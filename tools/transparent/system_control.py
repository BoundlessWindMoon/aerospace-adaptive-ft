"""Positive control for the old detector. Probe arithmetic, separately from array faults."""

import argparse
import ctypes as ct
import json
import os
from pathlib import Path
import subprocess
import tempfile
from system_build import (
    HERE,
    ROOT,
    auto,
    build_variants,
    historical_build,
    historical_variant,
    jobs,
    link_baselines,
    require,
    save,
    digest,
)
from system_study import Program, P

PROBE = r"""
#include <stdint.h>
#include <string.h>
static uint64_t cursor, chosen, count;
void reset_probe(uint64_t n) { cursor=count=0; chosen=n; }
uint64_t visits(void) { return cursor; }
uint64_t hits(void) { return count; }
double probe_arithmetic(double x) {
    if (cursor++ == chosen) {
        uint64_t value;
        memcpy(&value, &x, 8);
        value ^= UINT64_C(1)<<63;
        memcpy(&x, &value, 8);
        ++count;
    }
    return x;
}
"""


def control(folder, p, prior, tool, seed, n):
    trial = Program(folder, p)
    trial.setup(n, trial.dimensions(n), seed)
    name = p["entry"] if p["entry"].startswith("bench_") else "bench_selected"
    # old.ll is the exact historical trial primary, after injection of redundancy.
    sites = int(
        subprocess.check_output(
            [tool, "old.ll", name, "--probe", "probe.ll"], cwd=folder
        )
    )

    def run(*args):
        subprocess.run(args, cwd=folder, check=True)

    flags = ["clang-15", "-O3", "-fPIC", "-ffp-contract=off"]
    run(*flags, "-c", "probe.ll", "-o", "probe.o")
    run("llvm-objcopy-15", "--redefine-sym", name + "=local_body", "probe.o")
    (folder / "control.c").write_text(PROBE)
    (folder / "control.map").write_text(
        (folder / "inject.map")
        .read_text()
        .replace("local:", "reset_probe; visits; hits; local:")
    )
    run(
        *flags,
        "-DTRIAL",
        "-shared",
        "-I",
        prior,
        "-I",
        folder,
        HERE / "system_ref.c",
        "probe.o",
        *(["raw_body.o"] if p["projection"] else []),
        "control.c",
        prior / "rt.o",
        "-lm",
        "-Wl,-z,defs,--version-script=control.map",
        "-o",
        "control.so"
    )
    lib = ct.CDLL(str(folder / "control.so"))
    lib.local.argtypes = trial.run[True, "midterm"].argtypes
    lib.local.restype = None
    lib.setup.argtypes = [P, ct.POINTER(ct.c_size_t)]
    lib.setup.restype = None
    lib.setup(
        trial.run[False, "native"],
        (ct.c_size_t * trial.k)(*(trial.length.get(i, 0) for i in range(trial.k))),
    )
    lib.visits.restype = lib.hits.restype = ct.c_uint64
    lib.reset_probe.argtypes = [ct.c_uint64]
    lib.reset_probe.restype = None
    lib.arm(-1, 0, ct.c_size_t(0), 0)

    def execute(index):
        trial.reset()
        lib.reset_probe(index)
        lib.local(*trial.args)
        require(
            lib.hit_count() == 0 and lib.hits() == int(index >= 0), "wrong control hook"
        )
        return lib.last_status(), trial.exact(trial.out)

    require(execute(-1) == (0, True), "instrumented clean control")
    visits = lib.visits()
    targets = sorted({0, visits // 2, visits - 1}) if visits else []
    alarms = exact = 0
    for index in targets:
        status, ok = execute(index)
        require(status in (0, 1) and (not status or ok), "invalid control recovery")
        alarms += status
        exact += int(ok)
    return dict(
        entry=p["entry"],
        n=n,
        sites=sites,
        visits=visits,
        flips=len(targets),
        alarms=alarms,
        exact=exact,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--study", type=Path, default=ROOT / "results/transparent-system")
    cli.add_argument(
        "--upstream", type=Path, default=ROOT / "build/validation/upstream"
    )
    cli.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    opts = cli.parse_args()
    for k in list(os.environ):
        if k.startswith("ATFT_"):
            del os.environ[k]
    cfg = auto.settings(HERE / "system.yaml")[0]
    build = opts.adaptive_build.resolve()
    plans = json.loads((opts.study / "plans.json").read_text())
    rows = []
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d).resolve()
        build_variants(tmp, opts.upstream.resolve(), build)
        prior = historical_build(tmp, cfg)
        require(
            digest(tmp / "midterm.json") == digest(opts.study / "midterm.json"),
            "checkpoint drift",
        )
        tool = tmp / "footprint"
        n = cfg["study"]["widths"][0]
        import csv

        with (opts.study / "measurements.csv").open() as f:
            seeds = {
                r["entry"]: int(r["seed"])
                for r in csv.DictReader(f)
                if int(r["n"]) == n
            }
        for folder, p in jobs(tmp):
            link_baselines(folder, p, build)
            historical_variant(folder, p, prior, cfg)
            require(p == plans[p["entry"]], "plan drift in control")
            if "midterm" in p["arms"]:
                row = control(folder, p, prior, tool, seeds[p["entry"]], n)
                print(row, flush=True)
                rows.append(row)
    opts.out.mkdir(parents=True)
    save(opts.out / "control.csv", rows)
    meta = dict(
        driver=digest(Path(__file__)),
        study=digest(opts.study / "manifest.json"),
        results=digest(opts.out / "control.csv"),
    )
    (opts.out / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()
