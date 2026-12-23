"""Exercise the conservative default separately from the single-word campaign."""

import argparse
from collections import Counter
import ctypes as ct
import gzip
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import yaml

import auto
import effects
from auto import HERE, ROOT, front
from effect_study import Trial
from prune_study import named_ir
from verify_fallback import rows, require, digest

BASE = ROOT / "results/transparent-effects"


def arrays(folder, info, cfg):
    """Compare every external FP64 buffer including accumulators and padding."""
    sig = info["signature"]
    sig = sig.split(",") if isinstance(sig, str) else sig
    require(set(sig) <= {"ptr", "int", "double"}, "unsupported ABI")
    name = info["function"]
    native, release = (
        ct.CDLL(str(folder / lib)) for lib in ("native.so", "protected.so")
    )
    original, guarded = getattr(native, name), getattr(release, name)
    for fn in (original, guarded):
        fn.argtypes = [
            dict(ptr=ct.c_void_p, int=ct.c_int, double=ct.c_double)[k] for k in sig
        ]
        fn.restype = None
    rng = np.random.default_rng(cfg["seed"])
    for n in cfg["widths"]:
        for taper in (False, True):
            dims = iter(range(n, 0, -1))
            args = [
                (
                    None
                    if t == "ptr"
                    else 1.125 if t == "double" else next(dims) if taper else n
                )
                for t in sig
            ]
            a = {
                i: rng.uniform(-0.5, 0.5, n**3 + 16)
                for i, t in enumerate(sig)
                if t == "ptr"
            }
            b = {i: x.copy() for i, x in a.items()}
            for fn, buf in ((original, a), (guarded, b)):
                fn(*(buf[i].ctypes.data if i in buf else x for i, x in enumerate(args)))
            require(
                all(x.tobytes() == b[i].tobytes() for i, x in a.items()),
                "output mismatch " + name,
            )
            require(release.atft_last_status() in (0, 1, 2), "invalid status")
            yield release.atft_last_status()


def run(tmp, upstream, build, diagnostic=None):
    cfg, policy = auto.settings(HERE / "fallback.yaml")
    require(policy["local_model"] == "unknown", "expected conservative defaults")
    manifest = json.loads((BASE / "manifest.json").read_text())
    require(
        digest(BASE / "cases.csv") == manifest["results"]["cases.csv"], "cohort drift"
    )
    protocol = yaml.safe_load((ROOT / "tools/validation/protocol.yaml").read_text())
    for name, sha in protocol["external"]["sha256"].items():
        require(digest(upstream / name) == sha, "external source drift")
    cohort = rows(BASE / "cases.csv")
    tools = front.build_tools(tmp)
    foot = auto.compile_footprint(tmp)
    scanner = effects.build_scanner(tmp)
    if diagnostic:
        from ablate_indices import IndexAblation

        require(not diagnostic.exists(), "choose a fresh diagnostic CSV")
        hints = IndexAblation(tmp)
    passed, status = Counter(), Counter()
    traces = {}
    expected = rows(BASE / "events.csv")
    for group, source in (
        ("polybench", named_ir(tmp)),
        ("formula", ROOT / "results/validation/contracts.c"),
        ("external", upstream / "r8lib.c"),
    ):
        parent = tmp / group
        parent.mkdir()
        ir, entries = front.normalize(source, parent, tools)
        for case in cohort:
            if case["cohort"] != group:
                continue
            name = case["entry"]
            d = parent / name
            d.mkdir()
            try:
                info = auto.resolve(
                    d,
                    ir,
                    entries,
                    name,
                    tools,
                    foot,
                    cfg,
                    policy,
                    build,
                    scanner=scanner,
                )
            except auto.Unsupported as exc:
                require(
                    case["backend"] == "reject" and str(exc) == case["reason"],
                    "new failure " + name,
                )
                passed["rejected"] += 1
                continue
            require(case["backend"] != "reject", "unapproved new case")
            if info["backend"] == "exact":
                require(
                    info["primary"] == "adaptive.ll"
                    and info["adaptive"] == info["candidate_local"],
                    "lost local protection",
                )
            is_effect = info["backend"] == "effects"
            subprocess.run(
                [
                    "clang-15",
                    "-O3",
                    "-ffp-contract=off",
                    "-fPIC",
                    "-shared",
                    "closure.ll" if is_effect else "region.ll",
                    "-lm",
                    "-Wl,-z,defs",
                    "-o",
                    "native.so",
                ],
                check=True,
                cwd=d,
            )
            if is_effect:
                effects.generate(d, info, trial=True)
                trial = Trial(d, info)
                for r in expected:
                    if r["entry"] == name:
                        seed = int(r["seed"])
                        trial.setup(int(r["n"]), r["shape"], seed)
                        trace = trial.faults(cfg["study"], seed + 1)
                        require(len(trace) == int(r["trials"]), "changed trial count")
                        traces[seed] = trace
                        status[0] += 1
                if diagnostic:
                    hints.measure(d, trial)
            else:
                status.update(arrays(d, info, cfg["study"]))
            passed[group] += 1
            print(group, name, info["backend"], flush=True)
    log = b"".join(traces[int(r["seed"])] for r in expected)
    require(
        log == gzip.decompress((BASE / "traces.gz").read_bytes()),
        "changed effects outcomes",
    )
    if diagnostic:
        hints.export(diagnostic)
    print(
        "Default ABI",
        dict(passed),
        "clean status",
        dict(status),
        "effects trace bytes reproduced",
        len(log),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--index-ablation", type=Path, help="also time LLVM hint variants")
    cli.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    cli.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as d:
        run(
            Path(d).resolve(),
            args.upstream.resolve(),
            args.adaptive_build.resolve(),
            args.index_ablation,
        )
