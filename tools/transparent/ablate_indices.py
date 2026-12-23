"""Isolate the two LLVM hints, keeping the wrapper and shape cache fixed."""

import ctypes as ct
import json
import os
import re
import subprocess
from statistics import median
from unittest.mock import patch

import numpy as np
import effects
from compile import ROOT, HERE
from verify_fallback import digest, require
from study import save
import yaml


class IndexAblation:
    def __init__(self, tmp):
        source = ROOT / "results/transparent-refine-wide"
        meta = json.loads((source / "manifest.json").read_text())
        require(
            digest(source / "Effects.cpp")
            == meta["files"]["tools/transparent/Effects.cpp"],
            "changed initial scanner",
        )
        work = tmp / "diagnostic"
        work.mkdir()
        # Compile the archived optimizer only inside this diagnostic.
        with patch.object(effects, "HERE", source):
            self.scanner = effects.build_scanner(work)
        self.cfg = yaml.safe_load((HERE / "system.yaml").read_text())["study"]
        self.rows = []

    def variants(self, d, trial):
        wide = d / "wide"
        wide.mkdir()
        subprocess.run(
            [self.scanner, d / "compact.ll", trial.name, "--lower"],
            cwd=wide,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        text = (wide / "replay.ll").read_text()
        result = {"scaled": (trial.clean, trial.release)}
        for key in ("plain", "alias", "wrap", "both"):
            ir = text
            if key in ("plain", "wrap"):
                ir = re.sub(
                    r"^define .*@atft_replay\(.*$",
                    lambda m: m[0].replace("ptr noalias ", "ptr "),
                    ir,
                    flags=re.M,
                )
            if key in ("plain", "alias"):
                ir = re.sub(r"\b(add|mul|sub) (?:n[su]w )+", r"\1 ", ir)
            (wide / (key + ".ll")).write_text(ir)
            out = wide / (key + ".so")
            subprocess.run(
                [
                    "clang-15",
                    "-O3",
                    "-ffp-contract=off",
                    "-fPIC",
                    "-shared",
                    "-I",
                    d,
                    HERE / "effects.c",
                    wide / (key + ".ll"),
                    "extent.ll",
                    "-lm",
                    "-Wl,-z,defs,--version-script=protected.map",
                    "-o",
                    out,
                ],
                cwd=d,
                check=True,
            )
            lib = ct.CDLL(str(out))
            fn = getattr(lib, trial.name)
            fn.argtypes, fn.restype = trial.release.argtypes, None
            result[key] = (lib, fn)
        return result

    def measure(self, d, trial):
        variants = self.variants(d, trial)
        previous = os.sched_getaffinity(0)
        try:
            for n in self.cfg["widths"]:
                trial.setup(n, "uniform", self.cfg["seed"] + n)
                live, init = trial.ptrs(trial.a), trial.ptrs(trial.initial)
                sizes = (ct.c_size_t * trial.k)(
                    *(
                        trial.size[i] * trial.a[i].itemsize if i in trial.a else 0
                        for i in range(trial.k)
                    )
                )
                for cpu in self.cfg["cpus"]:
                    os.sched_setaffinity(0, {cpu})
                    rng = np.random.default_rng(self.cfg["seed"] + cpu + n)
                    for rnd in range(-1, self.cfg["rounds"]):
                        row = dict(entry=trial.name, n=n, cpu=cpu, round=rnd)
                        order = list(rng.permutation(list(variants)))
                        row["order"] = " ".join(order)
                        values = {}
                        for key in order:
                            lib, fn = variants[key]
                            ns = trial.timer(
                                fn, live, init, sizes, trial.d, 0, self.cfg["batch"]
                            )
                            require(
                                ns > 0
                                and lib.atft_last_status() == 0
                                and trial.exact(trial.a, trial.ports),
                                "ablation mismatch",
                            )
                            values[key] = ns
                        if rnd >= 0:
                            self.rows.append(
                                dict(row, **{k: values[k] for k in variants})
                            )
        finally:
            os.sched_setaffinity(0, previous)

    def export(self, path):
        save(path, self.rows)
        for name in sorted({r["entry"] for r in self.rows}):
            parts = [r for r in self.rows if r["entry"] == name]
            print(
                name,
                {
                    k: round(
                        median(
                            median(
                                r[k] / r["plain"]
                                for r in parts
                                if r["n"] == n and r["cpu"] == cpu
                            )
                            for n in self.cfg["widths"]
                            for cpu in self.cfg["cpus"]
                        ),
                        3,
                    )
                    for k in ("alias", "wrap", "both", "scaled")
                },
            )
