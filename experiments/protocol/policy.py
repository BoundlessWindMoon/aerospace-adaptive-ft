"""Shared semantics for fresh runs and offline audits. No compiler imports."""

from functools import lru_cache
import math
import numpy as np
from scipy.stats import beta, binom
import atft_core
from protocol.config import SITES, require

ABI = ("native", "repeat", "dmr", "local", "gen", "hybrid", "legacy", "projected", "task", "abft")
FIELDS = ("raw_bad", "bad", "retry", "third", "changed", "numeric", "margin", "vote")
BASE = ("native", "repeat", "dmr", "abft", "local", "legacy")
MENUS = dict(
    binary=BASE[:2],
    original=BASE,
    numeric=BASE + ("gen", "hybrid"),
    projection=BASE + ("gen", "hybrid", "projected"),
    joint=ABI,
    fixed=ABI,
)
IDS = {"2mm": [0, 2], "3mm": [0, 1, 2], "cnn": [1, 2, 3, 4]}


def events(cfg, job, split, count, offset=0, inject=True):
    # Same stream for every policy and lowering. Shapes and splits have
    # distinct streams. Comparisons within a stream are always paired.
    t = job["task"]
    rng = np.random.default_rng(
        np.random.SeedSequence(
            [
                cfg["seed"],
                list(IDS).index(t),
                job["width"],
                int(split == "held"),
                int(inject),
                offset,
            ]
        )
    )
    a, b = cfg["region"][split]
    e = np.zeros((count, 4), np.int32)
    e[:, 0] = rng.integers(a, b, size=count)
    e[:, 1] = -1
    if inject:
        sites = [IDS[t][SITES[t].index(s)] for s in job["sites"]]
        e[:, 1] = rng.choice(sites, count)
        length = np.array([0, 2304, 2048, 10, 2048])[e[:, 1]] if t == "cnn" else job["width"] ** 2
        e[:, 2] = rng.integers(length, size=count)
        e[:, 3] = rng.integers(np.where(e[:, 1] == 4, 1, 64))
    return e


@lru_cache(None)
def upper(k, n, tail):
    return 1.0 if k >= n else float(beta.isf(tail, k + 1, n - k))


def faults(cfg, job, split, ev, stats):
    t = job["task"]
    tail = (1 - cfg["statistics"]["confidence"]) / cfg["statistics"]["tests"]
    rows = []
    for site in ["all", *job["sites"]]:
        mask = np.ones(len(ev), bool) if site == "all" else ev[:, 1] == IDS[t][SITES[t].index(site)]
        for a, v in zip(job["policies"], stats):
            data = v[mask]
            counters = dict(zip(FIELDS, map(int, data.sum(axis=0))))
            n = len(data)
            limit = upper(counters["bad"], n, tail)
            forecast = upper(int(binom.isf(tail, n, limit)), n, tail) if n else 1.0
            rows.append(
                dict(
                    case=job["id"],
                    split=split,
                    site=site,
                    policy=a,
                    n=n,
                    **counters,
                    harmless_retry=int(np.sum((data[:, 2] > 0) & (data[:, 0] == 0))),
                    upper=limit,
                    forecast=forecast,
                )
            )
    return rows


def bounds(rows, mode, reserve):
    name = "forecast" if reserve else "upper"
    result = {}
    for r in rows:
        if (r["site"] == "all") == (mode == "pooled"):
            result[r["policy"]] = max(float(r[name]), result.get(r["policy"], 0.0))
    return result


def schedules(cfg, job, cost, cal, source):
    """Uses calibration rows only. Infeasibility is a reportable result."""
    require(all(row["split"] == "cal" for row in cal), "held rows reached calibration")
    o = cfg["orbit"]
    result = []
    for trace in o["traces"]:
        data, dt = atft_core.load_continuous_lambda(
            trace,
            source=source,
            **{k: o[k] for k in ("quiet_rate", "peak_rate", "field_threshold", "shell_max")},
        )
        require(
            dt > 0 and all(b[0] - a[0] == dt for a, b in zip(data, data[1:])), "irregular trace"
        )
        base = np.array([r for t, r in data])
        for mode in o["calibration"]:
            q = bounds(cal, mode, o["reserve"])
            for menu in o["menus"]:
                actions = [a for a in job["policies"] if a in MENUS[menu]]
                curve = atft_core.protection_curve(
                    {a: cost[a] for a in actions}, {a: q[a] for a in actions}
                )
                for scale in o["scales"]:
                    rates = base * scale
                    for cap in o["caps"]:
                        target = rates if menu != "fixed" else np.array([max(rates)])
                        missing = int(sum(rates * min(q[a] for a in actions) > cap))
                        header = dict(
                            case=job["id"],
                            trace=trace,
                            calibration=mode,
                            menu=menu,
                            scale=scale,
                            cap=cap,
                            slots=len(base),
                            infeasible_slots=missing,
                        )
                        if missing:
                            result.append((header, None, rates))
                            continue
                        picked = atft_core.adaptive_plan(curve, target, cap)
                        plan = np.array([ABI.index(a) for a in picked], np.int32)
                        if menu == "fixed":
                            plan = np.repeat(plan, len(rates))
                        require(
                            all(q[ABI[i]] * l <= cap for i, l in zip(plan, rates)),
                            "cap violated in calibration",
                        )
                        result.append((header, plan, rates))
    return result


def profile(cfg, job, schedule, cost, held):
    header, plan, rates = schedule
    meta = dict(
        **header, mix="", predicted_ns="", held_upper_peak="", held_over="", held_point_over=""
    )
    if plan is None:
        return meta
    mode = header["calibration"]
    risk = bounds(held, mode, False)
    point = bounds(
        [{**r, "upper": int(r["bad"]) / int(r["n"]) if int(r["n"]) else 1.0} for r in held],
        mode,
        False,
    )
    peak = rates * np.array([risk[ABI[i]] for i in plan])
    observed = rates * np.array([point[ABI[i]] for i in plan])
    meta.update(
        mix=" ".join(f"{a}={int((plan==i).sum())}" for i, a in enumerate(ABI) if i in plan),
        predicted_ns=float(np.mean([cost[ABI[i]] for i in plan])),
        held_upper_peak=float(max(peak)),
        held_over=int(sum(peak > header["cap"])),
        held_point_over=int(sum(observed > header["cap"])),
    )
    return meta
