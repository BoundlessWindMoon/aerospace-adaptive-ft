"""Check the unchanged caller ABI and every automatically selected delivery."""

import argparse
import csv
import ctypes as ct
import gzip
import itertools
import json
import os
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
import yaml

from compile import (
    ROOT,
    HERE,
    normalize,
    analyze,
    build_tools,
    policy,
    emit,
    Unsupported,
    TEST_HOOKS,
)
import numpy as np
from closed_loop.protect import discover
from prune_study import arrays, restore, named_ir, compile_cwd
from study import save

sys.path.insert(0, str(ROOT / "tools/validation"))
from engine import call_from, native, timing


def check(ok, why):
    if not ok:
        raise ValueError(why)


def load(path, name, types):
    lib = ct.CDLL(str(path))
    fn = getattr(lib, name)
    fn.argtypes = types
    fn.restype = None
    return lib, fn


def exercise(clean, fi, info, config, cfg):
    entry = info["function"]
    (fi / "probe.c").write_text(
        "#include <stdint.h>\n#include <string.h>\n" + TEST_HOOKS
    )
    for name, files in [("native", ["region.ll"]), ("raw", ["base.ll", "probe.c"])]:
        compile_cwd(
            fi,
            "clang-15",
            "-O3",
            "-ffp-contract=off",
            "-shared",
            "-fPIC",
            *files,
            "-lm",
            "-Wl,-z,defs",
            "-o",
            name + ".so"
        )
    rows = []
    trace = bytearray()
    outputs = info["outputs"]
    for index, dims in enumerate(config["validation"]["dimensions"]):
        args, types, data = arrays(info, dims, config["seed"] + index)
        reset = restore(data)
        _, ref = load(fi / "native.so", entry, types)
        native, normal = load(clean / "protected.so", entry, types)
        inj, control = load(fi / "raw.so", entry, types)
        lib, target = load(fi / "protected.so", entry, types)
        check(not hasattr(native, "atft_test_flip"), "test hook leaked")
        ref(*args)
        gold = {i: v.copy() for i, v in data.items()}

        def equal(items):
            return all(np.array_equal(data[i], gold[i]) for i in items)

        limit = {i: cfg["tolerance"] * np.linalg.norm(gold[i]) for i in outputs}
        check(
            all(np.isfinite(x) and x > 0 for x in limit.values()),
            "degenerate reference",
        )

        def bad():
            return any(
                not np.linalg.norm(data[i] - gold[i]) <= limit[i] for i in outputs
            )

        for handle, call in [(native, normal), (lib, target)]:
            reset()
            call(*args)
            check(
                handle.atft_last_status() == 0 and equal(data),
                "clean mismatch " + entry,
            )
        for site, slot in enumerate(info["event_slots"]):
            counts = dict(raw_bad=0, retries=0, bad=0, added=0)
            for word, bit in itertools.product(range(data[slot].size), range(64)):
                with np.errstate(all="ignore"):
                    reset()
                    inj.atft_test_flip(site, word, bit)
                    control(*args)
                    check(inj.atft_test_hits() == 1, "control not reached")
                    raw = bad()
                    reset()
                    lib.atft_test_flip(site, word, bit)
                    target(*args)
                    code = lib.atft_last_status()
                    check(
                        lib.atft_test_hits() == 1 and code in (0, 1, 2),
                        "protected site not reached",
                    )
                    after = bad()
                    check(not code or equal(outputs), "incorrect recovery " + entry)
                counts["raw_bad"] += int(raw)
                counts["retries"] += int(code != 0)
                counts["bad"] += int(after)
                counts["added"] += int(after and not raw)
                trace.append(int(raw) * 8 + int(after) * 4 + code)
            rows.append(
                dict(
                    entry=entry,
                    dimensions=index,
                    site=site,
                    slot=slot,
                    trials=data[slot].size * 64,
                    **counts
                )
            )
    return rows, trace


def record(path):
    return sha256(path.read_bytes()).hexdigest()


def run(out, upstream, build):
    cfg = policy(HERE / "policy.yaml")
    config = yaml.safe_load((ROOT / "tools/validation/protocol.yaml").read_text())
    for name, sha in config["external"]["sha256"].items():
        check(record(upstream / name) == sha, "external source changed")
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        tools = build_tools(d)
        bench = named_ir(d)
        with (ROOT / config["previous_scan"]["population"]).open() as f:
            pb = ["bench_pb_" + r["kernel"] for r in csv.DictReader(f)]
        cases = [
            ("polybench", bench, pb),
            ("external", upstream / "r8lib.c", list(config["external"]["cases"])),
            (
                "formula",
                ROOT / "results/validation/contracts.c",
                [f + "_" + k for f in config["formulas"] for k in config["forms"]],
            ),
        ]
        summary = []
        events = []
        costs = []
        buf = bytearray()
        plans = {}
        for group, source, names in cases:
            stage = d / group
            stage.mkdir()
            ir, entries = normalize(source, stage, tools)
            for n in names:
                row = dict(
                    cohort=group,
                    entry=n,
                    original_static="accepted",
                    all_inputs_static="accepted",
                    backend="reject",
                    outputs="",
                    policies="",
                    inputs="",
                    intermediates="",
                    trusted="",
                    reason="",
                )
                summary.append(row)
                # Identical normalized IR and entry names. No buffer annotations.
                try:
                    discover(tools[1], ir, n)
                except Unsupported as exc:
                    row["original_static"] = str(exc)
                try:
                    analyze(
                        ir,
                        entries,
                        n,
                        tools,
                        dict(cfg, sources="all_inputs"),
                        projection_only=True,
                    )
                except Unsupported as exc:
                    row["all_inputs_static"] = str(exc)
                try:
                    args = analyze(ir, entries, n, tools, cfg)
                except Unsupported as exc:
                    row["reason"] = str(exc)
                    print(n, "reject", str(exc), flush=True)
                    continue
                clean = stage / (n + "-clean")
                fi = stage / (n + "-fi")
                clean.mkdir()
                fi.mkdir()
                info = emit(clean, ir, args, cfg, build, tools)
                again = emit(
                    fi, ir, analyze(ir, entries, n, tools, cfg), cfg, build, tools, True
                )
                for key in (
                    "outputs",
                    "entry_inputs",
                    "compare_inputs",
                    "sources",
                    "policies",
                    "backend",
                    "event_slots",
                ):
                    check(info[key] == again[key], "FI changed plan")
                plans[n] = dict(info=info, fi_checks=again["pruning"]["actions"])
                if info["sources"] and info["entry_inputs"]:
                    narrow = stage / (n + "-intermediates")
                    narrow.mkdir()
                    old = dict(cfg, sources="completed")
                    old_info = emit(
                        narrow,
                        ir,
                        analyze(ir, entries, n, tools, old),
                        old,
                        build,
                        tools,
                    )
                    check(
                        old_info["outputs"] == info["outputs"],
                        "changed delivery buffers",
                    )
                    arms = dict(
                        native=native(clean, info),
                        completed=call_from(narrow / "protected.so", old_info),
                        all_inputs=call_from(clean / "protected.so", info),
                    )
                    costs.extend(
                        timing(
                            dict(config, tolerance=cfg["tolerance"]),
                            clean,
                            info,
                            "validation",
                            arms,
                        )
                    )
                tests, trace = exercise(clean, fi, again, config, cfg)
                events.extend(tests)
                buf += trace
                labels = lambda k: " ".join(info["names"][i] or str(i) for i in info[k])
                row.update(
                    backend=info["backend"],
                    outputs=labels("outputs"),
                    inputs=labels("entry_inputs"),
                    policies=" ".join(info["policies"]),
                    intermediates=labels("sources"),
                    trusted=labels("trusted_readonly"),
                )
                print(
                    n,
                    row["outputs"],
                    row["inputs"],
                    len(trace),
                    sum(r["bad"] for r in tests),
                    flush=True,
                )
        save(out / "cases.csv", summary)
        save(out / "events.csv", events)
        save(out / "timing.csv", costs)
        (out / "plans.json").write_text(json.dumps(plans, indent=2) + "\n")
        (out / "traces.gz").write_bytes(gzip.compress(buf, mtime=0))
        paths = [
            HERE / name
            for name in ("compile.py", "evaluate.py", "policy.yaml", "Boundary.cpp")
        ]
        paths.extend(
            ROOT / p
            for p in (
                "tools/validation/frozen.json",
                "tools/validation/protocol.yaml",
                "results/validation/contracts.c",
                config["previous_scan"]["population"],
            )
        )
        paths.append(ROOT / "tools/validation/engine.py")
        baseline = json.loads((ROOT / "tools/validation/frozen.json").read_text())
        check(
            all(record(ROOT / file) == sha for file, sha in baseline["files"].items()),
            "baseline drift",
        )
        meta = dict(
            sources={str(f.relative_to(ROOT)): record(f) for f in paths},
            build={name: record(build / name) for name in baseline["binaries"]},
            results={f.name: record(f) for f in sorted(out.iterdir())},
        )
        (out / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    cli.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    args = cli.parse_args()
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    run(args.out.resolve(), args.upstream.resolve(), args.adaptive_build.resolve())
