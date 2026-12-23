#!/usr/bin/env python3
"""Post hoc checks for the thesis review. Read verified records without rerunning or fitting."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import numpy as np
from scipy.stats import binomtest

ROOT = Path(__file__).resolve().parents[1] / "results"
DATA = ROOT / "thesis" / "data"


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def instruction():
    rows = read(DATA / "instruction/summary.csv")
    policies = {r["policy"] for r in rows}
    groups = defaultdict(dict)
    for r in rows:
        groups[r["program"], r["category"]][r["policy"]] = r
    if any(set(g) != policies for g in groups.values()):
        raise ValueError("Run the archive verifier before reviewing incomplete campaigns")
    common = [group for group in groups.values() if all(int(r["trials"]) for r in group.values())]
    print("Common nonempty program/category strata", len(common), "of", len(groups))
    for a in common[0]:
        for c in ["all", "fp64", "int_arith", "load", "addr", "cast", "cmp_branch"]:
            selected = [g[a] for g in common if c == "all" or g[a]["category"] == c]
            n, s, d = [sum(int(r[k]) for r in selected) for k in ("trials", "sdc", "due")]
            if n:
                print(
                    a,
                    c,
                    n,
                    s,
                    d,
                    "sdc-field, DUE and sum (%)",
                    *(round(100 * x / n, 3) for x in (s, d, s + d))
                )


def numeric():
    rows = read(DATA / "numeric/cost.csv")
    print(
        "Timing cells",
        len(rows),
        "Q3 below double execution",
        sum(float(r["q3"]) < 1 for r in rows),
    )
    for base in ["vs_duplicate", "vs_native"]:
        kernels = defaultdict(list)
        for r in rows:
            kernels[r["kernel"]].append(float(r[base]))
        ratios = [v for g in kernels.values() for v in g]
        print(
            base,
            "median ratio across cells / median of kernel medians",
            round(median(ratios), 6),
            round(median(median(g) for g in kernels.values()), 6),
        )


def regions(cfg):
    examples = []
    for j in cfg["jobs"]:
        cnn = j["task"] == "cnn"
        root = DATA / ("cnn" if cnn else "matrix") / j["id"]
        clean = read(root / "clean.csv")
        for row in clean:
            if int(row["repeat_calls"]) and row["policy"] != "repeat":
                print(
                    j["id"],
                    row["policy"],
                    "fault-free retries",
                    row["repeat_calls"],
                    "of",
                    row["clean_calls"],
                    "wrong",
                    row["wrong"],
                )
        with np.load(root / "held.npz", allow_pickle=False) as archive:
            e, x = archive["events"], archive["stats"]
            fields = list(archive["fields"])
            actions = list(archive["actions"])

        def col(action, field):
            return x[actions.index(action), :, fields.index(field)].astype(bool)

        pairs = [("projected", "task")] if cnn else [("abft", "local"), ("gen", "hybrid")]
        for a, b in pairs:
            left, right = col(a, "bad"), col(b, "bad")
            ix = left != right
            better = int(np.sum(left & ~right))
            worse = int(np.sum(~left & right))
            print(
                j["id"],
                a,
                b,
                "bad to good / good to bad",
                better,
                worse,
                "changed retry",
                int((col(a, "retry") != col(b, "retry")).sum()),
            )
            if cnn:
                examples.append(e[ix])
                print("Affected tiles", Counter(map(int, e[ix, 0])))
                if better + worse:
                    print(
                        "Discordant held events",
                        e[ix].tolist(),
                        "two-sided exact McNemar (exploratory)",
                        binomtest(better, better + worse, 0.5).pvalue,
                    )
        chosen = "task" if cnn else "gen"
        raw, redo = col(chosen, "raw_bad"), col(chosen, "retry")
        print(
            chosen,
            "retry on acceptable injected outputs / acceptable",
            int((~raw & redo).sum()),
            int((~raw).sum()),
            round(100 * (~raw & redo).sum() / (~raw).sum(), 3),
        )
    if len(examples) == 2:
        print("Same discordant events in both CNN implementations", np.array_equal(*examples))


def schedule():
    records = read(ROOT / "thesis_comparison.csv")
    for base in ("fixed", "binary", "original", "numeric", "projection"):
        rows = [r for r in records if r["measurement"] == "orbit" and r["base"] == base]
        values = np.array([[float(r[k + "_saved_pct"]) for k in ("first", "second")] for r in rows])
        print(
            "joint vs",
            base,
            "medians (%)",
            np.median(values, axis=0).round(4),
            "paired signs",
            Counter(tuple(map(int, v)) for v in np.sign(values)),
        )
        if base == "original":
            pairs = [
                read(ROOT / run / "comparisons.csv") for run in ("thesis", "thesis-rq4-replica")
            ]

            def positive_iqr(records):
                return {
                    (r["case"], r["trace"], r["calibration"])
                    for r in records
                    if r["vs"] == base and r["saved_pct_q25"] and float(r["saved_pct_q25"]) > 0
                }

            print(
                "Q1 strictly positive in both", len(positive_iqr(pairs[0]) & positive_iqr(pairs[1]))
            )
            for kind in ("cnn", "2mm", "3mm"):
                m = values[[r["case"].endswith(kind) for r in rows]]
                print(
                    kind,
                    "medians (%)",
                    np.median(m, axis=0).round(4),
                    "both faster",
                    int((m > 0).all(axis=1).sum()),
                    "of",
                    len(m),
                )
    for run in ("thesis", "thesis-rq4-replica"):
        profiles = [
            r
            for path in (ROOT / run / "data/orbit").glob("*.csv")
            if not path.stem.endswith("_time")
            for r in read(path)
            if r["menu"] == "joint"
        ]
        print(
            run,
            "grid by cap, infeasibility, held excess",
            Counter(
                (r["cap"], int(r["infeasible_slots"]) > 0, int(r["held_over"] or 0) > 0)
                for r in profiles
            ),
        )


if __name__ == "__main__":
    instruction()
    numeric()
    regions(json.loads((ROOT / "thesis/resolved.json").read_text()))
    schedule()
