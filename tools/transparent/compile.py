"""Derive a numeric protection contract from LLVM dataflow. No per-kernel rules."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools/automation"))
import prune
from closed_loop.protect import interface, parameters, TEST_HOOKS
from coimpact.synthesize import require, synthesize, wrapper, cell, Unsupported


def policy(path):
    cfg = yaml.safe_load(path.read_text())
    require(
        isinstance(cfg, dict) and set(cfg) == {"tolerance", "sources", "local_model"},
        "invalid policy fields",
    )
    require(
        type(cfg["tolerance"]) in (float, int) and 0 < cfg["tolerance"] <= 1,
        "invalid relative tolerance",
    )
    require(cfg["sources"] in ("completed", "all_inputs"), "unknown source scope")
    require(
        cfg["local_model"] in ("unknown", "cell"),
        "automatic interface supports single-word boundary events only",
    )
    return cfg


def build_tools(d):
    flags = lambda *args: shlex.split(
        subprocess.check_output(["llvm-config-15", *args], text=True)
    )
    scan = d / "boundary"
    subprocess.run(
        [
            "clang++-15",
            *flags("--cxxflags"),
            "-std=c++17",
            "-O1",
            HERE / "Boundary.cpp",
            *flags(
                "--ldflags", "--libs", "core", "irreader", "analysis", "--system-libs"
            ),
            "-o",
            scan,
        ],
        check=True,
    )
    return scan, prune.compile_regions(d), prune.compile_pruner(d)


def normalize(source, folder, tools):
    ir = folder / "input.ll"
    if source.suffix == ".c":
        raw = folder / "raw.ll"
        subprocess.run(
            [
                "clang-15",
                "-O1",
                "-fno-discard-value-names",
                "-ffp-contract=off",
                "-Xclang",
                "-disable-llvm-passes",
                "-S",
                "-emit-llvm",
                source,
                "-o",
                raw,
            ],
            check=True,
        )
        source = raw
    require(source.suffix in (".ll", ".bc"), "expected C or LLVM IR")
    canon = folder / "ssa.ll"
    subprocess.run(
        [
            "opt-15",
            "-passes=always-inline,sroa,mem2reg,loop-simplify",
            "-S",
            source,
            "-o",
            canon,
        ],
        check=True,
    )
    entries = json.loads(subprocess.check_output([tools[0], canon, ir]))
    return ir, entries


def analyze(ir, entries, entry, tools, cfg, *, projection_only=False):
    require(entry in entries, "no eligible external void function with that ABI")
    require(
        re.fullmatch(r"[a-zA-Z_]\w*", entry, re.ASCII)
        and not entry.startswith("atft_"),
        "unsupported or reserved symbol",
    )
    desc = entries[entry]

    def scan(*target):
        return subprocess.run(
            [tools[1], "analyse", ir, entry, *target], capture_output=True, text=True
        )

    result = scan()
    if result.returncode and "expected one delivered buffer" in result.stderr:
        # One legal sink opens the full store graph. Never pick a preferred output.
        for i in desc["pointers"]:
            variant = scan(desc["labels"][i])
            if not variant.returncode:
                result = variant
                break
    require(not result.returncode, result.stderr.strip() or "region scan failed")
    head, text = result.stdout.split("\n", 1)
    region = json.loads(head)
    require(not region["activation"], "activation requires an explicit downstream task")
    require(region["params"] == desc["labels"], "argument identity mismatch")
    stores = [
        [cell(x)[0] for x in line.split("\t")[3:]]
        for line in text.splitlines()
        if line.startswith("store\t")
    ]
    written = {dst for dst, *_ in stores}
    mids = region["sources"]
    sinks = sorted(written - set(mids))
    require(sinks and region["output"] in sinks, "no verified terminal buffers")
    readonly = sorted({i for _, *refs in stores for i in refs} - written)
    extra = readonly if not mids or cfg["sources"] == "all_inputs" else []
    require(mids or extra, "no completed producer or separate read-only source")
    # Each terminal array has its own tolerance and independent reference.
    compare = []
    reason = ""
    try:
        plans = [synthesize(text, mids + extra, [dst]) for dst in sinks]
    except Unsupported as exc:
        # A read-only buffer changed after its snapshot remains observable at
        # return. Compare it directly, leaving only intermediate faults for
        # the projection proof. Never discard an event from the contract.
        if projection_only or not (mids and extra):
            raise
        plans = [synthesize(text, mids, [dst]) for dst in sinks]
        compare = extra
        reason = str(exc)
    union = lambda key: sorted({i for plan in plans for i in getattr(plan, key)})
    merged = replace(
        plans[0],
        outputs=sinks,
        inputs=union("inputs"),
        backup=sorted(set(union("backup")) | set(compare)),
        snapshots=sorted(set(union("snapshots")) | set(compare)),
    )
    require(set(extra) <= set(merged.inputs) - written, "unverified read-only input")
    require(
        all(
            p.signature == region["signature"].split(",")
            and p.shapes == merged.shapes
            and p.written == written
            for p in plans
        ),
        "incompatible plan",
    )
    require(set(desc["pointers"]) == set(merged.shapes), "unknown pointer extent")
    # The weaver can mark all completed producers and one buffer on return.
    # Other terminal buffers are never read again after their completion.
    sites = mids + sinks + extra
    region.update(
        output=sinks[-1],
        outputs=sinks,
        entry_inputs=extra,
        compare_inputs=compare,
        projection_failure=reason,
        event_slots=sites,
        events=list(range(len(mids))),
        delivery_event=len(mids) + len(sinks) - 1,
        policy=plans[0].policy if len(plans) == 1 else "per-output",
        policies=[p.policy for p in plans],
        names=desc["names"],
        shapes=merged.shapes,
        checker_backup=merged.backup,
        checker_snapshots=merged.snapshots,
        save_output=sinks[-1] in merged.snapshots,
        trusted_readonly=sorted(set(readonly) - set(extra)),
    )
    return region, text, plans, merged


def checks(plans, compare):
    if len(plans) == 1 and not compare:
        return plans[0].c_code("delivery")
    code = [p.c_code(f"terminal_{i}") for i, p in enumerate(plans)]
    code.append(
        """static int delivery(const int *dims, const double *scalars,
        const double *const *inputs, const double *const *outputs, double tol) {
    int code=PASS;"""
    )
    for slot in compare:
        count = "*".join(f"(size_t)dims[{d[1:]}]" for d in plans[0].shapes[slot])
        code.append(
            f"    if(memcmp(inputs[{slot}],outputs[{slot}],sizeof(double)*{count})) return ALARM;"
        )
    for i in range(len(plans)):
        code.append(
            f"    code=terminal_{i}(dims,scalars,inputs,outputs,tol); if(code!=PASS) return code;"
        )
    return "\n".join(code + ["    return code;\n}"])


def emit(folder, ir, analysis, cfg, build, tools, hooks=False, *, exact=False):
    info, text, plans, merged = analysis
    entry = info["function"]
    invoke = lambda *args: subprocess.run(args, cwd=folder, check=True)
    invoke("llvm-extract-15", "--func=" + entry, "-S", ir, "-o", "region.ll")
    weave = dict(
        info,
        sources=info["sources"] + info["outputs"][:-1],
        events=list(range(info["delivery_event"])),
    )
    (folder / "weave.json").write_text(json.dumps([weave], indent=2) + "\n")
    (folder / "expressions.txt").write_text(text)
    for role in ("base", "replay"):
        invoke(
            tools[1],
            "weave",
            "region.ll",
            "weave.json",
            role,
            "fi" if hooks and role == "base" else "clean",
            role + ".ll",
        )
    with (folder / "adaptive.log").open("w") as log:
        subprocess.run(
            [
                "opt-15",
                f"-load-pass-plugin={build}/libAdaptiveFTPass.so",
                "-passes=adaptive-ft,verify",
                "-atft-entry=" + entry,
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
                "adaptive.ll",
            ],
            cwd=folder,
            stderr=log,
            check=True,
        )
    tags = ("ATFT_ABFT_INSERTED", "ATFT_REGION", "ATFT_DMR_GENERIC")
    info["adaptive"] = [
        s
        for s in (folder / "adaptive.log").read_text().splitlines()
        if s.startswith(tuple(f"{t},{entry}," for t in tags))
    ]
    model = cfg["local_model"]
    proof = dict(
        model=model, eligible=[], reason="retain checks for multiple delivery buffers"
    )
    if exact:
        proof["reason"] = "independent replay on private buffers"
    elif info["compare_inputs"]:
        proof["reason"] = (
            "retain local checks when immutable inputs are checked separately"
        )
    elif len(plans) == 1:
        try:
            proof = prune.certify(text, info, model)
        except (Unsupported, prune.isl.Error) as exc:
            proof = dict(model=model, eligible=[], reason=str(exc))
    if exact:
        proof["actions"] = []
        primary = "base.ll" if model == "cell" else "adaptive.ll"
        info["candidate_local"] = info["adaptive"]
        if primary == "base.ll":
            info["adaptive"] = []
        info["checker_backup"] = sorted(
            (set(merged.shapes) - merged.written) | set(merged.backup)
        )
        info["checker_snapshots"] = info["checker_backup"]
        info["workspace_slots"] = sorted(merged.shapes)
    else:
        proof["actions"] = prune.transform(tools[2], folder, entry, proof)
        primary = "pruned.ll"
    info.update(
        pruning=proof,
        contract=cfg,
        test_hooks=hooks,
        backend=(
            "exact" if exact else ("adaptive" if info["adaptive"] else "projection")
        ),
        primary=primary,
    )
    # Hide the transformed implementation. Export the caller's original symbol.
    invoke(
        "clang-15",
        "-O3",
        "-ffp-contract=off",
        "-fPIC",
        "-c",
        primary,
        "-o",
        "primary.o",
    )
    invoke("llvm-objcopy-15", "--redefine-sym", entry + "=atft_body", "primary.o")
    # Use the existing replay wrapper's ABI with the private implementation symbol.
    setup = """#include <stdlib.h>
#include "project.h"
#include "atft_runtime.h"
__attribute__((constructor)) static void init_runtime(void) { atft_abft_set(1,0); }
"""
    # Tell C how to bind the private primary without changing the replay name.
    types = ", ".join(parameters(merged))
    args = ", ".join(f"p{i}" for i in range(len(merged.signature)))
    # Pass the live read-only buffers alongside the terminal arrays. Their
    # trusted counterparts come from the same snapshots used for replay.
    call_plan = replace(merged, outputs=merged.outputs + info["compare_inputs"])
    if exact:
        import direct

        checker = direct.CHECK
        guard = direct.guard(
            merged, entry, info["compare_inputs"], bool(info["adaptive"])
        )
    else:
        checker = checks(plans, info["compare_inputs"])
        guard = wrapper(call_plan, entry, "delivery", adaptive=bool(info["adaptive"]))
    header, api = interface(merged, weave, hooks)
    public = f"""static _Thread_local int status=-1;
int atft_last_status(void) {{ return status; }}
void atft_export({types}) __asm__("{entry}");
void atft_export({types}) {{
    status=protected_{entry}({args},{float(cfg["tolerance"]).hex()});
    if(status<0) abort();
}}"""
    bind = f'extern void {entry}({types}) __asm__("atft_body");'
    if exact:
        bind = f"extern void atft_body({types});"
    (folder / "guard.c").write_text(
        "\n".join(
            [
                setup,
                TEST_HOOKS if hooks else "",
                checker,
                bind,
                guard,
                api,
                public,
            ]
        )
        + "\n"
    )
    (folder / "protected.h").write_text(header + "int atft_last_status(void);\n")
    exports = [entry, "atft_last_status", "protected_" + entry]
    if hooks:
        exports += ["atft_test_hits", "atft_test_flip"]
    (folder / "exports.map").write_text(
        "{ global: " + "; ".join(exports) + "; local: *; };\n"
    )
    prune.link(folder, build, "primary.o", "protected.so")
    (folder / "contract.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument(
        "--entry", help="only needed if the module has multiple candidate entries"
    )
    parser.add_argument("--out", required=True, type=Path, help="new directory")
    parser.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    parser.add_argument("--policy", type=Path, default=HERE / "policy.yaml")
    parser.add_argument(
        "--plan", action="store_true", help="analyze without producing a library"
    )
    args = parser.parse_args()
    try:
        cfg = policy(args.policy)
        out = args.out.resolve()
        require(not out.exists(), "use a new directory")
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as tmp:
            d = Path(tmp)
            tools = build_tools(d)
            ir, entries = normalize(args.source.resolve(), d, tools)
            entry = args.entry
            if entry is None:
                require(
                    len(entries) == 1,
                    f"found {len(entries)} candidate entries, select one with --entry",
                )
                entry = next(iter(entries))
            analysis = analyze(ir, entries, entry, tools, cfg)
            work = d / "result"
            work.mkdir()
            info = analysis[0]
            if args.plan:
                (work / "contract.json").write_text(
                    json.dumps(dict(info, contract=cfg), indent=2) + "\n"
                )
            else:
                emit(work, ir, analysis, cfg, args.adaptive_build.resolve(), tools)
            work.rename(out)
            label = lambda i: info["names"][i] or f"arg{i}"
            for key in [
                "entry_inputs",
                "sources",
                "outputs",
                "compare_inputs",
                "trusted_readonly",
            ]:
                print(key, [label(i) for i in info[key]])
            print(entry, info["policies"], info.get("backend", "analysis only"), out)
    except (
        Unsupported,
        ValueError,
        OSError,
        prune.isl.Error,
        subprocess.CalledProcessError,
        yaml.YAMLError,
    ) as exc:
        parser.exit(2, f"Protection unavailable: {exc}\n")


if __name__ == "__main__":
    main()
