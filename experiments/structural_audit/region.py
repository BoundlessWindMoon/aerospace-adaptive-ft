"""LLVM 15 regression for ABFT + residual DMR. Run from the repository root."""
import ctypes as ct
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / "build/region"
sys.path.insert(0, str(ROOT / "experiments"))
from benchmark_harness import BENCH_INCLUDE_DIRS, inc_flags

from roadmap.evaluate_aerospace_pipelines import protection_flags

EXCLUSIVE, _ = protection_flags()
REGION, HIGH = protection_flags(region_compose=True)
STACKED = [flag for flag in EXCLUSIVE if flag != "-atft-layer-exclusive"]


def run(*cmd):
    p = subprocess.run(cmd, cwd=BUILD, text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError(f"{cmd}\n{p.stderr[-4000:]}")
    return p


def transform(src, out, flags, mode="native"):
    log = run("opt-15", "-load-pass-plugin=./libAdaptiveFTPass.so", "-passes=adaptive-ft,verify",
              "-atft-mode=" + mode, *flags, "-S", src, "-o", out).stderr
    (BUILD / (out + ".log")).write_text(log)
    return log


def build_native():
    BUILD.mkdir(exist_ok=True, parents=True)
    run("cmake", "-S", ROOT, "-B", ".", "-DLLVM_DIR=" + run("llvm-config-15", "--cmakedir").stdout.strip(),
        "-DCMAKE_CXX_COMPILER=clang++-15", "-DCMAKE_C_COMPILER=clang-15")
    run("cmake", "--build", ".", "--target", "AdaptiveFTPass", "atft_rt", "-j2")
    run("clang-15", "-O1", "-Xclang", "-disable-llvm-passes", "-S", "-emit-llvm",
        ROOT / "benchmarks/benchmarks.c", *inc_flags([ROOT / d for d in BENCH_INCLUDE_DIRS]), "-o", "raw.ll")
    run("opt-15", "-passes=always-inline,sroa,mem2reg,loop-simplify", "-S", "raw.ll", "-o", "ssa.ll")


def build():
    build_native()
    run("llvm-extract-15", "--func=bench_cnn_conv_gemm", "ssa.ll", "-S", "-o", "cnn.ll")
    for policy, flags in [("low", REGION), ("high", HIGH)]:
        log = transform("ssa.ll", policy + ".ll", flags, "approx-simd")
        assert "ATFT_REGION,bench_cnn_conv_gemm,abft_updates=1" in log
        assert "ATFT_REGION,bench_pb_3mm,abft_updates=3,dmr_stores=0" in log
    run("clang-15", "-O0", "-Xclang", "-disable-O0-optnone", "-ffp-contract=off",
        "-emit-llvm", "-S", HERE / "reduction.c", "-o", "reduce.ll")
    run("opt-15", "-passes=sroa,mem2reg,loop-simplify", "-S", "reduce.ll", "-o", "red.ll")
    log = transform("red.ll", "mixed.ll", REGION + ["-atft-abft-min-gemm-reuse=8"])
    assert "ATFT_DMR_GENERIC,bench_mul," in log
    assert "ATFT_DMR_GENERIC,bench_mixed," not in log
    assert ("ATFT_REGION,bench_mixed,abft_updates=1,dmr_stores=1,dmr_branches=0,"
            "dmr_returns=0,reloads=3,shadow_arith=2,opaque=0") in log
    transform("cnn.ll", "no_dmr.ll", REGION + ["-atft-dmr-no-inject"])
    assert "call void @atft_loop_vote_commit" not in (BUILD / "no_dmr.ll").read_text()


def primary_site(ir, stage):
    """Locate the scalar primary instruction after pass O3, ignoring replicas."""
    before, middle = ir.split("call void @atft_abft_pre_bilinear_gen")
    middle, after = middle.split("call void @atft_abft_post_bilinear_gen")
    section, pattern, ty = {
        "im2col": (before, r"load (?:double|i64), ptr ", "double"),
        "gemm": (middle, r"fadd double ", "double"),
        "relu": (after, r"fcmp olt double ", "i1"),
    }[stage]
    matches = re.findall(r"^  (%[\w.]+) = (" + pattern + r".*)$", section, re.M)
    primary = [(name, rhs) for name, rhs in matches if not name.startswith("%atft.")]
    if stage == "gemm" and len(primary) == 2:
        # In stacked DMR, only the original update feeds the output store.
        primary = [(name, rhs) for name, rhs in primary if f"store double {name}," in section]
    assert len(primary) == 1, (stage, matches)
    return (*primary[0], ty)


def perturb(ir, stage):
    """Change the first dynamic result of one primary instruction after pass O3."""
    name, rhs, ty = primary_site(ir, stage)
    # LLVM can turn the first copy into a bitwise i64 load.
    if rhs.startswith("load i64"):
        ty = "i64"
        change = """%fp = bitcast i64 %v to double
  %plus = fadd double %fp, 1.0
  %changed = bitcast double %plus to i64"""
    elif ty == "double":
        change = "%changed = fadd double %v, 1.0"
    else:
        change = "%changed = xor i1 %v, true"
    ir = ir.replace(f"  {name} = {rhs}\n",
                    f"  %raw.event = {rhs}\n  {name} = call {ty} @event({ty} %raw.event)\n", 1)
    return ir + f"""
@fired = global i1 false
define internal {ty} @event({ty} %v) {{
  %already = load volatile i1, ptr @fired
  store volatile i1 true, ptr @fired
  {change}
  %result = select i1 %already, {ty} %v, {ty} %changed
  ret {ty} %result
}}
"""


def dispatcher(name, *modules):
    run("cmake", "--build", ".", "--target", "harness_rt")
    run("clang-15", "-O3", "-march=native", "-shared", "-fPIC",
        HERE / "region_dispatch.c", *modules, "libatft_rt.a", "libharness_rt.a",
        *(f"-I{ROOT / d}" for d in ("include", "harness", "benchmarks")),
        "-Wl,-Bsymbolic", "-lm", "-o", name)
    lib = ct.CDLL(str(BUILD / name))
    lib.measure_guard.argtypes = [ct.c_void_p]*4 + [ct.c_int]
    lib.measure_guard.restype = None
    return lib


def library(tag, ir):
    (BUILD / (tag + ".ll")).write_text(ir)
    run("opt-15", "-passes=verify", "-disable-output", tag + ".ll")
    run("clang-15", "-O3", "-march=native", "-ffp-contract=off", "-shared", "-fPIC",
        tag + ".ll", "-Wl,--whole-archive", "libatft_rt.a", "-Wl,--no-whole-archive", "-lm", "-o", tag + ".so")
    lib = ct.CDLL(str(BUILD / (tag + ".so")))
    lib.atft_abft_set(1, 0)  # Observe detection separately from repair.
    lib.bench_cnn_conv_gemm.argtypes = [ct.c_int] * 4 + [ct.c_void_p] * 4
    lib.bench_cnn_conv_gemm.restype = None
    return lib


def check(lib, dims, stage, tag, dmr_stages):
    ci, co, h, w = dims
    n = h * w
    x = (ct.c_double * (n * ci))(*[(i * 7 + 6) % 9 - 4 for i in range(n * ci)])
    weights = (ct.c_double * (co * ci * 9))(*[(i * 3 + 1) % 5 - 2 for i in range(co * ci * 9)])
    patch = (ct.c_double * (ci * 9 * n))()
    y = (ct.c_double * (co * n))()
    ref = []
    for oc in range(co):
        for p in range(n):
            total = 0
            for r in range(ci * 9):
                iy, ix = p // w + r // 3 % 3 - 1, p % w + r % 3 - 1
                if 0 <= iy < h and 0 <= ix < w:
                    total += weights[oc * ci * 9 + r] * x[r // 9 * n + iy * w + ix]
            ref.append(max(0, total))
    if stage == "shared_input":
        x[0] += 1  # incorrect memory before either load
    args = (*dims, x, weights, y, patch)
    stats = (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")
    prev = list(stats)
    lib.bench_cnn_conv_gemm(*args)
    assert stats[0] - prev[0] == co and stats[2] == 0
    abft, dmr = stats[1] - prev[1], lib.atft_dmr_take_flag()
    print(tag, stage, dims, "output[0]", y[0], "ABFT", abft, "DMR", dmr)
    assert abft == int(stage == "gemm")
    assert dmr == int(stage in dmr_stages)
    assert lib.atft_dmr_take_flag() == 0
    if stage == "clean":
        assert list(y) == ref
    elif stage == "shared_input":
        assert ref == [2] and list(y) == [3] and patch[4] == 3
    else:
        assert ct.c_bool.in_dll(lib, "fired").value
        assert ref == [2] and list(y) == ([0] if stage == "relu" else [3])
        assert patch[4] == (3 if stage == "im2col" else 2)
        if abft or dmr:
            lib.bench_cnn_conv_gemm(*args)  # explicit caller retry
            assert list(y) == ref and not lib.atft_dmr_take_flag()
            assert stats[1] == prev[1] + abft


def check_repair(lib):
    # Re-arm the same GEMM fault. A valid snapshot permits local repair.
    # Otherwise the runtime must leave recovery to the caller.
    stats = (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")
    x, weights = ct.c_double(2), (ct.c_double * 9)(*[1] * 9)
    y, workspace = ct.c_double(), (ct.c_double * 9)()
    lib.atft_abft_set(1, 1)
    with patch.dict(os.environ):
        os.environ.pop("ATFT_ABFT_NOCOPY", None)
        for nocopy in (False, True):
            if nocopy:
                os.environ["ATFT_ABFT_NOCOPY"] = "1"
            before = list(stats)
            ct.c_bool.in_dll(lib, "fired").value = False
            lib.bench_cnn_conv_gemm(1, 1, 1, 1, ct.byref(x), weights, ct.byref(y), workspace)
            assert stats[1] == before[1] + 1 and not lib.atft_dmr_take_flag()
            assert stats[2] == before[2] + int(not nocopy)
            assert y.value == (3 if nocopy else 2)


def time_clean(libs):
    # Same shape and inputs as eval_suite.c. Rotate order for paired timings.
    ci, co, h, w = 8, 16, 16, 16
    n = h * w
    x = (ct.c_double * (ci * n))(*[((i * 7) % 13 - 6) / 4 for i in range(ci * n)])
    weights = (ct.c_double * (co * ci * 9))(*[((i * 5) % 11 - 5) / 8 for i in range(co * ci * 9)])
    patch = (ct.c_double * (ci * 9 * n))()
    y = (ct.c_double * (co * n))()
    args = (ci, co, h, w, x, weights, y, patch)
    times = {tag: [] for tag in libs}
    tags = list(libs)
    ref = None
    for i in range(16):
        for tag in tags:
            lib = libs[tag]
            fn = lib.bench_cnn_conv_gemm
            start = perf_counter_ns()
            for _ in range(32):
                fn(*args)
            elapsed = (perf_counter_ns() - start) / 32000
            if i:
                times[tag].append(elapsed)
            assert not lib.atft_dmr_take_flag()
            assert not (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")[1]
            if ref is None:
                ref = list(y)
            assert list(y) == ref
        tags = tags[1:] + tags[:1]
    for tag, values in times.items():
        print(tag, "median us/call", round(statistics.median(values), 2))
    return times


def ablations():
    for overlap in (False, True):
        for predicates in (False, True):
            tag = "overlap" if overlap else "region"
            flags, stages = REGION.copy(), ["im2col"]
            if overlap:
                flags.append("-atft-region-include-updates")
                stages.append("gemm")
            if predicates:
                stages.append("relu")
            else:
                tag += "_no_pred"
                flags.append("-atft-region-skip-predicates")
            yield tag, flags, stages


def check_variant(tag, flags, stages):
    log = transform("cnn.ll", tag + ".ll", flags)
    ir = (BUILD / (tag + ".ll")).read_text()
    assert ("call void @atft_loop_vote_commit" in ir) == (tag != "function")
    if tag == "region":
        assert ("ATFT_REGION,bench_cnn_conv_gemm,abft_updates=1,dmr_stores=1,dmr_branches=1,"
                "dmr_returns=0,reloads=2,shadow_arith=0,opaque=0") in log
    clean = library(tag + "_clean", ir)
    tiny = (1, 1, 1, 1)
    for dims in [tiny, (2, 3, 5, 9)]:
        check(clean, dims, "clean", tag, stages)
    check(clean, tiny, "shared_input", tag, stages)
    for stage in ["im2col", "gemm", "relu"]:
        lib = library(tag + "_" + stage, perturb(ir, stage))
        check(lib, tiny, stage, tag, stages)
        if stage == "gemm" and tag == "region":
            check_repair(lib)
    return clean


if __name__ == "__main__":
    # Keep the historical overlap and timing sweep out of the classifier run.
    build()
    variants = [("function", EXCLUSIVE, ()), ("stacked", STACKED, ("im2col", "gemm")),
                *ablations()]
    time_clean({tag: check_variant(tag, flags, stages) for tag, flags, stages in variants})
