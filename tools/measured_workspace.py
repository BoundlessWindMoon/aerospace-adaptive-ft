#!/usr/bin/env python3
"""Verify the archived experiment revision without altering current sources or manifests."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "resources/thesis-baseline"
STUDIES = ("thesis", "thesis-rq4-replica", "thesis-cross", "thesis-chain", "thesis-chain-replica")


def populate(tmp):
    # The chain study covers the same 251 files plus the six chain drivers.
    code = json.loads((ROOT / "results/thesis-chain/provenance.json").read_text())["code"]
    saved = {str(p.relative_to(SAVED)) for p in SAVED.rglob("*") if p.is_file()}
    targets = {p.removesuffix(".patch") for p in saved}
    if not saved or len(targets) != len(saved) or targets - code.keys():
        raise ValueError(f"unexpected historical source set: {targets - code.keys()}")
    shutil.copytree(ROOT / "tools", tmp / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    for name, expected in code.items():
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError(name)
        path = (SAVED if name in saved else ROOT) / name
        (tmp / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, tmp / name)
        if name + ".patch" in saved:
            subprocess.run(
                ["patch", "--batch", "--forward", "--fuzz=0", name, str(SAVED / (name + ".patch"))],
                cwd=tmp,
                check=True,
            )
        if sha256((tmp / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"missing measured revision for {name}")
    (tmp / "results").symlink_to(ROOT / "results", target_is_directory=True)
    print(f"Verified {len(code)} source hashes, including {len(saved)} saved versions", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, help="also package the two original main studies")
    options = parser.parse_args()
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        populate(tmp)

        def run(*cmd):
            subprocess.run([sys.executable, "-B", *cmd], check=True, cwd=tmp)

        for name in STUDIES:
            script = (
                "chain_fi/study.py" if name.startswith("thesis-chain") else "thesis_evidence.py"
            )
            run("tools/" + script, "verify", "--strict-source", "--out", "results/" + name)
        if options.package:
            for name in (
                "requirements-review.txt",
                "requirements-thesis.txt",
                "tests/test_protocol.py",
                "docs/THESIS_EXPERIMENTS.md",
                "docs/thesis_comparison.png",
                "experiments/protocol/README.md",
                "experiments/coimpact/README.md",
                "experiments/coimpact/GENERATED.md",
                "experiments/coimpact/STATIC.md",
            ):
                (tmp / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, tmp / name)
            run("tools/package_thesis.py", "--out", options.package.resolve())


if __name__ == "__main__":
    main()
