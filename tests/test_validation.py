"""Review the exported trials independently of compilers and benchmark sources."""

import gzip
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/validation"))
import review


class Validation(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name) / "copy"
        shutil.copytree(ROOT / "results/validation", self.d)

    def replace(self, name, data):
        # Even an internally consistent hash list must not mask faulty records.
        (self.d / name).write_bytes(data)
        path = self.d / "manifest.json"
        meta = json.loads(path.read_text())
        meta["results"][name] = review.digest(self.d / name)
        path.write_text(json.dumps(meta))

    def test_different_denominators(self):
        summary = review.summarize(self.d)
        self.assertTrue(summary["design_match"] and summary["binary_match"])
        self.assertEqual(
            [summary["cohorts"][k]["n"] for k in ("previous", "formula", "external")],
            [18, 36, 10],
        )
        self.assertEqual(summary["cohorts"]["external"]["projection"], 1)
        self.assertEqual(sum(t["trials"] for t in summary["column"].values()), 20832)
        self.assertEqual(sum(t["trials"] for t in summary["cohorts"].values()), 325120)

    def test_repeated_column_event(self):
        key = "column.csv.gz"
        lines = gzip.decompress((self.d / key).read_bytes()).splitlines(keepends=True)
        lines[2] = lines[1]
        self.replace(key, gzip.compress(b"".join(lines)))
        with self.assertRaisesRegex(ValueError, "unpaired event"):
            review.summarize(self.d)

    def test_bad_trace(self):
        key = "traces.gz"
        data = gzip.decompress((self.d / key).read_bytes())
        self.replace(key, gzip.compress(bytes([data[0] ^ 8]) + data[1:]))
        with self.assertRaisesRegex(ValueError, "event counts"):
            review.summarize(self.d)

    def test_unproved_drop(self):
        key = "bench_pb_3mm.json"
        obj = json.loads((self.d / key).read_text())
        proof = obj["proofs"]["selective"]
        proof["actions"][0][0] = "drop"
        self.replace(key, json.dumps(obj).encode())
        with self.assertRaisesRegex(ValueError, "unjustified removal"):
            review.summarize(self.d)

    def test_missing_timing(self):
        key = "timing.csv"
        self.replace(key, (self.d / key).read_bytes().rsplit(b"\n", 2)[0] + b"\n")
        with self.assertRaisesRegex(ValueError, "timing coordinate"):
            review.summarize(self.d)

    def test_silent_exclusion(self):
        key = "cohorts.csv"
        self.replace(key, (self.d / key).read_bytes().rsplit(b"\n", 2)[0] + b"\n")
        with self.assertRaisesRegex(ValueError, "population mismatch"):
            review.summarize(self.d)
