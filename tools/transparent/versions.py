"""Resolve frozen compiler versions without changing a working checkout."""

import hashlib
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
V3 = ROOT / "resources/transparent-v3"
CHANGED = ("auto.py", "compile.py", "fallback.c", "effects.c", "Effects.cpp")


def source(path, sha, version=3):
    if path.parent == ROOT / "tools/transparent" and path.name in CHANGED:
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            v = version if path.name == "auto.py" else 3
            return ROOT / f"resources/transparent-v{v}" / path.name
    return path


def stage(root, version=3):
    """Build the historical driver in a private tree. Leave data and tools shared."""
    target = root / "tools/transparent"
    shutil.copytree(
        ROOT / "tools/transparent", target, ignore=shutil.ignore_patterns("__pycache__")
    )
    for name in CHANGED:
        shutil.copyfile(V3 / name, target / name)
    if version != 3:
        shutil.copyfile(
            ROOT / f"resources/transparent-v{version}/auto.py", target / "auto.py"
        )
    for name in (
        "benchmarks",
        "results",
        "experiments",
        "include",
        "tools/automation",
        "tools/validation",
        "build",
    ):
        (root / name).symlink_to(ROOT / name, target_is_directory=True)
    return target


if __name__ == "__main__":
    import argparse
    import subprocess
    import sys
    from tempfile import TemporaryDirectory

    versions = {
        "system_study": 3,
        "system_control": 3,
        "effect_study": 2,
        "fallback_study": 1,
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=versions)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        driver = stage(root, versions[args.study])
        # The historical study extracts its checkpoint with git show.
        if (ROOT / ".git").exists():
            (root / ".git").write_text(
                "gitdir: "
                + subprocess.check_output(
                    ["git", "rev-parse", "--absolute-git-dir"], cwd=ROOT, text=True
                )
            )
        sys.exit(
            subprocess.call(
                [sys.executable, "-B", driver / (args.study + ".py"), *args.args]
            )
        )
