"""Call the ordinary ABI on clean and fault-injected copies of each fallback."""

import ctypes as ct
import os
from pathlib import Path
import subprocess
from statistics import median
import numpy as np

from schedule import select, schedule

P = ct.POINTER(ct.c_double)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def invoke(path, entry, sig):
    lib = ct.CDLL(str(path))
    call = getattr(lib, entry)
    call.argtypes = [dict(int=ct.c_int, ptr=P, double=ct.c_double)[k] for k in sig]
    call.restype = None
    return lib, call


class Program:
    def __init__(self, d, info):
        self.d = d
        self.info = info
        self.ports = info["buffers"]
        self.written = info["written"]
        self.sig = info["signature"]
        self.name = info["function"]
        subprocess.run(
            [
                "clang-15",
                "-O3",
                "-ffp-contract=off",
                "-fPIC",
                "-shared",
                "region.ll",
                "-lm",
                "-Wl,-z,defs",
                "-o",
                "native.so",
            ],
            cwd=d,
            check=True,
        )
        _, self.native = invoke(d / "native.so", self.name, self.sig)
        self.clean, self.run = invoke(d / "protected.so", self.name, self.sig)
        self.fi, self.target = invoke(d / "trial.so", self.name, self.sig)
        require(not hasattr(self.clean, "arm"), "trial hooks in release")
        self.fi.arm.argtypes = [ct.c_int, ct.c_int, ct.c_size_t, ct.c_int]
        self.fi.arm.restype = None

    def setup(self, n, seed):
        self.n = n
        sizes = (ct.c_uint64 * len(self.sig))()
        dim = (ct.c_int * len(self.sig))(*(n if t == "int" else 0 for t in self.sig))
        require(not self.fi.sizes(dim, sizes), "extent error")
        self.size = {i: int(sizes[i]) for i in self.ports}
        require(
            all(0 < k <= n**3 for k in self.size.values()),
            "outside experiment allocation",
        )
        rng = np.random.default_rng(seed)
        self.arr = {i: rng.uniform(-0.7, 0.7, n**3 + 16) for i in self.ports}
        # Common, nonzero diagonal for all arrays. No kernel-specific preprocessing.
        for a in self.arr.values():
            a[: n * n : n + 1] += n
        self.start = {i: v.copy() for i, v in self.arr.items()}
        self.args = [
            self.arr[i].ctypes.data_as(P) if t == "ptr" else n if t == "int" else 1.125
            for i, t in enumerate(self.sig)
        ]
        self.native(*self.args)
        self.gold = {i: v.copy() for i, v in self.arr.items()}
        self.limits = {
            i: self.info["contract"]["tolerance"] * np.linalg.norm(v[: self.size[i]])
            for i, v in self.gold.items()
            if i in self.written
        }
        require(all(np.isfinite(v) for v in self.limits.values()), "nonfinite oracle")
        for i in self.ports:
            j = self.size[i] if i in self.written else 0
            require(
                np.array_equal(self.start[i][j:], self.gold[i][j:]), "unaccounted write"
            )
        for lib, fn in ((self.clean, self.run), (self.fi, self.target)):
            for mode in self.info["modes"]:
                select(lib, mode)
                if lib is self.fi:
                    self.fi.arm(-1, 0, 0, 0)
                self.reset()
                fn(*self.args)
                require(
                    self.exact() and lib.atft_last_status() in (0, 1),
                    "clean call differs " + self.name + " " + mode,
                )

    def reset(self):
        for i, a in self.arr.items():
            a[:] = self.start[i]

    def exact(self):
        return all(np.array_equal(self.arr[i], self.gold[i]) for i in self.written)

    def bad(self):
        return any(
            not np.linalg.norm(self.arr[i] - self.gold[i]) <= self.limits[i]
            for i in self.written
        )

    def faults(self, cfg, split, seed):
        rng = np.random.default_rng(seed)
        totals = {
            k: dict(split=split, n=0, failures=0, retries=0)
            for k in ["native"] + self.info["modes"]
        }
        trace = bytearray()
        with np.errstate(all="ignore"):
            for _ in range(cfg["trials_per_split"]):
                when = int(rng.integers(2))
                pool = self.ports if when == 0 else self.written
                slot = pool[int(rng.integers(len(pool)))]
                word = int(rng.integers(self.size[slot]))
                bit = int(rng.integers(64))
                self.reset()
                if when:
                    self.native(*self.args)
                self.arr[slot].view(np.uint64)[word] ^= np.uint64(1 << bit)
                if not when:
                    self.native(*self.args)
                for mode, t in totals.items():
                    flag = 0
                    if mode != "native":
                        select(self.fi, mode)
                        self.reset()
                        self.fi.arm(when, slot, word, bit)
                        self.target(*self.args)
                        flag = self.fi.atft_last_status()
                        require(
                            self.fi.hit_count() == 1 and flag in (0, 1),
                            "missed paired event",
                        )
                        if flag:
                            require(self.exact(), "wrong recovery")
                    bad = self.bad()
                    trace.append(int(bad) * 2 + flag)
                    t["n"] += 1
                    t["failures"] += int(bad)
                    t["retries"] += flag
        return totals, trace

    def clock(self):
        # Restore arguments outside each measured interval. Direct calls use the
        # original signature, including on the ordinary, non-instrumented build.
        sig = ",".join("double*" if k == "ptr" else k for k in self.sig)
        args = ",".join(
            f"a[{i}]" if k == "ptr" else "n" if k == "int" else "1.125"
            for i, k in enumerate(self.sig)
        )
        reset = "\n".join(f"memcpy(a[{i}],old[{i}],bytes[{i}]);" for i in self.ports)
        (self.d / "timer.c").write_text(
            f"""
#include <string.h>
#include <time.h>
#include <stdint.h>
typedef void(*call)({sig});
static uint64_t now(void){{ struct timespec t; clock_gettime(CLOCK_MONOTONIC_RAW,&t); return 1000000000ULL*t.tv_sec+t.tv_nsec; }}
double timer(call f,double **a,double **old,size_t *bytes,int n,int count) {{
 uint64_t sum=0;
 for(int r=0;r<count;r++) {{
    {reset}
    uint64_t t=now(); f({args}); sum+=now()-t;
 }}
 return (double)sum/count;
}}
"""
        )
        subprocess.run(
            ["clang-15", "-O3", "-shared", "-fPIC", "timer.c", "-o", "timer.so"],
            cwd=self.d,
            check=True,
        )
        self.timer = ct.CDLL(str(self.d / "timer.so")).timer
        self.timer.argtypes = [
            ct.c_void_p,
            ct.POINTER(P),
            ct.POINTER(P),
            ct.POINTER(ct.c_size_t),
            ct.c_int,
            ct.c_int,
        ]
        self.timer.restype = ct.c_double

    def costs(self, cfg, cpu, seed):
        prev = os.sched_getaffinity(0)
        rng = np.random.default_rng(seed)
        k = len(self.sig)
        ptr = lambda v: (P * k)(
            *(v[i].ctypes.data_as(P) if i in v else None for i in range(k))
        )
        live, old = ptr(self.arr), ptr(self.start)
        count = (ct.c_size_t * k)(*(self.size.get(i, 0) * 8 for i in range(k)))
        samples = {m: [] for m in ["native"] + self.info["modes"]}
        rows = []
        try:
            os.sched_setaffinity(0, {cpu})
            for rnd in range(-1, cfg["rounds"]):
                for pos, mode in enumerate(rng.permutation(list(samples))):
                    if mode != "native":
                        select(self.clean, mode)
                    call = self.native if mode == "native" else self.run
                    ns = self.timer(
                        call,
                        live,
                        old,
                        count,
                        self.n,
                        cfg["batch"] if rnd >= 0 else cfg["warmup"],
                    )
                    require(ns > 0 and self.exact(), "incorrect timed output")
                    if rnd >= 0:
                        rows.append(
                            dict(
                                entry=self.name,
                                n=self.n,
                                cpu=cpu,
                                round=rnd,
                                position=pos,
                                mode=mode,
                                ns=ns,
                                retry=(
                                    0
                                    if mode == "native"
                                    else self.clean.atft_last_status()
                                ),
                            )
                        )
                        samples[mode].append(ns)
        finally:
            os.sched_setaffinity(0, prev)
        return {
            key: median(vals) for key, vals in samples.items() if key != "native"
        }, rows
