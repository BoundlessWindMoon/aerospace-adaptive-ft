"""Interleave original and predicated CNN paths on identical held inputs."""

import argparse
import csv
import hashlib
import json
import os
from time import perf_counter_ns

from experiment import Bench, BUILD, OUT, cc, draw, np, save, ACTIONS

PRED = OUT / "predicated"
PAIRS = (
    ("task", "branch_task"),
    ("legacy", "branch_legacy"),
    ("task", "legacy"),
    ("task", "repeat"),
    ("task", "projected"),
    ("changed_slots", "frozen"),
)


def jobs():
    with (PRED / "slots.csv").open() as f:
        frozen = np.array(
            [ACTIONS.index(row["reserve_joint"]) for row in csv.DictReader(f)], np.int32
        )
    changed = frozen.copy()
    changed[changed == ACTIONS.index("projected")] = ACTIONS.index("task")
    constants = {
        k: np.full(1024, ACTIONS.index(k.removeprefix("branch_")), np.int32)
        for k in ("task", "legacy", "branch_task", "branch_legacy", "repeat", "projected")
    }
    return constants, dict(frozen=frozen, changed_slots=changed)


def collect():
    cc.configure_runtime()
    libs = {}
    for key, folder, results in (("branch", "standard", OUT), ("select", "predicated", PRED)):
        meta = json.loads((results / "run.json").read_text())
        for f in ("clean.so", "fi.so"):
            if hashlib.sha256((BUILD / folder / f).read_bytes()).hexdigest() != meta["hashes"][f]:
                raise ValueError("Rebuild and run both sweeps before comparison")
        libs[key] = Bench(2, 24, BUILD / folder)
        libs[key].verify()
    rows = []
    for cpu in (44, 20):
        os.sched_setaffinity(0, {cpu})
        for table in jobs():
            names = list(table)
            if cpu == 20:
                names.reverse()
            for trial in range(-1, 24):
                ev = draw(2, 24, "held", len(next(iter(table.values()))), 115000 + trial, False)
                for order, name in enumerate(names):
                    b = libs["branch" if name.startswith("branch_") else "select"]
                    start = perf_counter_ns()
                    b.batch(b.clean, table[name], ev)
                    ns = perf_counter_ns() - start
                    if trial >= 0:
                        rows.append(
                            dict(
                                cpu=cpu,
                                trial=trial,
                                order=order,
                                action=name,
                                count=len(ev),
                                elapsed_ns=ns,
                            )
                        )
                names = names[1:] + names[:1]
    save(PRED, "paired_time", rows)


def summary(export):
    with (PRED / "paired_time.csv").open() as f:
        rows = list(csv.DictReader(f))
    out = []
    for cpu in (44, 20):

        def times(k):
            chosen = [r for r in rows if int(r["cpu"]) == cpu and r["action"] == k]
            assert [int(r["trial"]) for r in chosen] == list(range(24))
            return np.array([int(r["elapsed_ns"]) / int(r["count"]) for r in chosen])

        for a, b in PAIRS:
            x, y = times(a), times(b)
            saved = 100 * (1 - x / y)
            out.append(
                dict(
                    cpu=cpu,
                    action=a,
                    baseline=b,
                    ns=round(float(np.median(x)), 2),
                    baseline_ns=round(float(np.median(y)), 2),
                    wins=int(sum(saved > 0)),
                    trials=len(x),
                    median_pct=round(float(np.median(saved)), 4),
                    q25_pct=round(float(np.quantile(saved, 0.25)), 4),
                    q75_pct=round(float(np.quantile(saved, 0.75)), 4),
                )
            )
    if export:
        save(PRED, "paired_summary", out)
    else:
        with (PRED / "paired_summary.csv").open() as f:
            assert list(csv.DictReader(f)) == [{k: str(v) for k, v in r.items()} for r in out]
        print("paired timing audit passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--audit", action="store_true")
    args = p.parse_args()
    if not args.audit:
        collect()
    summary(not args.audit)
