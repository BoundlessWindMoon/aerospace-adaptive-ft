"""Read-only audit of the inferred contract, event matrix and compiled caller trials."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import gzip
import json
from math import prod
from statistics import median
import math
from pathlib import Path

import yaml
from versions import source

ROOT = Path(__file__).resolve().parents[2]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def read(file):
    with file.open() as data:
        return list(csv.DictReader(data))


def verify(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    frozen = json.loads((ROOT / "tools/validation/frozen.json").read_text())
    cfg = yaml.safe_load((ROOT / "tools/validation/protocol.yaml").read_text())
    policy = yaml.safe_load((ROOT / "tools/transparent/policy.yaml").read_text())
    require(
        set(meta["results"])
        == {"cases.csv", "events.csv", "plans.json", "traces.gz", "timing.csv"},
        "missing evidence",
    )
    for base, files in [
        (folder, meta["results"]),
        (ROOT, meta["sources"]),
        (ROOT, frozen["files"]),
    ]:
        for name, expected in files.items():
            require(digest(source(base / name, expected)) == expected, "changed file " + name)
    population = [
        ("polybench", "bench_pb_" + r["kernel"])
        for r in read(ROOT / cfg["previous_scan"]["population"])
    ]
    population.extend(("external", name) for name in cfg["external"]["cases"])
    population.extend(
        ("formula", f + "_" + k) for f in cfg["formulas"] for k in cfg["forms"]
    )
    cases = read(folder / "cases.csv")
    require(
        [(r["cohort"], r["entry"]) for r in cases] == population, "population drift"
    )
    plans = json.loads((folder / "plans.json").read_text())
    require(
        set(plans) == {r["entry"] for r in cases if r["backend"] != "reject"},
        "incomplete plans",
    )
    stream = gzip.decompress((folder / "traces.gz").read_bytes())
    offset = 0
    events = iter(read(folder / "events.csv"))
    totals = defaultdict(Counter)
    for r in cases:
        name = r["entry"]
        stats = totals[r["cohort"]]
        stats["n"] += 1
        for key in ("original_static", "all_inputs_static"):
            require(r[key], "missing static outcome")
            stats[key] += int(r[key] == "accepted")
        if r["backend"] == "reject":
            require(r["reason"] and not r["outputs"], "unexplained rejection")
            continue
        rec = plans[name]
        info = rec["info"]
        require(
            info["function"] == name
            and info["contract"] == policy
            and not info["test_hooks"],
            "wrong contract",
        )
        require(
            info["backend"]
            == r["backend"]
            == ("adaptive" if info["adaptive"] else "projection"),
            "backend",
        )
        outputs = info["outputs"]
        extra = info["entry_inputs"]
        mids = info["sources"]
        direct = info["compare_inputs"]
        require(
            bool(direct) == bool(info["projection_failure"]),
            "missing projection reason",
        )
        if direct:
            require(
                mids
                and direct == extra
                and set(direct) <= set(info["checker_snapshots"])
                and r["all_inputs_static"] != "accepted",
                "missing read-only comparison",
            )
            stats["compare"] += 1
        sites = mids + outputs + extra
        require(
            outputs
            and (extra or mids)
            and len(sites) == len(set(sites))
            and sites == info["event_slots"],
            "missing event site",
        )
        pointers = {i for i, t in enumerate(info["signature"].split(",")) if t == "ptr"}
        require(
            set(sites) | set(info["trusted_readonly"]) == pointers
            and not set(sites).intersection(info["trusted_readonly"]),
            "unclassified pointer",
        )
        if not mids or policy["sources"] == "all_inputs":
            require(not info["trusted_readonly"], "missing entry coverage")
        require(
            len(outputs) == len(info["policies"])
            and set(extra) <= set(info["checker_backup"]),
            "uncovered input or output",
        )
        if len(outputs) > 1 or policy["local_model"] == "unknown":
            require(
                all(
                    a[0] == "keep"
                    for a in info["pruning"]["actions"] + rec["fi_checks"]
                ),
                "unsafe deletion",
            )
        for field, key in [
            ("inputs", "entry_inputs"),
            ("outputs", "outputs"),
            ("intermediates", "sources"),
            ("trusted", "trusted_readonly"),
        ]:
            require(
                r[field] == " ".join(info["names"][i] or str(i) for i in info[key]),
                "slot label mismatch",
            )
        stats[r["backend"]] += 1
        stats["multi"] += int(len(outputs) > 1)
        stats["outputs"] += len(outputs)
        for j, dims in enumerate(cfg["validation"]["dimensions"]):
            values = iter(dims)
            params = [
                next(values) if t == "int" else None
                for t in info["signature"].split(",")
            ]
            for i, slot in enumerate(sites):
                row = next(events, None)
                require(
                    row
                    and (
                        row["entry"],
                        int(row["dimensions"]),
                        int(row["site"]),
                        int(row["slot"]),
                    )
                    == (name, j, i, slot),
                    "event identity",
                )
                n = 64 * prod(params[int(k[1:])] for k in info["shapes"][str(slot)])
                x = stream[offset : offset + n]
                offset += n
                require(
                    len(x) == n and set(x) <= {0, 1, 2, 4, 8, 9, 10, 12},
                    "invalid outcome",
                )
                counts = dict(
                    trials=n,
                    raw_bad=sum(bool(v & 8) for v in x),
                    bad=sum(bool(v & 4) for v in x),
                    retries=sum(bool(v & 3) for v in x),
                    added=x.count(4),
                )
                require(
                    all(int(row[k]) == v for k, v in counts.items()),
                    "counts differ from trace",
                )
                stats.update(counts)
                if slot in direct:
                    require(
                        counts["retries"] == n and not counts["bad"],
                        "read-only bit change missed",
                    )
                    stats["direct_events"] += n
                    stats["direct_extra_retries"] += n - counts["raw_bad"]
    require(offset == len(stream) and next(events, None) is None, "unexpected events")
    print(
        "Original compiler and runtime hashes match:",
        meta["build"] == frozen["binaries"],
    )
    for group, stats in totals.items():
        print(group, dict(stats))
    report_costs(folder, cfg, plans)
    return totals


def report_costs(folder, cfg, plans):
    records = iter(read(folder / "timing.csv"))
    cells = []
    comparisons = []
    for name, rec in plans.items():
        info = rec["info"]
        if not (info["sources"] and info["entry_inputs"]):
            continue
        for cpu in cfg["timing"]["cpus"]:
            for n in cfg["validation"]["cost_sizes"]:
                ratios = []
                for rnd in range(cfg["timing"]["rounds"]):
                    arms = {}
                    for pos in range(3):
                        r = next(records, None)
                        require(
                            r
                            and r["entry"] == name
                            and r["stage"] == "validation"
                            and tuple(
                                map(int, [r["cpu"], r["n"], r["round"], r["position"]])
                            )
                            == (cpu, n, rnd, pos),
                            "timing identity",
                        )
                        ns = float(r["ns"])
                        require(math.isfinite(ns) and ns > 0, "invalid timing")
                        arms[r["arm"]] = ns
                    require(
                        set(arms) == {"native", "completed", "all_inputs"},
                        "timing pairs",
                    )
                    ratios.append(100 * (arms["all_inputs"] / arms["completed"] - 1))
                cells.append(median(ratios))
                if info["compare_inputs"]:
                    comparisons.append(cells[-1])
    require(next(records, None) is None, "unexpected timings")
    for title, items in [
        ("expanded scope", cells),
        ("including direct comparison", comparisons),
    ]:
        if items:
            print(
                title,
                len(items),
                "groups, median overhead (%)",
                round(median(items), 2),
                "range",
                round(min(items), 2),
                round(max(items), 2),
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=ROOT / "results/transparent")
    verify(cli.parse_args().out)
