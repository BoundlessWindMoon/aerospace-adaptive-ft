"""Recheck recorded FI, analytic assertions, and paired timing ratios."""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles

OUT = Path(__file__).resolve().parents[3] / "results/edge_rounds/tolerance"


def read(name):
    with (OUT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def audit():
    for name, total, summary in [
        ("fi", 279360, [115269, 53236, 197374, 200983, 191563]),
        ("holdout", 390144, [131352, 1016, 197492, 226116, 211715]),
    ]:
        rows = read(name)
        assert all(int(r["unsafe"]) == int(r["bad_replay"]) == 0 for r in rows)
        for p, cert in zip(["bounded", "equal", "local", "suffix", "line"], summary):
            selected = [r for r in rows if r["policy"] == p]
            assert sum(int(r["trials"]) for r in selected) == total
            assert sum(int(r["cert"]) for r in selected) == cert
            assert all(int(r["cert"]) <= int(r["acceptable"]) for r in selected)
            if p in ["local", "suffix", "line"]:
                assert all(int(r["cert"]) == int(r["local"]) + int(r["equal"]) for r in selected)
    assert all(r["clean"] == r["output"] == "1" and r["raw"] == "3" for r in read("danger"))
    g = defaultdict(dict)
    keys = ["kernel", "m", "n", "k", "data"]
    for r in read("mixed"):
        g[tuple(r[t] for t in keys)][r["policy"], int(r["trial"])] = r
    assert len(g) == 11
    result = []
    for key, rows in g.items():
        assert len(rows) == 45
        for policy in ["product", "bounded", "force", "suffix", "line"]:
            out = dict(zip(keys, key))
            out.update(policy=policy, cert=sum(int(rows[policy, i]["cert"]) for i in range(9)))
            for quantity in ["decision_ns", "whole_ns"]:

                def col(p):
                    return [float(rows[p, i][quantity]) for i in range(9)]

                ratios = [a / b for a, b in zip(col(policy), col("force"))]
                out[quantity] = round(median(col(policy)), 1)
                for stat, value in zip(
                    ["q1", "median", "q3"], quantiles(ratios, n=4, method="inclusive")
                ):
                    out[quantity + "_" + stat] = round(value, 5)
            result.append(out)
    with (OUT / "paired.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(result[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(result)
    print("ok: FI, holdout, witness, 11 mixed cost cases")


if __name__ == "__main__":
    audit()
