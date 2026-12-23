"""Build separate timing and injection binaries from the same benchmark IR."""

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXP = ROOT / "experiments"
BUILD = ROOT / "build/closed_loop"
sys.path[1:1] = list(map(str, [EXP, EXP / "coimpact", EXP / "structural_audit"]))

KERNELS = ("pb_2mm", "pb_3mm", "cnn_conv_gemm", "cnn_readout", "cnn_conv")


def run(*cmd):
    p = subprocess.run(cmd, cwd=BUILD, capture_output=True, text=True)
    if p.returncode:
        print(p.stderr, file=sys.stderr)
        p.check_returncode()
    return p.stdout


def once(pattern, replacement, body):
    body, count = re.subn(pattern, replacement, body, flags=re.M)
    if count != 1:
        raise ValueError(f"expected one match for {pattern}, got {count}")
    return body


def checks(ssa, original):
    from coimpact.synthesize import synthesize

    flags = lambda *args: shlex.split(run("llvm-config-15", *args))
    run(
        "clang++-15",
        *flags("--cxxflags"),
        "-std=c++17",
        "-O1",
        EXP / "coimpact/Access.cpp",
        *flags("--ldflags", "--libs", "core", "irreader", "analysis", "--system-libs"),
        "-o",
        "access",
    )
    # Recover the 2-D indexing required by Access from the known flattened
    # GEMM ABI. Fail on an unrecognised loop or changed pass operand mapping.
    source = (ROOT / "benchmarks/benchmarks.c").read_text().split("void bench_cnn_conv_gemm(")[1]
    loop = source[source.index("for (int oc") : source.index("for (int i = 0; i < cout * N;")]
    (post,) = [s for s in original.splitlines() if "call void @atft_abft_post_bilinear_gen(" in s]
    if (
        "ptr %6, ptr %5, ptr %7, ptr null, ptr null" not in post
        or "i32 0, i32 0, double 0.000000e+00" not in post
    ):
        raise ValueError("unexpected convolution ABI")
    for flat, vla, count in (
        ("out[oc * N + p]", "out[oc][p]", 2),
        ("weights[oc * K + r]", "weights[oc][r]", 1),
        ("patch[r * N + p]", "patch[r][p]", 1),
    ):
        if loop.count(flat) != count:
            raise ValueError(flat)
        loop = loop.replace(flat, vla)
    (BUILD / "outline.c").write_text(
        "void outline(int cout,int N,int K,double weights[cout][K],"
        "double patch[K][N],double out[cout][N]){\n" + loop + "}\n"
    )
    run(
        "clang-15",
        "-O1",
        "-Xclang",
        "-disable-llvm-passes",
        "-S",
        "-emit-llvm",
        "outline.c",
        "-o",
        "outline.raw.ll",
    )
    run(
        "opt-15",
        "-passes=always-inline,sroa,mem2reg,loop-simplify",
        "-S",
        "outline.raw.ll",
        "-o",
        "outline.ll",
    )
    parts = ['#include "project.h"']
    for label, ir, name, src, dst, expected in (
        ("score2", ssa, "bench_pb_2mm", [6], [10], "by_j"),
        ("score3", ssa, "bench_pb_3mm", [5, 8], [11], "both"),
        ("score_c", "outline.ll", "outline", [4], [5], "by_i"),
    ):
        expr = run("./access", ir, "--expressions", name)
        (BUILD / (label + ".txt")).write_text(expr)
        plan = synthesize(expr, src, dst)
        if plan.policy != expected:
            raise ValueError(f"{label} direction changed: {plan.policy}")
        parts.append(plan.c_code(label, error_radius=label == "score_c"))
        print(label, plan.policy, flush=True)
    # Reuse both original class routines verbatim, without a second benchmark main.
    suite = (EXP / "eval_suite.c").read_text()
    start = suite.rindex("typedef struct {", 0, suite.index("} class_bound_t;"))
    parts.append(
        suite[start : suite.index("\n}", suite.index("static void prepare_class_bound(")) + 2]
    )
    parts.append(
        """typedef struct {
        const double *cls_fw, *cls_pool, *cls_logits;
        const class_bound_t *cls_bound;
    } suite_workspace_t;"""
    )
    start = suite.index("static int class_stable(")
    parts.append(suite[start : suite.index("\n}", start) + 2])
    (BUILD / "checks.h").write_text("\n".join(parts) + "\n")


def variant(ir, mode, fi):
    local, generated = mode in ("local", "hy", "abft"), mode in ("gen", "hy")

    def instrument(match):
        name, body = match[1], match[0]

        def flip(slot, site):
            return f"  call void @fault(ptr %{slot}, i32 {site})\n" if fi else ""

        def before_branch(block, target, calls):
            return once(rf"(^{block}:.*\n)(  br label %{target}$)", rf"\g<1>{calls}\g<2>", body)

        def around(callee, slot, before="", after=""):
            return once(
                rf"^(  (?:tail )?call void @atft_abft_{callee}\(ptr %{slot},.*\n)",
                before + ("" if generated else r"\g<1>") + after,
                body,
            )

        if name in ("pb_2mm", "pb_3mm"):
            two = name == "pb_2mm"
            out = 10 if two else 11
            for site, (slot, block) in enumerate([(6, 66)] if two else [(5, 72), (8, 111)]):
                body = (
                    around("check_matrix_const", slot, after=flip(slot, site))
                    if local
                    else before_branch(block, block + 1, flip(slot, site))
                )
            if local:
                body = around(
                    "post_gemm" if two else "check_matrix_const", out, before=flip(out, 2)
                )
            else:
                body = once(r"^  ret void$", flip(out, 2) + "  ret void", body)
        if name == "cnn_conv_gemm":
            pre = "  call void @save_patch(ptr %7)\n" if generated else ""
            post = "  call void @check_patch(ptr %5, ptr %6)\n" if generated else ""
            if local:
                body = around("pre_bilinear_gen", 6, before=pre, after=flip(7, 1))
                body = around("post_bilinear_gen", 6, before=flip(6, 2), after=post)
            else:
                body = before_branch(13, 80, pre + flip(7, 1))
                body = before_branch(135, 136, flip(6, 2) + post)
            if fi:
                body = once(
                    r"^  (%\d+) = (fcmp olt double .*)$",
                    r"  %unflipped = \2" + "\n" + r"  \1 = call i1 @gate(i1 %unflipped)",
                    body,
                )
        return body

    ir = re.sub(r"(?ms)^define [^\n]* @bench_(\w+)\(.*?^}", instrument, ir)
    if mode == "hy":
        ir = ir.replace("@atft_abft_pre_region(", "@save_y(")
    ir = re.sub(
        r"^  (%\w+) = call double @llvm.fmuladd.f64\(double (\S+), double (\S+), double (\S+)\)$",
        lambda m: f"  %prod.{m[1][1:]} = fmul double {m[2]}, {m[3]}\n  {m[1]} = fadd double %prod.{m[1][1:]}, {m[4]}",
        ir,
        flags=re.M,
    )
    if fi:
        ir += "\ndeclare void @fault(ptr,i32)\ndeclare i1 @gate(i1)\n"
    if generated:
        ir += "\ndeclare void @save_patch(ptr)\ndeclare void @check_patch(ptr,ptr)\n"
    return ir


def build(reuse_edge=False, pilot=False, predicated=False, protocol=False):
    from edge_guard import run as edge

    BUILD.mkdir(exist_ok=True, parents=True)
    os.environ["TMPDIR"] = str(BUILD)
    base = ROOT / "build/edge" if reuse_edge and not protocol else BUILD / "edge"
    if not reuse_edge:
        edge.BUILD = edge.OUT = base
        base.mkdir(exist_ok=True)
        edge.build()
    ssa = base / "ssa.ll"
    original = (base / "original.ll").read_text()
    if predicated:
        run(
            "clang++-15",
            *shlex.split(run("llvm-config-15", "--cxxflags")),
            "-std=c++17",
            "-O1",
            HERE / "Predicate.cpp",
            *shlex.split(
                run(
                    "llvm-config-15",
                    "--ldflags",
                    "--libs",
                    "core",
                    "irreader",
                    "analysis",
                    "transformutils",
                    "--system-libs",
                )
            ),
            "-o",
            "predicate",
        )
        count = run("./predicate", base / "original.ll", "bench_cnn_conv_gemm", "6", "predicate.ll")
        if int(count) != 1:
            raise ValueError("unexpected conditional store count " + count)
        original = (BUILD / "predicate.ll").read_text()
    run("llvm-extract-15", *("--func=bench_" + n for n in KERNELS), "-S", ssa, "-o", "tiny.ll")
    tiny = (BUILD / "tiny.ll").read_text()
    checks(ssa, original)
    output = BUILD / ("predicated" if predicated else "pilot" if pilot else "standard")
    if protocol:
        output = BUILD / ("protocol_" + output.name)
    output.mkdir(exist_ok=True)
    if protocol:
        # Layer-exclusive ABFT on matched kernels. Postpone vectorization
        # until after inserting the shared scalar predicate event boundary.
        run(
            "opt-15",
            f"-load-pass-plugin={base}/libAdaptiveFTPass.so",
            "-passes=adaptive-ft,verify",
            "-atft-mode=approx-simd",
            "-atft-abft-insert",
            "-atft-abft-ext",
            "-atft-layer-exclusive",
            "-atft-dmr-generic",
            "-vectorize-loops=false",
            "-vectorize-slp=false",
            "-S",
            "tiny.ll",
            "-o",
            "abft.ll",
        )
        abft = (BUILD / "abft.ll").read_text()
        for name in KERNELS[:3]:
            body = abft.split("@bench_" + name + "(", 1)[1].split("\n}", 1)[0]
            if "@atft_abft_" not in body or "@atft_loop_vote_commit" in body:
                raise ValueError(f"Unexpected ABFT-only baseline for {name}")
    for fi in (False, True):
        tag = "fi" if fi else "clean"
        files = []
        for mode in ("base", "gen", "local", "hy", "dmr") + (("abft",) if protocol else ()):
            src = original if mode in ("local", "hy") else tiny
            if mode == "abft":
                src = abft
            out = variant(src, mode, fi)
            if mode == "dmr":
                (BUILD / "input.ll").write_text(out)
                run(
                    "opt-15",
                    f"-load-pass-plugin={base}/libAdaptiveFTPass.so",
                    "-passes=adaptive-ft,verify",
                    "-atft-mode=approx-simd",
                    "-atft-dmr-generic",
                    "-S",
                    "input.ll",
                    "-o",
                    "dmr.ll",
                )
                out = (BUILD / "dmr.ll").read_text()
                if out.count("call void @atft_loop_vote_commit") < 4:
                    raise ValueError("missing DMR")
            dest = mode + "_" + tag + ".ll"
            (BUILD / dest).write_text(out.replace("@bench_", "@" + mode + "_"))
            if mode in ("base", "gen") and not pilot:
                # AdaptiveFTPass runs an internal host O3 pipeline before
                # the final clang invocation. Give plain kernels the same pass.
                run("opt-15", "-mcpu=native", "-passes=default<O3>", "-S", dest, "-o", dest)
            run("opt-15", "-passes=verify", dest, "-disable-output")
            files.append(dest)
        run(
            "clang-15",
            "-O3",
            "-march=native",
            "-ffp-contract=off",
            "-fPIC",
            "-shared",
            "-Wall",
            "-Wextra",
            "-DFI=" + str(int(fi)),
            "-DPROTOCOL=" + str(int(protocol)),
            "-DPILOT=" + str(int(pilot)),
            "-I.",
            "-I" + str(EXP / "coimpact"),
            "-I" + str(ROOT / "include"),
            "-I" + str(ROOT / "benchmarks"),
            *files,
            HERE / "driver.c",
            base / "libatft_rt.a",
            "-lm",
            "-Wl,-Bsymbolic,-z,defs",
            "-o",
            tag + ".so",
        )
        shutil.copy2(BUILD / (tag + ".so"), output / (tag + ".so"))
    shutil.copy2(BUILD / "checks.h", output / "checks.h")


if __name__ == "__main__":
    build("--reuse-edge" in sys.argv, predicated="--predicated" in sys.argv)
