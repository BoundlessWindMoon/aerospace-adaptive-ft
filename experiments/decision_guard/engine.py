"""Build the LLVM prefix, expose the compiled checks and replay every single-bit event."""
import csv
import ctypes as ct
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import subprocess

import numpy as np

from train import BUILD, ROOT, D, H, K

HERE = Path(__file__).resolve().parent
POLICIES = ("native", "repeat", "layer", "select", "adaptive", "head")
SITES = {"pre": H*32, "hidden": H*8, "score": K*32}
COUNTS = ("events", "wrong", "skipped", "neurons", "head_replays", "full_replays",
          "local_repairs", "third_runs")


def save(path, rows):
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def build():
    BUILD.mkdir(parents=True, exist_ok=True)

    def run(*args):
        return subprocess.run(args, cwd=BUILD, check=True, text=True, capture_output=True)

    try:
        llvm = run("llvm-config-15", "--cmakedir").stdout.strip()
        run("cmake", "-S", ROOT, "-B", "llvm", f"-DLLVM_DIR={llvm}")
        run("cmake", "--build", "llvm", "--target", "AdaptiveFTPass", "-j2")
        opts = ["clang++-15", "-std=c++17", "-march=native", "-O3", "-fPIC",
                "-fno-exceptions", "-Wall", "-Wextra"]
        run(*opts, "-S", "-emit-llvm", "-Xclang", "-disable-llvm-passes",
            HERE / "model.cc", "-o", "input.ll")
        run("opt-15", "-passes=mem2reg", "input.ll", "-S", "-o", "ssa.ll")
        proc = run("opt-15", "-load-pass-plugin=llvm/libAdaptiveFTPass.so",
                   "-passes=atft-decision-prefix<dg_argmax>,verify", "-S", "ssa.ll", "-o", "generated.ll")
        if proc.stderr.strip() != "ATFT_DECISION_PREFIX,dg_predict,dg_argmax,__atft_prefix_dg_predict":
            raise RuntimeError(f"Unrecognized decision boundary {proc.stderr}")
        # Keep independent checks in another translation unit. No LTO.
        run(*opts, "-c", "generated.ll", "-o", "model.o")
        run(*opts, "-shared", "-Wl,-Bsymbolic", "-Wl,-z,defs", "model.o",
            HERE / "guard.cc", "-o", "guard.so")
        return proc.stderr.strip()
    except subprocess.CalledProcessError as err:
        raise RuntimeError(err.stdout + err.stderr) from err


def buf(v):
    if not v.flags.c_contiguous:
        raise ValueError("Contiguous array required")
    return v.ctypes.data


class Engine:
    def __init__(self, m):
        spec = {"a": ((H,D), np.int8), "b": ((H,), np.int32),
                "w": ((K,H), np.int8), "v": ((K,), np.int32)}
        for k, (shape, dtype) in spec.items():
            if m[k].shape != shape or m[k].dtype != dtype:
                raise ValueError(f"Bad parameter {k}")
        if any(abs(m[k].astype(np.int64)).max() > (1 << 28) for k in ("b", "v")):
            raise ValueError("Bias outside certified accumulator range")
        if not 0 < int(m['mult']) <= 2**31-1:
            raise ValueError("Invalid quantization multiplier")
        lib = self.lib = ct.CDLL(str(BUILD / "guard.so"))
        p, i = ct.c_void_p, ct.c_int
        lib.dg_plan.argtypes = [p]*4 + [i]
        lib.dg_plan.restype = p
        lib.dg_free.argtypes = [p]
        lib.dg_audit.argtypes = [p,p,i,i,p]
        lib.dg_batch.argtypes = [p,p,p,i,i,p]
        lib.dg_observe.argtypes = [p]*7
        lib.dg_free.restype = lib.dg_batch.restype = lib.dg_audit.restype = None
        self.ptr = lib.dg_plan(*(buf(m[k]) for k in spec), int(m['mult']))

    def close(self):
        if self.ptr:
            self.lib.dg_free(self.ptr)
            self.ptr = None

    def observe(self, x):
        z, h = np.empty(H,np.int32), np.empty(H,np.uint8)
        y, mark = np.empty(K,np.int32), np.empty(H,np.uint8)
        quick = ct.c_int()
        b = self.lib.dg_observe(self.ptr, buf(x), buf(z), buf(h), buf(y), buf(mark), ct.byref(quick))
        return b, z, h, y, mark, quick.value


def _audit(args):
    model, split, x, site = args
    engine = Engine(model)
    totals = np.zeros((len(POLICIES), len(COUNTS)), dtype=np.int64)
    engine.lib.dg_audit(engine.ptr, buf(x), len(x), site, buf(totals))
    engine.close()
    return split, site, totals


def audit(m, data, workers):
    counts = {s: np.zeros((len(SITES),len(POLICIES),len(COUNTS)),np.int64)
              for s in ("cal", "held")}
    jobs = [(m, s, block, j) for s in counts for j in range(len(SITES))
            for block in np.array_split(data[s][0], 4*workers)]
    with ProcessPoolExecutor(workers) as pool:
        for s, j, t in pool.map(_audit, jobs):
            counts[s][j] += t
    rows = []
    for split, values in counts.items():
        for (site, width), matrix in zip(SITES.items(), values):
            assert (matrix[:, 0] == len(data[split][0])*width).all()
            assert (matrix[1:5, 1] == 0).all()
            assert matrix[5, 1] == (0 if site == "score" else matrix[0, 1])
            for name, line in zip(POLICIES, matrix):
                rows.append(dict(split=split, site=site, policy=name, **dict(zip(COUNTS, line))))
    return rows
