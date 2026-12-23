"""Post-hoc sensitivity to site frequencies, with matched holdout replay."""

import argparse
import os
from audit import load
from experiment import (
    ACTIONS,
    BUILD,
    Bench,
    OUT,
    SITES,
    TASKS,
    cc,
    freeze,
    np,
    reserve,
    save,
    upper,
    relative,
)

TESTS = 2 * (6 * 2 + 6 * 3 + 9 * 4)


def analyze(stage, task, timing=None):
    k = TASKS.index(task)
    rates = cc.trace()
    faults = load(stage, "faults")
    costs = {r["action"]: float(r["cal_ns"]) for r in load(stage, "actions") if r["task"] == task}

    def by_site(split, forecast):
        rows = [
            r for r in faults if r["task"] == task and r["split"] == split and r["site"] != "all"
        ]

        def limit(r):
            n = int(r["n"])
            q = upper(int(r["bad"]), n, TESTS)
            return reserve(q, n, TESTS) if forecast else q

        assert len(rows) == len(costs) * len(SITES[k])
        return {a: max(limit(r) for r in rows if r["action"] == a) for a in costs}

    # Evaluate the stored decision and two alternative calibrations. No use
    # of the validation split or its event counts for any calibration.
    records = [r for r in load(stage, "slots") if r["task"] == task]
    plans = {
        "stored": np.array([ACTIONS.index(r.get("reserve_joint", r["joint"])) for r in records])
    }
    for forecast in (False, True):
        q = by_site("cal", forecast)
        menu = freeze(costs, q, rates, cc.CAP)
        for p in ("original", "joint"):
            plans[("reserve_" if forecast else "") + p] = menu[p]
    held = by_site("held", False)
    if timing is not None:
        timing.update(plans)
    rows = []
    for name, v in plans.items():
        risk = np.asarray([l * held[ACTIONS[a]] for l, a in zip(rates, v)])
        cost = float(np.mean([costs[ACTIONS[a]] for a in v]))
        mix = " ".join(f"{a}={int(sum(v==i))}" for i, a in enumerate(costs) if i in v)
        rows.append(
            dict(
                task=task,
                plan=name,
                mix=mix,
                predicted_ns=cost,
                held_worst=max(risk),
                held_worst_over=int(sum(risk > cc.CAP)),
            )
        )
    return rows


def replay(export):
    cc.configure_runtime()
    if export:
        os.sched_setaffinity(0, {44})
    raw = [] if export else load(OUT, "mixture_time")
    rows = []
    for k, t in enumerate(TASKS):
        stage = OUT / "predicated" if k == 2 else OUT
        plans = {}
        analyze(stage, t, plans)
        plans = {p: v for p, v in plans.items() if p.startswith("reserve_")}
        if k == 2:
            v = plans["reserve_joint"].copy()
            v[v == ACTIONS.index("projected")] = ACTIONS.index("task")
            plans["replace_projected"] = v
        if export:
            b = Bench(k, 24, BUILD / ("predicated" if k == 2 else "standard"))
            b.verify()
            times, _ = b.time("held", plans, 15, 81120 + k * 100, raw)
        else:
            times = {}
            reps = {}
            for p, v in plans.items():
                key = reps.setdefault(v.tobytes(), p)
                times[p] = np.array(
                    [
                        int(r["elapsed_ns"]) / int(r["length"])
                        for r in raw
                        if r["task"] == t and r["plan"] == key
                    ]
                )
                assert len(times[p]) == 15
        for p, v in times.items():
            rows.append(
                dict(
                    task=t,
                    plan=p,
                    ns=float(np.median(v)),
                    saved_vs_original=relative(v, times["reserve_original"]),
                    saved_vs_joint=relative(v, times["reserve_joint"]),
                )
            )
    if export:
        save(OUT, "mixture_time", raw)
        save(OUT, "mixture_replay", rows)
    else:
        assert load(OUT, "mixture_replay") == [{k: str(v) for k, v in r.items()} for r in rows]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    for folder, tasks in [(OUT, TASKS), (OUT / "pilot", TASKS), (OUT / "predicated", ["cnn"])]:
        rows = [row for t in tasks for row in analyze(folder, t)]
        if args.export:
            save(folder, "mixture", rows)
        else:
            assert load(folder, "mixture") == [{k: str(v) for k, v in r.items()} for r in rows]
            print(folder.name, "site sensitivity audit passed")
    replay(args.export)
