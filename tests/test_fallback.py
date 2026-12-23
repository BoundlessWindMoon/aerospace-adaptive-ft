"""End-to-end fallback contracts and the boundary between hard and calibrated policies."""

import ctypes as ct
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/transparent"))
from schedule import schedule, select

try:
    import auto
except ModuleNotFoundError as exc:
    if exc.name != "islpy":
        raise
    LLVM = False
else:
    LLVM = all(
        shutil.which(tool + "-15")
        for tool in (
            "clang",
            "clang++",
            "llvm-config",
            "llvm-objcopy",
            "llvm-extract",
            "opt",
        )
    )


class Policy(unittest.TestCase):
    def test_budget(self):
        costs = {"local": 1, "dual": 2}
        cal = {
            k: dict(split="cal", n=2000, failures=v)
            for k, v in [("local", 400), ("dual", 0)]
        }
        picked, _ = schedule(costs, cal, [0.00004, 0.008], 0.0001, 0.001)
        self.assertEqual(picked, ["local", "dual"])
        with self.assertRaises(ValueError):
            schedule(costs, cal, [1.0], 0, 0.001)
        cal["dual"]["split"] = "held"
        with self.assertRaises(ValueError):
            schedule(costs, cal, [0.00004], 0.0001, 0.001)


RECURRENCE = """
void scan(int n, double *y, const double *x) {
  for(int i=1;i<n;i++) y[i] = y[i-1] + x[i];
}
"""


@unittest.skipUnless(
    LLVM and os.getenv("ATFT_TEST_BUILD"), "requires LLVM, islpy and ATFT_TEST_BUILD"
)
class Fallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.d = Path(tmp.name)
        cls.tools = auto.front.build_tools(cls.d)
        cls.foot = auto.compile_footprint(cls.d)
        cls.cfg, cls.contract = auto.settings(auto.HERE / "fallback.yaml")
        cls.build = Path(os.environ["ATFT_TEST_BUILD"]).resolve()

    def compile(self, text, **options):
        path = self.d / self._testMethodName
        path.mkdir()
        src = path / "routine.c"
        src.write_text(text)
        ir, entries = auto.front.normalize(src, path, self.tools)
        work = path / "lib"
        work.mkdir()
        info = auto.resolve(
            work,
            ir,
            entries,
            next(iter(entries)),
            self.tools,
            self.foot,
            self.cfg,
            self.contract,
            self.build,
            **options
        )
        return work, info

    def test_preserve_projection(self):
        _, info = self.compile(
            (ROOT / "tests/fixtures/serial.c").read_text(), plan=True
        )
        self.assertEqual(info["outputs"], [11])
        self.assertNotIn("fallback", info)

    def test_effects_not_retried(self):
        with self.assertRaisesRegex(auto.Unsupported, "not replayable"):
            self.compile("extern void audit(double); void task(double *x){audit(*x);}")

    def test_address_dependent_on_input(self):
        with self.assertRaisesRegex(auto.Unsupported, "not replayable"):
            self.compile("void task(double *x,double *y){y[(int)x[0]]=1;}")

    def test_strict_abi_and_dimension_cache(self):
        d, info = self.compile(RECURRENCE)
        self.assertEqual(info["written"], [1])
        self.assertTrue(any(t.startswith("ATFT_DMR_GENERIC") for t in info["adaptive"]))
        lib = ct.CDLL(str(d / "protected.so"))
        self.assertFalse(hasattr(lib, "arm"))
        with self.assertRaises(ValueError):
            select(lib, "local")
        T = ct.c_double * 8
        for width in (3, 8, 4, 4, 3, 5, 6, 7, 8, 3):
            x, y = T(*([1] * 8)), T(*([10] * 8))
            lib.scan(width, y, x)
            self.assertEqual(list(y), [10 + i if i < width else 10 for i in range(8)])
            self.assertEqual(lib.atft_last_status(), 0)
            self.assertEqual(lib.protected_scan(width, x, x, ct.c_double(0.001)), -1)
        self.assertEqual(lib.protected_scan(8, x, x, ct.c_double(0.001)), -1)
        self.assertEqual(lib.protected_scan(0, x, y, ct.c_double(0.001)), -1)
        self.assertEqual(lib.protected_scan(1025, x, y, ct.c_double(0.001)), -1)

    def test_local_needs_explicit_opt_in(self):
        d, info = self.compile(RECURRENCE, budgeted=True)
        lib = ct.CDLL(str(d / "protected.so"))
        self.assertIn("local", info["modes"])
        self.assertEqual(info["default"], "dual")
        select(lib, "local")
        select(lib, "checked")
        select(lib, "dual")
