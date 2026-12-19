"""Decision value of the existing classifier guard. Read-only on the frozen trial."""

import argparse
from bisect import bisect_left
from fractions import Fraction as F
from math import ceil
from statistics import median

from scipy.optimize import linprog

from class_contract import (
    ACTIONS,
    AUDIT_SITES,
    SITES,
    SPLITS,
    event_bits,
    CAP,
    LATE,
    OUT,
    conditional_rates,
    paired_costs,
    cutoffs,
    decisions,
    policies,
    read,
    save,
    orbit_trace,
)
from class_budget import budget_audit

N, G, R = ACTIONS.values()


def atlas(split):
    return conditional_rates(split, (N, G, R))


def mix(rates, p):
    return {a: x + p * (y - x) for a, (x, y) in rates.items()}


def endpoints(rates, cuts):
    # If risk increases with p, equality is feasible, so every cell is
    # (previous endpoint, endpoint], with zero handled separately.
    points = {F(0), F(1)}
    for x, y in rates.values():
        assert x <= y
        if x < y:
            points.update((b - x) / (y - x) for b in set(cuts) if x < b < y)
    return sorted(points)


def timing(split):
    reps = paired_costs(split, (N, G, R))
    costs = {a: median(t[a] for t in reps) for a in (N, G, R)}
    # G may be dominated by R. This is a valid outcome of calibration.
    if not costs[N] < costs[R] or costs[G] < costs[N]:
        raise ValueError("The clean cost model requires native <= guard and native < repeat")
    return costs, reps


def window(q, cuts, cost):
    assert q[R] == 0 and q[R] <= q[G] <= q[N]
    assert cost[N] <= min(cost[G], cost[R])
    # Exact comparison against a finite trace, including equality.
    costly = bisect_left(cuts, q[N])
    useful = costly - bisect_left(cuts, q[G])
    base = (len(cuts) - costly) * cost[N] + costly * cost[R]
    ceiling = useful * (cost[R] - cost[N]) / base
    return dict(
        repeat_slots=costly,
        guard_slots=useful,
        saving=useful * max(0.0, cost[R] - cost[G]) / base,
        ceiling=ceiling,
    )


def coverage_rates():
    """Check every held-out tile. Never pool different sites by event count."""
    actions = (N, G, R, "muted")
    grid = {(int(r["tile"]), r["layer"]): r for r in read("grid") if r["split"] == "held"}
    expected = {(k, site) for k in SPLITS["held"] for site in AUDIT_SITES}
    totals = {s: dict.fromkeys(("events", *actions), 0) for s in AUDIT_SITES}
    for row in read("coverage"):
        key = int(row["tile"]), row["site"]
        expected.remove(key)
        site = row["site"]
        n = int(row["events"])
        assert n == AUDIT_SITES[site] * event_bits(site)
        assert 0 <= int(row["muted_retries"]) <= int(row["active_retries"]) <= n
        for field in totals[site]:
            assert 0 <= int(row[field]) <= n
            totals[site][field] += int(row[field])
        if site in SITES:
            assert all(row[a] == grid[key][a] for a in (N, G, R))
            assert row["muted"] == row[G] and row["muted_retries"] == row["active_retries"]
        else:
            assert int(row["active_retries"]) == n
    assert not expected
    return {s: {a: F(t[a], t["events"]) for a in actions} for s, t in totals.items()}


def coverage_bound(rates, cuts, cost):
    """Tight maximum over all constant site mixtures for the observed rates.

    G fails only at logit. For fixed logit weight p, concentrate all remaining
    mass on the site with highest native risk. This maximizes both replaceable
    slots and savings (k/(constant + m*delta) increases with m for fixed m-k).
    For the slots requiring the vote, maximize muted risk instead, provided
    muted risk never exceeds native risk. These are separate witnesses.
    """
    late = rates["logit"]
    early = [s for s in rates if s != "logit"]
    assert all(r[R] == 0 and r[G] <= r["muted"] <= r[N] for r in rates.values())
    assert all(rates[s][G] == 0 for s in early)
    rows = []
    for action in (N, "muted"):
        site = max(early, key=lambda s: rates[s][action])
        pair = {a: (rates[site][a], late[a]) for a in (N, G, R, "muted")}
        # p increases both risks. Enumerate every right-closed cell exactly.
        candidates = []
        points = endpoints(pair, cuts)
        for left, right in zip([None] + points, points):
            # Use an interior whole percent for reporting when possible.
            # Right endpoints are inclusive; left endpoints are exclusive.
            p = F(int(right * 100), 100)
            if left is not None and p <= left:
                p = right
            q = mix(pair, p)
            w = window(q, cuts, cost)
            vote = bisect_left(cuts, q["muted"]) - bisect_left(cuts, q[G])
            assert 0 <= vote <= w["guard_slots"]
            candidates.append((p, w, vote))
        if action == N:
            p, w, vote = max(candidates, key=lambda item: (item[1]["guard_slots"],
                                                         -item[1]["repeat_slots"], item[2]))
            # For this trace the maximum slot count also maximizes savings.
            assert w["ceiling"] == max(v["ceiling"] for _, v, _ in candidates)
        else:
            p, w, vote = max(candidates, key=lambda item: item[2])
        q = mix(pair, p)
        assert w["guard_slots"] == sum(q[G] <= b < q[N] for b in cuts)
        assert vote == sum(q[G] <= b < min(q["muted"], q[N]) for b in cuts)
        m, k = w["repeat_slots"], w["guard_slots"]
        base = (len(cuts) - m) * cost[N] + m * cost[R]
        limit = cost[R] - 0.01 * base / k if k else None
        rows.append(dict(maximize=action, early_site=site, logit_weight=str(p),
                         vote_slots=vote, guard_us_for_one_percent=limit, **w))
    return rows


def fractional(q, b, cost, actions):
    # One time point, per-round expected risk. The simplex with one
    # additional inequality has at most two active actions at a vertex.
    options = [cost[a] for a in actions if q[a] <= b]
    for a in actions:
        for d in actions:
            if q[a] < b < q[d]:
                w = float((b - q[a]) / (q[d] - q[a]))
                options.append(cost[a] + w * (cost[d] - cost[a]))
    return min(options)


def validate(q, cuts, c):
    # Independent direct baseline for the closed form and an LP check of
    # the expected-risk comparator, including budgets equal to the risks.
    def total(actions):
        return sum(min(c[a] for a in actions if q[a] <= b) for b in cuts)

    gain = 1 - total((N, G, R)) / total((N, R))
    assert abs(gain - window(q, cuts, c)["saving"]) < 1e-11
    for b in {min(cuts), q[G], q[N], (q[N] + q[G]) / 2, q[G] / 2}:
        for acts in [(N, R), (N, G, R)]:
            res = linprog(
                [c[a] for a in acts],
                A_ub=[[float(q[a]) for a in acts]],
                b_ub=[float(b)],
                A_eq=[[1.0] * len(acts)],
                b_eq=[1.0],
            )
            assert res.success and abs(res.fun - fractional(q, b, c, acts)) < 1e-7


def frozen(lam, rates, phase):
    # Audit the exact plans as originally chosen, without re-optimizing
    # thresholds or costs on the held-out tiles.
    train, reps = timing("cal")

    def risks(split):
        return {
            r["action"]: float(r["upper"])
            for r in read("faults")
            if r["split"] == split and r["action"] in train
        }

    cal, held = risks("cal"), risks("held")
    q = mix(rates, LATE)

    def by_id(values):
        return {a: values[label] for a, label in ACTIONS.items()}

    plans, curve = policies(by_id(train), by_id(cal), lam)
    expected = decisions(lam, plans)
    if phase == "sensitivity":
        return train, cal, q, expected, reps
    # Verify the frontier against the full unpruned menus, point by point.
    max_rate = max(lam)
    for row in expected:
        for key, menu in (("best_fixed", train), ("schedule", (N, R)), ("joint", train)):
            rate = max_rate if key == "best_fixed" else row["rate"]
            feasible = [a for a in menu if rate * cal[a] <= CAP]
            assert row[key] in feasible and train[row[key]] == min(train[a] for a in feasible)

    # Each retained action wins above the previous, cheaper action's
    # rate limit, up to and including its own. Keep rejected rows for audit.
    intervals = {}
    previous = None
    for point in curve:
        a = ACTIONS[point["policy"]]
        limit = CAP / cal[a] if cal[a] else float("inf")
        intervals[a] = (previous, limit)
        previous = limit
    rows = []
    for a in ACTIONS.values():
        lower, upper = intervals.get(a, (None, None))
        selected = [r for r in expected if r["joint"] == a]
        rows.append(dict(
            action=a, cal_us=train[a], cal_upper=cal[a], retained=int(a in intervals),
            rate_above=lower, rate_through=upper, selected=len(selected),
            strict_wins=sum(train[a] < train[r["schedule"]] for r in selected),
            faster_than_repeat=sum(t[a] < t[R] for t in reps), cal_rounds=len(reps),
        ))
    save("tradeoff", rows)
    if (OUT / "region_class_decisions.csv").exists():
        recorded = read("decisions")
        assert len(recorded) == len(expected)
        for row, choice in zip(recorded, expected):
            assert all(row[key] == str(val) for key, val in choice.items()), choice["step"]
    else:
        # The historical snapshot predates per-slot records. Mark the
        # reconstruction separately from the actual recorded decisions.
        save("reconstructed", expected)
    out = []
    for name in ("best_fixed", "schedule", "joint"):
        plan = [ACTIONS[a] for a in plans[name]]
        prior = next(r for r in read("plans") if r["plan"] == name)
        assert all(plan.count(a) == int(prior[a]) for a in train)
        assert sum(a != d for a, d in zip(plan, plan[1:])) == int(prior["switches"])
        prior_over = [v * held[a] > CAP for v, a in zip(lam, plan)]
        assert sum(prior_over) == int(prior["held_over"])
        actual = [v * float(q[a]) for v, a in zip(lam, plan)]
        out.append(
            dict(
                plan=name,
                held_upper_over=sum(prior_over),
                exact_over=sum(v > CAP for v in actual),
                exact_peak=max(actual),
                exact_peak_in_flagged=max(
                    (v for v, hit in zip(actual, prior_over) if hit), default=""
                ),
            )
        )
    save("audit", out)
    print("frozen", out)
    return train, cal, q, expected, reps


def frontier(q, cuts, c, target=0.01):
    # Invert the bound. At least k formerly expensive slots must admit
    # G, whose largest admissible risk is the kth largest cutoff below q_N.
    m = bisect_left(cuts, q[N])
    total = (len(cuts) - m) * c[N] + m * c[R]
    needed = ceil(total * target / (c[R] - c[N]))
    rows = []
    for k in range(needed, m + 1):
        risk = cuts[m - k]
        limit = c[R] - target * total / k
        result = window({**q, G: risk}, cuts, {**c, G: limit})
        assert result["saving"] >= target - 1e-12
        rows.append(dict(target=target, slots=k, risk_max=float(risk), guard_us_max=limit))
    return rows


def plot(cells, frontier_rows, q, c):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    plt.rcParams.update(
        {
            "font.family": ["WenQuanYi Micro Hei", "DejaVu Sans"],
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#b5c5ce",
            "text.color": "#14344c",
            "xtick.color": "#44576c",
            "ytick.color": "#44576c",
        }
    )
    fig, (a, b) = plt.subplots(1, 2, figsize=(11.2, 4.4), layout="constrained")
    blue, rust = "#096c78", "#b74523"
    for ax in (a, b):
        ax.grid(axis="y", color="#d9e2e8", lw=0.6)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=6)
    x = [r["right"] for r in cells]
    y = [r["ceiling"] for r in cells]
    a.fill_between(x, y, step="pre", color="#def1ef")
    a.step(x, y, where="pre", color=blue, lw=1.8)
    a.axhline(0.01, ls="--", color=rust, lw=1.1)
    a.set(
        xlim=(0, 1),
        ylim=(0, max(0.011, 1.12 * max(y))),
        xlabel="分数写回处的故障占比 p",
        ylabel="相比两档日程可节省的时间比例",
    )
    a.xaxis.set_major_formatter(PercentFormatter(1, 0))
    a.yaxis.set_major_formatter(PercentFormatter(1, 1))
    best = max(cells, key=lambda r: r["ceiling"])
    mid = next(r for r in cells if r["right"] >= 0.5)
    for px, row in [(best["right"], best), (0.5, mid)]:
        a.scatter(px, row["ceiling"], color=blue, zorder=5)
        a.annotate(
            f"{row['ceiling']:.3%}",
            (px, row["ceiling"]),
            xytext=(5, 6),
            textcoords="offset points",
            color=blue,
        )
    a.set_title("A   保持现有覆盖范围，假设保护零开销", loc="left", pad=14)
    rows = frontier_rows[::-1]
    x = [0] + [r["risk_max"] for r in rows]
    y = [rows[0]["guard_us_max"]] + [r["guard_us_max"] for r in rows]
    b.fill_between(x, c[N], y, step="pre", color="#d1ebe5")
    b.step(x, y, where="pre", color=blue, lw=1.8)
    b.axhline(c[N], color=blue, ls=":", lw=1)
    b.text(0.001, (c[N] + y[0]) / 2, "可节省至少 1%", color=blue)
    b.scatter(float(q[G]), c[G], color=rust, zorder=5)
    b.annotate(
        "现有中间档",
        (float(q[G]), c[G]),
        xytext=(-7, -3),
        textcoords="offset points",
        ha="right",
        color=rust,
    )
    b.annotate(
        f"全覆盖时最多 {y[0]:.2f} μs",
        (0.0005, y[0]),
        xytext=(0, 7),
        textcoords="offset points",
        color=blue,
    )
    b.set(
        xlim=(0, 0.025),
        ylim=(min(22, c[N] * 0.95), max(45, c[R] * 1.1, c[G] * 1.1)),
        xlabel="单次注错后类别翻转的条件概率",
        ylabel="中间档耗时（μs / 任务）",
    )
    b.xaxis.set_major_formatter(PercentFormatter(1, 1))
    b.set_title("B   固定 p = 50%，反推 1% 收益需要的条件", loc="left", pad=14)
    fig.savefig(OUT / "region_class_value.png", dpi=155)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("primary", "sensitivity", "both"), default="both")
    phase = parser.parse_args().phase
    lam, seconds = orbit_trace()
    rates = atlas("held")
    coverage = coverage_rates()
    inputs = frozen(lam, rates, phase)
    if phase == "primary":
        return
    budget_audit(lam, seconds, *inputs)
    cuts = cutoffs()
    print(
        "conditional:",
        {s: {a: tuple(map(float, r)) for a, r in atlas(s).items()} for s in ("cal", "held")},
    )
    cost, reps = timing("held")
    print("costs", cost)
    bounds = coverage_bound(coverage, cuts, cost)
    # If the maximal number of replacements also covers every required
    # repeat, the same witness maximizes savings at every paired cost.
    full = bounds[0]
    k = full["guard_slots"]
    if k == full["repeat_slots"] and all(t[N] <= min(t[G], t[R]) for t in reps):
        gains = [k * max(0, t[R] - t[G]) / ((len(cuts) - k) * t[N] + k * t[R]) for t in reps]
        full.update(round_min=min(gains), round_max=max(gains), rounds=len(reps))
    save("coverage_bound", bounds)
    print("coverage", bounds)
    # Sweep all feasibility changes, with exact decimal trace inputs.
    points = endpoints(rates, cuts)
    cells = []
    for i, right in enumerate(points):
        left = points[max(0, i - 1)]
        w = window(mix(rates, right), cuts, cost)
        assert w == window(mix(rates, (left + right) / 2), cuts, cost)
        cells.append(dict(left=float(left), right=float(right), **w))
    save("cells", cells)
    print("cells", len(cells), "best", max(cells, key=lambda r: r["saving"]))
    # Boundary checks. A cutoff equal to q_N still permits native. A
    # cutoff equal to q_G admits the guard. A slower guard is skipped.
    probe = mix(rates, LATE)
    edges = [probe[R], probe[G], probe[N]]
    assert window(probe, edges, cost)["guard_slots"] == 1
    assert window(probe, edges, {**cost, G: cost[R] + 1})["saving"] == 0
    eta = (cost[G] - cost[N]) / (cost[R] - cost[N])

    # Sign of the gap between the endpoint chord and guard, scaled by
    # q_N - q_R. Strictly positive means guard lies below the chord.
    def gap(p):
        q = mix(rates, p)
        return float(q[N] - q[G]) - eta * float(q[N] - q[R])

    if gap(0) > 0 > gap(1):
        print("chord crossing", gap(0) / (gap(0) - gap(1)))
    rows = []
    for p in (F(0), F(10, 2058), F(1, 10), F(1, 4), F(1, 2), F(3, 4), F(1)):
        q = mix(rates, p)
        validate(q, cuts, cost)
        w = window(q, cuts, cost)
        delta = float((q[N] - q[G]) / (q[N] - q[R]))

        def relaxed(acts):
            return sum(fractional(q, b, cost, acts) for b in cuts)

        relaxed_gain = 1 - relaxed((N, G, R)) / relaxed((N, R))
        assert (relaxed_gain > 1e-12) == (gap(p) > 0 and min(cuts) < q[N])
        rows.append(
            dict(
                late_p=float(p),
                native_q=float(q[N]),
                guard_q=float(q[G]),
                **w,
                coverage=delta,
                cost_share=eta,
                chord_us=cost[N] + delta * (cost[R] - cost[N]),
                fractional_saving=relaxed_gain,
            )
        )
    save("value", rows)
    for r in rows:
        print(*(f"{k}={v:.7g}" for k, v in r.items() if v != ""))
    q = mix(rates, LATE)
    targets = frontier(q, cuts, cost)
    save("frontier", targets, ["target", "slots", "risk_max", "guard_us_max"])
    if targets:
        print("one percent target", targets[0], targets[-1])
        plot(cells, targets, q, cost)
    else:
        print("The target is unreachable even at native cost and full coverage.")
    valid = [c for c in reps if c[N] <= min(c[G], c[R])]
    if len(valid) != len(reps):
        print("Paired model diagnostics omitted for out-of-order costs:", len(reps) - len(valid))
    if not valid:
        return
    reps = valid
    print("paired rounds below chord", sum(c[G] < fractional(q, q[G], c, (N, R)) for c in reps))
    print("ceiling across rounds at 50%", max(window(q, cuts, c)["ceiling"] for c in reps))
    maxima = [max(window(mix(rates, p), cuts, c)["ceiling"] for p in points) for c in reps]
    print("range of per-round best ceilings", min(maxima), max(maxima))
    print(
        "all p, all paired rounds, max positive gain",
        max(window(mix(rates, p), cuts, c)["saving"] for c in reps for p in points),
    )


if __name__ == "__main__":
    main()
