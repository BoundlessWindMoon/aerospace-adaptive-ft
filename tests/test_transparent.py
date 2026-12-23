"""The protection contract must survive argument renaming, stripping and output order."""

import ctypes as ct
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/transparent"))
try:
    import compile as compiler
    import auto
except ModuleNotFoundError as exc:
    if exc.name != "islpy":
        raise
    AVAILABLE = False
else:
    AVAILABLE = all(
        shutil.which(tool + "-15")
        for tool in (
            "llvm-config",
            "clang++",
            "clang",
            "opt",
            "llvm-extract",
            "llvm-objcopy",
        )
    )

PAIR = """
void indirect(double *first, int n, const double *mystery, double *last) {
    for(int i=0; i<n; ++i) first[i] += mystery[i];
    for(int i=0; i<n; ++i) last[i] = mystery[i];
}
"""


@unittest.skipUnless(AVAILABLE, "requires LLVM 15 and islpy")
class Transparent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.d = Path(tmp.name)
        cls.tools = compiler.build_tools(cls.d)
        cls.cfg = compiler.policy(compiler.HERE / "policy.yaml")

    def prepare(self, body=PAIR):
        d = self.d / self._testMethodName
        d.mkdir()
        src = d / "input.c"
        src.write_text(body)
        ir, entries = compiler.normalize(src, d, self.tools)
        return d, ir, entries

    def test_stripped_argument_names(self):
        d, ir, entries = self.prepare()
        ordinary = compiler.analyze(ir, entries, "indirect", self.tools, self.cfg)[0]
        stripped = d / "stripped.ll"
        subprocess.run(
            ["opt-15", "-passes=strip", "-S", ir, "-o", stripped], check=True
        )
        ir, entries = compiler.normalize(stripped, d, self.tools)
        same = compiler.analyze(ir, entries, "indirect", self.tools, self.cfg)[0]
        self.assertEqual(same["names"], [""] * 4)
        self.assertEqual(same["outputs"], [0, 3])
        self.assertEqual(same["entry_inputs"], [2])
        for key in ("outputs", "entry_inputs", "sources", "policies", "checker_backup"):
            self.assertEqual(same[key], ordinary[key])

    @unittest.skipUnless(os.getenv("ATFT_TEST_BUILD"), "requires AdaptiveFT build")
    def test_shared_exact_reference(self):
        d, ir, entries = self.prepare()
        for model, limit, expected in (
            ("unknown", 1 << 20, "adaptive.ll"),
            ("cell", 1 << 20, "base.ll"),
            ("cell", 8, "pruned.ll"),
        ):
            cfg = dict(self.cfg, local_model=model)
            work = d / expected
            work.mkdir()
            info = auto.project(
                work,
                ir,
                compiler.analyze(ir, entries, "indirect", self.tools, cfg),
                cfg,
                Path(os.environ["ATFT_TEST_BUILD"]).resolve(),
                self.tools,
                hooks=True,
                limit=limit,
            )
            self.assertEqual(info["primary"], expected)
            if limit == 8:
                self.assertEqual(info["selection"]["method"], "projection")
                continue
            self.assertEqual(info["backend"], "exact")
            self.assertEqual(info["checker_backup"], [0, 2])
            self.assertEqual(info["workspace_slots"], [0, 2, 3])
            self.assertTrue(info["candidate_local"])
            self.assertEqual(bool(info["adaptive"]), model == "unknown")
            lib = ct.CDLL(str(work / "protected.so"))
            lib.indirect.restype = None
            T = ct.c_double * 4
            for site in range(len(info["event_slots"])):
                for bit in (0, 63):
                    a, x, b = T(3, 4, 5, 99), T(2, 2, 2, 99), T(7, 7, 7, 99)
                    lib.atft_test_flip(site, 2, bit)
                    lib.indirect(a, 3, x, b)
                    self.assertEqual(lib.atft_test_hits(), 1)
                    if bit == 0:
                        self.assertEqual(lib.atft_last_status(), 0)
                        self.assertAlmostEqual(a[2], 7)
                        self.assertAlmostEqual(b[2], 2)
                        self.assertEqual((a[3], b[3]), (99, 99))
                    else:
                        self.assertEqual(lib.atft_last_status(), 1)
                        self.assertEqual(list(a), [5, 6, 7, 99])
                        self.assertEqual(list(b), [2, 2, 2, 99])
            self.assertEqual(lib.protected_indirect(a, 3, x, a, ct.c_double(0.01)), -1)
            self.assertEqual(lib.protected_indirect(a, 3, x, b, ct.c_double(0)), -1)

            # A difference in one terminal must not be diluted by the other
            # terminal's much larger norm. An exponent flip can also produce inf.
            for bit, expected in ((47, 1), (62, 2)):
                a, x, b = T(1e14, 1e14, 1e14), T(1, 1, 1), T()
                lib.atft_test_flip(info["event_slots"].index(3), 0, bit)
                lib.indirect(a, 3, x, b)
                self.assertEqual(lib.atft_last_status(), expected)
                self.assertEqual(list(b), [1, 1, 1, 0])

    @unittest.skipUnless(os.getenv("ATFT_TEST_BUILD"), "requires AdaptiveFT build")
    def test_direct_rectangular_delivery_and_plan(self):
        d, ir, entries = self.prepare(
            """
        void copy(int rows, int cols, double *a, double *x, double *y) {
            for(int i=0;i<rows;++i){
                y[i]=0;
                for(int j=0;j<cols;++j) y[i]+=a[i*cols+j]*x[j];
            }
        }
        """
        )
        cfg, contract = auto.settings(compiler.HERE / "system.yaml")
        seen = []
        for plan in (True, False):
            work = d / str(plan)
            work.mkdir()
            info = auto.resolve(
                work,
                ir,
                entries,
                "copy",
                self.tools,
                None,
                cfg,
                contract,
                Path(os.environ["ATFT_TEST_BUILD"]).resolve(),
                plan=plan,
            )
            seen.append(info["selection"])
            self.assertEqual((work / "protected.so").exists(), not plan)
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(seen[0]["method"], "exact")
        lib = ct.CDLL(str(work / "protected.so"))
        self.assertFalse(hasattr(lib, "atft_test_flip"))
        a = (ct.c_double * 6)(1, 2, 3, 4, 5, 6)
        x = (ct.c_double * 3)(2, 3, 4)
        out = (ct.c_double * 3)(-1, -1, -1)
        lib.copy(2, 3, a, x, out)
        self.assertEqual(list(out), [20, 47, -1])

    def test_stronger_scope_cannot_silently_fall_back(self):
        d, ir, entries = self.prepare((ROOT / "tests/fixtures/serial.c").read_text())
        plain = compiler.analyze(
            ir, entries, "serial", self.tools, dict(self.cfg, sources="completed")
        )[0]
        self.assertEqual(plain["trusted_readonly"], [5, 6, 7, 8])
        with self.assertRaisesRegex(compiler.Unsupported, "no separable matrix"):
            compiler.analyze(
                ir, entries, "serial", self.tools, self.cfg, projection_only=True
            )
        extended = compiler.analyze(ir, entries, "serial", self.tools, self.cfg)[0]
        self.assertEqual(extended["trusted_readonly"], [])
        self.assertEqual(extended["compare_inputs"], [5, 6, 7, 8])
        self.assertEqual(extended["checker_backup"], [5, 6, 7, 8])

    def test_cannot_discard_bad_second_sink(self):
        d, ir, entries = self.prepare(
            PAIR.replace("last[i] = mystery[i]", "last[i] = mystery[i+1]")
        )
        with self.assertRaises(compiler.Unsupported):
            compiler.analyze(ir, entries, "indirect", self.tools, self.cfg)

    def test_residual_proof_requires_complete_snapshots(self):
        _, ir, entries = self.prepare((ROOT / "tests/fixtures/serial.c").read_text())
        analysis = compiler.analyze(ir, entries, "serial", self.tools, self.cfg)
        cfg = dict(self.cfg, local_model="cell")
        self.assertIsNone(auto.residual_proof(analysis, self.cfg))
        self.assertIsNone(auto.residual_proof(analysis, dict(cfg, sources="completed")))
        self.assertEqual(auto.residual_proof(analysis, cfg)["eligible"], [9, 10, 11])
        for field in (
            "entry_inputs",
            "checker_backup",
            "checker_snapshots",
            "compare_inputs",
            "event_slots",
        ):
            incomplete = dict(analysis[0])
            incomplete[field] = incomplete[field][:-1]
            with self.subTest(field=field), self.assertRaisesRegex(
                compiler.Unsupported, "coverage"
            ):
                auto.residual_proof((incomplete, *analysis[1:]), cfg)

    @unittest.skipUnless(os.getenv("ATFT_TEST_BUILD"), "requires AdaptiveFT build")
    def test_input_comparison_survives_local_pruning(self):
        d, ir, entries = self.prepare((ROOT / "tests/fixtures/serial.c").read_text())
        work = d / "system"
        work.mkdir()
        cfg = dict(self.cfg, local_model="cell")
        analysis = compiler.analyze(ir, entries, "serial", self.tools, cfg)
        info = auto.project(
            work,
            ir,
            analysis,
            cfg,
            Path(os.environ["ATFT_TEST_BUILD"]).resolve(),
            self.tools,
            hooks=True,
        )
        self.assertEqual(info["pruning"]["compared_inputs"], [5, 6, 7, 8])
        self.assertEqual([a[0] for a in info["pruning"]["actions"]], ["drop"] * 3)
        lib = ct.CDLL(str(work / "protected.so"))
        lib.serial.restype = None
        matrix = ct.c_double * 4
        for site in range(len(info["event_slots"])):
            buf = [matrix(1, 0, 0, 1) for _ in range(4)] + [matrix() for _ in range(3)]
            lib.atft_test_flip(site, 0, 63)
            lib.serial(2, 2, 2, 2, 2, *buf)
            self.assertEqual(lib.atft_test_hits(), 1)
            self.assertIn(lib.atft_last_status(), (1, 2))
            self.assertEqual(list(buf[-1]), [1, 0, 0, 1])

    @unittest.skipUnless(
        os.getenv("ATFT_TEST_BUILD"), "set ATFT_TEST_BUILD for integration"
    )
    def test_original_abi_replay_restores_accumulator(self):
        d, ir, entries = self.prepare()
        work = d / "test"
        work.mkdir()
        plans = compiler.analyze(ir, entries, "indirect", self.tools, self.cfg)
        info = compiler.emit(
            work,
            ir,
            plans,
            self.cfg,
            Path(os.environ["ATFT_TEST_BUILD"]).resolve(),
            self.tools,
            True,
        )
        lib = ct.CDLL(str(work / "protected.so"))
        array = ct.c_double * 3
        fn = lib.indirect
        fn.argtypes = [
            ct.POINTER(ct.c_double),
            ct.c_int,
            ct.POINTER(ct.c_double),
            ct.POINTER(ct.c_double),
        ]
        fn.restype = None
        for site in range(len(info["event_slots"])):
            first, x, last = array(2, 4, 8), array(1, 2, 3), array()
            lib.atft_test_flip(site, 0, 62)
            fn(first, 3, x, last)
            self.assertEqual(lib.atft_test_hits(), 1)
            self.assertIn(lib.atft_last_status(), (1, 2))
            self.assertEqual(list(first), [3, 6, 11])
            self.assertEqual(list(last), [1, 2, 3])

    @unittest.skipUnless(
        os.getenv("ATFT_TEST_BUILD"), "set ATFT_TEST_BUILD for integration"
    )
    def test_original_single_output_pruning(self):
        d, ir, entries = self.prepare((ROOT / "tests/fixtures/serial.c").read_text())
        work = d / "test"
        work.mkdir()
        cfg = dict(self.cfg, local_model="cell", sources="completed")
        plans = compiler.analyze(ir, entries, "serial", self.tools, cfg)
        info = compiler.emit(
            work,
            ir,
            plans,
            cfg,
            Path(os.environ["ATFT_TEST_BUILD"]).resolve(),
            self.tools,
        )
        self.assertEqual([r[0] for r in info["pruning"]["actions"]], ["drop"] * 3)
        self.assertFalse(hasattr(ct.CDLL(str(work / "protected.so")), "atft_test_flip"))
