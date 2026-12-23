"""Optional LLVM integration tests. Review-only CI has no compiler requirement."""

import ctypes as ct
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tests/fixtures/serial.c"
sys.path.insert(0, str(ROOT / "experiments"))
try:
    from closed_loop.protect import Unsupported, compile_regions, discover, protect
except ModuleNotFoundError as exc:
    if exc.name != "islpy":
        raise
    HAS_TOOLS = False
else:
    HAS_TOOLS = all(
        shutil.which(c + "-15") for c in ("clang", "clang++", "opt", "llvm-config", "llvm-extract")
    )


@unittest.skipUnless(HAS_TOOLS, "requires LLVM 15 and islpy")
class Automation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        cls.exe = compile_regions(cls.base)

    def kernel(self, source, entry="serial", **kwargs):
        tmp = TemporaryDirectory(dir=self.base)
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        src = path / "kernel.c"
        src.write_text(source)
        d = path / "guard"
        info = protect(src, entry, d, exe=self.exe, **kwargs)
        return d, info

    def test_reordered_abi_without_registration(self):
        # Same graph, new function and buffer names, columns before rows,
        # delivery first and intermediate parameters in reverse order.
        src = SOURCE.read_text().replace(
            "serial(int m, int k, int p, int r, int n,",
            "unlisted(double *result, int n, int k, int p, int r, int m,",
        )
        src = src.replace("double *P, double *Q, double *Y", "double *right, double *left")
        src = src.replace("Q[", "right[").replace("P[", "left[").replace("Y[", "result[")
        d, info = self.kernel(src, "unlisted")
        self.assertEqual(info["output"], 0)
        self.assertEqual(info["sources"], [11, 10])
        self.assertEqual(info["policy"], "by_j")
        symbols = subprocess.check_output(
            ["nm", "-D", "--defined-only", d / "protected.so"], text=True
        )
        self.assertEqual([s.split()[-1] for s in symbols.splitlines()], ["protected_unlisted"])
        lib = ct.CDLL(str(d / "protected.so"))
        call = lib.protected_unlisted
        ptr = ct.POINTER(ct.c_double)
        call.argtypes = [ptr] + [ct.c_int] * 5 + [ptr] * 6 + [ct.c_double]
        m, k, p, r, n = 3, 5, 2, 7, 4
        rng = np.random.default_rng(31)
        a, b, c, e = [rng.random(shape) for shape in ((m, k), (k, p), (p, r), (r, n))]
        y, u, v = [np.zeros(shape) for shape in ((m, n), (m, p), (m, r))]
        data = [x.ctypes.data_as(ptr) for x in (y, a, b, c, e, v, u)]
        self.assertEqual(call(data[0], n, k, p, r, m, *data[1:], 0.001), 0)
        np.testing.assert_allclose(y, a @ b @ c @ e, rtol=1e-13)
        # Different starts but overlapping allocation, rejected before any writes.
        u_alias = y.ravel()[1:].ctypes.data_as(ptr)
        self.assertEqual(call(data[0], n, k, p, r, m, *data[1:-1], u_alias, 0.001), -1)
        self.assertEqual(call(data[0], n, k, p, r, 0, *data[1:], 0.001), -1)
        self.assertEqual(call(data[0], n, k, p, r, m, *data[1:], 0.0), -1)

    def test_numbering_and_contracts(self):
        d, info = self.kernel(SOURCE.read_text(), output="Y", test_hooks=True)
        self.assertEqual(info["event_slots"], [9, 10, 11])
        for step in ["strip", "instnamer"]:
            subprocess.run(
                ["opt-15", "-passes=" + step, "-S", d / "region.ll", "-o", d / "next.ll"],
                check=True,
            )
            other, _, _ = discover(self.exe, d / "next.ll", "serial")
            for k in ("sources", "output", "policy", "shapes", "checker_snapshots"):
                self.assertEqual(other[k], info[k])
        for bad in ([1, 2], [1, 1, 2], [1, -1, 2], [0, False, 2]):
            with self.assertRaisesRegex(Unsupported, "event binding"):
                discover(self.exe, d / "region.ll", "serial", bad)
        with self.assertRaisesRegex(Unsupported, "delivery buffer"):
            discover(self.exe, d / "region.ll", "serial", output="P")
        with self.assertRaisesRegex(Unsupported, "read-only"):
            discover(self.exe, d / "region.ll", "serial", inputs=["Q"])

    def test_reject_unproven_boundaries(self):
        src = SOURCE.read_text()
        bad = {
            "flat stride": src.replace("A[i*k+t]", "A[i*(k+1)+t]"),
            "rewritten after consumption": src.rsplit("}", 1)[0] + "for(int i=0;i<m;i++) P[i]=0; }",
            "one delivered buffer": src.rsplit("}", 1)[0] + "for(int i=0;i<m;i++) A[i]=0; }",
            "conditional stage": src.replace("    for", "    if (m>3) for", 1),
        }
        for reason, code in bad.items():
            with self.subTest(reason=reason), self.assertRaisesRegex(Unsupported, reason):
                self.kernel(code)

    def test_multiple_sinks_and_one_shot_injection(self):
        src = """
        void split(int m, int n, double *x, double *y, double *z, double *w) {
            for(int i=0;i<m;i++) {
                y[i]=0;
                z[i]=0;
                for(int j=0;j<n;j++) {
                    y[i]+=x[i*n+j]*w[j];
                    z[i]+=x[i*n+j]*w[j];
                }
            }
        }"""
        with self.assertRaisesRegex(Unsupported, "one delivered buffer"):
            self.kernel(src, "split", inputs=["x"])
        d, info = self.kernel(src, "split", inputs=["x"], output="y", test_hooks=True)
        self.assertEqual(info["event_slots"], [3, 2])
        lib = ct.CDLL(str(d / "protected.so"))
        call = lib.protected_split
        ptr = ct.POINTER(ct.c_double)
        call.argtypes = [ct.c_int, ct.c_int, ptr, ptr, ptr, ptr, ct.c_double]
        x, y, z = (ct.c_double * 6)(*range(1, 7)), (ct.c_double * 2)(), (ct.c_double * 2)()
        w = (ct.c_double * 3)(1, 1, 1)
        lib.atft_test_flip.restype = None
        lib.atft_test_flip(1, 6, 63)
        self.assertEqual(call(2, 3, x, y, z, w, 0.001), -1)
        self.assertEqual(lib.atft_test_hits(), 0)
        lib.atft_test_flip(1, 0, 63)
        self.assertIn(call(2, 3, x, y, z, w, 0.001), (1, 2))
        self.assertEqual(lib.atft_test_hits(), 1)
        self.assertEqual(list(y), [6, 15])

    @unittest.skipUnless(os.getenv("ATFT_TEST_BUILD"), "set ATFT_TEST_BUILD to the CMake build")
    def test_adaptive_entry_and_missing_root(self):
        build = Path(os.environ["ATFT_TEST_BUILD"]).resolve()
        d, info = self.kernel(SOURCE.read_text(), adaptive_build=build)
        self.assertEqual(
            sum(s.startswith("ATFT_ABFT_INSERTED,serial,") for s in info["adaptive"]), 3
        )
        symbols = subprocess.check_output(
            ["nm", "-D", "--defined-only", d / "protected.so"], text=True
        )
        self.assertEqual([s.split()[-1] for s in symbols.splitlines()], ["protected_serial"])
        lib = ct.CDLL(str(d / "protected.so"))
        call = lib.protected_serial
        ptr = ct.POINTER(ct.c_double)
        call.argtypes = [ct.c_int] * 5 + [ptr] * 7 + [ct.c_double]
        arrays = [(ct.c_double * 4)(1, 2, 3, 4) for _ in range(7)]
        self.assertEqual(call(2, 2, 2, 2, 2, *arrays, 0.01), 0)
        np.testing.assert_equal(list(arrays[-1]), [199.0, 290.0, 435.0, 634.0])
        p = subprocess.run(
            [
                "opt-15",
                f"-load-pass-plugin={build}/libAdaptiveFTPass.so",
                "-passes=adaptive-ft,verify",
                "-atft-entry=not_present",
                d / "region.ll",
                "-disable-output",
            ],
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("invalid -atft-entry", p.stderr)

    def test_activation_is_checked_before_using_the_radius(self):
        src = """
        void tail(int a,int b,int c,double *x,double *z,double *w,double *y) {
            for(int i=0;i<c;i++) for(int j=0;j<b;j++) z[i*b+j]=x[i*b+j];
            for(int i=0;i<a;i++) for(int j=0;j<b;j++) y[i*b+j]=0;
            for(int i=0;i<a;i++) for(int j=0;j<b;j++)
                for(int t=0;t<c;t++) y[i*b+j]+=w[i*c+t]*z[t*b+j];
            for(int i=0;i<a*b;i++) if(y[i]<0) y[i]=0;
        }"""
        with self.assertRaisesRegex(Unsupported, "downstream task contract"):
            self.kernel(src, "tail")
        with self.assertRaisesRegex(Unsupported, "activation store"):
            self.kernel(src.replace("y[i]=0", "y[i]=1"), "tail")


if __name__ == "__main__":
    unittest.main()
