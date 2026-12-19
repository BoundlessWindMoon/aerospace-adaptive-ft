"""Compare analytic coverage bounds with an independent small finite example."""

import unittest
from fractions import Fraction as F
from itertools import combinations_with_replacement

from region_class_value import N, G, R, coverage_bound


class CoverageTest(unittest.TestCase):
    def test_distinct_witnesses_and_budget_equality(self):
        rates = {
            "conv": {N: F(2, 8), G: 0, R: 0, "muted": 0},
            "im2col": {N: F(1, 8), G: 0, R: 0, "muted": F(1, 8)},
            "relu": {N: F(1, 16), G: 0, R: 0, "muted": F(1, 16)},
            "logit": {N: F(1, 2), G: F(3, 8), R: 0, "muted": F(3, 8)},
        }
        cuts = [F(i, 16) for i in (1, 2, 3, 3, 4, 5, 7)]
        cost = {N: 1, G: 1.1, R: 2}
        full, vote = coverage_bound(rates, cuts, cost)
        # Both optima are represented on this simplex lattice, including
        # a tie at the repeated budget. Compute decisions without bisect.
        trials = []
        for sites in combinations_with_replacement(rates, 12):
            q = {a: sum((rates[s][a] for s in sites), F(0)) / 12 for a in (*cost, "muted")}
            base = sum(min(cost[a] for a in (N, R) if q[a] <= b) for b in cuts)
            joint = sum(min(cost[a] for a in cost if q[a] <= b) for b in cuts)
            trials.append((sum(q[G] <= b < q[N] for b in cuts),
                           sum(q[G] <= b < min(q[N], q["muted"]) for b in cuts),
                           1 - joint / base))
        self.assertEqual(full["guard_slots"], max(t[0] for t in trials))
        self.assertEqual(vote["vote_slots"], max(t[1] for t in trials))
        self.assertAlmostEqual(full["saving"], max(t[2] for t in trials))
        self.assertNotEqual(full["early_site"], vote["early_site"])
        slower, _ = coverage_bound(rates, cuts, {**cost, G: 3})
        self.assertEqual(slower["saving"], 0)
        self.assertEqual(slower["guard_slots"], full["guard_slots"])


if __name__ == "__main__":
    unittest.main()
