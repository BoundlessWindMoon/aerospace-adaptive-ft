"""Build separate timing and injection binaries from the same benchmark IR."""

import os
from pathlib import Path
import json
import yaml
import shlex
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXP = ROOT / "experiments"
BUILD = ROOT / "build/closed_loop"
sys.path[1:1] = list(map(str, [HERE, EXP, EXP / "coimpact", EXP / "structural_audit"]))


def run(*cmd):
    p = subprocess.run(cmd, cwd=BUILD, capture_output=True, text=True)
    if p.returncode:
        print(p.stderr, file=sys.stderr)
        p.check_returncode()
    return p.stdout


def checks(ssa):
    from protect import adapter, compile_regions, discover

    exe = compile_regions(BUILD)
    contracts = yaml.safe_load((HERE / "contracts.yaml").read_text())
    parts = ['#include "project.h"']
    plans = []
    for name, contract in contracts.items():
        if set(contract) != {"checker", "events"}:
            raise ValueError(f"invalid binding for {name}")
        label = contract["checker"]
        if not label.isascii() or not label.isidentifier():
            raise ValueError("invalid checker name")
        info, expr, plan = discover(exe, ssa, name, contract["events"])
        (BUILD / (label + ".txt")).write_text(expr)
        active = info["activation"]
        parts += [plan.c_code(label, error_radius=active), adapter(plan, label, active)]
        plans.append(dict(info, checker=label))
        print(label, plan.policy, flush=True)
    (BUILD / "region_plan.json").write_text(json.dumps(plans, indent=2) + "\n")
    (BUILD / "checks.h").write_text("\n".join(parts) + "\n")
    return plans


def build(reuse_edge=False, pilot=False, predicated=False, protocol=False):
    from edge_guard import run as edge

    BUILD.mkdir(exist_ok=True, parents=True)
    os.environ["TMPDIR"] = str(BUILD)
    base = ROOT / "build/edge" if reuse_edge and not protocol else BUILD / "edge"
    if not reuse_edge:
        edge.BUILD = edge.OUT = base
        base.mkdir(exist_ok=True)
        edge.prepare()
    ssa = base / "ssa.ll"
    plans = checks(ssa)
    original = BUILD / "protected.ll"
    entries = ["--func=" + p["function"] for p in plans]
    run("llvm-extract-15", *entries, "-S", base / "all.ll", "-o", original)
    if predicated:
        run(
            "clang++-15",
            *shlex.split(run("llvm-config-15", "--cxxflags")),
            "-std=c++17",
            "-O1",
            HERE / "Predicate.cpp",
            *shlex.split(
                run(
                    "llvm-config-15",
                    "--ldflags",
                    "--libs",
                    "core",
                    "irreader",
                    "analysis",
                    "transformutils",
                    "--system-libs",
                )
            ),
            "-o",
            "predicate",
        )
        (active,) = [p for p in plans if p["activation"]]
        count = run(
            "./predicate", original, active["function"], str(active["output"]), "predicate.ll"
        )
        if int(count) != 1:
            raise ValueError("unexpected conditional store count " + count)
        original = BUILD / "predicate.ll"
    kernels = [p["function"] for p in plans] + ["bench_cnn_readout", "bench_cnn_conv"]
    run("llvm-extract-15", *("--func=" + n for n in kernels), "-S", ssa, "-o", "tiny.ll")
    output = BUILD / ("predicated" if predicated else "pilot" if pilot else "standard")
    if protocol:
        output = BUILD / ("protocol_" + output.name)
    output.mkdir(exist_ok=True)
    if protocol:
        # Layer-exclusive ABFT on matched kernels. Postpone vectorization
        # until after inserting the shared scalar predicate event boundary.
        run(
            "opt-15",
            f"-load-pass-plugin={base}/libAdaptiveFTPass.so",
            "-passes=adaptive-ft,verify",
            "-atft-mode=approx-simd",
            "-atft-abft-insert",
            "-atft-abft-ext",
            "-atft-layer-exclusive",
            "-atft-dmr-generic",
            "-vectorize-loops=false",
            "-vectorize-slp=false",
            "-S",
            "tiny.ll",
            "-o",
            "abft.ll",
        )
        abft = (BUILD / "abft.ll").read_text()
        for plan in plans:
            name = plan["function"]
            body = abft.split("@" + name + "(", 1)[1].split("\n}", 1)[0]
            if "@atft_abft_" not in body or "@atft_loop_vote_commit" in body:
                raise ValueError(f"Unexpected ABFT-only baseline for {name}")
    for fi in (False, True):
        tag = "fi" if fi else "clean"
        files = []
        for mode in ("base", "gen", "local", "hy", "dmr") + (("abft",) if protocol else ()):
            src = original if mode in ("local", "hy") else "tiny.ll"
            if mode == "abft":
                src = "abft.ll"
            run("./regions", "weave", src, "region_plan.json", mode, tag, "input.ll")
            out = (BUILD / "input.ll").read_text()
            if mode == "dmr":
                run(
                    "opt-15",
                    f"-load-pass-plugin={base}/libAdaptiveFTPass.so",
                    "-passes=adaptive-ft,verify",
                    "-atft-mode=approx-simd",
                    "-atft-dmr-generic",
                    "-S",
                    "input.ll",
                    "-o",
                    "dmr.ll",
                )
                out = (BUILD / "dmr.ll").read_text()
                if out.count("call void @atft_loop_vote_commit") < 4:
                    raise ValueError("missing DMR")
            dest = mode + "_" + tag + ".ll"
            (BUILD / dest).write_text(out.replace("@bench_", "@" + mode + "_"))
            if mode in ("base", "gen") and not pilot:
                # AdaptiveFTPass runs an internal host O3 pipeline before
                # the final clang invocation. Give plain kernels the same pass.
                run("opt-15", "-mcpu=native", "-passes=default<O3>", "-S", dest, "-o", dest)
            run("opt-15", "-passes=verify", dest, "-disable-output")
            files.append(dest)
        run(
            "clang-15",
            "-O3",
            "-march=native",
            "-ffp-contract=off",
            "-fPIC",
            "-shared",
            "-Wall",
            "-Wextra",
            "-DFI=" + str(int(fi)),
            "-DPROTOCOL=" + str(int(protocol)),
            "-DPILOT=" + str(int(pilot)),
            "-I.",
            "-I" + str(EXP / "coimpact"),
            "-I" + str(ROOT / "include"),
            "-I" + str(ROOT / "benchmarks"),
            *files,
            HERE / "driver.c",
            base / "libatft_rt.a",
            "-lm",
            "-Wl,-Bsymbolic,-z,defs",
            "-o",
            tag + ".so",
        )
        shutil.copy2(BUILD / (tag + ".so"), output / (tag + ".so"))
    for filename in ("region_plan.json", "checks.h"):
        shutil.copy2(BUILD / filename, output / filename)


if __name__ == "__main__":
    build("--reuse-edge" in sys.argv, predicated="--predicated" in sys.argv)
