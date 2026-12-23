"""Calibrate, freeze decisions before validation injection, and replay actual kernels."""

import csv
import json
import os
import shutil
import sys
from time import perf_counter_ns
import numpy as np

from worker import EXP, ROOT, write, require, digest
from protocol import policy as p

sys.path.insert(0, str(EXP / "closed_loop"))
from experiment import Bench, TASKS, ABI_ACTIONS, FIELDS, cc
from build import BUILD, build


def bind(cfg, j):
    require(p.ABI == ABI_ACTIONS and p.FIELDS == FIELDS, "driver ABI drift")
    directory = BUILD / ("protocol_predicated" if j["predicated"] else "protocol_standard")
    return Bench(
        TASKS.index(j["task"]),
        j["width"],
        directory,
        options=dict(
            **j, seed=cfg["seed"], alpha=cfg["region"]["alpha"], beta=cfg["region"]["beta"]
        ),
    )


def measure(cfg, j, b, plans, split, offset):
    rt = cfg["runtime"]
    aliases = {}
    unique = {}
    for name, v in plans.items():
        aliases[name] = unique.setdefault(v.tobytes(), name)
    names = list(unique.values())
    times = {name: [] for name in names}
    if not names:
        return [], {}, {}
    rng = np.random.default_rng(cfg["seed"] + offset)
    rng.shuffle(names)
    size = len(plans[names[0]])
    rows = []
    for i in range(-rt["warmup"], rt["rounds"]):
        e = p.events(cfg, j, split, size, i + rt["warmup"] + offset, False)
        for ix, name in enumerate(names):
            start = perf_counter_ns()
            b.batch(b.clean, plans[name], e)
            elapsed = perf_counter_ns() - start
            if i >= 0:
                times[name].append(elapsed / size)
                rows.append(
                    dict(
                        case=j["id"],
                        split=split,
                        round=i,
                        order=ix,
                        policy=name,
                        length=size,
                        elapsed_ns=elapsed,
                    )
                )
        names = names[1:] + names[:1]
    medians = {a: float(np.median(times[r])) for a, r in aliases.items()}
    return rows, medians, aliases


def collect(cfg, j, out):
    print("Validating", j["id"], flush=True)
    b = bind(cfg, j)
    b.verify()
    dest = out / j["id"]
    dest.mkdir()
    rt = cfg["runtime"]
    n = cfg["region"]["events_per_split"]
    controls = {a: np.full(rt["batch"], p.ABI.index(a), np.int32) for a in j["policies"]}
    for split in ("cal", "held"):
        events = p.events(cfg, j, split, n)
        _, stats = b.inject(split, n, 0, events)
        np.savez_compressed(
            dest / (split + ".npz"),
            events=events,
            stats=stats.astype("u1"),
            actions=j["policies"],
            fields=p.FIELDS,
        )
        rows = p.faults(cfg, j, split, events, stats)
        write(dest / (split + ".csv"), rows)
        timing, cost, _ = measure(cfg, j, b, controls, split, 100)
        write(dest / (split + "_time.csv"), timing)
        if split == "cal" and "orbit" in cfg["stages"]:
            decisions = p.schedules(cfg, j, cost, rows, ROOT / "results/rq9_orbit_timeseries.csv")
            write(dest / "frozen.csv", [h for h, v, l in decisions])
            np.savez_compressed(
                dest / "frozen.npz",
                **{f"p{i}": v for i, (h, v, l) in enumerate(decisions) if v is not None},
            )
        print(
            j["id"],
            split,
            [(r["policy"], r["bad"]) for r in rows if r["site"] == "all"],
            flush=True,
        )
    ev = np.zeros((81, 4), np.int32)
    ev[:, 0] = np.arange(81)
    ev[:, 1] = -1
    clean = []
    for a in j["policies"]:
        report = np.empty((81, len(p.FIELDS)), np.int32)
        b.batch(b.clean, a, ev, report)
        clean.append(
            dict(
                policy=a,
                clean_calls=len(ev),
                repeat_calls=int(report[:, 2].sum()),
                extra_passes=int(report[:, 2:4].sum()),
                wrong=int(report[:, 1].sum()),
            )
        )
    write(dest / "clean.csv", clean)


def read(file):
    with file.open() as f:
        return list(csv.DictReader(f))


def replay(cfg, j, b, src, out):
    timings = read(src / "cal_time.csv")
    costs = {
        a: float(
            np.median(
                [int(r["elapsed_ns"]) / int(r["length"]) for r in timings if r["policy"] == a]
            )
        )
        for a in j["policies"]
    }
    decisions = p.schedules(
        cfg, j, costs, read(src / "cal.csv"), ROOT / "results/rq9_orbit_timeseries.csv"
    )
    frozen = np.load(src / "frozen.npz", allow_pickle=False)
    held = read(src / "held.csv")
    measured = {}
    profiles = []
    for i, (h, v, l) in enumerate(decisions):
        key = f"p{i}"
        profiles.append(p.profile(cfg, j, (h, v, l), costs, held))
        if v is None:
            require(key not in frozen, "unexpected frozen decision")
            continue
        require(np.array_equal(v, frozen[key]), "frozen plan drift")
        if h["scale"] == 1 and h["cap"] == cfg["orbit"]["measured_cap"]:
            measured[key] = v
    rows, latency, alias = measure(cfg, j, b, measured, "held", 200)
    if rows:
        write(out / (j["id"] + "_time.csv"), rows)
    for i, profile in enumerate(profiles):
        key = f"p{i}"
        profile.update(id=key, measured_as=alias.get(key, ""), measured_ns=latency.get(key, ""))
    write(out / (j["id"] + ".csv"), profiles)


def run(cfg, out, stage):
    cc.configure_runtime()
    rt = cfg["runtime"]
    if stage == "orbit":
        os.sched_setaffinity(0, {rt["cpu"]})
        for j in cfg["jobs"]:
            folder = "cnn" if j["task"] == "cnn" else "matrix"
            replay(cfg, j, bind(cfg, j), out.parent / folder / j["id"], out)
        return
    jobs = [j for j in cfg["jobs"] if (j["task"] == "cnn") == (stage == "cnn")]
    for pred in sorted(set(j["predicated"] for j in jobs)):
        name = "protocol_predicated" if pred else "protocol_standard"
        if not (BUILD / name / "clean.so").is_file():
            build(reuse_edge=(BUILD / "edge/all.ll").is_file(), predicated=pred, protocol=True)
        for lib in ["clean.so", "fi.so", "checks.h", "region_plan.json"]:
            shutil.copy2(BUILD / name / lib, out / (name + "_" + lib))
    os.sched_setaffinity(0, {rt["cpu"]})
    for j in jobs:
        collect(cfg, j, out)
