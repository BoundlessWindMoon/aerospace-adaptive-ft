"""Regression tests for the thesis protocol. No LLVM or downloaded data required."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import jsonschema
import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
import run as cli
from protocol import policy as p
from protocol.config import DEFAULT, ROOT, resolve
from protocol.verify import coverage, times


class ConfigTests(unittest.TestCase):
    def altered(self, edit, suite="thesis"):
        doc = yaml.safe_load(DEFAULT.read_text())
        edit(doc)
        with TemporaryDirectory() as d:
            path = Path(d) / "protocol.yaml"
            path.write_text(yaml.safe_dump(doc))
            return resolve(path, suite)

    def test_quick_budgets_are_explicit(self):
        quick = resolve(DEFAULT, "integration")
        full = resolve(DEFAULT, "thesis")
        self.assertEqual(quick["stages"], full["stages"])
        self.assertLess(quick["instruction"]["trials"], full["instruction"]["trials"])
        self.assertEqual(len(full["jobs"]), 8)
        self.assertEqual(cli.plan(full)["contracts"], 20)
        self.assertEqual(
            cli.inputs(resolve(DEFAULT, "smoke")), ["results/rq9_orbit_timeseries.csv"]
        )
        with self.assertRaisesRegex(ValueError, "Unknown suite"):
            resolve(DEFAULT, "typo")

    def test_invalid_schema(self):
        for edit in (
            lambda doc: doc["region"].update(direciton="by_i"),
            lambda doc: doc["workloads"].update(direction="by_j"),
            lambda doc: doc["quick"]["runtime"].update(warmup=0),
            lambda doc: doc["instruction"].pop("trials"),
            lambda doc: doc["workloads"].update(bit_positions=[0, 64]),
        ):
            with self.subTest(edit=edit), self.assertRaises(jsonschema.ValidationError):
                self.altered(edit)

    def test_duplicate_yaml(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "bad.yaml"
            path.write_text(DEFAULT.read_text() + "\nseed: 2\n")
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                resolve(path, "smoke")

    def test_legacy_missing_config(self):
        import benchmark_harness

        with TemporaryDirectory() as d, self.assertRaises(RuntimeError):
            benchmark_harness.load_config(Path(d) / "missing.yaml")

    def test_incoherent_config(self):
        for edit in (
            lambda doc: doc["region"].update(held=[26, 81]),
            lambda doc: doc["workloads"]["contracts"].update(gemm=[["A", "A"]]),
            lambda doc: doc["instruction"].update(programs=["unregistered"]),
            lambda doc: doc["orbit"].update(measured_cap=0.02),
            lambda doc: doc["spectral"].update(weights="../private.npz"),
            lambda doc: doc["suites"].update(thesis=["orbit"]),
        ):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.altered(edit)

    def test_familywise_sample_size(self):
        cfg = resolve(DEFAULT, "thesis")
        stat = cfg["statistics"]
        self.assertEqual(stat["tests"], 494)
        n = stat["zero_failure_min_samples"]
        alpha = (1 - stat["confidence"]) / stat["tests"]
        self.assertLessEqual(p.upper(0, n, alpha), stat["sample_target"])
        self.assertGreater(p.upper(0, n - 1, alpha), stat["sample_target"])
        self.assertEqual(p.upper(0, 0, alpha), 1.0)


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = resolve(DEFAULT, "integration")
        cls.job = cls.cfg["jobs"][0]

    def test_paired_draws_and_disjoint_samples(self):
        a, b = self.cfg["jobs"][-2:]
        self.assertNotEqual(a["predicated"], b["predicated"])
        for split in ("cal", "held"):
            ev = p.events(self.cfg, a, split, 512)
            np.testing.assert_array_equal(ev, p.events(self.cfg, b, split, 512))
            lo, hi = self.cfg["region"][split]
            self.assertTrue(((lo <= ev[:, 0]) & (ev[:, 0] < hi)).all())
            self.assertTrue((ev[ev[:, 1] == 4, 3] == 0).all())
            self.assertFalse(np.array_equal(ev, p.events(dict(self.cfg, seed=9), a, split, 512)))

    def test_never_select_from_holdout(self):
        with self.assertRaisesRegex(ValueError, "held rows"):
            p.schedules(self.cfg, self.job, {}, [dict(split="held")], None)

    def test_infeasible_is_not_a_fallback(self):
        job = dict(self.job, policies=["native", "repeat"])
        opts = dict(
            self.cfg["orbit"],
            menus=["binary"],
            calibration=["pooled"],
            caps=[1.0e-12],
            scales=[1],
            traces=["sampex"],
        )
        cal = [
            dict(policy=a, site="all", split="cal", upper=1.0, forecast=1.0)
            for a in job["policies"]
        ]
        cost = dict(native=1, repeat=2)
        schedules = p.schedules(
            dict(self.cfg, orbit=opts), job, cost, cal, ROOT / "results/rq9_orbit_timeseries.csv"
        )
        [(info, plan, rates)] = schedules
        self.assertEqual(info["infeasible_slots"], len(rates))
        self.assertIsNone(plan)
        self.assertEqual(p.profile(self.cfg, job, schedules[0], cost, [])["mix"], "")

    def test_no_duplicate_or_missing_rows(self):
        with self.assertRaises(ValueError):
            coverage([dict(a="x")] * 2, ["a"], [("x",), ("y",)])
        row = dict(policy="native", round="0", elapsed_ns="32", length="2")
        with self.assertRaises(ValueError):
            times([row], 2)
        with self.assertRaises(ValueError):
            times([row, row], 2)

    def test_manifest_detects_new_missing_and_edited(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            path = root / "data/samples.csv"
            path.write_text("field\n1\n")
            cli.write(root / "manifest.json", dict(files=cli.collect_files(root)))
            for mutation in [
                lambda: path.write_text("field\n2\n"),
                path.unlink,
                lambda: (root / "data/extra").touch(),
            ]:
                path.write_text("field\n1\n")
                mutation()
                with self.assertRaisesRegex(ValueError, "modified"):
                    cli.check(root, self.cfg)


if __name__ == "__main__":
    unittest.main()
