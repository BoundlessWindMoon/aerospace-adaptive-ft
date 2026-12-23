#!/usr/bin/env python3
"""Check pinned upstreams and inputs. Only --fetch downloads missing dependencies."""
import argparse
from importlib.metadata import version
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
import run as cli
from decision_guard.train import scene, SOURCES
from protocol.config import DEFAULT, digest, require, resolve

UPSTREAM = {
    "polybench-c": (
        "MatthiasJReisinger/PolyBenchC-4.2.1",
        "3e872547cef7e5c9909422ef1e6af03cf4e56072",
    ),
    "kissfft": ("mborgerding/kissfft", "f3fd3a58f1b98972d0f06a1db775a984198cb788"),
    "llvm-loop-perforation": (
        "avanhatt/llvm-loop-perforation",
        "5182f366ea4df2fa5dbf5f0863809f2d17f495a4",
    ),
    "coast": ("byuccl/coast", "397a26ecdb01e7c329884d12c9f6bb2a05c3abc9"),
    "obpmark": ("OBPMark/OBPMark", "d9533e1444bd3b157966bdbe65b252ed5c8dc46e"),
}
PINNED = {
    "results/rq9_orbit_timeseries.csv": "8be2ff2cfa2d54bff1dd436aa869aa5fac4f962f6c7dbfc0085d8be8b50b3def",
    "results/decision_guard/weights.npz": "165cdd7e5c282c8467fe5975b1a17c089243e6937173d82f1ffdc35012b5008a",
}


def upstream(name, fetch):
    repo, revision = UPSTREAM[name]
    dst = ROOT / "third_party" / name
    if not dst.exists() and fetch:
        dst.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=dst.parent) as tmp:
            clone = Path(tmp) / "repo"
            subprocess.run(
                ["git", "clone", "--no-checkout", f"https://github.com/{repo}.git", str(clone)],
                check=True,
            )
            subprocess.run(["git", "checkout", "--detach", revision], cwd=clone, check=True)
            clone.rename(dst)
    require((dst / ".git").exists(), f"Missing dependency {name}. Pass --fetch to download it")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dst, text=True).strip()
    changes = subprocess.check_output(["git", "status", "--porcelain"], cwd=dst)
    require(head == revision and not changes, f"{name} differs from {revision}. Left unchanged")
    print(name, revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", default="thesis")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    cfg = resolve(DEFAULT, args.suite)
    for cmd in (
        "git",
        "cmake",
        "make",
        "clang-15",
        "clang++-15",
        "llvm-config-15",
        "opt-15",
        "llvm-extract-15",
    ):
        require(shutil.which(cmd), f"Missing tool {cmd}")
    # Also support the project's earlier local islpy installation.
    local = (
        ROOT
        / f"build/coimpact_static/py/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
    )
    if local.is_dir():
        sys.path.insert(0, str(local))
    lines = (ROOT / "requirements-review.txt").read_text().splitlines()
    lines += (ROOT / "requirements-thesis.txt").read_text().splitlines()
    for line in lines:
        if "==" in line:
            name, expected = line.split("==")
            actual = version(name)
            print(name, actual if actual == expected else f"{actual} (reference {expected})")
    require(set(UPSTREAM) == set(cli.DEPS), "dependency list drift")
    for name in cli.DEPS:
        upstream(name, args.fetch)
    for rel in cli.inputs(cfg):
        if rel.endswith(".mat"):
            name = Path(rel).stem.removeprefix("Indian_pines_")
            scene(name, fetch=args.fetch)
            sha = SOURCES[name][1]
        else:
            sha = PINNED[rel]
        require((ROOT / rel).is_file() and digest(ROOT / rel) == sha, f"Missing or modified {rel}")
        print(rel, sha)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError, ImportError) as exc:
        sys.exit(str(exc))
