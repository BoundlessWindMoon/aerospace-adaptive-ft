"""Locked populations and provenance. No LLVM dependency for archival review."""

import csv
from hashlib import sha256
import json
from pathlib import Path

import yaml
from programs import kernel

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def locked():
    for line in (HERE / "plan.lock").read_text().splitlines():
        sha, name = line.split()
        check(digest(ROOT / name) == sha, f"changed design {name}")
    baseline = json.loads((HERE / "frozen.json").read_text())
    for filename, sha in baseline["files"].items():
        check(digest(ROOT / filename) == sha, "changed frozen input " + filename)
    return baseline


def inputs(cfg):
    files = [
        HERE / name
        for name in [
            "design.py",
            "engine.py",
            "matrix_probe.c",
            "run.py",
            "plan.lock",
            "protocol.yaml",
            "programs.py",
            "frozen.json",
        ]
    ]
    files.extend(ROOT / name for name in cfg["previous_scan"].values())
    return {str(f.relative_to(ROOT)): digest(f) for f in files}


def population(cfg):
    prev = cfg["previous_scan"]
    exclude = set(yaml.safe_load((ROOT / prev["exclude"]).read_text())["cases"])
    with (ROOT / prev["population"]).open() as f:
        names = ["bench_pb_" + r["kernel"] for r in csv.DictReader(f)]
    check(len(names) == len(set(names)), "duplicate baseline")
    old = [("previous", n, "original", n, {}) for n in names if n not in exclude]
    ext = [
        ("external", n, "original", n, s) for n, s in cfg["external"]["cases"].items()
    ]
    grid = [
        ("formula", f, k, f + "_" + k, {})
        for f in cfg["formulas"]
        for k in cfg["forms"]
    ]
    return old + ext + grid


def render(cfg):
    return "\n".join(
        kernel(f + "_" + k, s, k)
        for f, s in cfg["formulas"].items()
        for k in cfg["forms"]
    )
