"""Verify completeness and reconstruct outcomes from raw measurements."""

from collections import Counter, defaultdict
import csv
import gzip
from itertools import product
import math
import numpy as np
from protocol.config import require
from protocol import policy as p


def read(folder, name):
    with (folder / (name + ".csv")).open() as f:
        rows = list(csv.DictReader(f))
    require(rows, f"empty table {folder}/{name}")
    return rows


def same(row, expected):
    for k, v in expected.items():
        ok = (
            math.isclose(float(row[k]), v, rel_tol=1e-10, abs_tol=1e-16)
            if isinstance(v, float)
            else row[k] == str(v)
        )
        require(ok, f"mismatch {k} {row[k]} vs {v}")


def coverage(rows, fields, expected):
    actual = [tuple(r[f] for f in fields) for r in rows]
    require(
        len(actual) == len(set(actual)) and set(actual) == set(expected),
        f"missing, extra or duplicate observations for {fields}",
    )


def instructions(cfg, root):
    spec = cfg["instruction"]
    rows = read(root, "summary")
    coverage(
        rows,
        ["policy", "category", "program"],
        product(spec["policies"], spec["categories"], spec["programs"]),
    )
    for a, c in product(spec["policies"], spec["categories"]):
        block = {r["program"]: r for r in rows if r["policy"] == a and r["category"] == c}
        totals = defaultdict(Counter)
        with gzip.open(root / (a + "_" + c + ".csv.gz"), "rt") as stream:
            for item in csv.DictReader(stream):
                prog = item["program"]
                n = totals[prog]
                require(
                    int(item["trial"]) == sum(n.values())
                    and 1 <= int(item["step"]) <= int(block[prog]["dynamic_sites"])
                    and 0 <= int(item["bit_draw"]) < 64,
                    "invalid dynamic fault draw",
                )
                n[item["outcome"]] += 1
        for t, r in block.items():
            counts = {k: totals[t][k] for k in ("masked", "benign", "recovered", "sdc", "due")}
            trials = spec["trials"] if int(r["dynamic_sites"]) else 0
            same(r, dict(trials=trials, **counts))
            require(sum(counts.values()) == trials, "missing trials")


def spectral(cfg, root):
    widths = {"pre": 8192, "hidden": 2048, "score": 512}
    actions = ["native", "repeat", "layer", "select", "adaptive", "head"]
    faults = read(root, "faults")
    coverage(
        faults,
        ["split", "policy", "site"],
        product(("cal", "held"), actions, cfg["spectral"]["sites"]),
    )
    for split in ("cal", "held"):
        x = read(root, split)
        n = cfg["spectral"]["samples_per_split"]
        require(
            (n == "all" or len(x) == n) and len({r["sample_index"] for r in x}) == len(x),
            "spectral sample count",
        )
        for r in faults:
            if r["split"] == split:
                same(r, dict(events=len(x) * widths[r["site"]]))
                require(0 <= int(r["wrong"]) <= int(r["events"]), "invalid wrong count")
    coverage(
        read(root, "timing"),
        ["split", "policy", "round"],
        product(("cal", "held"), actions, map(str, range(cfg["runtime"]["rounds"]))),
    )


def static_or_numeric(cfg, root, static):
    w = cfg["workloads"]
    plans = read(root, "plans")
    fields = ["kernel", "source", "output"]
    coverage(plans, fields, [(k, s, o) for k, values in w["contracts"].items() for s, o in values])
    valid = read(root, "validation")
    shapes = ["x".join(map(str, s)) for s in w["shapes"]]
    tasks = [tuple(r[k] for k in fields) for r in plans if static or r["policy"]]
    if static:
        rows = read(root, "coverage")
        require(
            len({r["kernel"] for r in rows}) == len(rows) == 30, "PolyBench denominator changed"
        )
        coverage(valid, fields + ["shape"], [(*t, s) for t, s in product(tasks, shapes)])
        for r in valid:
            require(
                r["pairs"] == r["trace_pairs"] and int(r["missing"]) == int(r["extra"]) == 0,
                "symbolic relation disagrees with trace",
            )
        return
    require(all(r["policy"] or r["reason"] for r in plans), "unexplained rejection")
    coverage(
        valid,
        fields + ["shape", "distribution", "tol"],
        [
            (*t, s, d, str(u))
            for t, s, d, u in product(tasks, shapes, w["distributions"], w["tolerances"])
        ],
    )
    for r in valid:
        require(
            int(r["events"]) > 0
            and int(r["missed"]) == int(r["delivered_bad"]) == 0
            and int(r["alarm"]) + int(r["review"]) == int(r["replayed"]),
            "invalid delivery",
        )
    raw = read(root, "cost_raw")
    rounds = cfg["runtime"]["rounds"]
    coverage(
        raw,
        fields + ["n", "trial", "policy"],
        [
            (*t, str(n), str(i), a)
            for t, n, i, a in product(
                tasks, w["cost_sizes"], range(rounds), ("native", "project", "duplicate")
            )
        ],
    )
    values = {tuple(r[k] for k in fields + ["n", "policy", "trial"]): float(r["ns"]) for r in raw}
    table = read(root, "cost")
    coverage(table, fields + ["n"], [(*t, str(n)) for t, n in product(tasks, w["cost_sizes"])])
    for r in table:
        tag = tuple(r[k] for k in fields + ["n"])
        for baseline in ("native", "duplicate"):
            ratios = [
                values[tag + ("project", str(i))] / values[tag + (baseline, str(i))]
                for i in range(rounds)
            ]
            same(r, {"vs_" + baseline: round(float(np.median(ratios)), 5)})


def times(rows, rounds):
    seen = defaultdict(dict)
    for r in rows:
        a = r["policy"]
        i = int(r["round"])
        require(i not in seen[a] and int(r["elapsed_ns"]) > 0, "duplicate or invalid time")
        seen[a][i] = int(r["elapsed_ns"]) / int(r["length"])
    expected = set(range(rounds))
    require(all(set(t) == expected for t in seen.values()), "incomplete timing")
    return {a: np.array([t[i] for i in range(rounds)]) for a, t in seen.items()}


def region(cfg, folder, j):
    root = folder / "data" / ("cnn" if j["task"] == "cnn" else "matrix") / j["id"]
    rt = cfg["runtime"]
    clean = read(root, "clean")
    coverage(clean, ["policy"], [(a,) for a in j["policies"]])
    require(all(int(r["wrong"]) == 0 for r in clean), "fault-free deliveries changed")
    for split in ("cal", "held"):
        time = times(read(root, split + "_time"), rt["rounds"])
        require(set(time) == set(j["policies"]), "timing incomplete")
        if split == "cal":
            cost = {a: float(np.median(x)) for a, x in time.items()}
        n = cfg["region"]["events_per_split"]
        with np.load(root / (split + ".npz"), allow_pickle=False) as d:
            require(
                tuple(d["fields"]) == p.FIELDS and list(d["actions"]) == j["policies"],
                "invalid metadata",
            )
            x = d["stats"]
            e = d["events"]
        require(np.array_equal(e, p.events(cfg, j, split, n)), "event stream changed")
        require(
            x.shape == (len(j["policies"]), n, len(p.FIELDS)) and x.max() <= 1,
            "invalid event records",
        )
        require(
            (x[:, :, 0] == x[:1, :, 0]).all() and (x[:, :, 4] == x[:1, :, 4]).all(),
            "unpaired raw errors",
        )
        require(
            (x[:, :, 3] <= x[:, :, 2]).all()
            and (x[:, :, 1] == x[:, :, 0] * (1 - x[:, :, 2])).all(),
            "replay accounting",
        )
        for a in ("repeat", "task") if j["task"] == "cnn" else ("repeat", "gen", "hybrid"):
            if a in j["policies"]:
                require(not x[j["policies"].index(a), :, 1].any(), f"unexpected wrong delivery {a}")
        rows = read(root, split)
        expected = p.faults(cfg, j, split, e, x)
        require(len(expected) == len(rows), "missing rows")
        for actual, ref in zip(rows, expected):
            same(actual, ref)
    if "orbit" not in cfg["stages"]:
        return
    orbit = folder / "data/orbit"
    decisions = p.schedules(
        cfg, j, cost, read(root, "cal"), folder / "workspace/results/rq9_orbit_timeseries.csv"
    )
    recorded = read(root, "frozen")
    profiles = read(orbit, j["id"])
    require(len(decisions) == len(recorded) == len(profiles), "incomplete schedules")
    timefile = orbit / (j["id"] + "_time.csv")
    time = times(read(orbit, j["id"] + "_time"), rt["rounds"]) if timefile.exists() else {}
    aliases = {}
    with np.load(root / "frozen.npz", allow_pickle=False) as f:
        require(
            len(f.files) == sum(v is not None for _, v, _ in decisions), "infeasible plan mismatch"
        )
        for i, (h, v, rates) in enumerate(decisions):
            name = f"p{i}"
            same(recorded[i], h)
            meta = p.profile(cfg, j, (h, v, rates), cost, rows)
            meta.update(id=name, measured_as="", measured_ns="")
            if v is not None:
                require(np.array_equal(f[name], v), "frozen decision mismatch")
                if h["scale"] == 1 and h["cap"] == cfg["orbit"]["measured_cap"]:
                    rep = aliases.setdefault(v.tobytes(), name)
                    meta.update(measured_as=rep, measured_ns=float(np.median(time[rep])))
            same(profiles[i], meta)
    require(set(time) == set(aliases.values()), "incorrect deduplication of replay timings")


def verify(folder, cfg):
    for s in cfg["stages"]:
        root = folder / "data" / s
        if s in ("structure", "numeric"):
            static_or_numeric(cfg, root, s == "structure")
        if s == "instruction":
            instructions(cfg, root)
        if s == "spectral":
            spectral(cfg, root)
    cnn = {}
    for j in cfg["jobs"]:
        region(cfg, folder, j)
        if j["task"] == "cnn":
            for part in ("cal", "held"):
                k = (part, j["tolerance"], tuple(j["policies"]), tuple(j["sites"]))
                with np.load(
                    folder / "data/cnn" / j["id"] / (part + ".npz"), allow_pickle=False
                ) as f:
                    require(
                        np.array_equal(cnn.setdefault(k, f["stats"]), f["stats"]),
                        "predicate changed outcomes",
                    )
