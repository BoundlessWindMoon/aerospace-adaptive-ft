"""Build the opt-in LLVM experiment outside the normal regression directory."""

import argparse
import csv
import os
import random
import re
import shlex
import statistics as stats
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from benchmark_harness import BENCH_INCLUDE_DIRS, inc_flags
from roadmap.evaluate_aerospace_pipelines import protection_flags

BUILD = ROOT / "build/edge"
OUT = ROOT / "results/edge_guard"
CFLAGS = [
    "-O3",
    "-march=native",
    "-ffp-contract=off",
    "-I" + str(ROOT / "include"),
    "-I" + str(ROOT / "benchmarks"),
    "-Wall",
    "-Wextra",
    "-Werror",
]


def run(*args):
    p = subprocess.run(args, cwd=BUILD, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f"{args}\n{p.stdout[-1000:]}\n{p.stderr[-4000:]}")
    return p


def transform(src, dst, fi=False):
    step = "edge-fi" if fi else "edge-guard"
    p = run(
        "opt-15",
        "-load-pass-plugin=./edge.so",
        f"-passes=function({step}),verify",
        "-S",
        src,
        "-o",
        dst,
    )
    return [line for line in p.stderr.splitlines() if line.startswith("EDGE,")]


def prepare():
    run(
        "cmake",
        "-S",
        ROOT,
        "-B",
        ".",
        "-DLLVM_DIR=" + run("llvm-config-15", "--cmakedir").stdout.strip(),
        "-DCMAKE_CXX_COMPILER=clang++-15",
        "-DCMAKE_C_COMPILER=clang-15",
    )
    run("cmake", "--build", ".", "--target", "AdaptiveFTPass", "atft_rt", "-j2")
    run(
        "clang-15",
        "-O1",
        "-Xclang",
        "-disable-llvm-passes",
        "-S",
        "-emit-llvm",
        ROOT / "benchmarks/benchmarks.c",
        *inc_flags([ROOT / d for d in BENCH_INCLUDE_DIRS]),
        "-o",
        "raw.ll",
    )
    run(
        "opt-15", "-passes=always-inline,sroa,mem2reg,loop-simplify", "-S", "raw.ll", "-o", "ssa.ll"
    )
    flags, _ = protection_flags(region_compose=True)
    p = run(
        "opt-15",
        "-load-pass-plugin=./libAdaptiveFTPass.so",
        "-passes=adaptive-ft,verify",
        "-atft-mode=approx-simd",
        *flags,
        "-atft-region-shadow=snapshot",
        "-S",
        "ssa.ll",
        "-o",
        "all.ll",
    )
    (BUILD / "adaptive.log").write_text(p.stderr)


def build():
    prepare()
    run(
        "clang++-15",
        *shlex.split(run("llvm-config-15", "--cxxflags").stdout),
        "-std=c++17",
        "-fno-rtti",
        "-shared",
        "-fPIC",
        "-O1",
        HERE / "EdgePass.cpp",
        "-o",
        "edge.so",
    )
    rows = transform("all.ll", "audit.ll")
    print(*rows, sep="\n", flush=True)
    assert len(rows) == 4 and len([r for r in rows if "opaque" in r]) == 1
    (OUT / "edges.csv").write_text(
        "tag,function,side,producer,output,loop\n" + "\n".join(rows) + "\n"
    )
    run(
        "llvm-extract-15",
        "--func=bench_pb_2mm",
        "--func=bench_pb_3mm",
        "--func=bench_cnn_conv_gemm",
        "-S",
        "all.ll",
        "-o",
        "original.ll",
    )
    assert transform("original.ll", "guard.ll") == rows
    assert transform("original.ll", "fi.ll", True) == rows
    # Negative controls and invariance under renaming.
    ir = (BUILD / "original.ll").read_text()
    (BUILD / "renamed.ll").write_text(ir.replace("bench_", "unseen_"))
    assert transform("renamed.ll", "other.ll") == [r.replace("bench_", "unseen_") for r in rows]
    changed = ir.replace(
        "tail call void @atft_abft_check_matrix_const",
        "call void @unknown_write()\n  tail call void @atft_abft_check_matrix_const",
    )
    changed = changed.replace(
        "tail call void @atft_abft_post_",
        "call void @unknown_write()\n  tail call void @atft_abft_post_",
    )
    (BUILD / "unknown.ll").write_text(changed + "\ndeclare void @unknown_write()\n")
    assert not transform("unknown.ll", "other.ll")
    cold, count = re.subn(
        r"(?m)^  call void @edge_open\(i32 ([01]),.*$",
        r"\g<0>\n  call void @edge_event(i32 \1)",
        (BUILD / "guard.ll").read_text(),
    )
    assert count == len(rows)
    (BUILD / "cold.ll").write_text(cold + "\ndeclare void @edge_event(i32)\n")
    run("opt-15", "-passes=verify", "-disable-output", "cold.ll")
    for tag in ("original", "guard", "cold", "fi"):
        run(
            "clang-15",
            *CFLAGS,
            "-D" + tag.upper() + "_BUILD",
            tag + ".ll",
            HERE / "edge.c",
            HERE / "probe.c",
            "libatft_rt.a",
            "-lm",
            "-o",
            tag,
        )


def write(name, rows):
    with (OUT / name).open("w", newline="") as f:
        out = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def timing():
    rng = random.Random(741)
    modes = [
        "base",
        "global",
        "stripe",
        "product",
        "copy",
        "bounded",
        "coded",
        "bypass",
        "cold_bypass",
    ]
    raw = []
    summary = []
    for op in range(4):
        for size in (32, 96, 192):
            cases = [
                (i, bit)
                for i in range(7)
                for bit in (-1, 63, 10)
                if not (bit >= 0 and i == 0) and not (bit == 10 and i not in (2, 5))
            ]
            cases.extend([(7, -1), (8, -1)])
            samples = {case: [] for case in cases}
            metadata = {}
            for trial in range(11):
                rng.shuffle(cases)
                for i, bit in cases:
                    tag = "original" if not i else "guard" if bit < 0 and i != 8 else "cold"
                    line = run(
                        "./" + tag, str(op), str(size), str(i if i < 7 else 0), str(bit)
                    ).stdout.strip()
                    name, m, n, k, ns, words, action = line.split(",")
                    row = dict(
                        kernel=name,
                        m=m,
                        n=n,
                        k=k,
                        policy=modes[i],
                        bit=bit,
                        words=words,
                        action=action,
                    )
                    raw.append(dict(**row, trial=trial, ns=ns))
                    samples[i, bit].append(float(ns))
                    metadata[i, bit] = row
            for key, values in samples.items():
                # Paired ratios in each randomized block, baseline is original clean.
                ratio = [v / b for v, b in zip(values, samples[0, -1])]
                matched = [v / b for v, b in zip(values, samples[7 if key[1] < 0 else 8, -1])]
                q = stats.quantiles(ratio, n=4, method="inclusive")
                summary.append(
                    dict(
                        **metadata[key],
                        ns=stats.median(values),
                        ratio=round(q[1], 4),
                        q1=round(q[0], 4),
                        q3=round(q[2], 4),
                        matched=round(stats.median(matched), 4),
                    )
                )
            print("timed", name, size, flush=True)
    write("trials.csv", raw)
    write("timing.csv", summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--skip-time", action="store_true")
    parser.add_argument("--cpu", type=int)
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True, parents=True)
    OUT.mkdir(exist_ok=True, parents=True)
    os.environ["TMPDIR"] = str(BUILD)
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    if not args.skip_build:
        build()
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    p = run("./fi")
    print(p.stderr, flush=True)
    (OUT / "events.csv").write_text(p.stdout)
    (OUT / "tolerance.csv").write_text(run("./fi", "--tolerance").stdout)
    if not args.skip_time:
        timing()


if __name__ == "__main__":
    main()
