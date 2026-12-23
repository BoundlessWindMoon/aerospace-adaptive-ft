"""End-to-end validation, normal-path timings and frozen SAMPEX replay."""
import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import numpy as np

from engine import Engine, SITES, POLICIES, build, save, audit, buf
from train import BUILD, REF, ROOT, H, K, samples, infer
sys.path.insert(0, str(ROOT / "experiments"))
from atft_core import adaptive_plan, load_continuous_lambda, protection_curve

CAP = 1e-4
REPS = 3


def validate(engine, m, x, truth):
    """Independently check which coordinates can change the observed argmax.

    A linear pairwise difference attains its minimum at either endpoint. Use
    both endpoints and NumPy argmax directly, without the C pairwise bound.
    """
    z, h, y = infer(m, x)
    labels = y.argmax(1)
    wt = m['w'].astype(np.int32).T
    rows = []
    for i, sample in enumerate(x):
        best, pre, act, score, mark, cheap = engine.observe(sample)
        assert best == labels[i]
        assert np.array_equal(pre, z[i]) and np.array_equal(act, h[i])
        assert np.array_equal(score, y[i])
        critical = np.zeros(H, bool)
        for endpoint in (0, 255):
            alt = score + (endpoint - h[i, :, None]) * wt
            critical |= alt.argmax(1) != best
        assert np.array_equal(critical, mark) and not (cheap and mark.any())
        rows.append(dict(pixel=i, true_class=truth[i]+1, pred_class=best+1,
                         skipped=cheap, needed=int(mark.sum())))
    return labels, rows


def measure(engine, name, x, labels, plans, seed, rounds, reps=REPS, warmup=2):
    rng = np.random.default_rng(seed)
    array = np.empty(len(x), dtype=np.uint8)
    params = {}
    for key, codes in plans.items():
        assert codes.shape == (len(x),) and codes.dtype == np.uint8 and codes.max() < len(POLICIES)
        params[key] = (engine.ptr, buf(x), buf(codes), len(x), reps, buf(array))
    batch = engine.lib.dg_batch
    rows = []
    for iteration in range(-warmup, rounds):
        for key in rng.permutation(list(plans)):
            args = params[key]
            t = perf_counter_ns()
            batch(*args)
            elapsed = perf_counter_ns() - t
            if not np.array_equal(array, labels):
                raise AssertionError(f"clean label mismatch: {key}")
            if iteration >= 0:
                rows.append(dict(split=name, round=iteration, policy=key, ns=elapsed/(len(x)*reps)))
    return rows


def constant(n):
    return {key: np.full(n, i, np.uint8) for i, key in enumerate(POLICIES)}


def costs(rows):
    return {key: median(r["ns"] for r in rows if r["policy"] == key) for key in POLICIES}


def comparison(rows, a, b):
    def series(key):
        return {r["round"]: float(r["ns"]) for r in rows if r["policy"] == key}
    x, y = series(a), series(b)
    assert len(x) and x.keys() == y.keys()
    savings = [1-x[t]/y[t] for t in x]
    return dict(split=rows[0]["split"], method=a, baseline=b, paired=median(savings),
                wins=sum(v > 0 for v in savings), rounds=len(savings),
                p25=np.percentile(savings,25), p75=np.percentile(savings,75))


def risks(rows, split, mode):
    # No device prior: compare the worst location with two explicit mixtures.
    out = {}
    for k in POLICIES:
        rr = [r for r in rows if r["split"] == split and r["policy"] == k]
        assert {r["site"] for r in rr} == set(SITES)
        q = [int(r["wrong"])/int(r["events"]) for r in rr]
        out[k] = {"worst": max(q), "equal_sites": sum(q)/len(q),
                  "equal_bits": sum(int(r["wrong"]) for r in rr)/sum(int(r["events"]) for r in rr)}[mode]
    return out


def schedule(faults, costs):
    rates = [t[1] for t in load_continuous_lambda("sampex")[0]]
    plans, rows = {}, []
    for mode in ("guaranteed", "worst", "equal_sites", "equal_bits"):
        # The guaranteed menu budgets one possible wrong result per unverified
        # event. Protected kernels rely on the single-site proof, not sampling.
        if mode == "guaranteed":
            q = held = {k:float(k in ("native", "head")) for k in POLICIES}
        else:
            q = risks(faults, "cal", mode)
            held = risks(faults, "held", mode)
        if mode in ("guaranteed", "worst"):
            plans[mode] = {}
        for label, menu in (("fixed", POLICIES), ("two", ("native", "repeat")),
                            ("with_layer", ("native", "layer", "repeat")),
                            ("with_adaptive", ("native", "adaptive", "repeat")),
                            ("all", POLICIES)):
            curve = protection_curve({k:costs[k] for k in menu}, {k:q[k] for k in menu})
            actions = adaptive_plan(curve, [max(rates)]*len(rates) if label == "fixed" else rates, CAP)
            if mode in plans:
                plans[mode][label] = np.array([POLICIES.index(k) for k in actions],np.uint8)
            h = [rate*held[a] for rate,a in zip(rates,actions)]
            rows.append(dict(mixture=mode, plan=label, **{a:actions.count(a) for a in POLICIES},
                             cal_peak=max(rate*q[a] for rate,a in zip(rates, actions)),
                             held_peak=max(h), held_over=sum(v>CAP for v in h),
                             cal_ns=sum(costs[k] for k in actions)/len(rates)))
    return plans, rows

def run():
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, default=REF/"weights.npz")
    p.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--rounds", type=int, default=21)
    p.add_argument("--reuse-audit", action="store_true",
                   help="Reuse the frozen counts only with matching weights and code")
    args = p.parse_args()
    if not 1 <= args.workers <= 64 or args.rounds < 1:
        p.error("Expected 1..64 workers and positive round count")
    marker = build()
    data = samples()
    model = dict(np.load(args.model,allow_pickle=False))
    cpu = args.cpu
    report = BUILD/"report"
    report.mkdir(exist_ok=True)
    digest = hashlib.sha256()
    for k in sorted(model):
        digest.update(model[k].tobytes())
    for source in ("model.cc", "model.h", "guard.cc", "train.py", "engine.py"):
        digest.update((Path(__file__).parent/source).read_bytes())
    digest.update((ROOT/"passes/AdaptiveFTPass.cpp").read_bytes())
    fingerprint = digest.hexdigest()
    if args.reuse_audit:
        if json.loads((REF/"run.json").read_text())["audit_inputs"] != fingerprint:
            raise ValueError("Recompute the exhaustive audit after changing the model or harness")
        with (REF/"faults.csv").open() as f:
            faults = list(csv.DictReader(f))
    else:
        print("Running all bit flips on both splits", flush=True)
        faults = audit(model, data, args.workers)
    save(report/"faults.csv", faults)
    os.sched_setaffinity(0, {cpu})
    engine = Engine(model)
    summary = dict(audit_inputs=fingerprint, llvm=marker, cpu=cpu, rounds=args.rounds, reps=REPS,
                   compiler=subprocess.check_output(["clang++-15","--version"],text=True).splitlines()[0],
                   platform=platform.platform(),
                   processor=next(l.split(":")[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                                  if l.startswith("model name")))
    timings, pairs = [], []
    for part in ("cal", "held"):
        x, truth = data[part]
        labels, items = validate(engine, model, x, truth)
        save(report/f"{part}.csv",items)
        summary[part] = dict(n=len(items), correct=int((labels==truth).sum()),
                             skipped=sum(r["skipped"] for r in items),
                             no_suspects=sum(r["needed"]==0 for r in items),
                             mean_suspects=sum(r["needed"] for r in items)/len(items))
        r = measure(engine,part,x,labels,constant(len(x)),2026+(part=="held"),args.rounds)
        timings.extend(r)
        print(part, summary[part], costs(r), flush=True)
        for a, b in (("adaptive","layer"), ("adaptive","repeat"), ("adaptive","select"),
                     ("adaptive","native"), ("layer","native"), ("select","native")):
            pairs.append(comparison(r,a,b))
        if part == "cal":
            plans, scenarios = schedule(faults, costs(r))
            save(report/"schedules.csv",scenarios)
        else:
            for assumption, menus in plans.items():
                n = len(next(iter(menus.values())))
                samples_ix = np.arange(n) % len(x)
                r = measure(engine,assumption,x[samples_ix],labels[samples_ix],menus,3031,
                            args.rounds, reps=1)
                timings.extend(r)
                for a,b in (("with_adaptive","two"), ("with_adaptive","with_layer"),
                            ("with_adaptive","fixed"), ("all","fixed")):
                    pairs.append(comparison(r,a,b))
    engine.close()
    save(report/"times.csv",timings)
    save(report/"paired.csv",pairs)
    (report/"run.json").write_text(json.dumps(summary, indent=2)+"\n")
    print("Results in", report)


if __name__ == "__main__":
    run()
