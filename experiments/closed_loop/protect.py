"""Discover completed dense regions, synthesize their checks and emit a guarded library."""

import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path[1:1] = [str(EXP), str(EXP / "coimpact")]

from coimpact.synthesize import Term, Unsupported, require, synthesize, wrapper


def compile_regions(out):
    flags = lambda *args: shlex.split(subprocess.check_output(["llvm-config-15", *args], text=True))
    exe = out / "regions"
    subprocess.run(
        [
            "clang++-15",
            *flags("--cxxflags"),
            "-std=c++17",
            "-O1",
            HERE / "Regions.cpp",
            *flags("--ldflags", "--libs", "core", "irreader", "analysis", "--system-libs"),
            "-o",
            exe,
        ],
        check=True,
    )
    return exe


def discover(exe, ir, function, events=None, *, output=None, inputs=()):
    target = [] if output is None else [output]
    result = subprocess.run([exe, "analyse", ir, function, *target], text=True, capture_output=True)
    require(result.returncode == 0, result.stderr.strip() or "region discovery failed")
    header, expr = result.stdout.split("\n", 1)
    info = json.loads(header)
    src, dst = info["sources"], info["output"]
    if output is not None:
        require(info["params"][dst] == output, "delivery buffer differs from contract")
    extra = []
    for name in inputs:
        require(name and name in info["params"], f"unknown entry input {name}")
        slot = info["params"].index(name)
        require(
            slot not in extra and info["signature"].split(",")[slot] == "ptr",
            f"invalid entry input {name}",
        )
        extra.append(slot)
    require(src or extra, "no completed intermediate buffer, specify read-only --input")
    info["entry_inputs"] = extra
    if events is None:
        events = list(range(len(src) + 1))
    require(
        isinstance(events, list)
        and len(events) == len(src) + 1
        and all(type(i) is int and 0 <= i < 2**31 for i in events)
        and len(set(events)) == len(events),
        "invalid event binding",
    )
    if info["activation"]:
        require(not extra, "entry inputs outside the contraction slice")
        # The compact slice interface is independent of the enclosing function.
        # A single input error must stay in one column for the task radius bound.
        plan = synthesize(expr, [4], [5])
        require(
            plan.shapes == {3: ("p0", "p2"), 4: ("p2", "p1"), 5: ("p0", "p1")}
            and plan.values[5] == [Term((), ((3, False), (4, False)))]
            and plan.snapshots == [4]
            and plan.single_line
            and expr.count("\nexpr\t") == 2
            and "\nexpr\t0\n" in expr,
            "incompatible contraction for activation boundary",
        )
        info["checker_args"] = ["rows", "columns", "depth", info["weight"], src[0], dst]
    else:
        plan = synthesize(expr, src + extra, [dst])
        require(set(extra) <= set(plan.inputs) - plan.written, "expected read-only entry inputs")
        require(info["signature"].split(",") == plan.signature, "checker ABI mismatch")
    info.update(
        events=events[:-1],
        delivery_event=events[-1],
        save_output=plan.outputs[0] in plan.snapshots,
        policy=plan.policy,
        checker_snapshots=plan.snapshots,
        checker_backup=plan.backup,
        shapes=plan.shapes,
    )
    return info, expr, plan


def parameters(plan, readonly=False):
    ptr = "const double *" if readonly else "double *"
    return [f"{ptr if t == 'ptr' else t} p{i}" for i, t in enumerate(plan.signature)]


def array(plan, kind, slots=None, saved=()):
    if slots is None:
        slots = [i for i, t in enumerate(plan.signature) if t == kind]
    return ", ".join(f"[{i}]={'old' if i in saved else 'p'}{i}" for i in slots) or "0"


def adapter(plan, name, active):
    """Bind the benchmark's ordered function arguments to generated checker slots."""
    originals = [] if active else plan.snapshots
    args = parameters(plan, readonly=True) + [f"const double *old{i}" for i in originals]
    args += ["double tol"] + (["double *radius"] if active else [])
    return f"""static int eval_{name}({', '.join(args)}) {{
    int dims[] = {{{array(plan, 'int')}}};
    double scalars[] = {{{array(plan, 'double')}}};
    const double *inputs[] = {{{array(plan, 'ptr', plan.inputs, originals)}}};
    const double *outputs[] = {{{array(plan, 'ptr', plan.outputs)}}};
    return {name}(dims,scalars,inputs,outputs,tol{',radius' if active else ''});
}}"""


TEST_HOOKS = """
static _Thread_local int site=-1, word, bit, hits;
void atft_test_flip(int event, int pos, int b) {
    site=event; word=pos; bit=b; hits=0;
}
int atft_test_hits(void) { return hits; }
void fault(double *data, int event) {
    if(site!=event) return;
    site=-1;
    uint64_t value;
    memcpy(&value,data+word,sizeof value);
    value ^= UINT64_C(1)<<bit;
    memcpy(data+word,&value,sizeof value);
    ++hits;
}
"""


def interface(plan, info, test_hooks):
    """Present the original ABI, with a trailing tolerance and an explicit status."""
    sig = f"int protected_{info['function']}({', '.join(parameters(plan) + ['double tol'])})"
    code = [sig + " {"]
    add = lambda s: code.append("    " + s)
    for i, kind in enumerate(plan.signature):
        if kind == "int":
            add(f"if(p{i}<1 || p{i}>CAPACITY) return -1;")
    # Check actual ranges before taking snapshots or invoking a restrict kernel.
    slots = sorted(plan.shapes)
    for i in slots:
        add(f"if(!p{i}) return -1;")
        add(f"uintptr_t addr{i}=(uintptr_t)p{i};")
        add(f"size_t len{i}={'*'.join(plan.shapes[i])};")
        add(f"if(addr{i}>UINTPTR_MAX-len{i}*sizeof(double)) return -1;")
        add(f"uintptr_t end{i}=addr{i}+len{i}*sizeof(double);")
        for j in slots:
            if j < i:
                add(f"if(addr{i}<end{j} && addr{j}<end{i}) return -1;")
    if test_hooks:
        sites = info["sources"] + [info["output"]] + info["entry_inputs"]
        add("size_t sizes[]={" + ",".join(f"len{i}" for i in sites) + "};")
        add(f"if(site < -1 || site >= {len(sites)}) return -1;")
        add("if(site>=0 && (bit<0 || bit>=64 || word<0 || (size_t)word>=sizes[site])) return -1;")
    add(f"int dims[]={{{array(plan, 'int')}}};")
    add(f"double scalars[]={{{array(plan, 'double')}}};")
    add(f"double *buffers[]={{{array(plan, 'ptr')}}};")
    add("return guard_delivery(dims,scalars,buffers,tol);")
    code.append("}")
    header = ["#pragma once", sig + ";"]
    if test_hooks:
        header.extend(
            ["void atft_test_flip(int event, int pos, int bit);", "int atft_test_hits(void);"]
        )
    return "\n".join(header) + "\n", "\n".join(code)


def protect(
    source,
    function,
    out,
    *,
    output=None,
    inputs=(),
    test_hooks=False,
    exe=None,
    adaptive_build=None,
):
    require(re.fullmatch("[A-Za-z_][A-Za-z_0-9]*", function), "invalid function name")
    require(source.suffix in (".c", ".ll"), "expected C or LLVM IR")
    out.mkdir(parents=True, exist_ok=True)
    require(not any(out.iterdir()), "use a new or empty output directory")
    exe = (exe or compile_regions(out)).resolve()

    def run(*cmd):
        subprocess.run(cmd, cwd=out, check=True)

    ir = source.resolve()
    if source.suffix == ".c":
        run(
            "clang-15",
            "-O1",
            "-ffp-contract=off",
            "-fno-discard-value-names",
            "-Xclang",
            "-disable-llvm-passes",
            "-S",
            "-emit-llvm",
            ir,
            "-o",
            "raw.ll",
        )
        run(
            "opt-15",
            "-passes=always-inline,sroa,mem2reg,loop-simplify",
            "-S",
            "raw.ll",
            "-o",
            "ssa.ll",
        )
        ir = "ssa.ll"
    run("llvm-extract-15", f"--func={function}", "-S", ir, "-o", "region.ll")
    info, expr, plan = discover(exe, out / "region.ll", function, output=output, inputs=inputs)
    require(not info["activation"], "activation requires the downstream task contract")
    info["test_hooks"] = test_hooks
    info["event_slots"] = info["sources"] + [info["output"]] + info["entry_inputs"]
    (out / "region_plan.json").write_text(json.dumps([info], indent=2) + "\n")
    (out / "expressions.txt").write_text(expr)
    for mode, tag in (("base", "fi" if test_hooks else "clean"), ("replay", "clean")):
        run(exe, "weave", "region.ll", "region_plan.json", mode, tag, f"{mode}.ll")
    primary, runtime, setup = "base.ll", [], ""
    if adaptive_build is not None:
        build = adaptive_build.resolve()
        primary = "adaptive.ll"
        cmd = [
            "opt-15",
            f"-load-pass-plugin={build}/libAdaptiveFTPass.so",
            "-passes=adaptive-ft,verify",
            f"-atft-entry={function}",
            "-atft-mode=approx-simd",
            "-atft-abft-insert",
            "-atft-abft-ext",
            "-atft-layer-exclusive",
            "-atft-dmr-generic",
            "-atft-region-compose",
            "-atft-region-shadow=snapshot",
            "-S",
            "base.ll",
            "-o",
            primary,
        ]
        step = subprocess.run(cmd, cwd=out, text=True, stderr=subprocess.PIPE)
        (out / "adaptive.log").write_text(step.stderr)
        if step.returncode:
            raise RuntimeError(step.stderr)
        tags = ("ATFT_ABFT_INSERTED", "ATFT_REGION", "ATFT_DMR_GENERIC")
        info["adaptive"] = [
            line
            for line in step.stderr.splitlines()
            if line.startswith(tuple(f"{tag},{function}," for tag in tags))
        ]
        require(info["adaptive"], "AdaptiveFT produced no protection for this entry")
        (out / "region_plan.json").write_text(json.dumps([info], indent=2) + "\n")
        runtime = ["-I", EXP.parent / "include", build / "libatft_rt.a"]
        setup = """#include "atft_runtime.h"
__attribute__((constructor)) static void start_runtime(void) { atft_abft_set(1,0); }"""
    header, api = interface(plan, info, test_hooks)
    (out / "protected.h").write_text(header)
    code = [
        "#include <stdlib.h>",
        '#include "project.h"',
        '#include "protected.h"',
        setup,
        TEST_HOOKS if test_hooks else "",
        plan.c_code("delivery"),
        wrapper(plan, function, "delivery", adaptive=adaptive_build is not None),
        api,
    ]
    (out / "guard.c").write_text("\n".join(code) + "\n")
    symbols = [f"protected_{function}"] + (
        ["atft_test_flip", "atft_test_hits"] if test_hooks else []
    )
    (out / "exports.map").write_text("{ global: " + "; ".join(symbols) + "; local: *; };\n")
    run(
        "clang-15",
        "-O3",
        "-ffp-contract=off",
        "-shared",
        "-fPIC",
        "-I",
        EXP / "coimpact",
        "guard.c",
        primary,
        "replay.ll",
        *runtime,
        "-lm",
        "-Wl,-z,defs,--version-script=exports.map",
        "-o",
        "protected.so",
    )
    return info


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--entry", required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--output", help="select a named sink (required if several exist)")
    cli.add_argument("--input", action="append", default=[], help="also protect a read-only input")
    cli.add_argument("--test-hooks", action="store_true", help="export single-bit test injection")
    cli.add_argument(
        "--adaptive-build",
        type=Path,
        help="also apply the original AdaptiveFT pass and runtime from this CMake build",
    )
    args = cli.parse_args()
    try:
        info = protect(
            args.source,
            args.entry,
            args.out,
            output=args.output,
            inputs=args.input,
            test_hooks=args.test_hooks,
            adaptive_build=args.adaptive_build,
        )
    except (Unsupported, subprocess.CalledProcessError, OSError, RuntimeError) as error:
        cli.exit(2, str(error) + "\n")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
