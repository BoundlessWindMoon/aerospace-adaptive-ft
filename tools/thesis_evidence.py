#!/usr/bin/env python3
"""Export or check a portable evidence directory without running archived code."""
import argparse
import csv
import gzip
import json
import re
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
import run as cli
from protocol.config import digest, require
from protocol.report import render
from protocol.verify import read, times, verify

DEFAULT = ROOT / "results/thesis"
TRACE = "results/rq9_orbit_timeseries.csv"
METADATA = {"status.json", "provenance.json", "input.yaml", "plan.json", "resolved.json"}


def load(folder, name):
    return json.loads((folder / name).read_text())


def records(folder):
    hashes = load(folder, "manifest.json")["files"]
    retained = {}
    for name, sha in hashes.items():
        path = Path(name)
        require(not path.is_absolute() and ".." not in path.parts, "invalid manifest path")
        if name in METADATA or (path.parts[0] == "data" and path.suffix not in (".so", ".log")):
            retained[name] = sha
    require(METADATA <= set(retained), "incomplete metadata")
    return retained


def contrasts(folder, cfg):
    """Per-round savings. Keep infeasible, violated and identical schedules visible."""
    with (folder / "comparisons.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "case",
                "trace",
                "calibration",
                "cap",
                "vs",
                "joint_missing",
                "base_missing",
                "joint_held_over",
                "base_held_over",
                "same_plan",
                "rounds",
                "saved_pct_q25",
                "saved_pct_median",
                "saved_pct_q75",
            ]
        )
        if "orbit" not in cfg["stages"]:
            return
        data = folder / "data/orbit"
        for job in cfg["jobs"]:
            name = job["id"]
            groups = {}
            for row in read(data, name):
                if float(row["scale"]) == 1 and float(row["cap"]) == cfg["orbit"]["measured_cap"]:
                    groups.setdefault((row["trace"], row["calibration"]), {})[row["menu"]] = row
            timed = name + "_time"
            t = (
                times(read(data, timed), cfg["runtime"]["rounds"])
                if (data / (timed + ".csv")).exists()
                else {}
            )
            for (trace, mode), plans in groups.items():
                if "joint" not in plans:
                    continue
                x = plans["joint"]
                for menu, y in plans.items():
                    if menu == "joint":
                        continue
                    pair = [
                        name,
                        trace,
                        mode,
                        x["cap"],
                        menu,
                        x["infeasible_slots"],
                        y["infeasible_slots"],
                        x["held_over"],
                        y["held_over"],
                    ]
                    a, b = x["measured_as"], y["measured_as"]
                    if a and b:
                        savings = 100 * (1 - t[a] / t[b])
                        q = np.percentile(savings, [25, 50, 75])
                        pair.extend([int(a == b), len(savings), *(f"{v:.6f}" for v in q)])
                    else:
                        pair.extend(["", 0, "", "", ""])
                    writer.writerow(pair)


def derived(folder, cfg):
    render(folder, cfg)
    contrasts(folder, cfg)


def instruction_draws(folder, cfg):
    """Reconstruct the dynamic step and bit stream independently of the C harness."""
    if "instruction" not in cfg["stages"]:
        return
    names = re.findall(
        r'\{\s*"(\w+)",\s*"[^"]+",\s*BK_', (ROOT / "experiments/eval_suite.c").read_text()
    )
    ids = {name: i for i, name in enumerate(names, 1)}
    data = folder / "data/instruction"
    sizes = {
        (r["policy"], r["category"], r["program"]): int(r["dynamic_sites"])
        for r in read(data, "summary")
    }
    mask = (1 << 64) - 1

    def stream(program):
        state = cfg["seed"] ^ (ids[program] << 32)
        while True:
            state = (state + 0x9E3779B97F4A7C15) & mask
            z = ((state ^ (state >> 30)) * 0xBF58476D1CE4E5B9) & mask
            z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & mask
            yield z ^ (z >> 31)

    for policy in cfg["instruction"]["policies"]:
        for cat in cfg["instruction"]["categories"]:
            streams = {name: stream(name) for name in cfg["instruction"]["programs"]}
            with gzip.open(data / f"{policy}_{cat}.csv.gz", "rt") as f:
                for row in csv.DictReader(f):
                    prog = row["program"]
                    rng = streams[prog]
                    step = 1 + next(rng) % sizes[policy, cat, prog]
                    bit = next(rng) % 64
                    require(
                        (int(row["step"]), int(row["bit_draw"])) == (step, bit),
                        f"unexpected draw in {policy} {cat} {prog}, trial {row['trial']}",
                    )


def review(folder, strict):
    hashes = records(folder)
    actual = {str(f.relative_to(folder)) for f in folder.rglob("*") if f.is_file()}
    require(
        actual == set(hashes) | {"manifest.json", "report.md", "comparisons.csv"},
        "unexpected or missing evidence files",
    )
    for name, sha in hashes.items():
        require(digest(folder / name) == sha, f"evidence mismatch {name}")
    cfg = load(folder, "resolved.json")
    require(load(folder, "plan.json") == cli.plan(cfg), "plan mismatch")
    status = load(folder, "status.json")
    require(
        set(status) == set(cfg["stages"])
        and all(x["state"] == "complete" and x["exit"] == 0 for x in status.values()),
        "incomplete stages",
    )
    prov = load(folder, "provenance.json")
    require(set(prov["inputs"]) == set(cli.inputs(cfg)), "incomplete inputs")
    if strict:
        require(cli.sources(ROOT) == prov["sources"], "checkout differs from measured sources")
    # No binaries, original builds, upstream repositories, private logs or scene downloads.
    with TemporaryDirectory() as temp:
        view = Path(temp)
        (view / "data").symlink_to((folder / "data").resolve(), target_is_directory=True)
        if "orbit" in cfg["stages"]:
            require(digest(ROOT / TRACE) == prov["inputs"][TRACE], "trace input mismatch")
            (view / "workspace/results").mkdir(parents=True)
            shutil.copyfile(ROOT / TRACE, view / "workspace" / TRACE)
        verify(view, cfg)
        instruction_draws(view, cfg)
        derived(view, cfg)
        for name in ("report.md", "comparisons.csv"):
            require(digest(view / name) == digest(folder / name), f"regenerated {name} differs")
    print(f"Verified {len(hashes)} archived files, raw counts, schedules and reports in {folder}")


def export(source, folder):
    cfg = load(source, "resolved.json")
    cli.check(source, cfg, strict=True)
    require(not folder.exists(), f"Will not overwrite {folder}")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as temp:
        archive = Path(temp) / "archive"
        archive.mkdir()
        for name in [*records(source), "manifest.json"]:
            (archive / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source / name, archive / name)
        derived(archive, cfg)
        review(archive, strict=True)
        archive.rename(folder)
    print("Exported", folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["verify", "export"])
    parser.add_argument(
        "--source", type=Path, help="completed run for export, defaults to latest thesis"
    )
    parser.add_argument("--out", type=Path, default=DEFAULT, help="evidence directory")
    parser.add_argument("--strict-source", action="store_true")
    args = parser.parse_args()
    if args.action == "export":
        export(args.source or Path((cli.RUNS / "thesis.latest").read_text().strip()), args.out)
    else:
        require(args.source is None, "use --out for the archive to verify")
        review(args.out, args.strict_source)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        sys.exit(str(exc))
