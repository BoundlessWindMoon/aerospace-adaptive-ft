"""One fixed memory-fault contract across dispatch, local-only and replay baselines."""

import argparse
import ctypes as ct
import gzip
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import numpy as np

from system_build import (
    HERE,
    ROOT,
    auto,
    build_variants,
    historical_build,
    historical_variant,
    digest,
    jobs,
    link_baselines,
    require,
    save,
)
from effect_study import DTYPES

P = ct.c_void_p
PACK = struct.Struct("<BBIB")  # stage, argument, word, bit, then one byte per arm


class Program:
    def __init__(self, folder, plan):
        self.plan = plan
        self.entry = plan["entry"]
        self.arms = plan["arms"]
        self.sig = plan["signature"]
        self.slots = plan["slots"]
        self.out = plan["outputs"]
        self.k = len(self.sig)
        self.woven = plan["projection"]
        self.libs = {}
        self.run = {}
        types = [dict(int=ct.c_int, double=ct.c_double, ptr=P)[s] for s in self.sig]
        for test in (False, True):
            for mode in self.arms:
                name = self.entry
                if mode == "native" and not test:
                    path = folder / "native.so"
                elif mode == "midterm":
                    path = folder / ("midtrial.so" if test else "mid.so")
                    name = "local"
                elif mode in ("native", "dual", "local"):
                    path = folder / ("inject.so" if test else "bench.so")
                    name = "raw" if mode == "native" else mode
                elif test and not self.woven:
                    path = folder / "trial.so"
                else:
                    path = (folder / "fi" if test else folder) / (
                        "keep.so" if mode == "keep" else "protected.so"
                    )
                lib = ct.CDLL(str(path))
                fn = getattr(lib, name)
                fn.argtypes, fn.restype = types, None
                self.libs[test, mode] = lib
                self.run[test, mode] = fn
                if not test:
                    require(
                        not any(hasattr(lib, s) for s in ("atft_test_flip", "arm")),
                        "hook in release",
                    )
                elif mode in ("full", "keep") and self.woven:
                    lib.atft_test_flip.argtypes = [ct.c_int] * 3
                    lib.atft_test_flip.restype = None
                else:
                    lib.arm.argtypes = [ct.c_int, ct.c_int, ct.c_size_t, ct.c_int]
                    lib.arm.restype = None
        self.timer = self.libs[False, "dual"].timer
        self.timer.argtypes = [
            P,
            ct.POINTER(P),
            ct.POINTER(P),
            ct.c_int,
            ct.c_int,
            ct.c_int,
        ]
        self.timer.restype = ct.c_double

    def dimensions(self, n):
        if self.woven:
            return {i: n ** len(self.plan["shapes"][str(i)]) for i in self.slots}
        lengths = (ct.c_uint64 * self.k)()
        dims = (ct.c_int * self.k)(*(n if s == "int" else 0 for s in self.sig))
        code = self.libs[True, "full"].sizes(dims, lengths)
        if code == -1:
            return None
        require(code == 0, "bad dimension code")
        return {i: lengths[i] for i in self.slots}

    def ptrs(self, arrays):
        return (P * self.k)(
            *(arrays[i].ctypes.data if i in arrays else None for i in range(self.k))
        )

    def reset(self):
        for i in self.slots:
            self.live[i][:] = self.initial[i]

    def exact(self, slots):
        return all(self.live[i].tobytes() == self.gold[i].tobytes() for i in slots)

    def bad(self):
        for i in self.out:
            a = self.live[i]
            if i in self.limit:
                if (
                    not np.linalg.norm(a[: self.size[i]] - self.gold[i][: self.size[i]])
                    <= self.limit[i]
                ):
                    return True
            elif not self.exact([i]):
                return True
        return False

    def trial(self, mode, stage=-1, slot=0, word=0, bit=0):
        lib = self.libs[True, mode]
        site = self.plan["events"].index(slot) if self.woven and stage >= 0 else stage
        prod = mode in ("full", "keep")
        if prod and self.woven:
            lib.atft_test_flip(site, word, bit)
        else:
            lib.arm(site, slot, word, bit)
        self.run[True, mode](*self.args)
        hits = lib.atft_test_hits() if prod and self.woven else lib.hit_count()
        status = lib.atft_last_status() if prod else lib.last_status()
        require(
            hits == int(stage >= 0) and status in (0, 1, 2),
            f"{self.entry} {mode} site={site} hits={hits} status={status}",
        )
        return status

    def setup(self, n, sizes, seed):
        self.size = sizes
        self.n = n
        rng = np.random.default_rng(seed)
        self.live = {}
        for i, count in sizes.items():
            require(0 < count <= n**3, "unexpected extent")
            dtype = np.dtype(DTYPES[self.plan["types"][i]])
            # Pad out the enclosing array as the legacy local checks may scan
            # entire rows/planes even when native code skips their boundaries.
            capacity = max(count, n ** (3 if count > n * n else 2)) + 16
            if dtype.kind == "f":
                a = rng.uniform(-0.5, 0.5, capacity).astype(dtype)
                a[: min(n * n, count) : n + 1] += n
            else:
                a = rng.integers(0, 4, capacity, dtype=dtype)
            self.live[i] = a
        self.initial = {i: a.copy() for i, a in self.live.items()}
        self.ptr = self.ptrs(self.live)
        self.old = self.ptrs(self.initial)
        self.args = [
            self.ptr[i] if t == "ptr" else n if t == "int" else 1.125
            for i, t in enumerate(self.sig)
        ]
        self.length = {i: sizes[i] * a.itemsize for i, a in self.live.items()}
        bytes_ = (ct.c_size_t * self.k)(*(self.length.get(i, 0) for i in range(self.k)))
        for test, mode in self.libs:
            if mode not in ("dual", "midterm"):
                continue
            init = self.libs[test, mode].setup
            init.argtypes = [P, ct.POINTER(ct.c_size_t)]
            init.restype = None
            init(self.run[False, "native"], bytes_)
        self.run[False, "native"](*self.args)
        self.gold = {i: a.copy() for i, a in self.live.items()}
        self.limit = {}
        for i, a in self.gold.items():
            require(np.isfinite(a).all(), self.entry + " nonfinite oracle")
            end = sizes[i] if i in self.out + self.plan["intermediates"] else 0
            require(
                a[end:].tobytes() == self.initial[i][end:].tobytes(),
                "unaccounted native write",
            )
            if i in self.out and a.dtype.kind == "f":
                self.limit[i] = self.plan["policy"]["tolerance"] * np.linalg.norm(
                    a[:end]
                )
        self.clean = {}
        for mode in self.arms:
            self.reset()
            self.run[False, mode](*self.args)
            self.clean[mode] = self.status(mode)
            require(
                self.exact(self.slots), f"{self.entry} {mode} clean mismatch at {n}"
            )
            self.reset()
            self.trial(mode)
            require(self.exact(self.slots), f"{self.entry} {mode} clean trial mismatch")

    def status(self, mode):
        if mode == "native":
            return 0
        lib = self.libs[False, mode]
        code = (
            lib.last_status()
            if mode in ("midterm", "local", "dual")
            else lib.atft_last_status()
        )
        require(code in (0, 1, 2), "release status")
        return code

    def faults(self, count, seed):
        # Uniform over the available stages, then over slots, prefix words and bits.
        groups = [self.plan["inputs"], self.out, self.plan["intermediates"]]
        active = [i for i, g in enumerate(groups) if g]
        rng = np.random.default_rng(seed)
        trace = bytearray()
        with np.errstate(all="ignore"):
            for _ in range(count):
                stage = active[rng.integers(len(active))]
                choices = groups[stage]
                slot = choices[rng.integers(len(choices))]
                word = int(rng.integers(self.size[slot]))
                bit = int(rng.integers(8 * self.live[slot].itemsize))
                trace.extend(PACK.pack(stage, slot, word, bit))
                for arm in self.arms:
                    self.reset()
                    code = self.trial(arm, stage, slot, word, bit)
                    bad = self.bad()
                    exact = self.exact(self.out)
                    require(not code or exact, "alarm did not restore delivery")
                    require(
                        arm not in ("full", "keep", "dual") or not bad,
                        f"{self.entry} incorrect {arm} delivery {stage} {slot} {word} {bit}",
                    )
                    trace.append(code + 4 * int(bad) + 8 * int(not exact))
        return trace

    def timings(self, cfg, cpu, seed):
        previous = os.sched_getaffinity(0)
        arms = self.arms + ([] if self.woven else ["cold"])
        rng = np.random.default_rng(seed)
        rows = []
        try:
            os.sched_setaffinity(0, {cpu})
            for rnd in range(-1, cfg["rounds"]):
                for pos, arm in enumerate(rng.permutation(arms)):
                    mode = "full" if arm == "cold" else arm
                    fn = self.run[False, mode]
                    ns = self.timer(
                        fn,
                        self.ptr,
                        self.old,
                        self.n,
                        cfg["batch"] if rnd >= 0 else cfg["warmup"],
                        int(arm == "cold"),
                    )
                    require(
                        ns > 0
                        and self.exact(self.slots)
                        and self.status(mode) == self.clean[mode],
                        f"{self.entry} timed mismatch {arm} {self.n}",
                    )
                    if rnd >= 0:
                        rows.append(
                            dict(
                                entry=self.entry,
                                n=self.n,
                                cpu=cpu,
                                round=rnd,
                                position=pos,
                                arm=arm,
                                ns=ns,
                            )
                        )
        finally:
            os.sched_setaffinity(0, previous)
        return rows


def summarize_trace(stream, arms):
    size = PACK.size + len(arms)
    for stage, label in enumerate(("entry", "delivery", "intermediate")):
        for j, arm in enumerate(arms):
            outcomes = [
                stream[offset + PACK.size + j]
                for offset in range(0, len(stream), size)
                if stream[offset] == stage
            ]
            if outcomes:
                yield dict(
                    stage=label,
                    arm=arm,
                    trials=len(outcomes),
                    errors=sum(bool(b & 4) for b in outcomes),
                    changed=sum(bool(b & 8) for b in outcomes),
                    recoveries=sum(bool(b & 3) for b in outcomes),
                )


def experiment(tmp, out, config):
    cfg = config["study"]
    plans = {}
    rows, times, events = [], [], []
    trace = bytearray()
    shutil.copyfile(tmp / "cases.csv", out / "cases.csv")
    shutil.copyfile(tmp / "midterm.json", out / "midterm.json")
    for folder, plan in jobs(tmp):
        trial = Program(folder, plan)
        name = trial.entry
        plans[name] = plan
        sizes = cfg["widths"][:]
        if trial.woven or plan["backend"] == "effects":
            sizes += cfg["scaling"]
        for n in sizes:
            seed = cfg["seed"] + 100 * len(rows)
            base = dict(entry=name, n=n)
            span = trial.dimensions(n)
            item = dict(
                **base,
                seed=seed,
                state="ok",
                lengths="",
                snapshot=0,
                dual_snapshot=0,
                clean="",
                trials=0,
            )
            rows.append(item)
            if not span or sum(span.values()) > cfg["max_elements"]:
                require(n in cfg["scaling"], "main run rejected")
                item["state"] = "extent rejected" if not span else "size budget"
                continue
            print("measuring", name, n, flush=True)
            trial.setup(n, span, seed)
            item.update(
                lengths=" ".join(str(span[i]) for i in trial.slots),
                snapshot=sum(trial.length[i] for i in plan["backup"]),
                dual_snapshot=sum(trial.length.values()),
                clean=" ".join(str(x) for x in trial.clean.values()),
            )
            if n in cfg["widths"]:
                log = trial.faults(cfg["samples"], seed + 1)
                trace += log
                item["trials"] = cfg["samples"]
                events.extend(
                    dict(**base, **r) for r in summarize_trace(log, trial.arms)
                )
            else:
                # The scaling sweep isolates timing. It does not add FI samples.
                require(n in cfg["scaling"], "unknown size")
            batch = cfg["batch"] if n in cfg["widths"] else cfg["large_batch"]
            for cpu in cfg["cpus"]:
                times.extend(trial.timings(dict(cfg, batch=batch), cpu, seed + cpu + 2))
    save(out / "measurements.csv", rows)
    save(out / "timing.csv", times)
    save(out / "events.csv", events)
    (out / "plans.json").write_text(json.dumps(plans, indent=2) + "\n")
    (out / "traces.gz").write_bytes(gzip.compress(trace, mtime=0))


def freeze(out, build):
    previous = ROOT / "results/transparent-effects"
    sources = set(json.loads((previous / "manifest.json").read_text())["files"])
    sources.update(
        (
            "results/transparent-effects/manifest.json",
            "results/transparent-effects/cases.csv",
            "tools/automation/prune.py",
            "tools/automation/Prune.cpp",
            "experiments/closed_loop/Regions.cpp",
            "experiments/closed_loop/protect.py",
            "experiments/coimpact/synthesize.py",
            "experiments/coimpact/project.h",
            "passes/AdaptiveFTPass.cpp",
            "runtime/atft_runtime.c",
            "include/atft_runtime.h",
        )
    )
    sources.update(
        "tools/transparent/" + x
        for x in (
            "system.yaml",
            "system_policy.yaml",
            "system_build.py",
            "system_study.py",
            "system_ref.c",
        )
    )
    meta = dict(
        files={s: digest(ROOT / s) for s in sorted(sources)},
        binaries={
            s: digest(build / s) for s in ("libAdaptiveFTPass.so", "libatft_rt.a")
        },
        results={p.name: digest(p) for p in sorted(out.iterdir())},
    )
    (out / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    cli.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    options = cli.parse_args()
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    config, _ = auto.settings(HERE / "system.yaml")
    out, build = options.out.resolve(), options.adaptive_build.resolve()
    require(not out.exists(), "use a new results directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory(
        dir=out.parent
    ) as staging:
        tmp = Path(work).resolve()
        build_variants(tmp, options.upstream.resolve(), build)
        prior = historical_build(tmp, config)
        for folder, plan in jobs(tmp):
            link_baselines(folder, plan, build)
            historical_variant(folder, plan, prior, config)
        result = Path(staging) / "results"
        result.mkdir()
        experiment(tmp, result, config)
        freeze(result, build)
        result.rename(out)


if __name__ == "__main__":
    main()
