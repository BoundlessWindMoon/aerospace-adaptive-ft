"""Checks for the deterministic per-task risk budget, without LLVM or data files."""
import unittest
from itertools import product
from math import inf, nan, nextafter

from atft_core import adaptive_plan, cumulative_plan, protection_curve


class TestProtectionCurve(unittest.TestCase):
    def test_boundaries_and_infeasibility(self):
        curve = protection_curve(dict(a=1, b=2, c=3), dict(a=.5, b=.25, c=.125))
        rates = [0, 1, nextafter(1, inf), 2, nextafter(2, inf), 4]
        self.assertEqual(adaptive_plan(curve, rates, .5), list("aabbcc"))
        with self.assertRaises(ValueError):
            adaptive_plan(curve, [1, nextafter(4, inf)], .5)

    def test_dominance_and_equal_cost(self):
        curve = protection_curve(
            dict(a=1, b=2, c=2, d=3, e=2),
            dict(a=.5, b=.25, c=0, d=0, e=0),
        )
        self.assertEqual(adaptive_plan(curve, [0, 3], 0), ["a", "c"])
        self.assertEqual([p["policy"] for p in curve], ["a", "c"])

    def test_matches_unpruned_minimum(self):
        # Includes dominated actions, duplicate coordinates and arbitrary order.
        for costs in product((1, 2, 3), repeat=3):
            for risks in product((0, .25, .5), repeat=3):
                curve = protection_curve(dict(enumerate(costs)), dict(enumerate(risks)))
                for rate in (0, 1, 2, 4):
                    feasible = [i for i in range(3) if rate * risks[i] <= .5]
                    if feasible:
                        selected, = adaptive_plan(curve, [rate], .5)
                        self.assertIn(selected, feasible)
                        self.assertEqual(costs[selected], min(costs[i] for i in feasible))
                    else:
                        with self.assertRaises(ValueError):
                            adaptive_plan(curve, [rate], .5)

    def test_invalid_inputs(self):
        for c, q in [(0, 0), (inf, .5), (1, nan), (1, 1.1), (1, -.1)]:
            with self.assertRaises(ValueError):
                protection_curve({"a": c}, {"a": q})
        with self.assertRaises(ValueError):
            protection_curve({"a": 1}, {"b": 0})
        for rate, cap in [(nan, 1), (-1, 1), (1, -1), (1, inf)]:
            with self.assertRaises(ValueError):
                adaptive_plan(protection_curve({"a": 1}, {"a": 0}), [rate], cap)


class TestCumulativePlan(unittest.TestCase):
    def test_matches_every_small_discrete_schedule(self):
        # Exact dyadic breakpoints, including tied and zero rate slots.
        rates = [1, 3, 0, 3, 2]
        risk = dict(n=.5, g=.25, r=.125)
        for middle in (1, 1.25, 1.9, 2.5):
            costs = dict(n=1, g=middle, r=2)
            for menu in ("nr", "ngr"):
                c, q = {a: costs[a] for a in menu}, {a: risk[a] for a in menu}

                def score(plan):
                    return (sum(2 * v * q[a] for v, a in zip(rates, plan)), sum(c[a] for a in plan))

                choices = [score(p) for p in product(menu, repeat=len(rates))]
                for budget in {0, *(v for v, _ in choices)}:
                    plan = cumulative_plan(c, q, rates, 2, budget)
                    feasible = [cost for v, cost in choices if v <= budget]
                    if not feasible:
                        self.assertIsNone(plan)
                    else:
                        self.assertEqual(len(plan), len(rates))
                        self.assertLessEqual(score(plan)[0], budget)
                        self.assertAlmostEqual(score(plan)[1], min(feasible))

    def test_count_is_not_a_peak_limit(self):
        cost, risk = dict(n=1, r=2), dict(n=.5, r=0)
        rates = [1, 3]
        self.assertEqual(adaptive_plan(protection_curve(cost, risk), rates, 1), ["n", "r"])
        self.assertEqual(cumulative_plan(cost, risk, rates, 1, 2), ["n", "n"])
        self.assertEqual(cumulative_plan(cost, risk, rates, 1, .5), ["n", "r"])
        self.assertIsNone(cumulative_plan(dict(n=1), dict(n=.5), rates, 1, 1))
        with self.assertRaises(ValueError):
            cumulative_plan(cost, risk, rates, 0, 1)


if __name__ == "__main__":
    unittest.main()
