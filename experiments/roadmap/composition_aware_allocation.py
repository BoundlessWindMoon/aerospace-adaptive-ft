#!/usr/bin/env python3
"""Composition-aware allocation on the 3-kernel chain.

Uses measured per-kernel options (o, e), chain propagation weights w (per-kernel SDC ->
end-to-end criticality), and stage time shares alpha. Compares:
  - independent: budget on sum(e_i) (treats every kernel's SDC as end-to-end)
  - composition-aware: budget on sum(w_i * e_i)
Both pick the min-overhead configuration meeting a budget; we report the TRUE end-to-end
criticality sum(w_i e_i) of the chosen configuration.

This is an offline analysis on measured numbers; it does not run new fault injection.
"""
import csv
import itertools
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "results" / "opt" / "roadmap" / "composition_allocation.csv"

# alpha: stage time share (chain_stage_times.c, N=128/T=20: 0.2096/0.4513/0.3391)
# softmax: decision stage is a cheap matvec+softmax; jacobi/LU shares dominate.
SCEN = {
    "gemm": {
        "alpha": {"jacobi": 0.2096, "lu": 0.4513, "gemm": 0.3391},
        "w": {"jacobi": 0.0, "lu": 0.118, "gemm": 1.0},
        "opts": {
            "jacobi": [("native", 1.0, 0.045), ("spectral1", 1.045, 0.020),
                       ("spectral3", 1.056, 0.018)],
            "lu": [("native", 1.0, 0.135), ("freivalds", 1.07, 0.0)],
            "gemm": [("native", 1.0, 0.055), ("abft", 1.819, 0.0)],
        },
    },
    "softmax": {
        "alpha": {"jacobi": 0.31, "lu": 0.68, "decision": 0.01},
        "w": {"jacobi": 0.143, "lu": 0.110, "decision": 1.0},
        "opts": {
            "jacobi": [("native", 1.0, 0.045), ("spectral1", 1.045, 0.020),
                       ("spectral3", 1.056, 0.018)],
            "lu": [("native", 1.0, 0.135), ("freivalds", 1.07, 0.0)],
            "decision": [("native", 1.0, 0.0)],
        },
    },
    "norm": {
        # w: A1 end-to-end SDC 91 / per-kernel 54 = 1.69; x 233 / 905 = 0.257
        "alpha": {"jacobi": 0.31, "lu": 0.68, "norm": 0.01},
        "w": {"jacobi": 91.0 / 54.0, "lu": 233.0 / 905.0, "norm": 1.0},
        "opts": {
            "jacobi": [("native", 1.0, 0.045), ("spectral1", 1.045, 0.020),
                       ("spectral3", 1.056, 0.018)],
            "lu": [("native", 1.0, 0.135), ("freivalds", 1.07, 0.0)],
            "norm": [("native", 1.0, 0.0)],
        },
    },
}


def configs(sc):
    names = list(sc["opts"].keys())
    for combo in itertools.product(*[sc["opts"][n] for n in names]):
        o = sum(sc["alpha"][n] * c[1] for n, c in zip(names, combo))
        e_true = sum(sc["w"][n] * c[2] for n, c in zip(names, combo))
        e_ind = sum(c[2] for c in combo)
        cfg = "+".join(f"{n}:{c[0]}" for n, c in zip(names, combo))
        yield {"config": cfg, "O": o, "E_true": e_true, "E_ind": e_ind}


def pick(cfgs, key, budget):
    ok = [c for c in cfgs if c[key] <= budget + 1e-15]
    return min(ok, key=lambda c: c["O"]) if ok else None


def main():
    rows = []
    for name, sc in SCEN.items():
        cfgs = list(configs(sc))
        budgets = sorted({round(c["E_true"], 8) for c in cfgs}
                         | {round(c["E_ind"], 8) for c in cfgs})
        for B in budgets:
            ind = pick(cfgs, "E_ind", B)
            comp = pick(cfgs, "E_true", B)
            if ind:
                rows.append({"scenario": name, "budget": B, "strategy": "independent",
                             "config": ind["config"], "O": ind["O"],
                             "E_true": ind["E_true"], "E_ind": ind["E_ind"]})
            if comp:
                rows.append({"scenario": name, "budget": B, "strategy": "composition",
                             "config": comp["config"], "O": comp["O"],
                             "E_true": comp["E_true"], "E_ind": comp["E_ind"]})

    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["scenario", "budget", "strategy", "config",
                                          "O", "E_true", "E_ind"])
        w.writeheader()
        w.writerows(rows)

    print(f"-> {OUT} ({len(rows)} rows)")
    for name in SCEN:
        print(f"\n== {name} ==")
        print("budget  ind_O  ind_Etrue  comp_O  comp_Etrue  comp_config")
        for B in sorted({r["budget"] for r in rows if r["scenario"] == name}):
            ind = next((r for r in rows if r["scenario"] == name
                        and r["budget"] == B and r["strategy"] == "independent"), None)
            comp = next((r for r in rows if r["scenario"] == name
                         and r["budget"] == B and r["strategy"] == "composition"), None)
            if ind and comp:
                print(f"{B:7.4f}  {ind['O']:5.3f}  {ind['E_true']:8.5f}  "
                      f"{comp['O']:5.3f}  {comp['E_true']:8.5f}  {comp['config']}")


if __name__ == "__main__":
    main()
