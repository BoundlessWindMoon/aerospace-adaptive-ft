#!/usr/bin/env python3
"""Supply-curve sanity: per-kernel (overhead, fp64 SDC) points from matrix_solid,
Pareto frontier, lower convex hull, and the integrality (convexification) gap.

This is an offline check on existing results; it does not run new experiments.
"""
import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OPT = ROOT / "results" / "opt"
OUT = OPT / "roadmap" / "supply_curve_analysis.csv"


def load_pmu():
    times = {}
    with (OPT / "pmu_a4_t200_matrix_solid.csv").open() as f:
        for r in csv.DictReader(f):
            times[(r["benchmark"], r["policy"])] = float(r["exec_time_us"])
    return times


def load_sdc():
    sdc = {}
    with (OPT / "fi_outcomes_a4_t200_matrix_solid.csv").open() as f:
        for r in csv.DictReader(f):
            if r["fi_target_type"] != "fp64":
                continue
            key = (r["benchmark"], r["policy"])
            sdc[key] = float(r["sdc_pct"]) / 100.0
    return sdc


def pareto(points):
    # points: list of (o, e, policy); minimize o and e.
    pts = sorted(points, key=lambda x: (x[0], x[1]))
    out = []
    best_e = float("inf")
    for p in pts:
        if p[1] < best_e - 1e-15:
            out.append(p)
            best_e = p[1]
    return out


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def lower_hull(points):
    # points sorted by o ascending, e decreasing; lower convex envelope.
    h = []
    for p in points:
        while len(h) >= 2 and cross(h[-2], h[-1], p) <= 0.0:
            h.pop()
        h.append(p)
    return h


def hull_e_at(h, o):
    if o <= h[0][0]:
        return h[0][1]
    if o >= h[-1][0]:
        return h[-1][1]
    for i in range(len(h) - 1):
        x0, y0 = h[i][0], h[i][1]
        x1, y1 = h[i + 1][0], h[i + 1][1]
        if x0 <= o <= x1 and x1 > x0:
            return y0 + (y1 - y0) * (o - x0) / (x1 - x0)
    return h[-1][1]


def main():
    times = load_pmu()
    sdc = load_sdc()
    benches = sorted({b for (b, _) in times})
    rows = []
    for b in benches:
        native = times.get((b, "native"))
        if not native:
            continue
        pts = []
        for (bb, p), t in times.items():
            if bb != b:
                continue
            if (b, p) not in sdc:
                continue
            o = t / native
            e = sdc[(b, p)]
            pts.append((o, e, p))
        front = pareto(pts)
        hull = lower_hull(front)
        max_gap = 0.0
        for (o, e, p) in front:
            he = hull_e_at(hull, o)
            gap = e - he
            if gap > max_gap:
                max_gap = gap
        native_e = sdc.get((b, "native"), float("nan"))
        best_zero = min((o for (o, e, p) in pts if e <= 1e-12), default=float("nan"))
        rows.append({
            "benchmark": b,
            "n_points": len(pts),
            "n_frontier": len(front),
            "n_hull": len(hull),
            "max_convex_gap": max_gap,
            "native_e": native_e,
            "cheapest_e0_overhead": best_zero,
            "frontier": ";".join(f"{p}:{o:.3f}/{e:.4f}" for (o, e, p) in front),
            "hull": ";".join(f"{p}:{o:.3f}/{e:.4f}" for (o, e, p) in hull),
        })

    fields = list(rows[0].keys())
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"-> {OUT} ({len(rows)} kernels)")
    print("benchmark,native_e,cheapest_e0,max_convex_gap,n_frontier/n_hull")
    for r in rows:
        print(f'{r["benchmark"]},{r["native_e"]:.4f},{r["cheapest_e0_overhead"]:.3f},'
              f'{r["max_convex_gap"]:.4f},{r["n_frontier"]}/{r["n_hull"]}')


if __name__ == "__main__":
    main()
