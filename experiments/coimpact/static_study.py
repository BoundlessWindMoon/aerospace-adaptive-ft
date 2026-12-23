"""Infer from IR first. Only the optional validation phase runs a target."""

import argparse
import csv
import ctypes as ct
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from time import perf_counter

from infer import BUILD, ROOT, Unsupported, choose, dependence, isl, parse, task

HERE = Path(__file__).resolve().parent
OUT = ROOT / "results/coimpact/static"
sys.path.insert(0, str(ROOT / "experiments/edge_rounds/recovery"))
import study as trace

original = trace.fp.layout
NEW = ("gemm", "mvt", "trmm", "syrk", "syr2k", "gesummv")
KERNELS = trace.fp.KERNELS + NEW


def layout(kernel, m, n, k):
    # ABI roles, delivered buffers and allowed sources. No checker directions.
    p, q = ct.c_double(1.3), ct.c_double(0.8)
    if kernel == "gemm":
        return (
            [m, n, k, p, q, "A", "B", "C"],
            dict(A=m * k, B=k * n, C=m * n),
            [("A", "C"), ("B", "C")],
        )
    if kernel == "mvt":
        return [n, "x", "y", "u", "v", "A"], dict(x=n, y=n, u=n, v=n, A=n * n), [("A", "xy")]
    if kernel == "trmm":
        return [m, n, p, "A", "B"], dict(A=m * m, B=m * n), [("A", "B")]
    if kernel == "syrk":
        return [n, m, p, q, "C", "A"], dict(C=n * n, A=n * m), [("A", "C")]
    if kernel == "syr2k":
        return [n, m, p, q, "C", "A", "B"], dict(C=n * n, A=n * m, B=n * m), [("A", "C")]
    if kernel == "gesummv":
        return (
            [n, p, q, "A", "B", "T", "x", "y"],
            dict(A=n * n, B=n * n, T=n, x=n, y=n),
            [("T", "y"), ("x", "y")],
        )
    return original(kernel, m, n, k)


def command(*args):
    return subprocess.check_output(args, cwd=BUILD, text=True)


def compile_ir():
    flags = shlex.split(command("llvm-config-15", "--cxxflags"))
    libs = shlex.split(
        command(
            "llvm-config-15", "--ldflags", "--libs", "core", "irreader", "analysis", "--system-libs"
        )
    )
    command("clang++-15", *flags, "-std=c++17", "-O1", HERE / "Access.cpp", *libs, "-o", "access")
    command(
        "clang-15",
        "-O1",
        "-Xclang",
        "-disable-llvm-passes",
        "-S",
        "-emit-llvm",
        ROOT / "benchmarks/benchmarks.c",
        *trace.run.inc_flags([ROOT / d for d in trace.run.BENCH_INCLUDE_DIRS]),
        "-o",
        "suite_raw.ll",
    )
    command(
        "opt-15",
        "-passes=always-inline,sroa,mem2reg,loop-simplify,verify",
        "-S",
        "suite_raw.ll",
        "-o",
        "suite.ll",
    )


def write(filename, rows):
    with (OUT / (filename + ".csv")).open("w") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def analyze(contracts=None):
    suite = (BUILD / "suite.ll").read_text()
    names = re.findall(r"^define .*?@bench_pb_(\w+)\(", suite, re.M)
    assert len(names) == 30
    coverage = []
    plans = []
    for name in names:
        begin = perf_counter()
        p = subprocess.run(
            ["./access", "suite.ll", "bench_pb_" + name], cwd=BUILD, capture_output=True, text=True
        )
        if p.returncode not in (0, 2):
            raise RuntimeError(p.stderr)
        result = dict(
            kernel=name, access=int(not p.returncode), symbolic=0, one_step="", reason="", ms=0
        )
        mapping = None
        ctx = isl.DEFAULT_CONTEXT
        ctx.reset_operations()
        ctx.set_max_operations(3000000)
        try:
            if p.returncode:
                raise Unsupported(p.stderr.strip().removeprefix("unsupported: "))
            entries, strides = parse(p.stdout)
            mapping = dependence(entries)
            result["symbolic"] = 1
        except Unsupported as e:
            result["reason"] = str(e)
        except isl.Error as e:
            if "maximal number of operations" not in str(e):
                raise
            result["reason"] = "analysis budget exhausted"
        finally:
            ctx.set_max_operations(0)
            ctx.reset_operations()
        result["ms"] = round((perf_counter() - begin) * 1e3, 3)
        if not p.returncode and name in ("jacobi2d", "jacobi1d", "fdtd2d"):
            # A separate task contract for a single time step.
            entries, strides = parse(p.stdout, {"p0": 1})
            mapping = dependence(entries)
            result["one_step"] = 1
        coverage.append(result)
        if name not in KERNELS:
            continue
        assert mapping is not None
        (BUILD / (name + ".tsv")).write_text(p.stdout)
        # No values or shape substitutions enter the map or the check search.
        args, _, tasks = layout(name, 5, 7, 4)
        if name == "3mm":
            tasks = tasks + [("EF", "Y")]
        if contracts is not None:
            tasks = contracts.get(name, [])
        for source, out in tasks:
            h = task(mapping, [args.index(x) for x in source], [args.index(x) for x in out])
            assert not h.is_empty()
            strategy = choose(h)
            # For a single vector by_j simply checks each delivered scalar.
            if strategy == "by_j" and len(out) == 1 and strides[args.index(out)] == "vector":
                strategy = "per_element"
            plans.append(
                dict(
                    kernel=name,
                    source=source,
                    output=out,
                    policy=strategy,
                    strides=" ".join(f"{j}={strides[j]}" for j in sorted(strides)),
                    relation=str(h),
                )
            )
    write("coverage", coverage)
    write("plans", plans)
    print(
        "All-parameter / one-step fallback / access / scanned",
        sum(r["symbolic"] for r in coverage),
        sum(r["one_step"] == 1 and not r["symbolic"] for r in coverage),
        sum(r["access"] for r in coverage),
        len(coverage),
    )
    for p in plans:
        print(p["kernel"], p["source"], p["output"], p["policy"])
    # A name-only change must preserve access patterns. An indirect address
    # and a data-dependent branch must be rejected.
    renamed = suite.replace("@bench_pb_", "@other_")
    (BUILD / "renamed.ll").write_text(renamed)
    for name in KERNELS:
        lines = command("./access", "renamed.ll", "other_" + name).splitlines()[1:]
        assert lines == (BUILD / (name + ".tsv")).read_text().splitlines()[1:]
    (BUILD / "reject.c").write_text(
        """
    void gather(int n, int *p, double *x, double *y){
        for(int i=0;i<n;i++) y[i]=x[p[i]];
    }
    void mask(int n, double *x, double *y){
        for(int i=0;i<n;i++) if(x[i]>0) y[i]=x[i];
    }
    """
    )
    command(
        "clang-15",
        "-O1",
        "-Xclang",
        "-disable-llvm-passes",
        "-S",
        "-emit-llvm",
        "reject.c",
        "-o",
        "reject.ll",
    )
    command(
        "opt-15", "-passes=sroa,mem2reg,loop-simplify,verify", "-S", "reject.ll", "-o", "neg.ll"
    )
    for fn in ("gather", "mask"):
        p = subprocess.run(["./access", "neg.ll", fn], cwd=BUILD, capture_output=True, text=True)
        assert p.returncode == 2 and "unsupported" in p.stderr
    print("renamed and rejection checks passed", flush=True)


def coordinates(arg, index, args, sizes, strides):
    stride = strides[arg]
    width = sizes[args[arg]] if stride == "vector" else args[int(stride[1:])]
    return divmod(index, width)


def edges(plan, args, sizes):
    """Instantiate only for independent validation, never for inference."""
    h = isl.Map(plan["relation"])
    for j, a in enumerate(args):
        if type(a) == int:
            dim = h.find_dim_by_name(isl.dim_type.param, f"p{j}")
            assert dim >= 0
            h = h.fix_val(isl.dim_type.param, dim, a)
    cells = set()

    def add(point):
        cells.add(
            tuple(point.get_coordinate_val(isl.dim_type.set, j).to_python() for j in range(5))
        )

    h.wrap().flatten().foreach_point(add)
    return cells


def validate(cases=None, bits=(63, 60, 50, 7)):
    with (OUT / "plans.csv").open() as f:
        plans = list(csv.DictReader(f))
    trace.fp.layout = layout
    trace.fp.KERNELS = KERNELS
    trace.fp.BUILD = trace.run.BUILD = BUILD
    lib = trace.fp.compile_trace()
    rows = []
    cases = cases or [
        ((5, 7, 4), 781),
        ((8, 11, 6), 781),
        ((3, 4, 2), 781),
        ((13, 9, 5), 963),
        ((4, 15, 3), 1257),
        ((12, 5, 1), 473),
    ]
    for name in KERNELS:
        for num, (shape, seed) in enumerate(cases):
            args, sizes, _ = layout(name, *shape)
            t = trace.Trace(lib, name, shape, seed)
            for plan in [r for r in plans if r["kernel"] == name]:
                strides = {
                    int(a): s for a, s in (item.split("=") for item in plan["strides"].split())
                }
                predicted = edges(plan, args, sizes)
                actual = set()
                events = changed = 0
                for src in plan["source"]:
                    role = trace.Task(t, src, plan["output"])
                    positions = {}
                    for o, y in enumerate(plan["output"]):
                        for j, addr in enumerate(t.addr[y]):
                            i, c = coordinates(args.index(y), j, args, sizes, strides)
                            positions[t.last[addr]] = (i + o, c)
                    for j, v in enumerate(role.src):
                        slot = args.index(src)
                        coord = (slot,) + coordinates(slot, j, args, sizes, strides)
                        for dst in role.reach[j]:
                            actual.add(coord + positions[dst])
                        if len(plan["source"]) > 1:
                            continue  # pooled case overlaps
                        for bit in bits:
                            t.reset()
                            t.lib.start_trace(None, max(v, 0), bit, None)
                            if v < 0:
                                ct.c_uint64.from_address(t.ptr[v]).value ^= 1 << bit
                            t.fn(*t.args)
                            assert trace.word(trace.read(t.ptr[v])) == t.clean[t.ptr[v]] ^ (
                                1 << bit
                            )
                            diff = [
                                positions[u]
                                for u in role.dst
                                if trace.word(trace.read(t.ptr[u])) != t.clean[t.ptr[u]]
                            ]
                            assert all(coord + d in predicted for d in diff)
                            events += 1
                            changed += bool(diff)
                assert predicted == actual, (
                    name,
                    shape,
                    plan["source"],
                    len(predicted - actual),
                    len(actual - predicted),
                )
                rows.append(
                    dict(
                        kernel=name,
                        shape="x".join(map(str, shape)),
                        seed=seed,
                        source=plan["source"],
                        output=plan["output"],
                        new_kernel=int(name in NEW),
                        new_shape=int(num >= 3),
                        pairs=len(predicted),
                        trace_pairs=len(actual),
                        extra=len(predicted - actual),
                        missing=len(actual - predicted),
                        events=events,
                        changed=changed,
                    )
                )
    write("validation", rows)
    print(len(rows), "maps", sum(r["events"] for r in rows), "injections")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--verify", action="store_true", help="run benchmarks and compare to already-saved plans"
    )
    args = ap.parse_args()
    BUILD.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(BUILD)
    if args.verify:
        validate()
    else:
        compile_ir()
        analyze()
