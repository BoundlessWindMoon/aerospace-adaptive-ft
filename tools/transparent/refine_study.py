"""Rebuild the previous compiler and its replacement on identical normalized IR."""

import argparse
import csv
import ctypes as ct
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from versions import stage, ROOT
from system_build import (
    HERE,
    auto,
    effects,
    front,
    describe,
    digest,
    jobs,
    require,
    save,
)
from system_study import Program, PACK

OLD = ROOT / "results/transparent-system"


def baseline(work, old, upstream, build):
    driver = stage(work / "archive")
    old.mkdir()
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            """from system_build import *
import sys
d,u,b = map(Path,sys.argv[1:])
build_variants(d,u,b)
for f,p in jobs(d):
    link_baselines(f,p,b)
""",
            old,
            upstream,
            build,
        ],
        check=True,
        cwd=driver,
    )
    require(
        (old / "cases.csv").read_bytes() == (OLD / "cases.csv").read_bytes(),
        "old cohort drift",
    )


def candidates(old, new, build):
    cfg, policy = auto.settings(HERE / "system.yaml")
    tools = tuple(old / name for name in ("boundary", "regions", "prune"))
    scanner = effects.build_scanner(new)
    modules = {}
    for group in ("polybench", "external"):
        d = old / group
        ir = new / (group + ".ll")
        entries = json.loads(subprocess.check_output([tools[0], d / "ssa.ll", ir]))
        require(ir.read_bytes() == (d / "input.ll").read_bytes(), "SSA drift")
        modules[group] = ir, entries
    plans = {}
    with (old / "cases.csv").open() as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        group, name = row["cohort"], row["entry"]
        ir, entries = modules[group]
        ref = old / group / name
        dest = new / name
        dest.mkdir()
        try:
            info = auto.resolve(
                dest,
                ir,
                entries,
                name,
                tools,
                old / "footprint",
                cfg,
                policy,
                build,
                scanner=scanner,
            )
        except auto.Unsupported as exc:
            require(
                row["backend"] == "reject" and str(exc) == row["reason"],
                "rejection changed",
            )
            continue
        was = json.loads((ref / "design.json").read_text())
        kind = info["backend"]
        if kind == "effects":
            effects.generate(dest, info, trial=True)
        elif kind == "fallback":
            auto.generate(dest, info, cfg, policy, build, trial=True)
        else:
            trial = dest / "fi"
            trial.mkdir()
            args = front.analyze(ir, entries, name, tools, policy)
            other = auto.project(
                trial,
                ir,
                args,
                policy,
                build,
                tools,
                hooks=True,
                limit=cfg["max_snapshot_bytes"],
            )
            require(
                other["selection"] == info["selection"]
                and other["primary"] == info["primary"],
                "trial strategy mismatch",
            )
            if kind == "exact":
                # Timing-only ablations, never production alternatives.
                auto.link_primary(ref, build, name, "base.ll", "guard_only.so")
                conservative = dest / "conservative"
                conservative.mkdir()
                default = front.policy(HERE / "policy.yaml")
                args = front.analyze(ir, entries, name, tools, default)
                kept = auto.project(
                    conservative,
                    ir,
                    args,
                    default,
                    build,
                    tools,
                    limit=cfg["max_snapshot_bytes"],
                )
                require(
                    kept["primary"] == "adaptive.ll"
                    and kept["adaptive"] == was["local"],
                    "lost default local checks",
                )
            else:
                require(
                    json.loads(json.dumps(info["pruning"])) == was["pruning"],
                    "changed a projection certificate",
                )
        meta = describe(info, info["adaptive"], kind)
        keys = (
            "signature",
            "slots",
            "types",
            "inputs",
            "outputs",
            "intermediates",
            "events",
            "policy",
            "compared",
            "scratch",
            "math",
        )
        require(all(was[k] == meta[k] for k in keys), name + " contract drift")
        plans[name] = {
            k: info[k]
            for k in (
                "backend",
                "selection",
                "primary",
                "checker_backup",
                "workspace_slots",
                "adaptive",
                "candidate_local",
                "pruning",
                "event_slots",
                "outputs",
            )
            if k in info
        }
        for lib in ("native", "inject", "bench"):
            (dest / (lib + ".so")).symlink_to(ref / (lib + ".so"))
        print("candidate", name, kind, flush=True)
    return plans


def pair(ref, dest, p, exact):
    cfg = dict(p, arms=["native", "dual", "full"])
    # Keep the original driver ABI. "keep" here is just its second library slot.
    program = Program(dest, cfg)
    other = Program(ref, cfg)
    program.arms = program.arms + ["keep"]
    for test in (True, False):
        program.libs[test, "keep"] = other.libs[test, "full"]
        program.run[test, "keep"] = other.run[test, "full"]
    diag = {}
    if exact:
        for arm, path in [
            ("guard_only", ref / "guard_only.so"),
            ("default", dest / "conservative/protected.so"),
        ]:
            lib = ct.CDLL(str(path))
            require(not hasattr(lib, "atft_test_flip"), "FI exposed in diagnostic")
            fn = getattr(lib, p["entry"])
            fn.argtypes, fn.restype = program.run[False, "full"].argtypes, None
            diag[arm] = (lib, fn)
    return program, other, diag


def replay(p, source, offset, historical, count, log):
    # Use the actual archived sites and require exact reproduction of the old
    # status, task verdict and bitwise verdict on every draw, including benign FI.
    with np.errstate(all="ignore"):
        for _ in range(count):
            event = PACK.unpack_from(source, offset)
            offset += PACK.size
            for arm in p.arms:
                p.reset()
                code = p.trial(arm, *event)
                bad = p.bad()
                changed = not p.exact(p.out)
                outcome = code + 4 * int(bad) + 8 * int(changed)
                if arm == "full":
                    log.append(outcome)
                else:
                    old = "full" if arm == "keep" else arm
                    require(
                        source[offset + historical.index(old)] == outcome,
                        p.entry + " archived result mismatch " + arm,
                    )
                require(not code or not changed, "incomplete alarm recovery")
                require(
                    arm == "native" or not bad,
                    f"{p.entry} delivery failed {arm} {event}",
                )
            offset += len(historical)
    return offset


def timings(p, diag, cfg, control, cpu, seed):
    prior = os.sched_getaffinity(0)
    rng = np.random.default_rng(seed + cpu + 2)
    modes = {"previous": "keep", "current": "full", "dual": "dual", "native": "native"}
    labels = list(modes) + list(diag)
    if not p.woven:
        for prefix in ("switch", "miss"):
            for role in ("previous", "current"):
                key = prefix + "_" + role
                modes[key] = modes[role]
                labels.append(key)
    batch = cfg["batch"] if p.n in cfg["widths"] else cfg["large_batch"]

    def call(fn, n, reps=1, alternate=False):
        return p.timer(fn, p.ptr, p.old, n, reps, int(alternate))

    rows = []
    try:
        os.sched_setaffinity(0, {cpu})
        for rnd in range(-1, cfg["rounds"]):
            for pos, key in enumerate(rng.permutation(labels)):
                if key in diag:
                    lib, fn = diag[key]
                else:
                    mode = modes[key]
                    fn = p.run[False, mode]
                reps = cfg["warmup"] if rnd < 0 else batch
                if key.startswith("miss_"):
                    samples = []
                    for _ in range(reps):
                        # If the target was present, at most three of seven
                        # distinct other keys could hit. Four FIFO insertions
                        # suffice to evict even the newest target.
                        for width in control["evict"]:
                            call(fn, width)
                        samples.append(call(fn, p.n))
                    ns = sum(samples) / reps
                else:
                    if not p.woven and key not in ("dual", "native"):
                        # Prime the target even if the preceding trial evicted it.
                        if key.startswith("switch_"):
                            call(fn, control["alternating"])
                        call(fn, p.n)
                    ns = call(fn, p.n, reps, key.startswith("switch_"))
                status = lib.atft_last_status() if key in diag else p.status(mode)
                require(
                    ns > 0 and p.exact(p.slots) and status == 0,
                    f"{p.entry} bad timing result {p.n} {key} {status}",
                )
                if rnd >= 0:
                    rows.append(
                        dict(
                            entry=p.entry,
                            n=p.n,
                            cpu=cpu,
                            round=rnd,
                            position=pos,
                            arm=key,
                            ns=ns,
                        )
                    )
    finally:
        os.sched_setaffinity(0, prior)
    return rows


def experiment(old, new, out, plans):
    import yaml

    cfg = auto.settings(HERE / "system.yaml")[0]["study"]
    control = yaml.safe_load((HERE / "refine.yaml").read_text())
    require(control["alternating"] == 4, "system_ref.c uses width four")
    require(
        len(set(control["evict"])) >= 7
        and set(control["evict"]).isdisjoint(cfg["widths"] + cfg["scaling"]),
        "controls cannot guarantee FIFO eviction",
    )
    historical = json.loads((OLD / "plans.json").read_text())
    require(set(plans) == set(historical), "coverage drift")
    source = gzip.decompress((OLD / "traces.gz").read_bytes())
    log, offset = bytearray(), 0
    with (OLD / "measurements.csv").open() as f:
        inputs = list(csv.DictReader(f))
    times = []
    checks = []
    for ref, meta in jobs(old):
        name = meta["entry"]
        plan = plans[name]
        p, prev, diag = pair(ref, new / name, meta, plan["backend"] == "exact")
        for r in inputs:
            if r["entry"] != name:
                continue
            n, seed, count = map(int, (r["n"], r["seed"], r["trials"]))
            sizes = p.dimensions(n)
            require(sizes == prev.dimensions(n), "changed extent")
            if not sizes:
                require(r["state"] == "extent rejected", "new rejection")
                checks.append(
                    dict(entry=name, n=n, state=r["state"], workspace=0, trials=0)
                )
                continue
            require(
                list(sizes.values()) == list(map(int, r["lengths"].split())),
                "length drift",
            )
            if not p.woven:
                for width in control["evict"] + [control["alternating"]]:
                    a = p.dimensions(width)
                    require(
                        a
                        and a == prev.dimensions(width)
                        and all(a[i] <= sizes[i] for i in sizes),
                        "unsafe timing control",
                    )
            p.setup(n, sizes, seed)
            require(not any(p.clean.values()), "clean alarm")
            scratch = plan.get("workspace_slots", meta["backup"])
            checks.append(
                dict(
                    entry=name,
                    n=n,
                    state="ok",
                    workspace=sum(p.length[i] for i in scratch),
                    trials=count,
                )
            )
            offset = replay(p, source, offset, historical[name]["arms"], count, log)
            print("paired", name, n, count, flush=True)
            for cpu in cfg["cpus"]:
                times.extend(timings(p, diag, cfg, control, cpu, seed))
    require(offset == len(source), "traces not exhausted")
    save(out / "measurements.csv", checks)
    save(out / "timing.csv", times)
    (out / "outcomes.gz").write_bytes(gzip.compress(log, mtime=0))
    (out / "plans.json").write_text(json.dumps(plans, indent=2) + "\n")


def freeze(old, out, build):
    import verify_refine as review

    dense = {
        p["entry"]: (folder / "expressions.txt").read_text()
        for folder, p in jobs(old)
        if p["projection"]
    }
    (out / "expressions.json").write_text(json.dumps(dense, indent=2) + "\n")
    for name, table in review.derive(out).items():
        (out / name).write_text(table)
    metadata = dict(
        files=review.sources(),
        binaries={
            s: digest(build / s) for s in ("libAdaptiveFTPass.so", "libatft_rt.a")
        },
        results={file.name: digest(file) for file in sorted(out.iterdir())},
    )
    (out / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    review.verify(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    parser.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    args = parser.parse_args()
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    out = args.out.resolve()
    build = args.adaptive_build.resolve()
    require(not out.exists(), "use a fresh results directory")
    out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory(
        dir=out.parent
    ) as target:
        work = Path(tmp).resolve()
        old, new, report = work / "v3", work / "current", Path(target) / "results"
        new.mkdir()
        report.mkdir()
        baseline(work, old, args.upstream.resolve(), build)
        plans = candidates(old, new, build)
        experiment(old, new, report, plans)
        freeze(old, report, build)
        report.rename(out)


if __name__ == "__main__":
    main()
