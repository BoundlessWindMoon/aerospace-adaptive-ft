"""Common task and budget used by measurement, replay, and the classifier audit."""

import csv
import os
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments"))
import atft_core

# The first four IDs match eval_suite.c. The last two are controls only.
DIRECT, NATIVE, GUARD, REPEAT, LOCAL, DIRECT_REPEAT = range(6)
ACTIONS = {NATIVE: "native", GUARD: "guard", REPEAT: "repeat"}
SPLITS = {"cal": range(27), "held": range(27, 81)}
SITES = {"conv": 2048, "logit": 10}
# Only the post-hoc held-out audit includes input loads and ReLU tests.
# A padded 3x3 kernel has 15 + 16 + 15 valid loads along each axis.
AUDIT_SITES = {**SITES, "im2col": (15 + 16 + 15) ** 2, "relu": SITES["conv"]}

LATE = Fraction(1, 2)
# Historical stress point from adaptive_capstone.py, not a mission allocation.
CAP = 1e-4
ORBIT = "sampex"
REFERENCE = ROOT / "results/classification"
OUT = Path(os.environ.get("ATFT_CLASS_DIR", ROOT / "build/mainline/run")).resolve()


def configure_runtime():
    """Use the same runtime options for timing, injection and screening."""
    for key in list(os.environ):
        if key.startswith("ATFT_") and key != "ATFT_CLASS_DIR":
            del os.environ[key]
    os.environ.update(ATFT_ABFT_NOCOPY="1", ATFT_ABFT_RELU_COLUMNS="0")


def event_bits(site):
    return 1 if site == "relu" else 64


def orbit_trace():
    series, seconds = atft_core.load_continuous_lambda(ORBIT)
    if seconds <= 0 or any(b[0] - a[0] != seconds for a, b in zip(series, series[1:])):
        raise ValueError("The classifier audit requires equally spaced orbit samples")
    return [v for _, v in series], seconds


def trace():
    return orbit_trace()[0]


def cutoffs():
    return sorted(Fraction(str(CAP)) / Fraction(str(v)) for v in trace())


def read(name):
    with (OUT / f"region_class_{name}.csv").open(newline="") as f:
        return list(csv.DictReader(f))


def save(name, rows, columns=None):
    if OUT == REFERENCE.resolve():
        raise ValueError("The recorded run is read-only")
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / f"region_class_{name}.csv").open("w", newline="") as f:
        out = csv.DictWriter(f, fieldnames=columns or list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def policies(cost, risk, lam):
    """Build both menus independently, so dropping a dominated baseline
    action from the full curve never changes the two-action control.
    """
    if cost.keys() != ACTIONS.keys() or risk.keys() != ACTIONS.keys() or not len(lam):
        raise ValueError("Incomplete classifier calibration or empty trace")
    curve = atft_core.protection_curve(cost, risk)
    baseline = (NATIVE, REPEAT)
    two = atft_core.protection_curve(
        {a: cost[a] for a in baseline}, {a: risk[a] for a in baseline}
    )
    # Keep even dominated constant plans for paired measurements.
    plans = {name: np.full(len(lam), a, dtype=np.int32) for a, name in ACTIONS.items()}
    fixed, = atft_core.adaptive_plan(curve, [max(lam)], CAP)
    plans["best_fixed"] = plans[ACTIONS[fixed]]
    for name, menu in (("schedule", two), ("joint", curve)):
        plans[name] = np.asarray(atft_core.adaptive_plan(menu, lam, CAP), dtype=np.int32)
    return plans, curve


def decisions(lam, plans):
    return [
        dict(
            step=i, rate=v, **{k: ACTIONS[plans[k][i]] for k in ("best_fixed", "schedule", "joint")}
        )
        for i, v in enumerate(lam)
    ]


def conditional_rates(split, actions):
    """Layer-conditional risks for requested columns only, including native-only screening."""
    rows = [r for r in read("grid") if r["split"] == split]
    expected = {(tile, site) for tile in SPLITS[split] for site in SITES}
    assert len(rows) == len(expected)
    assert {(int(r["tile"]), r["layer"]) for r in rows} == expected
    assert all(int(r["n"]) == 64 * SITES[r["layer"]] for r in rows)

    def rate(a, site):
        sub = [r for r in rows if r["layer"] == site]
        assert all(0 <= int(r[a]) <= int(r["n"]) for r in sub)
        return Fraction(sum(int(r[a]) for r in sub), sum(int(r["n"]) for r in sub))

    return {a: tuple(rate(a, s) for s in SITES) for a in actions}


def paired_costs(split, actions, convert=float):
    pairs = {}
    for row in read("times"):
        if row["split"] == split and row["plan"] in actions:
            trial = pairs.setdefault(int(row["rep"]), {})
            assert row["plan"] not in trial
            trial[row["plan"]] = convert(row["us"])
    assert pairs and all(set(t) == set(actions) and min(t.values()) > 0 for t in pairs.values())
    return list(pairs.values())
