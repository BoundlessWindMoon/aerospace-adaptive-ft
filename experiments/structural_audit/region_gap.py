"""Recheck two comparisons on existing inputs. Changes no protection policy."""
import os
import random
from itertools import product
from statistics import median
from time import perf_counter_ns

from region import build
from region_adaptive import reset, save
from region_online import buffers
from region_refine import dispatcher, two_way_collision
from region_scale import inputs
import atft_core as core


def budget():
    # Reproduce the legacy serial model; zero risks are model assumptions.
    menu = core.build_menu()
    trace, dt = core.load_continuous_lambda("sampex")
    ratecap, limit = core.integrate(trace, menu, lambda cs, lam, p:
                                    core.choose_ratecap(cs, lam, p, 1e-4), False, dt)
    _, dynamic, actual = core.solve_to_budget(trace, menu, False, dt, limit, "costate")
    assert actual <= limit + 1e-10
    exposure = sum(lam for _, lam in trace)*dt
    # With just two distinct risks per kernel, retain the cheapest action at each risk.
    choices = []
    for candidates in menu.values():
        available = core.avail(candidates, False)
        choices.append([(min(c["o"] for c in available if c["e"] == risk), risk)
                        for risk in sorted({c["e"] for c in available})])
    fixed = [(sum(o for o, e in mix)/len(menu), sum(e for o, e in mix)*exposure)
             for mix in product(*choices)]
    best, risk = min(pair for pair in fixed if pair[1] <= limit)
    print("rate cap", ratecap, "budget", limit, "costate", dynamic, actual,
          "static combinations", len(fixed), "best feasible", best, risk,
          "relative saving %", 100*(1-dynamic/best))


def compare(lib, seed):
    cases = [next(buffers(x, w, p) for name, p, x, w in inputs() if name == "cancel_36"),
             two_way_collision(None)]
    expected = []
    for args in cases:
        reset(lib, "0")
        lib.measure_guard(*args[4:], 1)
        expected.append(bytes(args[6]))
    rng = random.Random(seed)
    rows = []
    for r in range(15):
        trace = [0, 1]*96
        rng.shuffle(trace)
        order = ["0", "1", "auto", "needed"]
        rng.shuffle(order)
        for policy in order:
            stats = reset(lib, policy)
            elapsed, work = [0, 0], [0, 0]
            for i in trace:
                args = cases[i]
                before = stats[0]
                t = perf_counter_ns()
                lib.measure_guard(*args[4:], 1)
                elapsed[i] += perf_counter_ns()-t
                assert bytes(args[6]) == expected[i] and not stats[1]
                work[i] += stats[0]-before
            rows.append(dict(seed=seed, rep=r, policy=policy, us=sum(elapsed)/192000,
                             cancel_us=elapsed[0]/96000, pair_us=elapsed[1]/96000,
                             cancel_checks=work[0], pair_checks=work[1]))
    return rows


def report(rows):
    def times(policy):
        return [row["us"] for row in rows if row["policy"] == policy]
    for p in ("0", "1", "needed", "auto"):
        print(p, median(times(p)))
    for p in ("1", "needed"):
        diffs = [100*(1-x/y) for x, y in zip(times("auto"), times(p))]
        print("auto vs", p, "median paired saving %", median(diffs),
              "wins", sum(d > 0 for d in diffs), "/", len(diffs))


if __name__ == "__main__":
    os.environ["ATFT_ABFT_NOCOPY"] = "1"
    budget()
    build()
    lib = dispatcher("gap_compare.so", "low.ll")
    rows = []
    for seed in (2026, 2027, 2028):
        sample = compare(lib, seed)
        report(sample)
        rows.extend(sample)
    report(rows)
    save("region_gap.csv", rows)
