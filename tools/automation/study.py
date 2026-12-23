"""Exercise guarded entry points against uninstrumented kernels, including rejection cases."""

import argparse
import csv
import gzip
import ctypes as ct
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from benchmark_harness import BENCH_INCLUDE_DIRS, inc_flags
from closed_loop.protect import TEST_HOOKS, Unsupported, compile_regions, protect

PTR = ct.POINTER(ct.c_double)


def exercise(directory, info, cfg):
    run = lambda *cmd: subprocess.run(cmd, check=True, cwd=directory)
    run(
        "clang-15",
        "-O3",
        "-ffp-contract=off",
        "-fPIC",
        "-shared",
        "region.ll",
        "-Wl,-z,defs",
        "-lm",
        "-o",
        "original.so",
    )
    entry = info["function"]
    (directory / "hooks.c").write_text("#include <stdint.h>\n#include <string.h>\n" + TEST_HOOKS)
    run(
        "clang-15",
        "-O3",
        "-ffp-contract=off",
        "-fPIC",
        "-shared",
        "base.ll",
        "hooks.c",
        "-Wl,-z,defs",
        "-lm",
        "-o",
        "unprotected.so",
    )
    control = ct.CDLL(str(directory / "unprotected.so"))
    inject_only = getattr(control, entry)
    lib = ct.CDLL(str(directory / "protected.so"))
    original = getattr(ct.CDLL(str(directory / "original.so")), entry)
    guard = getattr(lib, "protected_" + entry)
    kinds = info["signature"].split(",")
    original.argtypes = [dict(int=ct.c_int, ptr=PTR, double=ct.c_double)[t] for t in kinds]
    original.restype = lib.atft_test_flip.restype = None
    inject_only.restype = control.atft_test_flip.restype = None
    inject_only.argtypes = original.argtypes
    guard.argtypes = original.argtypes + [ct.c_double]
    rng = np.random.default_rng(cfg["seed"])
    tol = cfg["tolerance"]
    out = info["output"]
    rows = []
    for dims in cfg["dimensions"]:
        for dist in cfg["distributions"]:
            sizes = iter(dims)
            args = [next(sizes) if t == "int" else 1.31 if t == "double" else None for t in kinds]
            data = {}
            for i, shape in sorted(info["shapes"].items()):
                length = math.prod(args[int(p[1:])] for p in shape)
                x = rng.uniform(-1, 1, length)
                if dist == "positive":
                    x = np.abs(x)
                elif dist == "alternating":
                    x = np.abs(x)
                    x[::2] *= -1
                elif dist != "uniform":
                    raise ValueError(dist)
                data[i] = x
                args[i] = x.ctypes.data_as(PTR)
            init = {i: x.copy() for i, x in data.items()}

            def reset():
                for i, x in data.items():
                    x[:] = init[i]

            original(*args)
            gold = data[out].copy()
            limit = tol * np.linalg.norm(gold)
            reset()
            clean = guard(*args, tol)
            if clean not in (0, 1, 2) or not np.array_equal(gold, data[out]) or not limit > 0:
                raise ValueError(f"invalid clean delivery for {entry}")
            for site, i in enumerate(info["event_slots"]):
                trials = data[i].size * 64
                counts = [0, 0, 0]
                bad = changed = raw_bad = retries_within = 0
                trace = bytearray()
                for word in range(data[i].size):
                    for bit in range(64):
                        reset()
                        control.atft_test_flip(site, word, bit)
                        inject_only(*args)
                        if control.atft_test_hits() != 1:
                            raise RuntimeError(
                                f"missed control injection {entry} {site} {word} {bit}"
                            )
                        with np.errstate(all="ignore"):
                            violation = not (np.linalg.norm(data[out] - gold) <= limit)
                        raw_bad += int(violation)
                        reset()
                        lib.atft_test_flip(site, word, bit)
                        status = guard(*args, tol)
                        if lib.atft_test_hits() != 1 or status not in (0, 1, 2):
                            raise RuntimeError(f"failed injection {entry} {site} {word} {bit}")
                        counts[status] += 1
                        retries_within += int(status != 0 and not violation)
                        with np.errstate(all="ignore"):
                            err = np.linalg.norm(data[out] - gold)
                        changed += int(err != 0.0)
                        bad += int(not (err <= limit))
                        trace.append(
                            (int(violation) << 3) | (int(not (err <= limit)) << 2) | status
                        )
                        if status and err != 0.0:
                            raise RuntimeError(
                                f"replay differs from native {entry} {site} {word} {bit}"
                            )
                tracefile = f"{entry}-{len(rows):03d}.bin"
                (directory.parent / "traces" / tracefile).write_bytes(trace)
                rows.append(
                    dict(
                        function=entry,
                        shape="x".join(str(args[i]) for i, t in enumerate(kinds) if t == "int"),
                        distribution=dist,
                        buffer=info["params"][i],
                        site=site,
                        clean=clean,
                        trials=trials,
                        trace=tracefile,
                        raw_bad=raw_bad,
                        retries_within=retries_within,
                        passed=counts[0],
                        alarm=counts[1],
                        review=counts[2],
                        changed=changed,
                        bad=bad,
                    )
                )
    return rows


def save(path, rows):
    with path.open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=HERE / "study.yaml")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--adaptive-build", type=Path)
    opts = parser.parse_args()
    build = opts.adaptive_build
    cfg = yaml.safe_load(opts.config.read_text())
    out = opts.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "study.yaml").write_bytes(opts.config.read_bytes())
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        (folder / "traces").mkdir()
        exe = compile_regions(folder)
        raw, ir = folder / "raw.ll", folder / "ssa.ll"
        subprocess.run(
            [
                "clang-15",
                "-O1",
                "-fno-discard-value-names",
                "-Xclang",
                "-disable-llvm-passes",
                "-ffp-contract=off",
                "-S",
                "-emit-llvm",
                ROOT / "benchmarks/benchmarks.c",
                *inc_flags([ROOT / d for d in BENCH_INCLUDE_DIRS]),
                "-o",
                raw,
            ],
            check=True,
        )
        subprocess.run(
            ["opt-15", "-passes=always-inline,sroa,mem2reg,loop-simplify", "-S", raw, "-o", ir],
            check=True,
        )
        plans, details = [], []
        for entry, spec in cfg["cases"].items():
            opts = dict(spec)
            source = ROOT / opts.pop("source") if "source" in opts else ir
            d = folder / entry
            row = dict(
                function=entry,
                intermediate="",
                entry_inputs="",
                output="",
                policy="",
                adaptive="",
                rejection="",
            )
            try:
                info = protect(
                    source, entry, d, exe=exe, test_hooks=True, adaptive_build=build, **opts
                )
            except Unsupported as e:
                row["rejection"] = str(e).removeprefix("unsupported: ")
            else:
                param = info["params"]
                row.update(
                    intermediate=" ".join(param[i] for i in info["sources"]),
                    entry_inputs=" ".join(param[i] for i in info["entry_inputs"]),
                    output=param[info["output"]],
                    policy=info["policy"],
                    adaptive=" | ".join(info.get("adaptive", ())),
                )
                details.extend(exercise(d, info, cfg))
            plans.append(row)
            print(entry, row["policy"] or row["rejection"], flush=True)
        save(out / "plans.csv", plans)
        save(out / "events.csv", details)
        with (out / "traces.gz").open("xb") as f, gzip.GzipFile(
            filename="", fileobj=f, mode="wb", mtime=0
        ) as z:
            for row in details:
                z.write((folder / "traces" / row["trace"]).read_bytes())
        files = [
            HERE / "study.py",
            ROOT / "benchmarks/benchmarks.c",
            ROOT / "benchmarks/benchmarks.h",
            ROOT / "experiments/benchmark_harness.py",
            *[ROOT / v["source"] for v in cfg["cases"].values() if "source" in v],
            *[
                ROOT / "experiments" / name
                for name in (
                    "closed_loop/protect.py",
                    "closed_loop/Regions.cpp",
                    "coimpact/Access.h",
                    "coimpact/infer.py",
                    "coimpact/synthesize.py",
                    "coimpact/project.h",
                )
            ],
        ]
        if build:
            files += [
                ROOT / name
                for name in (
                    "passes/AdaptiveFTPass.cpp",
                    "include/atft_runtime.h",
                    "runtime/atft_runtime.c",
                    "CMakeLists.txt",
                )
            ]
        digest = lambda p: sha256(p.read_bytes()).hexdigest()
        (out / "manifest.json").write_text(
            json.dumps(
                dict(
                    sources={str(p.relative_to(ROOT)): digest(p) for p in files},
                    clang=subprocess.check_output(
                        ["clang-15", "--version"], text=True
                    ).splitlines()[0],
                    numpy=np.__version__,
                    polybench=subprocess.check_output(
                        ["git", "rev-parse", "HEAD"],
                        cwd=ROOT / "third_party/polybench-c",
                        text=True,
                    ).strip(),
                    adaptive_binaries=(
                        {
                            name: digest(build / name)
                            for name in ("libAdaptiveFTPass.so", "libatft_rt.a")
                        }
                        if build
                        else {}
                    ),
                    results={p.name: digest(p) for p in sorted(out.iterdir())},
                ),
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        totals = {
            k: sum(r[k] for r in details)
            for k in (
                "trials",
                "raw_bad",
                "passed",
                "alarm",
                "review",
                "changed",
                "bad",
                "retries_within",
            )
        }
        print(totals)
        if totals["bad"]:
            raise SystemExit("out-of-tolerance delivery")


if __name__ == "__main__":
    main()
