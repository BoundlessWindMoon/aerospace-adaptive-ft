"""Offline comparisons of peak and integrated risk on the frozen classifier trace."""

from fractions import Fraction as F
from itertools import accumulate
from math import fsum, isclose

import numpy as np

from class_contract import ACTIONS, CAP, OUT, save
from atft_core import cumulative_plan

N, G, R = ACTIONS.values()
# An illustrative expected count, independent of the calibrated schedules.
EXAMPLE = 1


def budget_frontier(rates, seconds, cost, cal, exact=None):
    """For each count k, protect the k highest rates. This minimizes both
    peak and integrated risk among all two-action schedules of that cost.
    Held-out risks are evaluated in the same order, never used to select k.
    """
    if not len(rates) or seconds <= 0 or min(rates) < 0 or max(rates) <= 0:
        raise ValueError("Need a nonnegative trace with positive total exposure")
    if not (0 < cost[N] < cost[R] and 0 <= cal[R] < cal[N] <= 1):
        raise ValueError("The two-action bound requires a cheaper, riskier single execution")
    ordered = sorted((F(str(x)) for x in rates), reverse=True)
    prefix = list(accumulate(ordered, initial=F(0)))
    n, total = len(rates), prefix[-1]
    dt = F(str(seconds))
    # Build timing schedules before there is any held-out evidence.
    risks = {"cal": cal}
    if exact is not None:
        risks["held"] = exact
    pairs = {key: (F(str(q[N])), F(str(q[R]))) for key, q in risks.items()}
    rows = []
    for k, mass in enumerate(prefix):
        lower = ordered[k] if k < n else 0
        upper = ordered[0] if k else 0
        price = ((n - k) * cost[N] + k * cost[R]) / n
        row = dict(repeat=k, exposure_share=float(mass / total), cal_us=price,
                   saving_vs_repeat=1 - price / cost[R])
        for key, (qn, qr) in pairs.items():
            # Match cheapest_feasible's float multiplication at inclusive caps.
            row[key + "_peak"] = max(float(qn) * float(lower), float(qr) * float(upper))
            row[key + "_expected"] = float(dt * ((total - mass) * qn + mass * qr))
        rows.append(row)
    return rows


def minimum_repeats(frontier, peak=None, expected=None):
    """A missing constraint is unrestricted. None means no feasible plan."""
    return next((r["repeat"] for r in frontier
                 if (peak is None or r["cal_peak"] <= peak)
                 and (expected is None or r["cal_expected"] <= expected)), None)


def timing_counts(frontier):
    """Calibration only. Ignore peak ties that cannot change a decision."""
    native_peak = frontier[0]["cal_peak"]
    points = dict(
        repeat=frontier[-1]["repeat"],
        strict=minimum_repeats(frontier, peak=frontier[-1]["cal_peak"]),
        original=minimum_repeats(frontier, peak=CAP),
        relaxed=next((r["repeat"] for r in frontier if r["cal_peak"] < native_peak), 0),
        cumulative=minimum_repeats(frontier, expected=EXAMPLE),
    )
    if None in points.values():
        raise ValueError(f"Cannot time infeasible calibration points: {points}")
    return points


class LoadOrderError(ValueError):
    """The two-action exposure comparison is inapplicable at these costs."""


def execution_frontier(frontier, cost, peak=CAP, expected=EXAMPLE):
    """Invert the same two-action frontier for uniform requests per wall second.

    A request is exposed only for its action's clean duration. The prefix
    order remains optimal while R has lower duration-weighted risk than N.
    For k>0 the old peak includes the R term. Scaling the maximum by tau_N
    and taking the max with tau_R's R term replaces that term exactly.
    """
    tn, tr = (float(cost[a]) * 1e-6 for a in (N, R))
    native, repeat = frontier[0], frontier[-1]
    en, er = tn * native["cal_expected"], tr * repeat["cal_expected"]
    if not (peak > 0 and expected > 0):
        raise ValueError("Budgets must be positive")
    if not (0 < tn < tr and 0 <= er < en):
        raise LoadOrderError("Check duration and duration-weighted risk ordering")
    rows = []
    for row in frontier:
        share = row["exposure_share"]
        k = row["repeat"]
        p = max(tn * row["cal_peak"], tr * repeat["cal_peak"] if k else 0)
        e = (1 - share) * en + share * er
        rows.append(dict(repeat=k, capacity_hz=1 / tr,
                         peak_per_hz=p, expected_per_hz=e,
                         peak_limit_hz=peak / p if p else float("inf"),
                         expected_limit_hz=expected / e if e else float("inf")))
    return rows


def execution_count(rows, hz, *constraints):
    """Only compare policies serving the same load within each slot."""
    if not 0 <= hz <= rows[0]["capacity_hz"]:
        raise ValueError("Offered load exceeds common serial capacity")
    return next((row["repeat"] for row in rows
                 if all(hz <= row[c + "_limit_hz"] for c in constraints)), None)


def load_round(frontier, trial, rep):
    row = dict(rep=rep, native_us=trial[N], repeat_us=trial[R],
               capacity_hz=None, peak_limit_hz=None, expected_limit_hz=None,
               peak_k=None, expected_k=None)
    try:
        curve = execution_frontier(frontier, trial)
    except LoadOrderError:
        return row
    base = curve[0]
    hz = base["capacity_hz"]
    row.update(capacity_hz=hz, peak_limit_hz=base["peak_limit_hz"],
               expected_limit_hz=base["expected_limit_hz"],
               peak_k=execution_count(curve, hz, "peak"),
               expected_k=execution_count(curve, hz, "expected"))
    return row


def execution_audit(frontier, cost, rounds):
    limits = execution_frontier(frontier, cost)
    save("load_frontier", limits)
    capacity = limits[0]["capacity_hz"]
    cases = [("one_per_minute", 1 / 60), ("one_per_second", 1),
             ("10k", 10000), ("20k", 20000), ("capacity", capacity)]
    rows = []
    for name, hz in cases:
        if hz > capacity:
            continue
        rows.append(dict(case=name, hz=hz, native_peak=hz * limits[0]["peak_per_hz"],
                         native_expected=hz * limits[0]["expected_per_hz"],
                         peak_k=execution_count(limits, hz, "peak"),
                         expected_k=execution_count(limits, hz, "expected"),
                         joint_k=execution_count(limits, hz, "peak", "expected")))
    save("load", rows)
    # Vary only the two measured durations, using their paired round IDs.
    sensitivity = [load_round(frontier, trial, i) for i, trial in enumerate(rounds, 1)]
    save("load_rounds", sensitivity)
    plot_load(limits)


def alignment(rates, schedule, risk, seconds):
    """All cyclic shifts preserve action counts and circular transition count."""
    v = np.asarray(rates)
    strong = np.asarray(schedule) == R
    assert set(schedule) <= {N, R}
    low, high = float(risk[N]), float(risk[R])
    exposure = v.sum()
    rows = []
    for offset in range(len(v)):
        mask = np.roll(strong, offset)
        intensity = v * np.where(mask, high, low)
        rows.append(dict(
            lag_steps=offset, exposure_share=float(v[mask].sum() / exposure),
            held_expected=float(intensity.sum() * seconds),
            held_peak=float(intensity.max()), held_over=int((intensity > CAP).sum()),
        ))
    # Each slot is protected exactly k times among the T rotations.
    assert isclose(fsum(r["exposure_share"] for r in rows), int(strong.sum()))
    expected = exposure * seconds * (low + (high - low) * strong.mean())
    assert isclose(fsum(r["held_expected"] for r in rows) / len(v), expected)
    return rows


def budget_audit(rates, seconds, cost, cal, exact, decisions, rounds):
    """Budget comparisons never change actions or measured timings."""
    n = len(rates)
    duration = seconds * n
    total = fsum(rates) * seconds
    peak_cap_integral = CAP * duration
    fixed = {a: [a] * n for a in cost}
    schedules = {key: [r[key] for r in decisions] for key in ("best_fixed", "schedule", "joint")}
    rows = []

    def record(name, plan, budget=None):
        if plan is None:
            raise ValueError(f"No feasible integral comparison for {name} at {budget}")
        values = [rate * cal[a] for rate, a in zip(rates, plan)]
        held = [rate * float(exact[a]) for rate, a in zip(rates, plan)]
        count = seconds * fsum(values)
        if budget is not None:
            assert count <= budget or isclose(count, budget, rel_tol=1e-12)
        rows.append(dict(
            plan=name, step_s=seconds, slots=n, count_budget=budget,
            **{a: plan.count(a) for a in cost},
            cal_us=fsum(cost[a] for a in plan) / n,
            cal_expected=count, cal_peak=max(values), cal_over=sum(x > CAP for x in values),
            held_expected=seconds * fsum(held), held_peak=max(held),
            held_over=sum(x > CAP for x in held),
        ))

    for name, plan in {**fixed, **schedules}.items():
        record(name, plan)

    def fixed_under(budget):
        feasible = [a for a in cost if total * cal[a] <= budget]
        return fixed[min(feasible, key=cost.get)] if feasible else None

    for tag, budget in (("integrated_cap", peak_cap_integral), ("one", EXAMPLE)):
        record(tag + "_fixed", fixed_under(budget), budget)
        for label, menu in (("two", (N, R)), ("joint", cost)):
            plan = cumulative_plan({a: cost[a] for a in menu}, {a: cal[a] for a in menu},
                                   rates, seconds, budget)
            record(tag + "_" + label, plan, budget)
    frontier = budget_frontier(rates, seconds, cost, cal, exact)
    for name, peak, count in (("schedule", CAP, None), ("one_two", None, EXAMPLE),
                              ("integrated_cap_two", None, peak_cap_integral)):
        actual = next(r for r in rows if r["plan"] == name)
        k = minimum_repeats(frontier, peak, count)
        assert k == actual[R]
        for field in ("cal_us", "cal_expected", "cal_peak", "held_expected", "held_peak"):
            assert isclose(frontier[k][field], actual[field]), (name, field)
    save("budget_frontier", frontier)
    execution_audit(frontier, cost, rounds)
    save("budget", rows)
    shifts = alignment(rates, schedules["schedule"], exact, seconds)
    assert isclose(shifts[0]["exposure_share"],
                   fsum(sorted(rates, reverse=True)[:schedules["schedule"].count(R)]) / fsum(rates))
    save("alignment", shifts)
    plot_alignment(rates, schedules["schedule"].count(R), shifts, seconds)
    plot_frontier(frontier)


def plot_load(limits):
    """Thresholds are inclusive, so a step rises just after its x value."""
    import matplotlib.pyplot as plt
    from matplotlib.ticker import StrMethodFormatter

    capacity = limits[0]["capacity_hz"]
    with plt.rc_context({"font.family": ["WenQuanYi Micro Hei", "DejaVu Sans"],
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#b5c5ce", "text.color": "#14344c"}):
        fig, ax = plt.subplots(figsize=(8.8, 3.9), layout="constrained")
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#d9e2e8", lw=.6)
        for metric, label, color, offset in (
            ("peak", "逐分钟限制错类速率 ≤ 10⁻⁴/s", "#096c78", -56),
            ("expected", "72 小时累计期望错类数 ≤ 1", "#b74523", 0),
        ):
            field = metric + "_limit_hz"
            points = {}
            for row in limits:
                points.setdefault(min(row[field], capacity), row["repeat"])
                if row[field] >= capacity:
                    break
            x = list(points)
            ax.step([0, *x], [0, *points.values()], where="pre", color=color, lw=2.2, label=label)
            if x[0] < capacity:
                ax.scatter(x[0], 0, color=color, s=20, zorder=4)
                ax.annotate(f"{x[0]:,.0f}", (x[0], 0), xytext=(offset, 16),
                            textcoords="offset points", color=color, ha="right",
                            arrowprops=dict(arrowstyle="-", color=color, lw=.8))
        ax.set(xlabel="每秒处理的图块数（单核，两档相同）", ylabel="需双执行的分钟数",
               xlim=(0, capacity * 1.015))
        ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.set_xticks([x for x in ax.get_xticks() if 0 <= x < .93 * capacity] + [capacity])
        ax.set_title("相同吞吐量下，负载多高才需要双执行？", loc="left", pad=12)
        ax.legend(loc="upper left", frameon=False)
        fig.savefig(OUT / "region_class_load.png", dpi=145)
        plt.close(fig)


def plot_alignment(rates, k, shifts, seconds):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    teal, rust = "#096c78", "#b74523"
    with plt.rc_context({"font.family": ["WenQuanYi Micro Hei", "DejaVu Sans"],
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#b5c5ce", "text.color": "#14344c"}):
        fig, (a, b) = plt.subplots(1, 2, figsize=(11, 3.9), layout="constrained")
        for axis in (a, b):
            axis.set_axisbelow(True)
            axis.grid(axis="y", color="#d9e2e8", lw=.6)
            axis.tick_params(length=0, pad=6)
        n = len(rates)
        share = np.r_[0., np.cumsum(sorted(rates, reverse=True))] / fsum(rates)
        x = np.arange(n + 1) / n
        a.plot(x, share, color=teal, lw=2, label="优先保护高风险时刻")
        a.plot(x, x, ls="--", color="#718496", label="循环平移的平均覆盖")
        a.scatter(k/n, share[k], color=rust, zorder=4)
        a.annotate(f"{k/n:.2%} 的时段覆盖 {share[k]:.2%} 的暴露",
                   (k/n, share[k]), xytext=(14, -6), textcoords="offset points", color=rust)
        a.set(xlim=(0, 1), ylim=(0, 1.04), xlabel="双执行时段占比", ylabel="覆盖的代理故障暴露占比")
        a.set_title("A   相同复算次数，时机能改变多少暴露？", loc="left", pad=12)
        a.xaxis.set_major_formatter(PercentFormatter(1, 0))
        a.yaxis.set_major_formatter(PercentFormatter(1, 0))
        a.legend(loc="lower right", frameon=False)
        lag = np.arange(-5, 6)
        over = [shifts[i % n]["held_over"] for i in lag]
        b.bar(lag, over, width=.68, color=[rust if abs(i) == 1 else teal for i in lag])
        for i, v in zip(lag, over):
            b.annotate(str(v), (i, v), xytext=(0, 4), textcoords="offset points", ha="center")
        b.set(xticks=lag, ylim=(0, max(over + [1])*1.18), ylabel="留出集模型越限点数",
              xlabel=f"日程偏移量（每步 {seconds:g} 秒，正值为推迟）")
        b.set_title(f"B   固定 {k} 次双执行，日程偏移的影响", loc="left", pad=12)
        fig.savefig(OUT / "region_class_alignment.png", dpi=140)
        plt.close(fig)


def plot_frontier(frontier):
    """Step curves against the cheapest feasible fixed member of {N, R}."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import PercentFormatter, NullLocator, ScalarFormatter

    teal, rust = "#096c78", "#b74523"
    with plt.rc_context({"font.family": ["WenQuanYi Micro Hei", "DejaVu Sans"],
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#b5c5ce", "text.color": "#14344c"}):
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.1), sharey=True, layout="constrained")
        for ax, metric, scale, label in zip(axes, ("peak", "expected"), (1e6, 1), (
                "逐时刻错类速率上限（10⁻⁶ / 秒）", "72 小时累计期望错类次数上限")):
            # For ties use the cheapest count at the boundary. At k=0
            # the optimal fixed action changes too, so savings drop to zero.
            field = "cal_" + metric
            values = {}
            for row in frontier:
                values.setdefault(row[field] * scale, row["saving_vs_repeat"] if row["repeat"] else 0)
            x = sorted(values)
            lower, upper = x[0], x[-1]
            start, end = (lower / 1.4, upper * 1.45) if metric == "peak" else (0, upper * 1.12)
            ax.set(xlim=(start, end), ylim=(-.02, .52), xlabel=label)
            ax.set_axisbelow(True)
            ax.grid(axis="y", color="#d9e2e8", lw=.6)
            ax.axvspan(start, lower, color="#e2e8ef")
            ax.axvspan(frontier[0]["held_" + metric] * scale, upper, color="#fae5ce")
            ax.step(x + [end], [values[v] for v in x] + [0], where="post", color=teal, lw=2)
            point = CAP if metric == "peak" else EXAMPLE
            k = minimum_repeats(frontier, **{metric: point})
            y = frontier[k]["saving_vs_repeat"] if k else 0
            ax.scatter(point * scale, y, color=rust, zorder=4)
            ax.annotate(f"{k} 次双执行 · {y:.2%}", (point * scale, y),
                        xytext=(-38 if metric == "peak" else 26, -25), textcoords="offset points",
                        ha="center", color=rust)
            ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
        axes[0].legend(handles=[
            Patch(facecolor="#e2e8ef", label="校准下两档均不可行"),
            Patch(facecolor="#fae5ce", label="单执行在留出集已达标，校准仍要求复算"),
        ], loc="lower left", bbox_to_anchor=(.10, .04), frameon=False, fontsize=9)
        axes[0].set_xscale("log")
        axes[0].set_xticks([5, 10, 20, 50, 100, 200, 300])
        axes[0].xaxis.set_major_formatter(ScalarFormatter())
        axes[0].xaxis.set_minor_locator(NullLocator())
        axes[0].set_ylabel("相对最便宜可行固定档的模型节时")
        axes[0].set_title("A   限制每个时刻的风险", loc="left", pad=10)
        axes[1].set_title("B   只限制全程累计风险", loc="left", pad=10)
        fig.savefig(OUT / "region_class_budget_frontier.png", dpi=140)
        plt.close(fig)
