"""Compile IR-derived projections and challenge them on native executions."""

import argparse
import csv
import ctypes as ct
import math
import os
import shlex
import subprocess

import static_study as suite
from static_study import HERE, ROOT, KERNELS, trace, layout
from synthesize import synthesize, wrapper, Unsupported

BUILD = ROOT / "build/coimpact_gen"
OUT = ROOT / "results/coimpact/generated"
POINTER = ct.POINTER(ct.c_double)


def run(*cmd):
    return subprocess.check_output(cmd, text=True, cwd=BUILD)


def write(name, rows):
    with (OUT / f"{name}.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read(name):
    with (OUT / f"{name}.csv").open() as f:
        return list(csv.DictReader(f))


def compile_access():
    flags = shlex.split(run("llvm-config-15", "--cxxflags"))
    libs = shlex.split(
        run(
            "llvm-config-15", "--ldflags", "--libs", "core", "irreader", "analysis", "--system-libs"
        )
    )
    run("clang++-15", *flags, "-std=c++17", "-O1", HERE / "Access.cpp", *libs, "-o", "access")


def generate(ir, contracts=None):
    plans, summary, code = (
        {},
        [],
        ['#include "project.h"', "#include <stdlib.h>", '#include "entry.h"'],
    )
    for k in KERNELS:
        args, _, tasks = layout(k, 5, 7, 4)
        if k == "3mm":
            tasks = tasks + [("EF", "Y")]
        if contracts is not None:
            tasks = contracts.get(k, [])
        text = run("./access", ir, "--expressions", "bench_pb_" + k)
        for src, out in tasks:
            prefix = f"check_{k}_{src}_{out}"
            row = dict(
                kernel=k, source=src, output=out, policy="", snapshots="", backup="", reason=""
            )
            summary.append(row)
            try:
                p = synthesize(text, list(map(args.index, src)), list(map(args.index, out)))
                code.append(p.c_code(prefix))
                code.append(wrapper(p, "bench_pb_" + k, prefix))
            except Unsupported as e:
                row["reason"] = str(e)
                continue
            row.update(
                policy=p.policy,
                snapshots=" ".join(args[j] for j in p.snapshots),
                backup=" ".join(args[j] for j in p.backup),
            )
            plans[k, src, out] = (p, prefix)
    write("plans", summary)
    (BUILD / "generated.c").write_text("\n\n".join(code) + "\n")
    replay = run(
        "llvm-extract-15",
        *("--func=bench_pb_" + k for k in sorted({k for k, _, _ in plans})),
        "-S",
        ir,
        "-o",
        "-",
    ).replace("@bench_pb_", "@replay_bench_pb_")
    assert "@memory_event" not in replay and "@llvm.fmuladd" not in replay
    (BUILD / "ordered_replay.ll").write_text(replay)
    common = [
        "clang-15",
        "-O3",
        "-march=native",
        "-ffp-contract=off",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-fPIC",
        "-shared",
        "-I",
        HERE,
        "generated.c",
        "ordered_replay.ll",
        "-lm",
        "-Wl,-z,defs",
    ]
    run(*common, ir, "-o", "guarded.so")
    run(*common, "-DGEN_FAULT", ir.parent / "trace.so", "-o", "generated.so")
    return plans


def bind(lib, t, p, prefix):
    args, _, _ = layout(t.kernel, *t.shape)
    dims = (ct.c_int * len(args))()
    scalar = (ct.c_double * len(args))()
    inputs = (POINTER * len(args))()
    outputs = (POINTER * len(args))()
    objs = (POINTER * len(args))()
    for i, x in enumerate(args):
        if isinstance(x, int):
            dims[i] = x
        elif isinstance(x, ct.c_double):
            scalar[i] = x.value
        elif i in p.inputs:
            a = t.arrays[x]
            inputs[i] = type(a).from_buffer_copy(t.initial[x]) if i in p.snapshots else a
        if i in p.outputs:
            outputs[i] = t.arrays[x]
        if isinstance(x, str):
            objs[i] = t.arrays[x]
    fn = getattr(lib, prefix)
    fn.argtypes = [
        ct.POINTER(ct.c_int),
        POINTER,
        ct.POINTER(POINTER),
        ct.POINTER(POINTER),
        ct.c_double,
    ]
    fn.restype = ct.c_int
    guard = getattr(lib, "guard_" + prefix)
    guard.argtypes = [ct.POINTER(ct.c_int), POINTER, ct.POINTER(POINTER), ct.c_double]
    guard.restype = ct.c_int
    return (lambda tol: fn(dims, scalar, inputs, outputs, tol)), (
        lambda tol: guard(dims, scalar, objs, tol)
    )


def validate(
    plans,
    native,
    *,
    cases=None,
    bits=range(64),
    tolerances=(0.01, 0.001, 0.0001),
    distribution="uniform",
):
    lib = ct.CDLL(str(BUILD / "generated.so"))
    lib.set_entry.argtypes = [ct.c_void_p, ct.c_int]
    lib.set_entry.restype = None
    normal = ct.CDLL(str(BUILD / "guarded.so"))
    rows = []
    for k in KERNELS:
        jobs = [(s, o, p, name) for (key, s, o), (p, name) in plans.items() if key == k]
        if not jobs:
            continue
        for shape, seed in cases or [
            ((5, 7, 4), 781),
            ((8, 11, 6), 781),
            ((3, 4, 2), 781),
            ((13, 9, 5), 963),
            ((4, 15, 3), 1257),
            ((12, 5, 1), 473),
        ]:
            t = trace.Trace(native, k, shape, seed, distribution)
            for src, out, p, prefix in jobs:
                t.reset()
                t.lib.start_trace(None, 0, 0, None)
                t.fn(*t.args)
                judge, deliver = bind(lib, t, p, prefix)
                baseline = [x for b in out for x in t.arrays[b]]
                norm = math.hypot(*baseline)
                assert norm > 0
                assert judge(0.01) == 0 and judge(0.0001) == 0 and judge(0) == 2
                # A failed input guard, NaN or overflow must never certify.
                a = t.arrays[out[0]]
                before = a[0]
                for v in (math.nan, math.inf, 1.0e300):
                    a[0] = v
                    assert judge(0.01) != 0
                a[0] = before
                t.reset()
                _, clean_guard = bind(normal, t, p, prefix)
                assert clean_guard(0.01) == 0 and all(
                    trace.word(x) == trace.word(y)
                    for x, y in zip((x for b in out for x in t.arrays[b]), baseline)
                )
                counts = {
                    tol: dict(
                        events=0,
                        harmful=0,
                        missed=0,
                        alarm=0,
                        review=0,
                        benign_retry=0,
                        replayed=0,
                        delivered_bad=0,
                    )
                    for tol in sorted(tolerances, reverse=True)
                }
                for source in src:
                    role = trace.Task(t, source, out)
                    for v in role.src:
                        for bit in bits:
                            t.reset()
                            t.lib.start_trace(None, max(v, 0), bit, None)
                            if v < 0:
                                ct.c_uint64.from_address(t.ptr[v]).value ^= 1 << bit
                            t.fn(*t.args)
                            assert ct.c_uint64.from_address(t.ptr[v]).value == (
                                t.clean[t.ptr[v]] ^ (1 << bit)
                            )
                            actual = [x for b in out for x in t.arrays[b]]
                            e = math.hypot(*(x - y for x, y in zip(actual, baseline)))
                            last_code = 0
                            decisions = {tol: judge(tol) for tol in counts}
                            for tol, r in counts.items():
                                fail = not math.isfinite(e) or e > tol * norm
                                code = decisions[tol]
                                assert not last_code or code
                                last_code = code
                                r["events"] += 1
                                r["harmful"] += fail
                                r["missed"] += fail and code == 0
                                r["alarm"] += code == 1
                                r["review"] += code == 2
                                r["benign_retry"] += not fail and code != 0
                                assert not (fail and code == 0), (
                                    k,
                                    shape,
                                    source,
                                    out,
                                    v,
                                    bit,
                                    tol,
                                )
                                # Re-inject inside the complete wrapper. Neither the
                                # golden result nor the Python snapshots reach it.
                                t.reset()
                                t.lib.start_trace(None, max(v, 0), bit, None)
                                lib.set_entry(t.ptr[v] if v < 0 else None, bit)
                                assert deliver(tol) == code
                                delivered = [x for b in out for x in t.arrays[b]]
                                expected = baseline if code else actual
                                assert all(
                                    trace.word(x) == trace.word(y)
                                    for x, y in zip(delivered, expected)
                                )
                                r["replayed"] += bool(code)
                                error = math.hypot(*(x - y for x, y in zip(delivered, baseline)))
                                r["delivered_bad"] += not math.isfinite(error) or error > tol * norm
                for tol, r in counts.items():
                    rows.append(
                        dict(
                            kernel=k,
                            source=src,
                            output=out,
                            shape="x".join(map(str, shape)),
                            seed=seed,
                            tol=tol,
                            pooled=int(len(src) > 1),
                            **r,
                        )
                    )
        print("verified", k, flush=True)
    write("validation", rows)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--reuse", action="store_true", help="use a prior static_study.py --verify build"
    )
    ap.add_argument("--audit", action="store_true")
    args = ap.parse_args()
    if not args.audit:
        BUILD.mkdir(parents=True, exist_ok=True)
        OUT.mkdir(parents=True, exist_ok=True)
        trace.fp.layout = layout
        trace.fp.KERNELS = KERNELS
        trace.fp.BUILD = trace.run.BUILD = BUILD
        os.environ["TMPDIR"] = str(BUILD)
        compile_access()
        if args.reuse:
            native = ct.CDLL(str(suite.BUILD / "trace.so"))
            ir = suite.BUILD / "ordered.ll"
        else:
            native = trace.fp.compile_trace()
            ir = BUILD / "ordered.ll"
        plans = generate(ir)
        validate(plans, native)
    audit()


def audit():
    plans = read("plans")
    assert len(plans) == 20 and sum(bool(p["policy"]) for p in plans) == 16
    valid = read("validation")
    assert len(valid) == 16 * 6 * 3
    expected = {(p["kernel"], p["source"], p["output"]) for p in plans if p["policy"]}
    for tol in (0.01, 0.001, 0.0001):
        group = [r for r in valid if float(r["tol"]) == tol]
        assert len({(r["kernel"], r["source"], r["output"], r["shape"]) for r in group}) == 6 * len(
            expected
        )
        assert {(r["kernel"], r["source"], r["output"]) for r in group} == expected
        assert all(
            int(r["missed"]) == int(r["delivered_bad"]) == 0
            and int(r["events"]) > 0
            and int(r["replayed"]) == int(r["alarm"]) + int(r["review"])
            and int(r["alarm"]) + int(r["review"]) == int(r["harmful"]) + int(r["benign_retry"])
            for r in group
        )
        solo = [r for r in group if r["pooled"] == "0"]
        print(
            tol,
            {
                k: sum(int(r[k]) for r in solo)
                for k in ("events", "harmful", "missed", "alarm", "review", "benign_retry")
            },
        )


if __name__ == "__main__":
    main()
