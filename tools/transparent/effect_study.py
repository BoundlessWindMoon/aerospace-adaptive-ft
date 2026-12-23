"""Build the full original cohort. Compare newly admitted entries against native IR."""

import argparse
import csv
import ctypes as ct
import gzip
import json
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import yaml

import auto
import effects
from auto import HERE, ROOT, front, Unsupported
from exercise import require
from fallback_study import digest
from prune_study import named_ir
from study import save


def compile_cases(tmp, upstream, build, config, policy):
    old = ROOT / "results/transparent-fallback/cases.csv"
    with old.open() as f:
        previous = list(csv.DictReader(f))
    protocol = yaml.safe_load((ROOT / "tools/validation/protocol.yaml").read_text())
    for name, sha in protocol["external"]["sha256"].items():
        require(digest(upstream / name) == sha, "external source mismatch")
    tools = front.build_tools(tmp)
    foot = auto.compile_footprint(tmp)
    scanner = effects.build_scanner(tmp)
    sources = dict(
        polybench=named_ir(tmp),
        formula=ROOT / "results/validation/contracts.c",
        external=upstream / "r8lib.c",
    )
    cases, jobs = [], {}
    for group, source in sources.items():
        parent = tmp / group
        parent.mkdir()
        ir, entries = front.normalize(source, parent, tools)
        for old in previous:
            if group != old["cohort"]:
                continue
            n = old["entry"]
            folder = parent / n
            folder.mkdir()
            prev = old["backend"]
            row = dict(
                cohort=group, entry=n, previous=prev, backend="reject", reason=""
            )
            cases.append(row)
            try:
                info = auto.resolve(
                    folder,
                    ir,
                    entries,
                    n,
                    tools,
                    foot,
                    config,
                    policy,
                    build,
                    scanner=scanner,
                )
            except Unsupported as exc:
                require(prev == "reject" and str(exc).startswith(old["reason"]), n)
                row["reason"] = str(exc)
                print("reject", n, exc, flush=True)
                continue
            backend = info["backend"]
            if backend == "fallback":
                backend = "region" if info["adaptive"] else "dual"
            row["backend"] = backend
            require((folder / "protected.so").is_file(), "missing library")
            if prev != "reject":
                require(backend == prev, "dispatch changed " + n)
                continue
            require(
                backend == "effects" and info["initial_rejection"] == old["reason"], n
            )
            print("admitted", n, info["elements"], flush=True)
            effects.generate(folder, info, trial=True)
            # Compile the original reachable definitions, before inlining, allocation
            # rewriting or the shape pass. No generated code is shared with the oracle.
            subprocess.run(
                [
                    "clang-15",
                    "-shared",
                    "-fPIC",
                    "-O3",
                    "-ffp-contract=off",
                    "closure.ll",
                    "-lm",
                    "-Wl,-z,defs",
                    "-o",
                    "native.so",
                ],
                cwd=folder,
                check=True,
            )
            jobs[n] = (folder, info)
    return cases, jobs


P = ct.c_void_p
DTYPES = {
    "i8": "int8",
    "i16": "int16",
    "i32": "int32",
    "i64": "int64",
    "f32": "float32",
    "f64": "float64",
}


class Trial:
    def __init__(self, folder, info):
        self.info = info
        self.name = info["function"]
        self.sig = info["signature"]
        self.k = len(self.sig)
        self.ports = info["buffers"]
        self.out = info["written"]

        def bind(file):
            lib = ct.CDLL(str(folder / file))
            fn = getattr(lib, self.name)
            fn.argtypes = [
                dict(int=ct.c_int, double=ct.c_double, ptr=P)[t] for t in self.sig
            ]
            fn.restype = None
            return lib, fn

        _, self.native = bind("native.so")
        self.clean, self.release = bind("protected.so")
        self.fi, self.inject = bind("trial.so")
        for hook in ("arm", "sizes", "capture", "hit_count"):
            require(not hasattr(self.clean, hook), "trial hook leaked")
        self.fi.arm.argtypes = [ct.c_int, ct.c_int, ct.c_size_t, ct.c_int]
        self.fi.arm.restype = self.fi.capture.restype = None
        self.fi.capture.argtypes = [ct.POINTER(P)]
        self.fi.sizes.argtypes = [ct.POINTER(ct.c_int), ct.POINTER(ct.c_uint64)]
        self.timer = timer(folder, self.sig)

    def ptrs(self, arrays):
        return (P * self.k)(
            *(arrays[i].ctypes.data if i in arrays else None for i in range(self.k))
        )

    def reset(self):
        for i in self.ports:
            self.a[i][:] = self.initial[i]

    def exact(self, arrays, slots):
        return all(arrays[i].tobytes() == self.gold[i].tobytes() for i in slots)

    def setup(self, n, shape, seed):
        dims = iter(range(n, 0, -1)) if shape == "taper" else iter([n] * self.k)
        self.d = (ct.c_int * self.k)(
            *(next(dims) if t == "int" else 0 for t in self.sig)
        )
        sizes = (ct.c_uint64 * self.k)()
        require(self.fi.sizes(self.d, sizes) == 0, "extent error")
        self.size = {i: sizes[i] for i in self.ports}
        require(all(0 < x <= n**3 for x in self.size.values()), "allocation bounds")
        rng = np.random.default_rng(seed)
        self.a = {}
        for i in self.ports:
            dtype = np.dtype(DTYPES[self.info["elements"][i]])
            if dtype.kind == "f":
                a = rng.uniform(-0.5, 0.5, n**3 + 16).astype(dtype)
                cols = list(filter(bool, self.d))
                stride = cols[min(1, len(cols) - 1)]
                a[: stride**2 : stride + 1] += n
            else:
                a = rng.integers(0, 4, n**3 + 16, dtype=dtype)
            self.a[i] = a
        self.args = [
            self.a[i].ctypes.data if t == "ptr" else self.d[i] if t == "int" else 1.125
            for i, t in enumerate(self.sig)
        ]
        self.initial = {i: x.copy() for i, x in self.a.items()}
        self.native(*self.args)
        self.gold = {i: x.copy() for i, x in self.a.items()}
        self.before = {i: x.copy() for i, x in self.initial.items()}
        self.fi.capture(self.ptrs(self.before))
        self.limit = {}
        for i, a in self.gold.items():
            end = sizes[i] if i in self.out else 0
            require(
                a[end:].tobytes() == self.initial[i][end:].tobytes(),
                "native write outside inferred region",
            )
            require(np.isfinite(a).all(), "nonfinite reference " + self.name)
            if end and a.dtype.kind == "f":
                self.limit[i] = self.info["contract"]["tolerance"] * np.linalg.norm(
                    a[:end]
                )
        self.fi.arm(-1, 0, 0, 0)
        for lib, fn in [(self.clean, self.release), (self.fi, self.inject)]:
            self.reset()
            fn(*self.args)
            require(
                lib.atft_last_status() == 0 and self.exact(self.a, self.ports),
                "clean mismatch " + self.name,
            )
        require(self.exact(self.before, self.ports), "primary mismatch " + self.name)

    def bad(self):
        for i in self.out:
            if i in self.limit:
                if not np.linalg.norm(self.before[i] - self.gold[i]) <= self.limit[i]:
                    return True
            elif not self.exact(self.before, [i]):
                return True
        return False

    def faults(self, cfg, seed):
        rng = np.random.default_rng(seed)
        trace = bytearray()
        with np.errstate(all="ignore"):
            for _ in range(cfg["trials_per_split"]):
                stage = int(rng.integers(2))
                choices = self.out if stage else self.ports
                i = choices[rng.integers(len(choices))]
                word = int(rng.integers(self.size[i]))
                bit = int(rng.integers(8 * self.a[i].itemsize))
                self.reset()
                self.fi.arm(stage, i, word, bit)
                self.inject(*self.args)
                alarm = self.fi.atft_last_status()
                require(
                    self.fi.hit_count() == 1 and alarm in (0, 1), "missed injection"
                )
                changed = not self.exact(self.before, self.out)
                outside = self.bad()
                failed = not self.exact(self.a, self.out)
                require(not failed and (not changed or alarm), "incorrect repair")
                trace.append(
                    stage
                    | (changed << 1)
                    | (outside << 2)
                    | (alarm << 3)
                    | (failed << 4)
                )
        return trace

    def costs(self, cfg, cpu, seed):
        old = os.sched_getaffinity(0)
        live, init = self.ptrs(self.a), self.ptrs(self.initial)
        sizes = (ct.c_size_t * self.k)(
            *(
                self.size[i] * self.a[i].itemsize if i in self.a else 0
                for i in range(self.k)
            )
        )
        rng = np.random.default_rng(seed)
        try:
            os.sched_setaffinity(0, {cpu})
            for rnd in range(-1, cfg["rounds"]):
                for pos, mode in enumerate(rng.permutation(["native", "warm", "cold"])):
                    fn = self.native if mode == "native" else self.release
                    ns = self.timer(
                        fn,
                        live,
                        init,
                        sizes,
                        self.d,
                        int(mode == "cold"),
                        cfg["batch"] if rnd >= 0 else cfg["warmup"],
                    )
                    require(
                        ns > 0
                        and self.exact(self.a, self.ports)
                        and self.clean.atft_last_status() == 0,
                        "timed call mismatch",
                    )
                    if rnd >= 0:
                        yield dict(cpu=cpu, round=rnd, position=pos, mode=mode, ns=ns)
        finally:
            os.sched_setaffinity(0, old)


def timer(d, sig):
    params = ", ".join("void*" if k == "ptr" else k for k in sig)

    def args(dim):
        return ", ".join(
            f"a[{i}]" if k == "ptr" else dim(i) if k == "int" else "1.125"
            for i, k in enumerate(sig)
        )

    reset = "\n".join(
        f"memcpy(a[{i}],init[{i}],bytes[{i}]);" for i, k in enumerate(sig) if k == "ptr"
    )
    # A valid unit shape evicts the cached dimensions outside the timed interval.
    (d / "timer.c").write_text(
        f"""
#include <string.h>
#include <time.h>
#include <stdint.h>
typedef void (*call)({params});
static uint64_t now(void) {{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW, &t);
    return 1000000000ULL*t.tv_sec + t.tv_nsec;
}}
double measure(call f, void **a, void **init, size_t *bytes, int *dims, int cold, int count) {{
    uint64_t sum = 0;
    for (int r=0; r<count; ++r) {{
        if (cold) {{
            {reset}
            f({args(lambda i: "1")});
        }}
        {reset}
        uint64_t t = now();
        f({args(lambda i: f"dims[{i}]")});
        sum += now()-t;
    }}
    return (double)sum / count;
}}
"""
    )
    subprocess.run(
        ["clang-15", "-O3", "-shared", "-fPIC", "timer.c", "-o", "timer.so"],
        cwd=d,
        check=True,
    )
    f = ct.CDLL(str(d / "timer.so")).measure
    f.restype = ct.c_double
    f.argtypes = [
        P,
        ct.POINTER(P),
        ct.POINTER(P),
        ct.POINTER(ct.c_size_t),
        ct.POINTER(ct.c_int),
        ct.c_int,
        ct.c_int,
    ]
    return f


def experiment(tmp, out, upstream, build):
    settings = yaml.safe_load((HERE / "effects.yaml").read_text())
    config, policy = auto.settings(HERE / settings["base"])
    cfg = config["study"]
    cases, jobs = compile_cases(tmp, upstream, build, config, policy)
    save(out / "cases.csv", cases)
    plans = {name: info for name, (_, info) in jobs.items()}
    (out / "plans.json").write_text(json.dumps(plans, indent=2) + "\n")
    trace = bytearray()
    records, timings = [], []
    for name, (folder, info) in jobs.items():
        trial = Trial(folder, info)
        for n in cfg["widths"]:
            for shape in settings["shapes"]:
                seed = cfg["seed"] + 10 * len(records)
                trial.setup(n, shape, seed)
                log = trial.faults(cfg, seed + 1)
                trace += log
                key = dict(entry=name, n=n, shape=shape)
                records.append(
                    dict(
                        **key,
                        seed=seed,
                        dimensions=" ".join(map(str, filter(bool, trial.d))),
                        lengths=" ".join(map(str, trial.size.values())),
                        clean_exact=1,
                        trials=len(log),
                        after=sum(b & 1 for b in log),
                        changed=sum(bool(b & 2) for b in log),
                        outside=sum(bool(b & 4) for b in log),
                        alarms=sum(bool(b & 8) for b in log),
                        failed=sum(bool(b & 16) for b in log),
                    )
                )
                print("checked", name, n, shape, records[-1]["outside"], flush=True)
                for cpu in cfg["cpus"]:
                    for row in trial.costs(cfg, cpu, seed + 2 + cpu):
                        timings.append(dict(**key, **row))
    save(out / "events.csv", records)
    save(out / "timing.csv", timings)
    (out / "traces.gz").write_bytes(gzip.compress(trace, mtime=0))
    previous = ROOT / "results/transparent-fallback"
    files = [
        ROOT / name
        for name in json.loads((previous / "manifest.json").read_text())["files"]
    ]
    files.extend(
        [
            previous / "manifest.json",
            previous / "cases.csv",
            ROOT / "benchmarks/benchmarks.c",
            ROOT / "tools/automation/prune_study.py",
            ROOT / "tools/automation/study.py",
            ROOT / "tools/validation/frozen.json",
        ]
    )
    files.extend(
        HERE / x
        for x in (
            "Effects.cpp",
            "effects.c",
            "effects.py",
            "effects.yaml",
            "effect_study.py",
        )
    )
    meta = dict(
        files={str(f.relative_to(ROOT)): digest(f) for f in files},
        binaries={
            name: digest(build / name)
            for name in ("libAdaptiveFTPass.so", "libatft_rt.a")
        },
        results={p.name: digest(p) for p in sorted(out.iterdir())},
    )
    (out / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    cli.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    args = cli.parse_args()
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        experiment(
            Path(tmp).resolve(),
            args.out.resolve(),
            args.upstream.resolve(),
            args.adaptive_build.resolve(),
        )
