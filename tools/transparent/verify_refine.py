"""Reconstruct selection, paired timings and event counts without LLVM."""

import argparse
import csv
import gzip
import io
import json
import math
from pathlib import Path
from statistics import median
import struct

import numpy as np
import yaml

from versions import ROOT, CHANGED
from verify_fallback import digest, require, rows

HERE = ROOT / "tools/transparent"
OLD = ROOT / "results/transparent-system"
DEFAULT = ROOT / "results/transparent-refine"
PACK = struct.Struct("<BBIB")


def sources():
    old = json.loads((OLD / "manifest.json").read_text())
    names = set(old["files"])
    for name in CHANGED:
        saved = "resources/transparent-v3/" + name
        names.add(saved)
        require(
            digest(ROOT / saved) == old["files"]["tools/transparent/" + name],
            "baseline drift",
        )
    names |= {
        "tools/transparent/" + s
        for s in (
            "direct.py",
            "versions.py",
            "shape_cache.h",
            "refine.yaml",
            "refine_study.py",
        )
    }
    names |= {
        "results/transparent-system/" + s
        for s in (
            "manifest.json",
            "measurements.csv",
            "plans.json",
            "traces.gz",
            "cases.csv",
        )
    }
    return {name: digest(ROOT / name) for name in sorted(names)}


def check_selection(plans, reference, expressions, limit):
    require(plans.keys() == reference.keys(), "missing cases")
    require(
        set(expressions) == {n for n, r in reference.items() if r["projection"]},
        "missing dense IR",
    )
    for name, old in reference.items():
        p = plans[name]
        if not old["projection"]:
            require(
                p["backend"]
                == ("effects" if old["backend"] == "effects" else "fallback"),
                "changed fallback",
            )
            continue
        expr = expressions[name].splitlines()
        require(expr[0].split("\t")[1] == name, "different kernel")
        work = max(
            len(s.split("\t")[2].split(" and "))
            for s in expr
            if s.startswith("store\t")
        )
        shape = old["shapes"]
        scanned = set(old["backup"] + old["outputs"] + old["compared"])
        # On this fixed cohort the backup includes the initial accumulators.
        degree = max(len(shape[str(i)]) for i in scanned)
        bound = 8 * sum(1024 ** len(v) for v in shape.values())
        exact = degree >= work and bound <= limit
        require(
            p["selection"]
            == dict(
                store_degree=work,
                scan_degree=degree,
                workspace_bound=bound,
                workspace_limit=limit,
                method="exact" if exact else "projection",
            ),
            "wrong method " + name,
        )
        require(
            p["event_slots"] == old["events"]
            and p["outputs"] == old["outputs"]
            and p["checker_backup"] == old["backup"],
            "scope drift " + name,
        )
        if exact:
            require(
                p["primary"] == "base.ll"
                and p["backend"] == "exact"
                and p["adaptive"] == []
                and p["candidate_local"] == old["local"]
                and p["workspace_slots"] == old["slots"],
                "wrong replay",
            )
        else:
            require(
                p["primary"] == "pruned.ll"
                and p["backend"] == old["backend"]
                and p["pruning"] == old["pruning"],
                "projection drift",
            )


def table(data):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=data[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
    return buf.getvalue()


def derive(folder):
    config = yaml.safe_load((HERE / "system.yaml").read_text())
    cfg = config["study"]
    plans = json.loads((folder / "plans.json").read_text())
    reference = json.loads((OLD / "plans.json").read_text())
    check_selection(
        plans,
        reference,
        json.loads((folder / "expressions.json").read_text()),
        config["max_snapshot_bytes"],
    )
    raw = gzip.decompress((OLD / "traces.gz").read_bytes())
    current = gzip.decompress((folder / "outcomes.gz").read_bytes())
    times = iter(rows(folder / "timing.csv"))
    pos = offset = 0
    events, cells = [], []
    before = rows(OLD / "measurements.csv")
    now = rows(folder / "measurements.csv")
    require(len(before) == len(now), "changed size sweep")
    for row, last in zip(now, before):
        name = row["entry"]
        n = int(row["n"])
        plan = plans[name]
        ref = reference[name]
        exact = plan["backend"] == "exact"
        dense = ref["projection"]
        group = "exact" if exact else "projection" if dense else plan["backend"]
        base = dict(entry=name, n=n, group=group)
        require(
            all(row[k] == last[k] for k in ("entry", "n", "state", "trials")),
            "sampling drift",
        )
        require(
            row["workspace"] == last["dual_snapshot" if exact else "snapshot"],
            "wrong array space",
        )
        if row["state"] != "ok":
            continue
        arms = ref["arms"]
        counts = {k: [0] * 6 for k in range(3)}
        for _ in range(int(row["trials"])):
            stage = raw[offset]
            offset += PACK.size
            a = raw[offset + arms.index("native")]
            b = raw[offset + arms.index("full")]
            c = current[pos]
            require(c in (0, 1, 2, 8, 12), "invalid status encoding")
            if not exact:
                require(b == c, "unintended change outside exact path")
            else:
                require(
                    bool(c) == bool(raw[offset + arms.index("dual")])
                    and (not (a & 4) or c in (1, 2)),
                    "lost discrepancy or missed bad delivery",
                )
            item = counts[stage]
            for i, value in enumerate(
                (1, bool(a & 4), bool(b & 3), bool(c & 3), bool(c & 8), bool(c & 4))
            ):
                item[i] += int(value)
            offset += len(arms)
            pos += 1
        for stage, (total, bad, prior, updated, changed, failed) in counts.items():
            if total:
                events.append(
                    dict(
                        **base,
                        stage=("entry", "delivery", "intermediate")[stage],
                        events=total,
                        native_bad=bad,
                        previous_alarms=prior,
                        current_alarms=updated,
                        current_changed=changed,
                        current_bad=failed
                    )
                )
        labels = ["previous", "current", "dual", "native"]
        if exact:
            labels += ["guard_only", "default"]
        if not dense:
            labels += [
                "switch_previous",
                "switch_current",
                "miss_previous",
                "miss_current",
            ]
        for cpu in cfg["cpus"]:
            rng = np.random.default_rng(int(last["seed"]) + cpu + 2)
            rng.permutation(labels)
            records = []
            for rnd in range(cfg["rounds"]):
                record = {}
                for place, label in enumerate(rng.permutation(labels)):
                    t = next(times)
                    require(
                        (
                            t["entry"],
                            int(t["n"]),
                            int(t["cpu"]),
                            int(t["round"]),
                            int(t["position"]),
                            t["arm"],
                        )
                        == (name, n, cpu, rnd, place, label),
                        "unpaired or reordered",
                    )
                    value = float(t["ns"])
                    require(0 < value and math.isfinite(value), "invalid timing")
                    record[label] = value
                records.append(record)

            def ratio(a, b):
                return (
                    median(t[a] / t[b] for t in records)
                    if a in labels and b in labels
                    else ""
                )

            cells.append(
                dict(
                    **base,
                    cpu=cpu,
                    old_dual=ratio("previous", "dual"),
                    new_dual=ratio("current", "dual"),
                    new_old=ratio("current", "previous"),
                    new_native=ratio("current", "native"),
                    guard_only_dual=ratio("guard_only", "dual"),
                    default_old=ratio("default", "previous"),
                    default_dual=ratio("default", "dual"),
                    switch_old_dual=ratio("switch_previous", "dual"),
                    switch_new_dual=ratio("switch_current", "dual"),
                    switch_new_old=ratio("switch_current", "switch_previous"),
                    miss_old_dual=ratio("miss_previous", "dual"),
                    miss_new_dual=ratio("miss_current", "dual"),
                    miss_new_old=ratio("miss_current", "miss_previous")
                )
            )
    require(
        offset == len(raw) and pos == len(current) and next(times, None) is None,
        "extra samples",
    )
    return {"comparison.csv": table(cells), "events.csv": table(events)}


def diagnostic_hashes(folder):
    return {
        "runtime_study": digest(folder / "manifest.json"),
        "initial_scanner": digest(ROOT / "results/transparent-refine-wide/Effects.cpp"),
        "diagnostic": digest(HERE / "ablate_indices.py"),
        "driver": digest(HERE / "regress_refine.py"),
        "records": digest(folder / "diagnostic/index.csv"),
    }


def check_diagnostic(folder):
    d = folder / "diagnostic"
    require(
        json.loads((d / "manifest.json").read_text()) == diagnostic_hashes(folder),
        "index diagnostic drift",
    )
    cfg = yaml.safe_load((HERE / "system.yaml").read_text())["study"]
    plans = json.loads((folder / "plans.json").read_text())
    labels = ["scaled", "plain", "alias", "wrap", "both"]
    records = iter(rows(d / "index.csv"))
    for entry, plan in plans.items():
        if plan["backend"] != "effects":
            continue
        for n in cfg["widths"]:
            for cpu in cfg["cpus"]:
                rng = np.random.default_rng(cfg["seed"] + cpu + n)
                rng.permutation(labels)
                for rnd in range(cfg["rounds"]):
                    row = next(records)
                    require(
                        (
                            row["entry"],
                            int(row["n"]),
                            int(row["cpu"]),
                            int(row["round"]),
                        )
                        == (entry, n, cpu, rnd)
                        and row["order"].split() == list(rng.permutation(labels))
                        and all(0 < float(row[k]) < math.inf for k in labels),
                        "bad index diagnostic",
                    )
    require(next(records, None) is None, "extra index timing")


def verify(folder):
    report = json.loads((folder / "manifest.json").read_text())
    frozen = json.loads((OLD / "manifest.json").read_text())
    compiler = sources()
    if folder.resolve() == ROOT / "results/transparent-refine-wide":
        # First full run of the optimizer, including its regressions. This
        # input is checked against the original manifest, never the live one.
        compiler["tools/transparent/Effects.cpp"] = digest(folder / "Effects.cpp")
    require(
        report["files"] == compiler and report["binaries"] == frozen["binaries"],
        "source or tool drift",
    )
    expected = {
        "expressions.json",
        "measurements.csv",
        "plans.json",
        "outcomes.gz",
        "timing.csv",
        "comparison.csv",
        "events.csv",
    }
    require(
        report["results"] == {k: digest(folder / k) for k in expected}, "data drift"
    )
    for name, expected in derive(folder).items():
        require((folder / name).read_text() == expected, "summary mismatch " + name)
    if folder.resolve() == DEFAULT or (folder / "diagnostic").exists():
        check_diagnostic(folder)
    print("Reviewed paired replay, all sites and timing cells from", folder)


def summarize(folder):
    """Print medians of within-round ratios, one vote per (entry, width, CPU)."""
    sizes = yaml.safe_load((HERE / "system.yaml").read_text())["study"]["widths"]
    events = rows(folder / "events.csv")
    cells = rows(folder / "comparison.csv")
    for group, include in (
        ("main", lambda r: int(r["n"]) in sizes),
        ("projection", lambda r: r["group"] == "projection"),
        ("shared reference", lambda r: r["group"] == "exact"),
        ("footprint", lambda r: r["group"] in ("effects", "fallback")),
    ):
        part = [r for r in cells if include(r)]
        print(
            group,
            "cells",
            len(part),
            "faster than before",
            sum(float(r["new_old"]) < 1 for r in part),
        )
        for key in list(part[0])[4:]:
            if all(r[key] for r in part):
                print(" ", key, round(median(float(r[key]) for r in part), 5))
        print(
            " ",
            {
                k: sum(int(r[k]) for r in events if include(r))
                for k in list(events[0])[4:]
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    verify(args.out)
    if args.summary:
        summarize(args.out)
