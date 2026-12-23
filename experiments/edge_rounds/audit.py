"""Read-only cross-check of the four experiments. Uses Python standard library only."""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import quantiles

OUT = Path(__file__).resolve().parents[2] / "results/edge_rounds"


def load(name, **filters):
    with (OUT / (name + ".csv")).open() as f:
        return [r for r in csv.DictReader(f) if all(r[k] == v for k, v in filters.items())]


def totals(rows, **expected):
    assert rows
    for key, val in expected.items():
        found = sum(int(r[key]) for r in rows)
        assert found == val, (key, val, found)


def recovery():
    for p, m, stores, backup in [
        ("entry", "output", 996808, 5402),
        ("survive", "output", 701080, 2392),
        ("survive", "word", 357784, 2392),
        ("fixed", "word", 342240, 446),
    ]:
        r = load("recovery/r2" if p == "fixed" else "recovery/r1", policy=p, mode=m)
        assert len(r) == 66 and len({x["kernel"] for x in r}) == 6
        totals(r, events=10008, errors=0, changed=9885, replayed_stores=stores, backup_words=backup)
    blind = load("recovery/r2", policy="blind")
    totals(blind, events=10008, errors=1470)
    assert all(
        (r["kernel"], r["source"], r["output"]) == ("gemver", "A", "w")
        for r in blind
        if int(r["errors"])
    )
    totals(load("recovery/all_bits", policy="fixed"), events=21248, errors=0)
    totals(
        load("recovery/union_checks"),
        dag_count=16384,
        configurations=196608,
        structural_failures=0,
        masked_example_required_extra=1,
    )

    def plans(name):
        rows = load("recovery/" + name)
        totals(rows, events=5136, errors=0)
        return {
            tuple(r[k] for k in ("kernel", "shape", "seed", "source", "output", "budget")): int(
                r["worst_stores"]
            )
            for r in rows
        }

    a, b = plans("budget"), plans("constrained")
    assert len(a) == 56 and a.keys() == b.keys()
    assert sum(a[k] < b[k] for k in a) == 17 and all(a[k] <= b[k] for k in a)
    print("Recovery: 66 configurations, 17/56 strict improvements. Blind repair fails as expected.")


def intervals():
    totals(
        load("interval/fi"),
        events=4423680,
        harmful=1195626,
        miss_row=115302,
        miss_rc=53568,
        unsafe=0,
    )
    totals(
        load("interval/native_fi"), events=1287168, exact_intervals=1287168, exact_bitmasks=1287168
    )
    totals(
        load("interval/reorder"),
        events=1121280,
        wrong=0,
        unsafe_index=14238,
        whole=17940480,
        replayed=6881280,
    )
    for model, events, harmful, missed, redone, full in [
        ("persistent", 279360, 63830, 16911, 1120576, 2241152),
        ("temporary", 1120576, 284319, 31963, 4735616, 11965696),
        ("pulses", 37184, 9055, 995, 74368, 242176),
    ]:
        rows = load("locator/observe", model=model)
        assert len(rows) == 11
        totals(
            rows, events=events, harmful=harmful, missed=missed, wrong=0, redone=redone, full=full
        )
        for r in rows:
            height, width, k = (int(r[f]) for f in ("m", "n", "k"))
            if r["kernel"] in ("conv", "3mm_R"):
                height, width = width, height
            a = height * k * 64
            # Width w has w+1 possible cuts, w(w+1)/2 nonempty intervals.
            cases = {"persistent": width + 1, "temporary": width * (width + 1) // 2, "pulses": 1}
            terms = {
                "persistent": width * (width + 1) // 2,
                "temporary": width * (width + 1) * (width + 2) // 6,
                "pulses": 2,
            }
            assert int(r["events"]) == a * cases[model] and int(r["redone"]) == a * terms[model]
            if r["data"] != "2" and model == "temporary":
                assert not int(r["missed"])
    print("Read observation: 3 schedules, event counts and actual replay lengths checked.")


def locate():
    base = load("../edge_guard/events", policy="base", model="persistent")
    totals(base, events=279360, severe=63830, missed=16911, made_bad=12216)
    for policy, redone in [("locator", 2241152), ("once", 966365), ("reverse", 960203)]:
        rows = load("locator/fi2", policy=policy)
        assert len(rows) == len(base) == 82
        if policy == "locator":
            assert rows == load("locator/fi1")
        for ref, r in zip(base, rows):
            assert all(
                r[k] == ref[k] for k in ("kernel", "data", "m", "n", "k", "q", "width", "events")
            )
            assert r["events"] == r["replays"] == r["detected"]
            assert int(r["words"]) == (2 if r["kernel"].startswith("3mm") else 1)
        totals(rows, events=279360, bad=0, regen=0, redone=redone)
    totals(
        load("locator/controls"),
        events=136448,
        naive_wrong=1582,
        naive_severe=0,
        reverse_wrong=0,
        once_wrong=0,
    )
    for name, n, counts in [
        ("fi", 279360, (115269, 53236, 197374, 200983, 191563)),
        ("holdout", 390144, (131352, 1016, 197492, 226116, 211715)),
    ]:
        for p, c in zip(("bounded", "equal", "local", "suffix", "line"), counts):
            rows = load("tolerance/" + name, policy=p)
            totals(rows, trials=n, cert=c, unsafe=0, bad_replay=0)
            if name == "fi":
                totals(rows, acceptable=215530)
            if p in ("suffix", "line"):
                combined = load("locator/joint_" + name, policy=p)
                assert [{k: v for k, v in r.items() if k != "redone"} for r in combined] == rows
                if name == "fi":
                    totals(combined, redone=607576 if p == "suffix" else 408967)
    print("Location: persistent baseline paired. Numerical gates agree across both signatures.")


def timing():
    for raw, summary, keys, reps, cases in [
        ("raw1", "time1", ("binary", "kernel", "shape"), 11, 16),
        ("raw2", "time2", ("binary", "kernel", "shape"), 11, 48),
        ("observe_raw", "observe_time", ("kernel", "shape"), 15, 15),
        ("joint_raw", "joint_time", ("kernel", "m", "n", "k", "data"), 9, 11),
    ]:
        joint = raw == "joint_raw"
        baseline = "full" if joint else "bypass"
        group = defaultdict(lambda: defaultdict(dict))

        def key(r):
            return tuple(r[k] for k in keys)

        for r in load("locator/" + raw):
            event = (int(r["trial"]), r.get("bit"), r.get("address"), r.get("q"))
            caseset = group[key(r)][r["policy"]]
            assert event not in caseset
            caseset[event] = r
        assert len(group) == cases
        summ = load("locator/" + summary)
        assert len(summ) == (cases if raw == "observe_raw" else sum(map(len, group.values())))
        for s in summ:
            g = group[key(s)]
            v = g[s.get("policy", "observed")]
            b = g[baseline]
            assert v.keys() == b.keys() and len(b) == reps * (64 if joint else 1)
            if joint:
                totals(
                    v.values(),
                    cert=int(s["cert"]),
                    redone=int(s["redone"]),
                    extra_terms=int(s["terms"]),
                )

            def elapsed(x, i):
                return sum(float(r["ns"]) for ev, r in x.items() if ev[0] == i)

            quartiles = quantiles(
                [elapsed(v, i) / elapsed(b, i) for i in range(reps)], n=4, method="inclusive"
            )
            for field, computed in zip(("q1", "ratio", "q3"), quartiles):
                assert abs(float(s[field]) - computed) < 0.00000501, (summary, s, computed)
    print("Timings: per-trial paired ratios and quartiles reconstructed.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run Python without -O")
    recovery()
    intervals()
    locate()
    timing()
