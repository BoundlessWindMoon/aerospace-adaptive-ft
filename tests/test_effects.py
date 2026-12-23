"""Exercise previously unseen identifiers and unsafe boundaries through auto.resolve."""

import ctypes as ct
from pathlib import Path
import os
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/transparent"))
try:
    import auto
    import effects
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


SOURCE = r"""
#include <math.h>
#include <stdlib.h>
static void combine(int n, int *p, const signed char *q) {
    for (int i = 0; i < n; i++)
        p[i] = p[i] > q[i] ? p[i] : q[i];
}
void arbitrary(int k, int *b, signed char *c) { combine(k,b,c); }
void increment(int k, int *b, int *c) {
    for (int i=0; i<k; ++i)
        for (int j=0; j<k; ++j) b[i*k+j] = c[i*k+j]+7;
}
void bounded(int n, double *x) {
    double t[4];
    for (int i=0; i<n; i++) t[i]=x[i]*2;
    for (int i=0; i<n; i++) x[i]=t[n-1-i];
}
void allocated(int n, double *x, double *y) {
    double *t=malloc(n*sizeof(*t));
    for(int i=0;i<n;i++) t[i]=sqrt(x[i]);
    for(int i=0;i<n;i++) y[i]=t[n-1-i];
    free(t);
}
void short_alloc(int n, int *x) {
    int *t=malloc((n-1)*sizeof(*t));
    for(int i=0;i<n;i++) t[i]=x[i]+1;
    for(int i=0;i<n;i++) x[i]=t[n-1-i];
    free(t);
}
extern void log_value(int);
static void helper(int x) { if(x) log_value(x); }
void output(int *x) { helper(*x); *x=1; }
void scatter(int *x, int *y) { y[x[0]]=1; }
void loop(int *x, int *y) { for(int i=0; i<x[0]; i++) y[i]=0; }
int global;
void state(int *x) { global+=1; *x=global; }
void escaping(int **x) { *x=malloc(sizeof(int)); }
void unsettled(int *x) { int *p=malloc(64); p[0]=1; *x=p[0]; }
void io(volatile int *x) { *x=3; }
void before(int *x) { x[-1]=5; x[2]=6; }
void resized(int n, int *x) {
    for (int i=0; i<n; ++i) x[i]+=4;
}
"""


@unittest.skipUnless(
    LLVM and os.getenv("ATFT_TEST_BUILD"), "requires LLVM, islpy and ATFT_TEST_BUILD"
)
class Effects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.d = Path(tmp.name)
        cls.tools = auto.front.build_tools(cls.d)
        cls.foot = auto.compile_footprint(cls.d)
        cls.scanner = effects.build_scanner(cls.d)
        cls.cfg, cls.contract = auto.settings(auto.HERE / "fallback.yaml")
        cls.build = Path(os.environ["ATFT_TEST_BUILD"]).resolve()
        src = cls.d / "unseen.c"
        src.write_text(SOURCE)
        cls.ir, cls.entries = auto.front.normalize(src, cls.d, cls.tools)

    def compile(self, entry, **options):
        folder = self.d / self._testMethodName / entry
        folder.mkdir(parents=True)
        info = auto.resolve(
            folder,
            self.ir,
            self.entries,
            entry,
            self.tools,
            self.foot,
            self.cfg,
            self.contract,
            self.build,
            scanner=self.scanner,
            **options
        )
        self.assertEqual(info["backend"], "effects")
        self.assertEqual(info["modes"], ["dual"])
        return folder, info

    def test_unsafe_effects(self):
        for entry in (
            "output",
            "scatter",
            "loop",
            "state",
            "escaping",
            "unsettled",
            "io",
        ):
            with self.subTest(entry=entry), self.assertRaisesRegex(
                auto.Unsupported, "not replayable"
            ):
                self.compile(entry, plan=True)

    def test_plan_is_not_executable(self):
        folder, info = self.compile("allocated", plan=True)
        self.assertFalse((folder / "protected.so").exists())
        self.assertEqual(info["scratch"], ["heap"])
        self.assertEqual(info["math"], ["sqrt"])

    def test_helper_mixed_width_and_cache(self):
        folder, info = self.compile("arbitrary", budgeted=True)
        self.assertEqual(info["elements"], ["", "i32", "i8"])
        lib = ct.CDLL(str(folder / "protected.so"))
        self.assertEqual(lib.atft_set_mode(1), -1)
        self.assertEqual(lib.atft_set_mode(2), -1)
        self.assertEqual(lib.atft_set_mode(0), 0)
        self.assertFalse(hasattr(lib, "capture"))
        for n in (4, 2, 2, 4):
            b = (ct.c_int * 4)(1, -4, 8, 5)
            c = (ct.c_byte * 4)(3, -1, 7, 9)
            lib.arbitrary(n, b, c)
            self.assertEqual(list(b), [3, -1, 8, 9 if n == 4 else 5])
            self.assertEqual(lib.atft_last_status(), 0)
        tol = ct.c_double(0.001)
        self.assertEqual(lib.protected_arbitrary(4, b, b, tol), -1)
        self.assertEqual(lib.protected_arbitrary(4, b, None, tol), -1)
        self.assertEqual(lib.protected_arbitrary(0, b, c, tol), -1)
        self.assertEqual(lib.protected_arbitrary(4, b, c, ct.c_double(0)), -1)

    def test_private_bounds_before_execution(self):
        folder, _ = self.compile("bounded")
        lib = ct.CDLL(str(folder / "protected.so"))
        x = (ct.c_double * 5)(1, 2, 3, 4, 5)
        for n, status in ((5, -1), (4, 0), (5, -1)):
            self.assertEqual(lib.protected_bounded(n, x, ct.c_double(0.001)), status)
            self.assertEqual(lib.atft_last_status(), status)
        self.assertEqual(list(x), [8, 6, 4, 2, 5])

    def test_repeated_invalid_shapes_and_eviction(self):
        folder, _ = self.compile("bounded")
        lib = ct.CDLL(str(folder / "protected.so"))
        for n in (4, 2, 5, 5, 2, 3, 1, 6, 4, 6, 2, 3):
            x = (ct.c_double * 6)(1, 2, 3, 4, 5, 6)
            expected = list(x)
            if n <= 4:
                expected[:n] = [2 * v for v in reversed(expected[:n])]
            self.assertEqual(
                lib.protected_bounded(n, x, ct.c_double(0.001)), 0 if n <= 4 else -1
            )
            self.assertEqual(list(x), expected)

    def test_index_facts_do_not_apply_to_corrupted_data(self):
        folder, _ = self.compile("increment")
        body = (folder / "replay.ll").read_text()
        extent = (folder / "extent.ll").read_text()
        self.assertIn("ptr noalias", body)
        self.assertRegex(body, r"mul nsw i32")
        self.assertNotRegex(body, r"add nsw i32 [^,]+, 1\b")
        self.assertRegex(body, r"add i32 [^,]+, 7\b")
        self.assertNotIn("add nsw", extent)
        lib = ct.CDLL(str(folder / "protected.so"))
        src = (ct.c_int * 4)(1, 2, 3, 4)
        out = (ct.c_int * 4)()
        lib.increment(2, out, src)
        self.assertEqual(list(out), [8, 9, 10, 11])
        self.assertEqual(lib.protected_increment(2, src, src, ct.c_double(0.001)), -1)
        folder, _ = self.compile("short_alloc")
        lib = ct.CDLL(str(folder / "protected.so"))
        z = (ct.c_int * 4)(4, 3, 2, 1)
        self.assertEqual(lib.protected_short_alloc(4, z, ct.c_double(0.001)), -1)
        self.assertEqual(list(z), [4, 3, 2, 1])

    def test_negative_offset_and_capacity_limit(self):
        folder, _ = self.compile("before")
        lib = ct.CDLL(str(folder / "protected.so"))
        data = (ct.c_int * 4)(1, 2, 3, 4)
        tol = ct.c_double(0.001)
        self.assertEqual(lib.protected_before(ct.byref(data, 4), tol), -1)
        self.assertEqual(list(data), [1, 2, 3, 4])
        self.cfg = dict(self.cfg, max_snapshot_bytes=8)
        folder, _ = self.compile("resized")
        lib = ct.CDLL(str(folder / "protected.so"))
        for n, status in ((3, -1), (2, 0), (4, -1), (1, 0)):
            self.assertEqual(lib.protected_resized(n, data, tol), status)
        self.assertEqual(list(data), [9, 6, 3, 4])

    def test_trusted_math_and_readonly_input(self):
        folder, info = self.compile("allocated")
        effects.generate(folder, info, trial=True)
        lib = ct.CDLL(str(folder / "trial.so"), use_errno=True)
        x = (ct.c_double * 3)(4, 9, 16)
        y = (ct.c_double * 3)()
        lib.arm(0, 1, ct.c_size_t(0), 63)
        ct.set_errno(17)
        lib.allocated(3, x, y)
        self.assertEqual(ct.get_errno(), 17)
        self.assertEqual(lib.atft_last_status(), 1)
        self.assertEqual(lib.hit_count(), 1)
        self.assertEqual(list(y), [4, 3, 2])
        # Only outputs are repaired. A read-only source may remain corrupted.
        self.assertEqual(list(x), [-4, 9, 16])
