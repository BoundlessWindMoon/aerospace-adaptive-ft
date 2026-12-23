"""Standalone interval experiments. Requires Python 3.10+, Clang 15 and Linux."""
import argparse
import csv
import os
from pathlib import Path
import statistics
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "results/edge_rounds/interval"
BUILD = ROOT / "build/rounds_interval"


def rows(name):
    with (OUT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def summarize():
    def total(records, name):
        return sum(int(x[name]) for x in records)

    f, native, order, timings = map(rows, ("fi", "native_fi", "reorder", "times"))
    assert len(f) == 100 and total(f, "events") == 4423680
    assert total(f, "unsafe") == total(f, "miss_fold_all") == total(f, "miss_gray_all") == 0
    assert len(native) == 12 and total(native, "events") == 1287168
    assert all(t["events"] == t["exact_intervals"] == t["exact_bitmasks"] for t in native)
    assert len(order) == 16 and total(order, "events") == 1121280 and not total(order, "wrong")
    for records, first in ((f, 4), (native, 5), (order, 4)):
        print({name: total(records, name) for name in list(records[0])[first:]})
    assert len(timings) == 704
    groups = {}
    for rec in timings:
        key = rec["side"], rec["n"], rec["k"]
        case = groups.setdefault(key, {})
        case[rec["mode"], int(rec["trial"])] = float(rec["us"])
    assert len(groups) == 8
    with (OUT / "summary.csv").open("w", newline="") as dst:
        out = csv.writer(dst, lineterminator="\n")
        out.writerow(("side", "n", "k", "mode", "us", "ratio_q1", "ratio", "ratio_q3"))
        for key, group in groups.items():
            assert len(group) == 88
            for mode in sorted({m for m, _ in group}):
                us = [group[mode, t] for t in range(11)]
                ratio = [dt / group["row", t] for t, dt in enumerate(us)]
                q = statistics.quantiles(ratio, n=4, method="inclusive")
                out.writerow((*key, mode, round(statistics.median(us), 6), *(round(x, 5) for x in q)))


def build(cpu, reuse_timing):
    BUILD.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(BUILD)
    if cpu is not None:
        os.sched_setaffinity(0, {cpu})
    common = ["-O3", "-march=native", "-I" + str(ROOT / "include")]
    runtime = BUILD / "rt.o"
    subprocess.run(["clang-15", "-fPIC", *common, "-c", ROOT / "runtime/atft_runtime.c",
                    "-o", runtime], check=True)
    for source, result in (("faults", "fi"), ("native", "native_fi"), ("reorder", "reorder")):
        exe = BUILD / source
        subprocess.run(["clang++-15", "-std=c++17", *common, "-Wall", "-Wextra", "-Werror",
                        "-ffp-contract=off", HERE / (source + ".cpp"), runtime, "-lm",
                        "-o", exe], check=True)
        data = subprocess.check_output([exe])
        (OUT / (result + ".csv")).write_bytes(data)
        if source == "native" and not reuse_timing:
            (OUT / "times.csv").write_bytes(subprocess.check_output([exe, "time"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cpu", type=int)
    cli.add_argument("--summarize", action="store_true", help="regenerate summary.csv only")
    cli.add_argument("--reuse-timing", action="store_true", help="rebuild and rerun FI only")
    args = cli.parse_args()
    if not args.summarize:
        build(args.cpu, args.reuse_timing)
    summarize()
