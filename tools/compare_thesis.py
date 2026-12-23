#!/usr/bin/env python3
"""Compare two verified campaigns on identical fault draws, with independent calibration."""
import argparse
import csv
import io
from pathlib import Path

import numpy as np
from thesis_evidence import DEFAULT, ROOT, load, read, require, times


def compare(first, second):
    a, b = [load(d, "resolved.json") for d in (first, second)]
    for k in ("jobs", "statistics", "region", "seed", "orbit"):
        require(a[k] == b[k], f"incompatible study field {k}")
    for k in ("rounds", "warmup", "batch"):
        require(a["runtime"][k] == b["runtime"][k], f"incompatible runtime field {k}")
    require(
        load(first, "provenance.json")["sources"] == load(second, "provenance.json")["sources"],
        "different experimental sources",
    )
    lines = io.StringIO()
    writer = csv.writer(lines, lineterminator="\n")
    writer.writerow(
        [
            "case",
            "measurement",
            "trace",
            "calibration",
            "candidate",
            "base",
            "first_cpu",
            "second_cpu",
            "first_saved_pct",
            "second_saved_pct",
            "same_direction",
            "changed_slots",
            "first_held_over",
            "second_held_over",
        ]
    )
    cpus = [c["runtime"]["cpu"] for c in (a, b)]

    def emit(key, values, slots="", excess=("", "")):
        agree = "" if None in values else int(np.sign(values[0]) == np.sign(values[1]))
        writer.writerow(
            [*key, *cpus, *["" if v is None else f"{v:.6f}" for v in values], agree, slots, *excess]
        )

    def comparisons(folder):
        return {
            (row["case"], row["trace"], row["calibration"], row["vs"]): row
            for row in read(folder, "comparisons")
        }

    left, right = comparisons(first), comparisons(second)
    require(left.keys() == right.keys(), "inconsistent comparisons")
    for job in a["jobs"]:
        name = job["id"]
        stage = "cnn" if job["task"] == "cnn" else "matrix"
        roots = [d / "data" / stage / name for d in (first, second)]
        for split in ("cal", "held"):
            with np.load(roots[0] / (split + ".npz"), allow_pickle=False) as orig, np.load(
                roots[1] / (split + ".npz"), allow_pickle=False
            ) as replica:
                for field in ("actions", "fields", "events", "stats"):
                    require(
                        np.array_equal(orig[field], replica[field]),
                        f"changed {field} for {name} {split}",
                    )
        timings = [times(read(d, "held_time"), a["runtime"]["rounds"]) for d in roots]
        for policy in job["policies"]:
            if policy == "repeat":
                continue
            saved = [100 * np.median(1 - t[policy] / t["repeat"]) for t in timings]
            emit([name, "clean", "", "", policy, "repeat"], saved)
        ids = [
            {
                (r["trace"], r["calibration"]): r["id"]
                for r in read(d / "data/orbit", name)
                if r["menu"] == "joint"
                and float(r["cap"]) == a["orbit"]["measured_cap"]
                and float(r["scale"]) == 1
            }
            for d in (first, second)
        ]
        with np.load(roots[0] / "frozen.npz", allow_pickle=False) as x, np.load(
            roots[1] / "frozen.npz", allow_pickle=False
        ) as y:
            for key, row in left.items():
                case, trace, mode, base = key
                if case != name:
                    continue
                l, r = (idx[trace, mode] for idx in ids)
                slots = int(np.sum(x[l] != y[r])) if l in x and r in y else ""
                pair = (row, right[key])
                saved = [
                    float(v["saved_pct_median"]) if v["saved_pct_median"] else None for v in pair
                ]
                emit(
                    [name, "orbit", trace, mode, "joint", base],
                    saved,
                    slots,
                    [v["joint_held_over"] for v in pair],
                )
    return lines.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, default=DEFAULT)
    parser.add_argument("--second", type=Path, default=ROOT / "results/thesis-rq4-replica")
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    content = compare(args.first, args.second)
    if args.check:
        require(content == args.check.read_text(), "comparison table changed")
        print("Identical events and outcomes. Recreated", args.check)
    else:
        print(content, end="")
