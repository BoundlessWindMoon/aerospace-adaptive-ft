"""Reproduce or review the paired challenge and frozen generalization study."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import yaml

from design import HERE, ROOT, check, digest, inputs, locked, population, render


def execute(args):
    cfg = yaml.safe_load(args.protocol.read_text())
    baseline = locked()
    cases = population(cfg)
    print("Cohorts", dict(Counter(r[0] for r in cases)), flush=True)
    if args.command == "plan":
        print(
            "Protection sources",
            len(baseline["files"]),
            "design match",
            digest(args.protocol) == digest(HERE / "protocol.yaml"),
        )
        return
    from engine import measure
    import numpy
    import islpy

    upstream = args.upstream.resolve()
    build = args.adaptive_build.resolve()
    ext = cfg["external"]
    if args.fetch:
        upstream.mkdir(parents=True, exist_ok=True)
        for name in ext["sha256"]:
            path = upstream / name
            if not path.exists():
                data = subprocess.check_output(
                    [
                        "curl",
                        "--max-time",
                        "180",
                        "--retry",
                        "2",
                        "-fsSL",
                        ext["url"] + name,
                    ]
                )
                with path.open("xb") as f:
                    f.write(data)

    def inspect():
        for name, sha in ext["sha256"].items():
            check(digest(upstream / name) == sha, "upstream changed " + name)
        return dict(
            sources=inputs(cfg),
            binaries={name: digest(build / name) for name in baseline["binaries"]},
            config=digest(args.protocol),
        )

    meta = inspect()
    check(
        set(cfg["timing"]["cpus"]) <= os.sched_getaffinity(0),
        "choose available CPUs in a copy of protocol.yaml",
    )
    folder = args.out.resolve()
    folder.mkdir(parents=True)
    (folder / "protocol.yaml").write_bytes(args.protocol.read_bytes())
    (folder / "contracts.c").write_text(render(cfg))
    measure(cfg, cases, folder, build, upstream)
    check(inspect() == meta and locked() == baseline, "inputs changed during run")
    cpu = next(
        (
            l.split(":", 1)[1].strip()
            for l in Path("/proc/cpuinfo").read_text().splitlines()
            if l.startswith("model name")
        ),
        "unknown",
    )
    meta.update(
        frozen=digest(HERE / "frozen.json"),
        design_match=meta["config"] == digest(HERE / "protocol.yaml"),
        binary_match=meta["binaries"] == baseline["binaries"],
        cpu=cpu,
        system=platform.platform(),
        python=platform.python_version(),
        numpy=numpy.__version__,
        islpy=islpy.__version__,
        clang=subprocess.check_output(
            ["clang-15", "--version"], text=True
        ).splitlines()[0],
        results={p.name: digest(p) for p in sorted(folder.iterdir())},
    )
    (folder / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    cmds = ap.add_subparsers(dest="command", required=True)
    for action in ("plan", "run"):
        sub = cmds.add_parser(action)
        sub.add_argument("--protocol", type=Path, default=HERE / "protocol.yaml")
    sub.add_argument("--out", type=Path, required=True)
    sub.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    sub.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    sub.add_argument("--fetch", action="store_true")
    verify = cmds.add_parser("verify")
    verify.add_argument("--out", type=Path, default=ROOT / "results/validation")
    verify.add_argument(
        "--all", action="store_true", help="also review earlier studies and chapter"
    )
    args = ap.parse_args()
    if args.command == "verify":
        from review import summarize, review_previous

        print(json.dumps(summarize(args.out), indent=2))
        if args.all:
            review_previous()
        return
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    execute(args)


if __name__ == "__main__":
    main()
