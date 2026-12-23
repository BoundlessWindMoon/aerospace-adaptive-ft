"""Paired fault calibration, frozen orbit plans, and independent audit."""

import argparse
from collections import Counter
import csv
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
from time import perf_counter_ns

for env in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[env] = "1"
from build import build, BUILD, ROOT, HERE
import numpy as np
from scipy.stats import beta, binom
import class_contract as cc
import region_class as rc
import atft_core

TASKS = ("2mm", "3mm", "cnn")
ACTIONS = ("native", "repeat", "dmr", "local", "gen", "hybrid", "legacy", "projected", "task")
FIELDS = ("raw_bad", "bad", "retry", "third", "changed", "numeric", "margin", "vote")
SITES = ({0: "T", 2: "Y"}, {0: "E", 1: "F", 2: "Y"}, {1: "patch", 2: "conv", 3: "logit", 4: "relu"})
ABI_ACTIONS = ACTIONS + ("abft",)
OUT = ROOT / "results/closed_loop"
TESTS = 2 * (6 + 6 + 9)
SEED = 735617


def save(out, name, rows):
    with (out / (name + ".csv")).open("w", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def upper(k, n, tests=TESTS):
    return 1.0 if k == n else float(beta.ppf(1 - 0.05 / tests, k + 1, n - k))


def reserve(q, n, tests=TESTS):
    # Conservative forecast of a second audit's CP upper limit, conditional
    # on an unchanged event law. Reuse the same family size for prediction.
    worst = int(binom.ppf(1 - 0.05 / tests, n, q))
    return upper(worst, n, tests)


def draw(kind, width, part, n, seed, inject):
    rng = np.random.default_rng(seed)
    tiles = cc.SPLITS[part]
    e = np.zeros((n, 4), np.int32)
    e[:, 0] = rng.choice(tiles, n)
    e[:, 1] = rng.choice(list(SITES[kind]), n) if inject else -1
    if inject:
        sizes = np.array([0, 2304, 2048, 10, 2048])[e[:, 1]] if kind == 2 else width**2
        e[:, 2] = rng.integers(sizes, size=n)
        e[:, 3] = rng.integers(np.where(e[:, 1] == 4, 1, 64))
    return e


def ptr(a):
    if a is None:
        return None
    assert a.flags.c_contiguous and a.dtype in (np.int32, np.float64)
    return a.ctypes.data_as(ct.c_void_p)


class Bench:
    def __init__(self, kind, width, directory=BUILD, *, options=None):
        settings = options or {}
        self.kind, self.width = kind, width
        self.name, self.actions = TASKS[kind], ACTIONS[: 9 if kind == 2 else 6]
        self.actions = settings.get("policies", self.actions)
        alpha, beta0 = settings.get("alpha", 1.37), settings.get("beta", 0.91)
        if kind == 2:
            self.x, self.cw, self.fw = rc.data()
        else:
            self.cw = self.fw = None
            rng = np.random.default_rng(settings.get("seed", SEED) + kind)
            self.x = rng.uniform(-1, 1, (81, 5, width, width))
            if settings.get("distribution") == "positive":
                self.x = np.abs(self.x)
            elif settings.get("distribution") == "alternating":
                # Adjacent terms of the first contraction nearly cancel.
                self.x[:, 0, :, 1::2] = self.x[:, 0, :, : width - 1 : 2]
                self.x[:, 1, 1::2, :] = -self.x[:, 1, : width - 1 : 2, :] * (1 - 2**-16)
        self.words = 10 if kind == 2 else width**2
        self.gold = np.empty((len(self.x), self.words))
        self.fi_gold = np.empty_like(self.gold)
        self.clean, self.fi = [ct.CDLL(str(directory / (name + ".so"))) for name in ("clean", "fi")]
        for lib, ref in ((self.clean, self.gold), (self.fi, self.fi_gold)):
            if options:
                lib.parameters.argtypes = [ct.c_double] * 3
                lib.parameters.restype = None
                lib.parameters(alpha, beta0, settings["tolerance"])
            code = lib.setup(kind, width, len(self.x), *map(ptr, [self.x, self.cw, self.fw, ref]))
            if code:
                raise RuntimeError(f"reference mismatch {self.name} {code}")
        assert self.gold.tobytes() == self.fi_gold.tobytes() and np.isfinite(self.gold).all()
        if kind != 2:
            a, b, c, d, old = self.x.transpose(1, 0, 2, 3)
            oracle = ((alpha * a) @ b) @ c + beta0 * old if kind == 0 else (a @ b) @ (c @ d)
            np.testing.assert_allclose(
                self.gold, oracle.reshape(self.gold.shape), atol=1e-10, rtol=1e-10
            )

    def batch(self, lib, action, events, reports=None, raw=None):
        actions = (
            np.full(len(events), ABI_ACTIONS.index(action), np.int32)
            if isinstance(action, str)
            else action
        )
        assert len(actions) == len(events)
        res = lib.batch(len(events), *map(ptr, [actions, events, reports, raw]))
        if res:
            raise RuntimeError(f"batch failed {self.name} {lib._name} {action} at {res}")

    def verify(self):
        ev = np.zeros((81, 4), np.int32)
        ev[:, 0] = np.arange(81)
        ev[:, 1] = -1
        for lib in (self.clean, self.fi):
            for a in self.actions:
                raw = np.empty_like(self.gold)
                stats = np.empty((len(ev), len(FIELDS)), np.int32)
                self.batch(lib, a, ev, stats, raw)
                if raw.tobytes() != self.gold.tobytes() or stats[:, 1].sum():
                    raise ValueError((self.name, a, lib._name, np.max(np.abs(raw - self.gold))))
        return True

    def inject(self, part, size, seed, events=None):
        ev = draw(self.kind, self.width, part, size, seed, True) if events is None else events
        if ev.shape != (size, 4) or ev.dtype != np.int32:
            raise ValueError("Invalid event array")
        results = np.empty((len(self.actions), size, len(FIELDS)), np.int32)
        # Compare pre-recovery words bit for bit, including signed zeros and NaNs.
        for begin in range(0, size, 512):
            end = min(begin + 512, size)
            raw = np.empty((end - begin, self.words))
            for i, a in enumerate(self.actions):
                self.batch(self.fi, a, ev[begin:end], results[i, begin:end], raw)
                if i == 0:
                    ref = raw.copy()
                elif not np.array_equal(ref.view("u8"), raw.view("u8")):
                    index = np.where((ref.view("u8") != raw.view("u8")).any(axis=1))[0][0]
                    raise ValueError(
                        (self.name, a, ev[begin + index], ref[index, :4], raw[index, :4])
                    )
        return ev, results

    def time(self, part, plans, trials, seed, rows):
        size = len(next(iter(plans.values())))
        unique = {}
        aliases = {}
        for name, plan in plans.items():
            aliases[name] = unique.setdefault(plan.tobytes(), name)
        names = list(unique.values())
        rng = np.random.default_rng(seed)
        rng.shuffle(names)
        obs = {name: [] for name in plans}
        for r in range(-1, trials):
            ev = draw(self.kind, self.width, part, size, seed + r, False)
            times = {}
            for j, name in enumerate(names):
                start = perf_counter_ns()
                self.batch(self.clean, plans[name], ev)
                elapsed = perf_counter_ns() - start
                times[name] = elapsed / size
                if r >= 0:
                    rows.append(
                        dict(
                            task=self.name,
                            split=part,
                            trial=r,
                            order=j,
                            plan=name,
                            length=size,
                            elapsed_ns=elapsed,
                        )
                    )
            if r >= 0:
                for name, rep in aliases.items():
                    obs[name].append(times[rep])
            names = names[1:] + names[:1]
        return {name: np.array(samples) for name, samples in obs.items()}, aliases


def freeze(cost, risk, rates, cap):
    """No access to held outcomes. Rebuild each baseline's own frontier."""

    def select(menu, series):
        menu = [a for a in cost if a in menu]
        curve = atft_core.protection_curve({a: cost[a] for a in menu}, {a: risk[a] for a in menu})
        return atft_core.adaptive_plan(curve, series, cap)

    pair = ("native", "repeat")
    old = pair + ("dmr", "local", "legacy")
    numeric = old + ("gen", "hybrid")
    chosen = select(cost, [max(rates)])[0]
    plans = {a: [a] * len(rates) for a in pair}
    plans.update(
        fixed=[chosen] * len(rates),
        binary=select(pair, rates),
        original=select(old, rates),
        numeric=select(numeric, rates),
        projection=select(numeric + ("projected",), rates),
        joint=select(cost, rates),
    )
    return {
        name: np.array([ACTIONS.index(a) for a in plan], np.int32) for name, plan in plans.items()
    }


def counts(b, e, stats, part, rows):
    for site in [-1, *SITES[b.kind]]:
        x = stats if site < 0 else stats[:, e[:, 1] == site]
        for a, vals in zip(b.actions, x):
            row = dict(
                task=b.name,
                split=part,
                site=SITES[b.kind].get(site, "all"),
                action=a,
                n=len(vals),
                **dict(zip(FIELDS, vals.sum(axis=0))),
            )
            rows.append(row)
    return {a: upper(int(vals[:, 1].sum()), len(vals)) for a, vals in zip(b.actions, stats)}


def relative(v, ref):
    return round(100 * float(np.median(1 - v / ref)), 4)


def study(args, out):
    rates, seconds = cc.orbit_trace()
    directory = BUILD / ("pilot" if args.pilot else "predicated" if args.predicated else "standard")
    source_seed = SEED if args.pilot else SEED + 10000
    rows = {s: [] for s in ("faults", "actions", "plans", "timing", "paired", "slots", "budgets")}
    for kind, name in enumerate(TASKS):
        if args.predicated and name != "cnn":
            continue
        print(name, "clean and paired checks", flush=True)
        b = Bench(kind, args.width, directory)
        b.verify()
        seed = source_seed + kind * 100
        cal, train = b.inject("cal", args.events, seed + 1)
        risk = counts(b, cal, train, "cal", rows["faults"])
        constants = {a: np.full(768, i, np.int32) for i, a in enumerate(b.actions)}
        latency, _ = b.time("cal", constants, args.trials, seed + 10, rows["timing"])
        cost = {a: float(np.median(t)) for a, t in latency.items()}
        # Freeze before generating even one validation injection.
        plans = freeze(cost, risk, rates, cc.CAP)
        forecast = {a: reserve(q, args.events) for a, q in risk.items()}
        if not args.pilot:
            guarded = freeze(cost, forecast, rates, cc.CAP)
            plans.update(
                {f"reserve_{p}": v for p, v in guarded.items() if p not in ("native", "repeat")}
            )
        sweeps = {}
        for cap in (cc.CAP / 10, cc.CAP / 3, cc.CAP, cc.CAP * 3):
            if min(risk.values()) * max(rates) <= cap:
                sweeps[cap] = freeze(cost, risk, rates, cap)
        for slot, rate in enumerate(rates):
            rows["slots"].append(
                dict(
                    task=name,
                    slot=slot,
                    rate=rate,
                    **{p: ACTIONS[v[slot]] for p, v in plans.items()},
                )
            )
        print(
            "frozen",
            Counter(ACTIONS[i] for i in plans.get("reserve_joint", plans["joint"])),
            flush=True,
        )
        held, test = b.inject("held", args.events, seed + 2)
        audit = counts(b, held, test, "held", rows["faults"])
        # Store per-event outcomes so every aggregate can be checked without rerunning FI.
        np.savez_compressed(
            out / (name + ".npz"),
            cal=cal,
            train=train.astype("u1"),
            held=held,
            test=test.astype("u1"),
            actions=b.actions,
            fields=FIELDS,
        )
        for i, a in enumerate(b.actions):
            ev = draw(kind, args.width, "held", len(cc.SPLITS["held"]), seed, False)
            ev[:, 0] = cc.SPLITS["held"]
            clean = np.empty((len(ev), len(FIELDS)), np.int32)
            b.batch(b.clean, a, ev, clean)
            rows["actions"].append(
                dict(
                    task=name,
                    action=a,
                    cal_ns=cost[a],
                    cal_ratio=cost[a] / cost["native"],
                    cal_upper=risk[a],
                    forecast=forecast[a],
                    held_upper=audit[a],
                    held_bad=int(test[i, :, 1].sum()),
                    clean_retry=int(clean[:, 2].sum()),
                    held_retry=int(test[i, :, 2].sum()),
                    held_third=int(test[i, :, 3].sum()),
                    held_extra_passes=float(test[i, :, 2:4].sum() / args.events),
                )
            )
        # Event-level attribution, including disagreements between two retry rules.
        for i, a in enumerate(b.actions):
            for j, c in enumerate(b.actions[:i]):
                for site in [-1, *SITES[kind]]:
                    mask = held[:, 1] == site if site >= 0 else np.ones(len(held), bool)
                    x, y = test[i, mask], test[j, mask]
                    rows["paired"].append(
                        dict(
                            task=name,
                            site=SITES[kind].get(site, "all"),
                            a=a,
                            b=c,
                            n=len(x),
                            only_a_bad=int((x[:, 1] > y[:, 1]).sum()),
                            only_b_bad=int((x[:, 1] < y[:, 1]).sum()),
                            only_a_retry=int((x[:, 2] > y[:, 2]).sum()),
                            only_b_retry=int((x[:, 2] < y[:, 2]).sum()),
                        )
                    )
        replay, alias = b.time("held", plans, args.trials, seed + 55, rows["timing"])
        rates_arr = np.asarray(rates)

        def summary(plan, cap):
            cal_peak = rates_arr * np.array([risk[ACTIONS[p]] for p in plan])
            held_peak = rates_arr * np.array([audit[ACTIONS[p]] for p in plan])
            observed = rates_arr * (test[:, :, 1].mean(axis=1)[plan])
            forecast_peak = rates_arr * np.array([forecast[ACTIONS[p]] for p in plan])
            switches = int(np.sum(plan[1:] != plan[:-1]))
            return dict(
                mix=" ".join(f"{a}={sum(plan==i)}" for i, a in enumerate(b.actions) if i in plan),
                switches=switches,
                predicted_ns=float(np.mean([cost[ACTIONS[p]] for p in plan])),
                cal_peak=max(cal_peak),
                cal_over=int(sum(cal_peak > cap)),
                forecast_peak=max(forecast_peak),
                held_point_over=int(sum(observed > cap)),
                held_peak=max(held_peak),
                held_over=int(sum(held_peak > cap)),
            )

        for p, plan in plans.items():
            v = replay[p]
            prefix = "reserve_" if p.startswith("reserve_") else ""
            row = dict(
                task=name,
                plan=p,
                measured_as=alias[p],
                **summary(plan, cc.CAP),
                held_ns=float(np.median(v)),
                vs_native=float(np.median(v / replay["native"])),
                **{
                    "saved_vs_" + q: relative(v, replay[prefix + q])
                    for q in ("fixed", "binary", "original", "numeric", "projection")
                },
            )
            rows["plans"].append(row)
            if p in ("joint", "reserve_joint"):
                print(row, flush=True)
        for cap, menus in sweeps.items():
            for p, plan in menus.items():
                rows["budgets"].append(dict(task=name, cap=cap, plan=p, **summary(plan, cap)))
    for name, values in rows.items():
        save(out, name, values)
    meta = dict(
        events_per_split=args.events,
        trials=args.trials,
        width=args.width,
        cpu=args.cpu,
        cap=cc.CAP,
        slots=len(rates),
        seconds_per_slot=seconds,
        tests=TESTS,
        seed=source_seed,
        pilot=args.pilot,
        predicated=args.predicated,
        platform=platform.platform(),
        numpy=np.__version__,
        python=sys.version,
        cpu_model=next(
            line.split(":")[1].strip()
            for line in Path("/proc/cpuinfo").read_text().splitlines()
            if "model name" in line
        ),
        hashes={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [
                directory / "checks.h",
                directory / "clean.so",
                directory / "fi.so",
                HERE / "driver.c",
                HERE / "build.py",
                HERE / "experiment.py",
                HERE / "Predicate.cpp",
            ]
        },
    )
    (out / "run.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--events", type=int, default=32768)
    p.add_argument("--trials", type=int, default=15)
    p.add_argument("--width", type=int, default=24)
    p.add_argument("--cpu", type=int, default=44)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--skip-build", action="store_true")
    p.add_argument(
        "--pilot", action="store_true", help="initial pilot settings and compiler pipeline"
    )
    p.add_argument(
        "--predicated", action="store_true", help="CNN private conditional-store ablation"
    )
    args = p.parse_args()
    if args.events < 4096 or not 1 <= args.width <= 64 or not 1 <= args.trials <= 40:
        p.error("require >=4096 events, 1..64 matrix width, 1..40 trials")
    cc.configure_runtime()
    if args.pilot and args.predicated:
        p.error("the pilot predates the conditional-store ablation")
    if not args.skip_build:
        build(pilot=args.pilot, predicated=args.predicated)
    if args.predicated and args.out == OUT:
        args.out = OUT / "predicated"
    if args.pilot and args.out == OUT:
        args.out = OUT / "pilot"
    os.sched_setaffinity(0, {args.cpu})
    args.out.mkdir(exist_ok=True, parents=True)
    study(args, args.out)
