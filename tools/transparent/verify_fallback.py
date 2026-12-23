"""Recompute fallback eligibility, paired counts, choices and held-out bounds."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
import yaml
from schedule import upper, schedule
from versions import source

ROOT = Path(__file__).resolve().parents[2]


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def verify(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    require(
        set(meta["results"])
        == {
            "plans.json",
            "cases.csv",
            "arithmetic.csv",
            "events.csv",
            "traces.gz",
            "timing.csv",
            "schedule.csv",
        },
        "missing study file",
    )
    for root, hashes in [(ROOT, meta["files"]), (folder, meta["results"])]:
        for name, sha in hashes.items():
            path = source(root / name, sha, 1)
            require(digest(path) == sha, "hash mismatch " + name)
    cfg = yaml.safe_load((ROOT / "tools/transparent/fallback.yaml").read_text())[
        "study"
    ]
    orbit = cfg["orbit"]
    old = {r["entry"]: r for r in rows(ROOT / "results/transparent/cases.csv")}
    cases = rows(folder / "cases.csv")
    require(
        len(cases) == len(old) and {r["entry"] for r in cases} == set(old),
        "missing or repeated entry",
    )
    plans = json.loads((folder / "plans.json").read_text())
    require(
        [r["entry"] for r in cases if r["backend"] in ("region", "dual")]
        == list(plans),
        "missing plans",
    )
    population = defaultdict(Counter)
    tags = Counter()
    for r in cases:
        name = r["entry"]
        require(
            (r["cohort"], r["original"]) == (old[name]["cohort"], old[name]["backend"]),
            "cohort drift",
        )
        c = population[r["cohort"]]
        c[r["backend"]] += 1
        if r["original"] != "reject":
            require(r["backend"] == r["original"], "overrode original compiler")
        elif r["backend"] == "reject":
            require(
                r["reason"] and old[name]["reason"] in r["reason"], "lost diagnostic"
            )
        else:
            p = plans[name]
            require(
                p["function"] == name and p["initial_rejection"] == old[name]["reason"],
                "wrong fallback",
            )
            active = p["adaptive"]
            require(
                p["modes"] == (["dual", "checked", "local"] if active else ["dual"])
                and r["backend"] == ("region" if active else "dual")
                and p["default"] == "dual",
                "dishonest modes",
            )
            require(
                p["written"]
                and set(p["buffers"]) == set(p["written"] + p["readonly"])
                and not set(p["written"]) & set(p["readonly"]),
                "incomplete effects",
            )
            tags.update({s.split(",")[0] for s in active})
    tail = orbit["alpha"] / (
        2 * len(cfg["widths"]) * sum(len(p["modes"]) for p in plans.values())
    )
    require(meta["tail"] == tail, "risk family")
    offset = 0
    raw = gzip.decompress((folder / "traces.gz").read_bytes())
    events = iter(rows(folder / "events.csv"))
    times = iter(rows(folder / "timing.csv"))
    picked = iter(rows(folder / "schedule.csv"))
    totals = defaultdict(Counter)
    choices = defaultdict(Counter)
    overhead = defaultdict(list)
    statuses = Counter()
    savings = []
    violations = 0
    for name, info in plans.items():
        modes = info["modes"]
        arms = ["native"] + modes
        for n in cfg["widths"]:
            parts = {}
            for split in ("cal", "held"):
                parts[split] = {}
                count = cfg["trials_per_split"]
                stop = offset + count * len(arms)
                block = raw[offset:stop]
                require(
                    len(block) == stop - offset and set(block) <= {0, 1, 2},
                    "bad event or bad recovery",
                )
                offset = stop
                for i, mode in enumerate(arms):
                    r = next(events, None)
                    require(
                        r
                        and (r["entry"], int(r["width"]), r["split"], r["mode"])
                        == (name, n, split, mode),
                        "event coordinate",
                    )
                    stream = block[i :: len(arms)]
                    stats = dict(
                        failures=stream.count(2), retries=stream.count(1), n=count
                    )
                    require(
                        all(int(r[k]) == v for k, v in stats.items()), "trace count"
                    )
                    if mode == "native":
                        require(not stats["retries"], "native retry")
                    else:
                        parts[split][mode] = dict(split=split, **stats)
                    totals[mode].update(stats)
            for cpu in cfg["cpus"]:
                samples = defaultdict(list)
                for rnd in range(cfg["rounds"]):
                    seen = set()
                    for pos in range(len(arms)):
                        r = next(times, None)
                        require(
                            r
                            and r["entry"] == name
                            and tuple(
                                int(r[k]) for k in ("n", "cpu", "round", "position")
                            )
                            == (n, cpu, rnd, pos),
                            "timing coordinate",
                        )
                        ns = float(r["ns"])
                        require(
                            r["mode"] in arms
                            and r["mode"] not in seen
                            and math.isfinite(ns)
                            and ns > 0
                            and r["retry"] in ("0", "1"),
                            "invalid timing",
                        )
                        seen.add(r["mode"])
                        samples[r["mode"]].append(ns)
                        statuses[r["mode"]] += int(r["retry"])
                costs = {m: median(samples[m]) for m in modes}
                for m, t in costs.items():
                    overhead[m].append(t / median(samples["native"]))
                overhead["default"].append(
                    costs[info["default"]] / median(samples["native"])
                )
                actions, risk = schedule(
                    costs, parts["cal"], orbit["rates"], orbit["cap"], tail
                )
                fixed = min(
                    t
                    for m, t in costs.items()
                    if max(orbit["rates"]) * risk[m] <= orbit["cap"]
                )
                savings.append(
                    100 * (1 - sum(costs[a] for a in actions) / (len(actions) * fixed))
                )
                for rate, a in zip(orbit["rates"], actions):
                    r = next(picked, None)
                    require(
                        r
                        and (
                            r["entry"],
                            int(r["n"]),
                            int(r["cpu"]),
                            float(r["rate"]),
                            r["action"],
                        )
                        == (name, n, cpu, rate, a)
                        and math.isclose(float(r["q"]), risk[a], rel_tol=1e-10)
                        and float(r["cost"]) == costs[a]
                        and float(r["fixed"]) == costs["dual"],
                        "schedule changed",
                    )
                    choices[rate][a] += 1
                    hold = parts["held"][a]
                    violations += (
                        upper(hold["failures"], hold["n"], tail) * rate > orbit["cap"]
                    )
    require(
        offset == len(raw)
        and all(next(it, None) is None for it in [events, times, picked]),
        "unexpected records",
    )
    probe = rows(folder / "arithmetic.csv")
    counts = Counter()
    arith = defaultdict(Counter)
    for r in probe:
        name = r["entry"]
        require(
            name in plans
            and plans[name]["adaptive"]
            and int(r["n"]) == cfg["widths"][-1]
            and int(r["event"]) == counts[name]
            and 0 <= int(r["site"]) < int(r["dynamic"])
            and 0 <= int(r["bit"]) < 64,
            "arithmetic site",
        )
        counts[name] += 1
        require(r["clean"] in ("0", "1"), "arithmetic clean status")
        arith["control"][r["clean"]] += 1
        for a in ["local", "checked"]:
            require(r[a] in ("0", "1", "2"), "illegal arithmetic outcome")
            arith[a][r[a]] += 1
    require(
        set(counts) == {n for n, p in plans.items() if p["adaptive"]}
        and all(n == cfg["arithmetic_trials"] for n in counts.values()),
        "partial arithmetic run",
    )
    frozen = json.loads((ROOT / "tools/validation/frozen.json").read_text())
    print("Original plugin and runtime match:", meta["binaries"] == frozen["binaries"])
    print("Coverage", dict(population), "tags", tags)
    print("Paired boundary trials", dict(totals))
    print("Arithmetic entries", len(counts), "outcomes", dict(arith))
    print(
        "Clean retries",
        statuses,
        "median ratios",
        {k: round(median(v), 4) for k, v in overhead.items()},
    )
    print("Action counts", dict(choices), "held bound violations", violations)
    print(
        "Estimated savings vs best feasible fixed, equal rate weights: median",
        round(median(savings), 3),
        "positive",
        sum(v > 1e-7 for v in savings),
        "of",
        len(savings),
    )
    return totals


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=ROOT / "results/transparent-fallback")
    verify(cli.parse_args().out)
