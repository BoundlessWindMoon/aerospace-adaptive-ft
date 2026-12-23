"""Re-analyse the full frozen cohort. Measure all previously rejected entries that pass."""

import argparse
import csv
import ctypes as ct
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import yaml
import numpy as np
import auto
from auto import ROOT, HERE, front, Unsupported
from exercise import Program, require, invoke
from schedule import select, schedule
from prune_study import named_ir
from study import save


def arithmetic(p, foot, build, cfg, seed):
    folder = p.d
    count = int(
        subprocess.check_output(
            [foot, "adaptive.ll", p.name, "--probe", "arith.ll"], cwd=folder
        )
    )
    if not count:
        return []
    run = lambda *args: subprocess.run(args, cwd=folder, check=True)
    flags = ["clang-15", "-O3", "-ffp-contract=off", "-fPIC"]
    run(*flags, "-c", "arith.ll", "-o", "arith.o")
    run("llvm-objcopy-15", "--redefine-sym", p.name + "=atft_body", "arith.o")
    (folder / "arithmetic.map").write_text(
        (folder / "trial.map").read_text().replace("local:", "arithmetic_count; local:")
    )
    run(
        *flags,
        "-shared",
        "-I",
        ROOT / "include",
        "-I",
        folder,
        "-DTRIAL",
        HERE / "fallback.c",
        "arith.o",
        "extent.o",
        "replay.o",
        build / "libatft_rt.a",
        "-lm",
        "-Wl,-z,defs,--version-script=arithmetic.map",
        "-o",
        "arith.so"
    )
    lib, fn = invoke(folder / "arith.so", p.name, p.sig)
    lib.arm.argtypes = p.fi.arm.argtypes
    lib.arm.restype = None
    lib.arithmetic_count.restype = ct.c_size_t
    select(lib, "local")
    p.reset()
    lib.arm(-1, 0, 0, 0)
    fn(*p.args)
    clean_status = lib.atft_last_status()
    require(p.exact(), "incorrect arithmetic control")
    live = lib.arithmetic_count()
    if not live:
        return []
    rng = np.random.default_rng(seed)
    rows = []
    with np.errstate(all="ignore"):
        for i in range(cfg["arithmetic_trials"]):
            word, bit = int(rng.integers(live)), int(rng.integers(64))
            row = dict(
                entry=p.name,
                n=p.n,
                event=i,
                site=word,
                bit=bit,
                dynamic=live,
                clean=clean_status,
            )
            for arm in ("local", "checked"):
                select(lib, arm)
                p.reset()
                lib.arm(2, 0, word, bit)
                fn(*p.args)
                code = lib.atft_last_status()
                require(
                    code in (0, 1) and lib.hit_count() == 1 and (not code or p.exact()),
                    "arithmetic probe missed or failed recovery",
                )
                row[arm] = code + 2 * int(p.bad())
            rows.append(row)
    return rows


def digest(f):
    return sha256(f.read_bytes()).hexdigest()


def experiment(tmp, out, build, upstream):
    config, policy = auto.settings(HERE / "fallback.yaml")
    cfg = config["study"]
    previous = ROOT / "results/transparent"
    with (previous / "cases.csv").open() as f:
        cases = list(csv.DictReader(f))
    upstream_files = yaml.safe_load(
        (ROOT / "tools/validation/protocol.yaml").read_text()
    )["external"]["sha256"]
    for name, sha in upstream_files.items():
        require(digest(upstream / name) == sha, "upstream changed")
    tools = front.build_tools(tmp)
    foot = auto.compile_footprint(tmp)
    sources = dict(
        polybench=named_ir(tmp),
        formula=ROOT / "results/validation/contracts.c",
        external=upstream / "r8lib.c",
    )
    rows = []
    plans = {}
    jobs = []
    for group, src in sources.items():
        d = tmp / group
        d.mkdir()
        ir, entries = front.normalize(src, d, tools)
        for r in cases:
            if group != r["cohort"]:
                continue
            n = r["entry"]
            row = dict(
                cohort=group,
                entry=n,
                original=r["backend"],
                backend=r["backend"],
                reason="",
            )
            rows.append(row)
            try:
                front.analyze(ir, entries, n, tools, policy)
            except Unsupported as reason:
                require(
                    r["backend"] == "reject" and str(reason) == r["reason"],
                    "original rejection drift " + n,
                )
                folder = d / n
                folder.mkdir()
                try:
                    info = auto.inspect(folder, ir, entries, n, foot, reason)
                except Unsupported as exc:
                    row["reason"] = str(exc)
                    print("reject", n, exc, flush=True)
                    continue
                plans[n] = auto.generate(
                    folder, info, config, policy, build, budgeted=True, trial=True
                )
                row["backend"] = "region" if info["adaptive"] else "dual"
                print("build", n, row["backend"], flush=True)
                jobs.append(Program(folder, info))
            else:
                require(r["backend"] != "reject", "original acceptance drift")
    save(out / "cases.csv", rows)
    clock = []
    trials = []
    arithmetic_rows = []
    schedules = []
    trace = bytearray()
    o = cfg["orbit"]
    tail = o["alpha"] / (
        2 * len(cfg["widths"]) * sum(len(p.info["modes"]) for p in jobs)
    )
    for index, p in enumerate(jobs):
        p.clock()
        for width, n in enumerate(cfg["widths"]):
            seed = cfg["seed"] + 100 * index + 10 * width
            p.setup(n, seed)
            cal, data = p.faults(cfg, "cal", seed + 1)
            trace += data
            chosen = []
            for cpu in cfg["cpus"]:
                cost, samples = p.costs(cfg, cpu, seed + cpu)
                clock.extend(samples)
                policy_set = {k: cal[k] for k in cost}
                actions, risk = schedule(cost, policy_set, o["rates"], o["cap"], tail)
                for rate, action in zip(o["rates"], actions):
                    chosen.append(
                        dict(
                            entry=p.name,
                            n=n,
                            cpu=cpu,
                            rate=rate,
                            action=action,
                            q=risk[action],
                            cost=cost[action],
                            fixed=cost["dual"],
                        )
                    )
            p.setup(n, seed + 2)
            held, data = p.faults(cfg, "held", seed + 3)
            trace += data
            for rec in chosen:
                select(p.clean, rec["action"])
                p.reset()
                p.run(*p.args)
                require(p.exact(), "dispatch output")
                schedules.append(rec)
            for totals in (cal, held):
                for mode, t in totals.items():
                    trials.append(dict(entry=p.name, width=n, mode=mode, **t))
            print("paired", p.name, n, [r["action"] for r in chosen], held, flush=True)
        if p.info["adaptive"]:
            arithmetic_rows.extend(arithmetic(p, foot, build, cfg, seed + 4))
    save(out / "events.csv", trials)
    save(out / "timing.csv", clock)
    save(out / "schedule.csv", schedules)
    save(out / "arithmetic.csv", arithmetic_rows)
    (out / "traces.gz").write_bytes(gzip.compress(trace, mtime=0))
    (out / "plans.json").write_text(json.dumps(plans, indent=2) + "\n")
    files = [
        HERE / x
        for x in (
            "auto.py",
            "Footprint.cpp",
            "fallback.c",
            "fallback.yaml",
            "schedule.py",
            "exercise.py",
            "fallback_study.py",
            "compile.py",
            "policy.yaml",
            "Boundary.cpp",
        )
    ]
    files.extend(
        [
            previous / "manifest.json",
            previous / "cases.csv",
            ROOT / "experiments/atft_core.py",
            ROOT / "tools/validation/protocol.yaml",
            ROOT / "results/validation/contracts.c",
        ]
    )
    meta = dict(
        files={str(x.relative_to(ROOT)): digest(x) for x in files},
        tail=tail,
        binaries={
            s: digest(build / s) for s in ["libAdaptiveFTPass.so", "libatft_rt.a"]
        },
        results={f.name: digest(f) for f in sorted(out.iterdir())},
    )
    (out / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    cli.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    args = cli.parse_args()
    for name in list(os.environ):
        if name.startswith("ATFT_"):
            del os.environ[name]
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        experiment(
            Path(tmp).resolve(),
            args.out.resolve(),
            args.adaptive_build.resolve(),
            args.upstream.resolve(),
        )
