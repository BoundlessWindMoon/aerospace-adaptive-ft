"""Adapters for dynamic IR faults and the trained spectral classifier."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import csv
import gzip
import os
import sys
from pathlib import Path
import numpy as np
from worker import EXP, ROOT, write, require


def instruction(cfg, out):
    import benchmark_harness as h

    spec = cfg["instruction"]
    os.environ["ATFT_BENCH_SUBSET"] = ",".join(spec["programs"])
    os.environ["ATFT_FI_SEED"] = str(cfg["seed"])
    os.environ["ATFT_RECORD_TRIALS"] = "1"
    h.apply_threshold_env(spec)
    print("Program subset", os.environ["ATFT_BENCH_SUBSET"], flush=True)
    ir = h.build_infrastructure()
    h.run_cmd(
        [
            h.CLANG,
            *h.CFLAGS,
            "-c",
            "experiments/eval_suite.c",
            *h.inc_flags(h.HARNESS_INCLUDE_DIRS),
            "-o",
            str(h.BUILD_DIR / "eval.o"),
        ]
    )
    flags = ["-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive", "-atft-dmr-generic"]
    modes = {
        "native": ("native", []),
        "dmr": ("approx-simd", ["-atft-dmr-generic"]),
        "abft": ("approx-simd", flags),
        "local": ("approx-simd", flags + ["-atft-region-compose", "-atft-region-shadow=snapshot"]),
        "exact_tmr": ("exact-tmr", []),
    }
    for a in spec["policies"]:
        mode, extra = modes[a]
        _, log = h.run_cmd(
            [
                h.OPT,
                f"-load-pass-plugin={h.PASS_POLICY_SO}",
                "-passes=adaptive-ft,verify",
                f"-atft-mode={mode}",
                *extra,
                "-S",
                str(ir),
                "-o",
                str(h.BUILD_DIR / f"{a}.ll"),
            ],
            want_stderr=True,
        )
        (out / f"{a}.log").write_text(log)

    def campaign(job):
        a, cat = job
        tag = a + "_" + cat
        mod = h.BUILD_DIR / (tag + ".ll")
        binary = h.BUILD_DIR / tag
        _, log = h.run_cmd(
            [
                h.OPT,
                f"-load-pass-plugin={h.PASS_FI_SO}",
                "-passes=standalone-fi,verify",
                f"-fi-target-type={cat}",
                "-S",
                str(h.BUILD_DIR / f"{a}.ll"),
                "-o",
                str(mod),
            ],
            want_stderr=True,
        )
        (out / (tag + ".log")).write_text(log)
        h.run_cmd(
            [
                h.CLANG,
                *h.CFLAGS,
                str(h.BUILD_DIR / "eval.o"),
                str(mod),
                str(h.LIB_ATFT_RT),
                str(h.LIB_HARNESS_RT),
                "-lm",
                "-o",
                str(binary),
            ]
        )
        env = os.environ.copy()
        if a in ("abft", "local"):
            env.update(ATFT_ABFT="1", ATFT_ABFT_REPAIR="0")
        raw = h.run_cmd(
            [str(binary), "--fi-one", a, str(h.GOLDEN_DIR), str(spec["trials"])],
            env=env,
            timeout_s=cfg["runtime"]["timeout_s"],
        )
        totals = {}
        counts = {t: Counter() for t in spec["programs"]}
        with gzip.open(out / (tag + ".csv.gz"), "wt", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["program", "trial", "step", "bit_draw", "outcome"])
            for line in raw.splitlines():
                parts = line.split(",")
                if parts[0] == "TRIAL":
                    counts[parts[1]][parts[5]] += 1
                    w.writerow(parts[1:])
                if parts[0] == "FI5_CSV":
                    totals[parts[2]] = tuple(map(int, parts[3:5]))
        require(set(totals) == set(counts), f"Missing programs {tag}: {set(counts)-set(totals)}")
        rows = []
        for t, v in counts.items():
            dyn, n = totals[t]
            require(
                n == sum(v.values()) == (spec["trials"] if dyn else 0),
                f"Incomplete injection {tag} {t}",
            )
            rows.append(
                dict(
                    program=t,
                    policy=a,
                    category=cat,
                    dynamic_sites=dyn,
                    trials=n,
                    **{o: v[o] for o in ["masked", "benign", "recovered", "sdc", "due"]},
                )
            )
        print(tag, sum(r["trials"] for r in rows), "trials", flush=True)
        return rows

    with ThreadPoolExecutor(cfg["runtime"]["workers"]) as pool:
        jobs = [(a, c) for a in spec["policies"] for c in spec["categories"]]
        rows = [r for block in pool.map(campaign, jobs) for r in block]
    write(out / "summary.csv", rows)


def spectral(cfg, out):
    sys.path.insert(0, str(EXP / "decision_guard"))
    import engine
    import run as dg

    spec = cfg["spectral"]
    rt = cfg["runtime"]
    engine.build()
    model = dict(np.load(ROOT / spec["weights"], allow_pickle=False))
    dataset = dg.samples()
    collected = {}
    records = []
    for split in ("cal", "held"):
        x, truth = dataset[split]
        n = spec["samples_per_split"]
        ix = np.arange(len(x))
        if n != "all":
            require(n <= len(x), "spectral sample exceeds split")
            ix = np.random.default_rng(cfg["seed"]).choice(len(x), n, replace=False)
        collected[split] = (x[ix], truth[ix], ix)
    with ProcessPoolExecutor(rt["workers"]) as pool:
        jobs = [
            (model, s, block, list(engine.SITES).index(site))
            for s, (x, _, _) in collected.items()
            for site in spec["sites"]
            for block in np.array_split(x, min(len(x), 4 * rt["workers"]))
        ]
        totals = {}
        for s, j, v in pool.map(engine._audit, jobs):
            site = list(engine.SITES)[j]
            totals[s, site] = totals.get((s, site), 0) + v
    for (s, site), counts in totals.items():
        for a, v in zip(engine.POLICIES, counts):
            records.append(dict(split=s, site=site, policy=a, **dict(zip(engine.COUNTS, v))))
    write(out / "faults.csv", records)
    os.sched_setaffinity(0, {rt["cpu"]})
    impl = engine.Engine(model)
    timing = []
    try:
        for s, (x, truth, ix) in collected.items():
            labels, rows = dg.validate(impl, model, x, truth)
            write(out / (s + ".csv"), [dict(r, sample_index=i) for i, r in zip(ix, rows)])
            timing.extend(
                dg.measure(
                    impl,
                    s,
                    x,
                    labels,
                    dg.constant(len(x)),
                    cfg["seed"],
                    rt["rounds"],
                    reps=max(1, rt["batch"] // len(x)),
                    warmup=rt["warmup"],
                )
            )
    finally:
        impl.close()
    write(out / "timing.csv", timing)
