"""Reconstruct paired system results from the fixed cohort, draws and raw timings."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import io
import shutil
import json
import math
from pathlib import Path
from statistics import median
import struct
import subprocess

import numpy as np
import yaml
from versions import source as frozen_source

from verify_fallback import ROOT, digest, require, rows

HERE = Path(__file__).resolve().parent
PREV = ROOT / "results/transparent-effects"
DEFAULT = ROOT / "results/transparent-system"


def provenance(folder, cfg):
    manifest = json.loads((folder / "manifest.json").read_text())
    old = json.loads((PREV / "manifest.json").read_text())
    expected = (
        set(old["files"])
        | {
            "results/transparent-effects/manifest.json",
            "results/transparent-effects/cases.csv",
            "tools/automation/prune.py",
            "tools/automation/Prune.cpp",
            "experiments/closed_loop/Regions.cpp",
            "experiments/closed_loop/protect.py",
            "experiments/coimpact/synthesize.py",
            "experiments/coimpact/project.h",
            "passes/AdaptiveFTPass.cpp",
            "runtime/atft_runtime.c",
            "include/atft_runtime.h",
        }
        | {
            "tools/transparent/" + s
            for s in (
                "system.yaml",
                "system_policy.yaml",
                "system_ref.c",
                "system_build.py",
                "system_study.py",
            )
        }
    )
    require(set(manifest["files"]) == expected, "missing sources")
    require(
        manifest["binaries"] == old["binaries"], "changed compiler plug-in or runtime"
    )
    require(
        set(manifest["results"])
        == {
            "cases.csv",
            "plans.json",
            "measurements.csv",
            "midterm.json",
            "timing.csv",
            "traces.gz",
            "events.csv",
        },
        "missing data",
    )
    for root, key in [(ROOT, "files"), (folder, "results")]:
        for name, sha in manifest[key].items():
            require(digest(frozen_source(root / name, sha)) == sha, "digest changed " + name)
    h = json.loads((folder / "midterm.json").read_text())
    require(
        h["flags"] == cfg["midterm"]["flags"]
        and h["commit"] == cfg["midterm"]["commit"]
        and set(h["objects"]) == {"pass.so", "rt.o"}
        and set(h["sources"])
        == {
            "passes/AdaptiveFTPass.cpp",
            "runtime/atft_runtime.c",
            "include/atft_runtime.h",
            "experiments/measure_main_matrix.py",
            "experiments/benchmark_harness.py",
        },
        "checkpoint mismatch",
    )
    # A shallow checkout can still verify the measured outputs without the old Git objects.
    available = (
        shutil.which("git")
        and subprocess.run(
            ["git", "cat-file", "-e", h["commit"] + "^{commit}"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )
    if available:
        for source, signature in h["sources"].items():
            data = subprocess.check_output(
                ["git", "show", h["commit"] + ":" + source], cwd=ROOT
            )
            require(sha256(data).hexdigest() == signature, "midterm source drift")
    print("Midterm", h["commit"][:8], "source check" if available else "manifest only")


def designs(folder, cfg, policy):
    previous = [r for r in rows(PREV / "cases.csv") if r["cohort"] in cfg["cohort"]]
    require(rows(folder / "cases.csv") == previous, "cohort or rejection drift")
    plans = json.loads((folder / "plans.json").read_text())
    require(
        list(plans) == [r["entry"] for r in previous if r["backend"] != "reject"],
        "missing plan",
    )
    for r in previous:
        if r["backend"] == "reject":
            continue
        p = plans[r["entry"]]
        require(
            p["entry"] == r["entry"]
            and p["backend"] == r["backend"]
            and p["policy"] == policy,
            "policy or dispatch drift",
        )
        projection = p["backend"] in ("adaptive", "projection")
        slots = [i for i, v in enumerate(p["signature"]) if v == "ptr"]
        require(
            slots == p["slots"]
            and len(p["signature"]) == len(p["types"])
            and all(
                p["types"][i] in ("f64", "f32", "i8", "i16", "i32", "i64")
                for i in slots
            )
            and p["outputs"]
            and set(p["backup"]) <= set(slots),
            "unknown buffer layout",
        )
        require(
            p["projection"] == projection
            and set(p["inputs"] + p["outputs"] + p["intermediates"]) == set(slots),
            "unaccounted access",
        )
        if projection:
            require(
                p["events"] == p["intermediates"] + p["outputs"] + p["inputs"]
                and len(p["events"]) == len(slots),
                "incorrect event mapping",
            )
        else:
            require(
                not p["events"] and not p["intermediates"] and p["backup"] == slots,
                "incomplete dual state",
            )
        proof = p["pruning"]
        dropped = [int(a[1]) for a in proof.get("actions", []) if a[0] == "drop"]
        require(
            p["drops"] == dropped and set(dropped) <= set(proof.get("eligible", [])),
            "uncertified removal",
        )
        if p["compared"] and dropped:
            c = set(p["compared"])
            require(
                c == set(proof["compared_inputs"]) == set(p["inputs"])
                and c <= set(p["backup"])
                and c.isdisjoint(proof["written"])
                and proof["model"] == "cell"
                and p["intermediates"],
                "lost persistent-input check",
            )
        arms = ["native", "dual"] + (["midterm"] if all(p["midterm"]) else [])
        arms += (
            (["local"] if p["local"] else []) + ["full"] + (["keep"] if dropped else [])
        )
        require(len(p["midterm"]) == 2 and arms == p["arms"], "missing comparison")
    return plans


def validate_event(code, arm, stage):
    require(0 <= code < 16 and (code & 3) < 3, "invalid outcome")
    flag, bad, changed = bool(code & 3), bool(code & 4), bool(code & 8)
    require(not bad or changed, "error without a changed output")
    require(not flag or not changed, "incorrect replay")
    require(arm not in ("full", "keep", "dual") or not bad, "unacceptable delivery")
    require(arm != "dual" or not changed, "dual mismatch")
    require(
        arm != "native" or (not flag and (stage != 1 or changed)), "invalid control"
    )
    return flag, bad, changed


def check_events(p, m, span, log, records, totals, offset):
    groups = [p["inputs"], p["outputs"], p["intermediates"]]
    active = [i for i, s in enumerate(groups) if s]
    rng = np.random.default_rng(int(m["seed"]) + 1)
    summary = defaultdict(Counter)
    for _ in range(int(m["trials"])):
        stage = active[rng.integers(len(active))]
        slot = groups[stage][rng.integers(len(groups[stage]))]
        word = int(rng.integers(span[slot]))
        bit = int(rng.integers(int(p["types"][slot][1:])))
        require(
            struct.unpack_from("<BBIB", log, offset) == (stage, slot, word, bit),
            "draw mismatch",
        )
        offset += 7
        raw_bad = None
        for arm in p["arms"]:
            flag, bad, changed = validate_event(log[offset], arm, stage)
            offset += 1
            if arm == "native":
                raw_bad = bad
            stats = summary[stage, arm]
            stats.update(
                trials=1, errors=int(bad), changed=int(changed), recoveries=int(flag)
            )
            totals[arm].update(
                trials=1,
                errors=int(bad),
                changed=int(changed),
                recoveries=int(flag),
                native_errors=int(raw_bad),
                added=int(bad and not raw_bad),
            )
    for stage in active:
        for arm in p["arms"]:
            r = next(records)
            require(
                (r["entry"], r["n"], r["stage"], r["arm"])
                == (
                    m["entry"],
                    m["n"],
                    ("entry", "delivery", "intermediate")[stage],
                    arm,
                )
                and all(
                    int(r[key]) == value for key, value in summary[stage, arm].items()
                ),
                "event log mismatch",
            )
    return offset


def choose(calibration):
    """Only the two eligible complete guards. Round ties go to the sized reference."""
    return (
        "full" if median(calibration["full"]) < median(calibration["dual"]) else "dual"
    )


def timings(p, m, cfg, table):
    arms = p["arms"] + ([] if p["projection"] else ["cold"])
    cut = cfg["calibration_rounds"]
    require(0 < cut < cfg["rounds"], "invalid calibration cut")
    for cpu in cfg["cpus"]:
        rng = np.random.default_rng(int(m["seed"]) + cpu + 2)
        rng.permutation(arms)  # warmup
        times = defaultdict(list)
        for rnd in range(cfg["rounds"]):
            for pos, arm in enumerate(rng.permutation(arms)):
                r = next(table)
                require(
                    (
                        r["entry"],
                        r["n"],
                        int(r["cpu"]),
                        int(r["round"]),
                        int(r["position"]),
                        r["arm"],
                    )
                    == (m["entry"], m["n"], cpu, rnd, pos, arm),
                    "unpaired timing",
                )
                ns = float(r["ns"])
                require(math.isfinite(ns) and ns > 0, "invalid clock")
                times[arm].append(ns)
        picked = choose({a: times[a][:cut] for a in ("dual", "full")})

        def ratio(a, b, start=0):
            if a not in times or b not in times:
                return ""
            return median(x / y for x, y in zip(times[a][start:], times[b][start:]))

        yield dict(
            entry=m["entry"],
            backend=p["backend"],
            n=int(m["n"]),
            cpu=cpu,
            full_native=ratio("full", "native"),
            dual_native=ratio("dual", "native"),
            full_dual=ratio("full", "dual"),
            cold_dual=ratio("cold", "dual"),
            midterm_native=ratio("midterm", "native"),
            local_native=ratio("local", "native"),
            full_keep=ratio("full", "keep"),
            choice=picked,
            held_chosen_dual=ratio(picked, "dual", cut),
            held_full_dual=ratio("full", "dual", cut),
            snapshot=int(m["snapshot"]),
            dual_snapshot=int(m["dual_snapshot"]),
        )


def positive_control(folder, plans, cfg):
    d = folder / "control"
    if not d.exists() and folder.resolve() != DEFAULT:
        return
    meta = json.loads((d / "manifest.json").read_text())
    require(
        meta
        == dict(
            driver=digest(HERE / "system_control.py"),
            study=digest(folder / "manifest.json"),
            results=digest(d / "control.csv"),
        ),
        "control provenance",
    )
    controls = rows(d / "control.csv")
    require(
        [r["entry"] for r in controls]
        == [k for k, p in plans.items() if "midterm" in p["arms"]],
        "missing positive control",
    )
    for r in controls:
        visits = int(r["visits"])
        count = len({0, visits // 2, visits - 1}) if visits else 0
        require(
            int(r["n"]) == cfg["widths"][0]
            and visits >= 0
            and (not visits or int(r["sites"]) > 0)
            and int(r["flips"]) == count
            and 0 <= int(r["alarms"]) <= int(r["exact"]) <= count,
            "inconsistent control result",
        )
    total = {k: sum(int(r[k]) for r in controls) for k in ("flips", "alarms", "exact")}
    require(total["alarms"] > 0, "no positive evidence for the legacy alert path")
    print(
        "Arithmetic control",
        sum(int(r["flips"]) > 0 for r in controls),
        "entries",
        total,
    )


def verify(folder):
    config = yaml.safe_load((HERE / "system.yaml").read_text())
    cfg = config["study"]
    policy = yaml.safe_load((HERE / config["contract"]).read_text())
    provenance(folder, config)
    plans = designs(folder, cfg, policy)
    positive_control(folder, plans, cfg)
    stream = gzip.decompress((folder / "traces.gz").read_bytes())
    data = rows(folder / "measurements.csv")
    records = iter(rows(folder / "events.csv"))
    table = iter(rows(folder / "timing.csv"))
    cells = []
    totals = defaultdict(Counter)
    skipped = []
    offset = index = 0
    for name, p in plans.items():
        sizes = cfg["widths"][:]
        if p["projection"] or p["backend"] == "effects":
            sizes += cfg["scaling"]
        for n in sizes:
            m = data[index]
            require(
                (m["entry"], int(m["n"]), int(m["seed"]))
                == (name, n, cfg["seed"] + 100 * index),
                "configuration drift",
            )
            index += 1
            if m["state"] != "ok":
                require(
                    n in cfg["scaling"]
                    and m["state"] in ("extent rejected", "size budget")
                    and not m["lengths"]
                    and not int(m["trials"])
                    and not m["clean"],
                    "excluded main cell",
                )
                skipped.append((name, n, m["state"]))
                continue
            lengths = list(map(int, m["lengths"].split()))
            span = dict(zip(p["slots"], lengths))
            require(
                len(lengths) == len(p["slots"])
                and sum(lengths) <= cfg["max_elements"]
                and all(0 < x <= n**3 for x in lengths),
                "invalid prefixes",
            )
            if p["projection"]:
                require(
                    all(
                        count == n ** len(p["shapes"][str(i)])
                        for i, count in span.items()
                    ),
                    "shape mismatch",
                )

            def size(indices):
                return sum(span[i] * (int(p["types"][i][1:]) // 8) for i in indices)

            require(
                size(p["backup"]) == int(m["snapshot"])
                and size(p["slots"]) == int(m["dual_snapshot"]),
                "snapshot mismatch",
            )
            status = list(map(int, m["clean"].split()))
            require(
                len(status) == len(p["arms"]) and set(status) <= {0, 1, 2},
                "clean status",
            )
            require(
                int(m["trials"]) == (cfg["samples"] if n in cfg["widths"] else 0),
                "trial budget drift",
            )
            if int(m["trials"]):
                offset = check_events(p, m, span, stream, records, totals, offset)
            cells.extend(timings(p, m, cfg, table))
    require(
        index == len(data)
        and len(stream) == offset
        and next(records, None) is None
        and next(table, None) is None,
        "surplus rows",
    )
    print(
        "Admitted", len(plans), "plans", Counter(p["backend"] for p in plans.values())
    )
    print("Removed", {k: p["drops"] for k, p in plans.items() if p["drops"]})
    print("Excluded sizes", skipped)
    for arm, stats in totals.items():
        print(arm, dict(stats))

    def show(group, subset):
        for key in (
            "full_native",
            "full_dual",
            "full_keep",
            "cold_dual",
            "held_chosen_dual",
        ):
            sample = [c[key] for c in subset if c[key] != ""]
            if sample:
                print(
                    group,
                    key,
                    len(sample),
                    "median",
                    round(median(sample), 5),
                    "below 1",
                    sum(x < 1 for x in sample),
                )

    show("main", [c for c in cells if c["n"] in cfg["widths"]])
    show("all removals", [c for c in cells if c["full_keep"] != ""])
    show(
        "composed proof",
        [c for c in cells if plans[c["entry"]]["compared"] and c["full_keep"] != ""],
    )
    show(
        "other projection",
        [c for c in cells if plans[c["entry"]]["projection"] and c["full_keep"] == ""],
    )
    show(
        "large dual",
        [c for c in cells if c["n"] in cfg["scaling"] and c["backend"] == "effects"],
    )
    for name, backends in (
        ("projection", ("adaptive", "projection")),
        ("effects", ("effects",)),
        ("single-function", ("dual", "region")),
    ):
        for n in cfg["widths"] + cfg["scaling"]:
            show(
                name + "/" + str(n),
                [c for c in cells if c["n"] == n and c["backend"] in backends],
            )
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cells[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(cells)
    return buf.getvalue()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=DEFAULT)
    cli.add_argument("--export", type=Path)
    args = cli.parse_args()
    result = verify(args.out)
    if args.export:
        with args.export.open("x") as f:
            f.write(result)
    if args.out.resolve() == DEFAULT or (args.out / "comparison.csv").exists():
        require(
            result == (args.out / "comparison.csv").read_text(),
            "derived comparison differs",
        )
