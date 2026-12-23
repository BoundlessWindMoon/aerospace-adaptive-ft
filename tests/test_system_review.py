"""Audit exclusions, replay semantics and the calibration/held-out boundary."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/transparent"))
from verify_system import choose, validate_event, timings
import numpy as np


class SystemReview(unittest.TestCase):
    def test_invalid_delivery_bits(self):
        for code, arm, stage in [
            (4, "local", 0),
            (9, "full", 1),
            (8, "dual", 0),
            (0, "native", 1),
            (12, "keep", 2),
            (3, "midterm", 1),
        ]:
            with self.subTest(code=code, arm=arm), self.assertRaises(ValueError):
                validate_event(code, arm, stage)
        self.assertEqual(validate_event(8, "full", 1), (False, False, True))
        self.assertEqual(validate_event(12, "midterm", 1), (False, True, True))

    def test_no_use_of_held_timings(self):
        plan = dict(
            arms=["native", "dual", "full"], projection=True, backend="adaptive"
        )
        item = dict(entry="kernel", n=16, seed=117, snapshot=64, dual_snapshot=96)
        cfg = dict(cpus=[1], calibration_rounds=2, rounds=5)
        rng = np.random.default_rng(120)
        rng.permutation(plan["arms"])
        rows = []
        for rnd in range(5):
            # Full wins calibration, loses every later pair.
            costs = dict(native=2, dual=6, full=5 if rnd < 2 else 9)
            for pos, arm in enumerate(rng.permutation(plan["arms"])):
                rows.append(
                    dict(
                        entry="kernel",
                        n=16,
                        cpu=1,
                        round=rnd,
                        position=pos,
                        arm=arm,
                        ns=costs[arm],
                    )
                )
        (cell,) = list(timings(plan, item, cfg, iter(rows)))
        self.assertEqual(cell["choice"], "full")
        self.assertEqual(cell["held_chosen_dual"], 1.5)
        self.assertEqual(choose(dict(full=[1], dual=[1])), "dual")
        rows[0]["arm"] = rows[1]["arm"]
        with self.assertRaisesRegex(ValueError, "unpaired"):
            list(timings(plan, item, cfg, iter(rows)))
