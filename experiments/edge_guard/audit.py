"""Read the saved CSVs only. Check paired FI, budgets and timing controls."""

import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2] / "results/edge_guard"


def load(name):
    with (ROOT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def verify_events():
    groups = defaultdict(dict)
    for r in load("events"):
        if r["model"] == "persistent":
            groups[r["kernel"], r["data"], r["q"]][r["policy"]] = r
    totals = defaultdict(int)
    for (_, _, q), variants in groups.items():
        assert len(variants) == 7
        base = variants["base"]
        trials = int(base["events"])
        for name, r in variants.items():
            assert int(r["events"]) == trials
            if name == "base":
                continue
            assert int(r["detected"]) == trials and not int(r["bad"])
            assert int(r["replays"]) + int(r["certified"]) == trials
            if name != "bounded":
                assert not int(r["certified"])
        for key in ("events", "severe", "missed", "made_bad", "still_bad"):
            totals[key] += int(base[key])
        if q == base["width"]:
            assert not int(base["changed"])
            totals["late_made_bad"] += int(base["made_bad"])
        for key in ("certified", "cert_changed", "replays"):
            totals[key] += int(variants["bounded"][key])
    print(dict(totals))
    assert totals == dict(
        events=279360,
        severe=63830,
        missed=16911,
        made_bad=12216,
        still_bad=76046,
        late_made_bad=9141,
        certified=115269,
        cert_changed=71577,
        replays=164091,
    )
    tolerance = load("tolerance")
    assert len(tolerance) == 42 and all(int(r["unsafe_certified"]) == 0 for r in tolerance)


def check_bicg():
    # An independent lower bound. A recovery action that computes a set
    # of q and s coordinates covers a Cartesian rectangle of input cells.
    rectangles = []
    for rows in range(1, 8):
        for cols in range(1, 16):
            mask = sum(
                1 << (4 * i + j)
                for i in range(3)
                for j in range(4)
                if rows >> i & 1 and cols >> j & 1
            )
            rectangles.append((mask, 5 * rows.bit_count() + 4 * cols.bit_count()))

    @lru_cache(None)
    def cover(left, budget):
        if not left:
            return 0
        pivot = left & -left
        return 1 + min(
            (
                cover(left & ~mask, budget)
                for mask, cost in rectangles
                if cost <= budget and mask & pivot
            ),
            default=100,
        )

    cases = load("footprint")
    plans = load("frontier")
    for rows, count in ((cases, 10008), (plans, 2328)):
        assert sum(int(r["events"]) for r in rows) == count
        assert all(int(r["residual"]) == 0 for r in rows)
        for r in rows:
            labels = list(map(int, r["labels"].split()))
            assert len(labels) == int(r["cells"]) and max(labels) < 1 << int(r["signal_bits"])
    costs = {}
    for r in plans:
        if r["kernel"] == "bicg" and r["output"] == "qs":
            b, worst = int(r["signal_bits"]), int(r["worst_stores"])
            assert cover(4095, worst) < 2**b <= cover(4095, worst - 1)
            costs[b] = worst
    print("BiCG minimum worst replay cost", costs)
    assert costs == {1: 31, 2: 21, 3: 13, 4: 9}


def check_times():
    raw = defaultdict(dict)
    for r in load("trials"):
        raw[r["kernel"], r["m"], r["policy"], r["bit"]][int(r["trial"])] = float(r["ns"])
    timings = load("timing")
    assert len(raw) == len(timings) == 12 * 17
    for r in timings:
        key = (r["kernel"], r["m"])
        t = raw[key + (r["policy"], r["bit"])]
        assert len(t) == 11
        assert median(t.values()) == float(r["ns"])
        bypass = "cold_bypass" if int(r["bit"]) >= 0 else "bypass"
        for label, policy in [("ratio", "base"), ("matched", bypass)]:
            ref = raw[key + (policy, "-1")]
            assert round(median(t[i] / ref[i] for i in range(11)), 4) == float(r[label])
    print(len(raw), "timing cases verified")


if __name__ == "__main__":
    verify_events()
    check_bicg()
    check_times()
