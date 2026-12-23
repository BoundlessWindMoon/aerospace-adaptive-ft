"""Check that old dispatch survives, then audit new deliveries and timing pairs."""

import argparse
from collections import Counter, defaultdict
import gzip
import itertools
import json
import math
from pathlib import Path
from statistics import median

import yaml
from verify_fallback import ROOT, digest, require, rows
from versions import source


HERE = Path(__file__).resolve().parent
PREVIOUS = ROOT / "results/transparent-fallback"


def provenance(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    previous = json.loads((PREVIOUS / "manifest.json").read_text())
    expected = (
        set(previous["files"])
        | {
            "results/transparent-fallback/manifest.json",
            "results/transparent-fallback/cases.csv",
            "benchmarks/benchmarks.c",
            "tools/automation/prune_study.py",
            "tools/automation/study.py",
            "tools/validation/frozen.json",
        }
        | {
            "tools/transparent/" + name
            for name in (
                "effects.py",
                "effects.c",
                "Effects.cpp",
                "effect_study.py",
                "effects.yaml",
            )
        }
    )
    require(set(meta["files"]) == expected, "incomplete source list")
    require(
        set(meta["results"])
        == {"cases.csv", "events.csv", "plans.json", "timing.csv", "traces.gz"},
        "incomplete evidence",
    )
    require(meta["binaries"] == previous["binaries"], "changed plug-in or runtime")
    for root, key in [(ROOT, "files"), (folder, "results")]:
        for name, sha in meta[key].items():
            path = source(root / name, sha, 2)
            require(digest(path) == sha, "digest changed " + name)


def coverage(folder, config):
    old = rows(PREVIOUS / "cases.csv")
    cases = rows(folder / "cases.csv")
    plans = json.loads((folder / "plans.json").read_text())
    policy = yaml.safe_load((HERE / config["contract"]).read_text())
    require(len(cases) == len(old) == len({r["entry"] for r in cases}), "entry count")
    require(
        list(plans) == [r["entry"] for r in cases if r["backend"] == "effects"],
        "missing or surplus plan",
    )
    totals = defaultdict(Counter)
    for r, prev in zip(cases, old):
        n = r["entry"]
        require(
            (n, r["cohort"], r["previous"])
            == (prev["entry"], prev["cohort"], prev["backend"]),
            "cohort drift",
        )
        totals[r["cohort"]][r["backend"]] += 1
        if prev["backend"] != "reject":
            require(
                r["backend"] == prev["backend"] and not r["reason"],
                "old dispatch changed",
            )
        elif r["backend"] == "reject":
            require(
                r["reason"].startswith(prev["reason"] + " | not replayable:"),
                "lost reason",
            )
        else:
            require(r["backend"] == "effects" and not r["reason"], "unknown dispatch")
            p = plans[n]
            sig = p["signature"]
            slots = [i for i, k in enumerate(sig) if k == "ptr"]
            types = p["elements"]
            written, readonly = set(p["written"]), set(p["readonly"])
            require(
                p["function"] == n
                and p["initial_rejection"] == prev["reason"]
                and p["backend"] == "effects"
                and p["default"] == "dual"
                and p["modes"] == ["dual"]
                and p["adaptive"] == []
                and not p["budgeted"]
                and p["contract"] == policy
                and all(
                    p[k] == config[k] for k in ("max_dimension", "max_snapshot_bytes")
                ),
                "incorrect protection claim",
            )
            require(
                slots == p["buffers"]
                and written
                and not (written & readonly)
                and written | readonly == set(slots),
                "output partition",
            )
            require(
                len(types) == len(sig) + len(p["scratch"])
                and all(
                    (not t) == (i < len(sig) and i not in slots)
                    for i, t in enumerate(types)
                )
                and set(types) <= {"", "f64", "f32", "i8", "i16", "i32", "i64"}
                and set(p["scratch"]) <= {"stack", "heap"}
                and set(p["math"]) <= {"exp", "pow", "sqrt"},
                "invalid storage or effects",
            )
    return plans, totals


def events(folder, keys, cfg, plans):
    trace = gzip.decompress((folder / "traces.gz").read_bytes())
    data = rows(folder / "events.csv")
    count = cfg["trials_per_split"]
    require(
        len(data) == len(keys) and len(trace) == count * len(keys), "incomplete trials"
    )
    totals = Counter()
    for j, (row, (entry, n, shape)) in enumerate(zip(data, keys)):
        ndim = plans[entry]["signature"].count("int")
        dims = [n] * ndim if shape == "uniform" else [n - i for i in range(ndim)]
        lengths = list(map(int, row["lengths"].split()))
        require(
            (row["entry"], int(row["n"]), row["shape"]) == (entry, n, shape)
            and int(row["seed"]) == cfg["seed"] + j * 10
            and list(map(int, row["dimensions"].split())) == dims
            and len(lengths) == len(plans[entry]["buffers"])
            and all(0 < x <= n**3 for x in lengths)
            and row["clean_exact"] == "1",
            "incorrect clean coverage",
        )
        batch = trace[j * count : (j + 1) * count]
        for x in batch:
            after, changed, outside, alarm, failure = (
                bool(x & (1 << bit)) for bit in range(5)
            )
            require(
                x < 32
                and not failure
                and (not changed or alarm)
                and (not outside or changed)
                and (not after or changed),
                "invalid outcome",
            )
        stats = dict(trials=count)
        for bit, name in enumerate(("after", "changed", "outside", "alarms", "failed")):
            stats[name] = sum(bool(x & (1 << bit)) for x in batch)
        require(
            all(int(row[k]) == value for k, value in stats.items()), "outcome count"
        )
        totals.update(stats)
    return totals


def timing(folder, keys, cfg):
    data = iter(rows(folder / "timing.csv"))
    ratios = defaultdict(list)
    for key, cpu in itertools.product(keys, cfg["cpus"]):
        sample = defaultdict(list)
        for rnd in range(cfg["rounds"]):
            seen = set()
            for pos in range(3):
                r = next(data, None)
                require(
                    r
                    and (r["entry"], int(r["n"]), r["shape"]) == key
                    and int(r["cpu"]) == cpu
                    and int(r["round"]) == rnd
                    and int(r["position"]) == pos,
                    "unpaired timings",
                )
                ns = float(r["ns"])
                require(math.isfinite(ns) and ns > 0, "invalid time")
                sample[r["mode"]].append(ns)
                seen.add(r["mode"])
            require(seen == {"warm", "cold", "native"}, "missing timing arm")
        for mode in ("warm", "cold"):
            ratios[mode].append(median(sample[mode]) / median(sample["native"]))
    require(next(data, None) is None, "extra timing records")
    return ratios


def verify(folder):
    provenance(folder)
    settings = yaml.safe_load((HERE / "effects.yaml").read_text())
    config = yaml.safe_load((HERE / settings["base"]).read_text())
    cfg = config["study"]
    require(settings["shapes"] == ["uniform", "taper"], "input matrix")
    plans, totals = coverage(folder, config)
    keys = list(itertools.product(plans, cfg["widths"], settings["shapes"]))
    stats = events(folder, keys, cfg, plans)
    ratios = timing(folder, keys, cfg)
    for cohort, counts in totals.items():
        print(
            cohort,
            sum(counts.values()) - counts["reject"],
            "/",
            sum(counts.values()),
            dict(counts),
        )
    print("New entries", len(plans), "clean groups", len(keys), dict(stats))
    for mode, r in ratios.items():
        print(
            mode,
            "cells",
            len(r),
            "median",
            round(median(r), 3),
            "range",
            round(min(r), 3),
            round(max(r), 3),
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=ROOT / "results/transparent-effects")
    verify(cli.parse_args().out)
