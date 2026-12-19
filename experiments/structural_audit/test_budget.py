"""Check complete two-action budget boundaries against all short schedules."""
from itertools import product
import unittest

from class_budget import N, R, budget_frontier, execution_count, execution_frontier, load_round, minimum_repeats


class BudgetTest(unittest.TestCase):
    def test_joint_minimum_and_inclusive_boundaries(self):
        cost, q = {N: 1, R: 2}, {N: .5, R: .125}
        for rates in ([1, 3, 3, 0, 4], [2, 2, 2], [1]):
            rows = budget_frontier(rates, 2, cost, q, q)
            choices = []
            for plan in product((N, R), repeat=len(rates)):
                v = [x * q[a] for x, a in zip(rates, plan)]
                choices.append((plan.count(R), max(v), 2 * sum(v)))
            for k, row in enumerate(rows):
                self.assertIn((k, row["cal_peak"], row["cal_expected"]), choices)
            for peak in {0, *(p for _, p, _ in choices)}:
                for count in {0, *(b for _, _, b in choices)}:
                    actual = [k for k, p, b in choices if p <= peak and b <= count]
                    self.assertEqual(minimum_repeats(rows, peak, count), min(actual, default=None))

    def test_peak_matches_pointwise_policy_at_every_breakpoint(self):
        from class_contract import trace
        import numpy as np
        rates = trace()
        q = {N: .03511147478184857, R: .0005842398785115314}
        rows = budget_frontier(rates, 60, {N: 1, R: 2}, q, q)
        native = np.asarray(rates) * q[N]
        for peak in {row["cal_peak"] for row in rows}:
            self.assertEqual(minimum_repeats(rows, peak=peak),
                             np.count_nonzero(native > peak))

    def test_serial_load_matches_every_duration_weighted_plan(self):
        rates = [1, 4, 0, 4, 2]
        cost, q = {N: 125000, R: 250000}, {N: .5, R: .125}
        rows = budget_frontier(rates, 2, cost, q, q)
        limits = execution_frontier(rows, cost, peak=.5, expected=2)
        plans = []
        for plan in product((N, R), repeat=len(rates)):
            v = [x * q[a] * cost[a] / 1e6 for x, a in zip(rates, plan)]
            plans.append((plan.count(R), max(v), 2 * sum(v)))
        for k, row in enumerate(limits):
            self.assertEqual(row["peak_per_hz"], min(p for i, p, _ in plans if i == k))
            self.assertAlmostEqual(row["expected_per_hz"], min(b for i, _, b in plans if i == k))
        for hz in (0, 1, 2, 2.5, 3, 4):
            feasible = [k for k, p, b in plans if p * hz <= .5 and b * hz <= 2]
            self.assertEqual(execution_count(limits, hz, "peak", "expected"),
                             min(feasible, default=None))
        with self.assertRaises(ValueError):
            execution_count(limits, 4.01, "peak")

    def test_duration_can_reverse_protection_order(self):
        cost = {N: 10, R: 30}
        q = {N: .5, R: .25}
        rows = budget_frontier([1, 2], 60, cost, q, q)
        with self.assertRaises(ValueError):
            execution_frontier(rows, cost)
        # Zero reported risk on R must not cause division by zero.
        q[R] = 0
        rows = budget_frontier([1, 2], 60, cost, q, q)
        limits = execution_frontier(rows, cost, peak=1e-10, expected=1e-10)
        self.assertEqual(execution_count(limits, 1, "peak", "expected"), 2)

    def test_out_of_order_round_keeps_measured_costs(self):
        q = {N: .5, R: .125}
        rows = budget_frontier([1, 2], 60, {N: 1, R: 2}, q)
        for repeat in (0.9, 1, 4):
            r = load_round(rows, {N: 1, R: repeat}, 3)
            self.assertEqual((r["rep"], r["native_us"], r["repeat_us"]), (3, 1, repeat))
            self.assertIsNone(r["capacity_hz"])
            self.assertIsNone(r["peak_k"])
        self.assertEqual(load_round(rows, {N: 1, R: 2}, 4)["capacity_hz"], 500000)

    def test_held_risk_does_not_select(self):
        q = {N: .75, R: .125}
        rows = budget_frontier([2, 1], 1, {N: 1, R: 2}, q, {N: .1, R: 0})
        self.assertEqual(minimum_repeats(rows, peak=1), 1)
        self.assertEqual(minimum_repeats(rows, expected=1), 1)
        self.assertEqual(minimum_repeats(rows, peak=.75, expected=.5), 2)
        self.assertIsNone(minimum_repeats(rows, peak=.2))


if __name__ == "__main__":
    unittest.main()
