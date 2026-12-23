"""Counterexamples and conservative fallbacks for local ABFT elimination."""

import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/automation"))
try:
    import prune as p
except ModuleNotFoundError as e:
    if e.name != "islpy":
        raise
    p = None


@unittest.skipUnless(p, "requires islpy")
class Coverage(unittest.TestCase):
    def test_same_event_must_have_a_separating_axis(self):
        h = p.isl.Map("{ [0] -> [0, j] : 0<=j<3; [1] -> [i, 1]: 0<=i<3 }")
        self.assertFalse(p.separated(h, "by_i", True)[0])
        self.assertFalse(p.separated(h, "by_j", True)[0])
        self.assertTrue(p.separated(h, "both", True)[0])
        combined = p.isl.Map("{[0]->[s]:0<=s<=1}").apply_range(h)
        self.assertFalse(p.separated(combined, "both", True)[0])

    def test_refined_classifier_requires_a_line(self):
        h = p.isl.Map("{[s]->[i,i]: 0<=i<=1}")
        self.assertTrue(p.separated(h, "both", False)[0])
        self.assertFalse(p.separated(h, "both", True)[0])


@unittest.skipUnless(
    p and shutil.which("llvm-config-15") and shutil.which("clang++-15"), "requires LLVM 15"
)
class Lowering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.d = Path(temp.name)
        cls.exe = p.compile_pruner(cls.d)

    def test_only_equivalent_mutually_exclusive_checks(self):
        call = """call void @atft_abft_check_matrix_const(ptr %y,ptr %a,ptr %b,i32 3,i32 3,i32 3,i64 3,i64 3,i64 3,double 1.0,double 0.0), !atft.voter.internal !0"""

        def transform(arm, other, proof):
            (self.d / "adaptive.ll").write_text(
                f"""
declare void @atft_abft_check_matrix_const(ptr,ptr,ptr,i32,i32,i32,i64,i64,i64,double,double)
define void @unlisted(ptr %y, ptr %a, ptr %b, i1 %flag) {{
entry:
  br i1 %flag, label %left, label %right
left:
  {arm}
  br label %exit
right:
  {other}
  br label %exit
exit:
  ret void
}}
!0 = !{{}}
"""
            )
            return p.transform(self.exe, self.d, "unlisted", proof)

        ok = dict(eligible=[0], trusted_operands=[1, 2])
        self.assertEqual(transform(call, call, ok)[0][0], "drop")
        self.assertNotIn("call void", (self.d / "pruned.ll").read_text())
        for a, b in [
            (call, ""),
            (call, call + "\n  " + call),
            (call, call.replace("double 1.0", "double 2.0")),
        ]:
            self.assertEqual(transform(a, b, ok)[0][0], "keep")
        self.assertEqual(
            transform(call, call, dict(eligible=[0], trusted_operands=[1]))[0][0], "keep"
        )
        self.assertEqual(transform(call, call, dict(eligible=[]))[0][0], "keep")

    @unittest.skipUnless(
        os.getenv("ATFT_TEST_BUILD"), "set ATFT_TEST_BUILD for the AdaptiveFT integration"
    )
    def test_serial_default_and_direction(self):
        d = self.d / "case"
        info, cert = p.generate(
            ROOT / "tests/fixtures/serial.c",
            "serial",
            d,
            Path(os.environ["ATFT_TEST_BUILD"]),
            "unknown",
            tools=(p.compile_regions(self.d), self.exe),
        )
        self.assertEqual((d / "protected.so").read_bytes(), (d / "pruned.so").read_bytes())
        self.assertTrue(all(r[0] == "keep" for r in cert["actions"]))
        expr = (d / "expressions.txt").read_text()
        for model, num in (("cell", 3), ("row", 3), ("column", 0), ("line", 0)):
            proof = p.certify(expr, info, model)
            actions = p.transform(self.exe, d, "serial", proof)
            self.assertEqual(sum(r[0] == "drop" for r in actions), num)
        stale = dict(info, checker_backup=[0])
        self.assertEqual(p.certify(expr, stale, "cell")["eligible"], [])


if __name__ == "__main__":
    unittest.main()
