"""Build paired variants from the same SSA module and the frozen AdaptiveFT pass."""

import csv
import json
from pathlib import Path
import subprocess
import yaml

import auto
import effects
from auto import ROOT, HERE, front, Unsupported
from exercise import require
from fallback_study import digest
from prune_study import named_ir
from study import save


def build_variants(tmp, upstream, build):
    config, policy = auto.settings(HERE / "system.yaml")
    cfg = config["study"]
    protocol = yaml.safe_load((ROOT / "tools/validation/protocol.yaml").read_text())
    for name, sha in protocol["external"]["sha256"].items():
        require(digest(upstream / name) == sha, "external source changed")
    with (ROOT / "results/transparent-effects/cases.csv").open() as f:
        cohort = [r for r in csv.DictReader(f) if r["cohort"] in cfg["cohort"]]
    tools = front.build_tools(tmp)
    foot = auto.compile_footprint(tmp)
    scanner = effects.build_scanner(tmp)
    modules = {}
    for group, source in [
        ("polybench", named_ir(tmp)),
        ("external", upstream / "r8lib.c"),
    ]:
        d = tmp / group
        d.mkdir()
        modules[group] = front.normalize(source, d, tools)
    rows = []
    for old in cohort:
        group, entry = old["cohort"], old["entry"]
        ir, entries = modules[group]
        folder = tmp / group / entry
        folder.mkdir()
        try:
            info = auto.resolve(
                folder,
                ir,
                entries,
                entry,
                tools,
                foot,
                config,
                policy,
                build,
                scanner=scanner,
            )
        except Unsupported as exc:
            require(
                old["backend"] == "reject" and str(exc) == old["reason"],
                "rejection drift",
            )
            rows.append(old)
            continue
        backend = info["backend"]
        if backend == "fallback":
            backend = "region" if info["adaptive"] else "dual"
        require(backend == old["backend"], "dispatch drift " + entry)
        trial = folder / "fi"
        projection = not info.get("fallback")
        if projection:
            trial.mkdir()
            args = front.analyze(ir, entries, entry, tools, policy)
            hooked = auto.project(trial, ir, args, policy, build, tools, hooks=True)
            require(hooked["pruning"] == info["pruning"], "FI changed check placement")
            if any(a[0] == "drop" for a in info["pruning"]["actions"]):
                for d in (folder, trial):
                    auto.link_primary(d, build, entry, "adaptive.ll", "keep.so")
        elif backend == "effects":
            effects.generate(folder, info, trial=True)
        else:
            auto.generate(folder, info, config, policy, build, trial=True)

        # Build local-only on the reachable original body even when the safe
        # deployment uses the effects path. Count actual insertion, not flags.
        if backend == "effects":
            with (folder / "local.log").open("w") as log:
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
                        "closure.ll",
                        "-o",
                        "adaptive.ll",
                    ],
                    cwd=folder,
                    check=True,
                    stderr=log,
                )
            tags = ("ATFT_ABFT_INSERTED", "ATFT_REGION", "ATFT_DMR_GENERIC")
            local = [
                line
                for line in (folder / "local.log").read_text().splitlines()
                if line.startswith(tuple(f"{t},{entry}," for t in tags))
            ]
        else:
            local = info["adaptive"]
        meta = describe(info, local, backend)
        (folder / "design.json").write_text(json.dumps(meta, indent=2) + "\n")
        rows.append(old)
        print("built", entry, meta["arms"], meta["drops"], flush=True)
    save(tmp / "cases.csv", rows)


def describe(info, local, backend):
    sig = info["signature"]
    projection = not info.get("fallback")
    if projection:
        sig = sig.split(",")
        slots = sorted(info["shapes"])
        inputs, outputs, mid = info["entry_inputs"], info["outputs"], info["sources"]
        types = ["f64" if k == "ptr" else "" for k in sig]
        backup = info["checker_backup"]
        events = info["event_slots"]
    else:
        slots = info["buffers"]
        types = info.get("elements", ["f64" if k == "ptr" else "" for k in sig])[
            : len(sig)
        ]
        outputs, mid = info["written"], []
        # No signed overflow assumptions for corrupted in-place integer operands.
        inputs = [i for i in slots if i in info["readonly"] or types[i].startswith("f")]
        backup = slots
        events = []
    proof = info.get("pruning", {})
    drops = [int(a[1]) for a in proof.get("actions", []) if a[0] == "drop"]
    arms = ["native", "dual"] + (["local"] if local else []) + ["full"]
    if drops:
        arms.append("keep")
    return dict(
        entry=info["function"],
        backend=backend,
        projection=projection,
        signature=sig,
        slots=slots,
        types=types,
        inputs=inputs,
        outputs=outputs,
        intermediates=mid,
        backup=backup,
        events=events,
        shapes=info.get("shapes", {}),
        arms=arms,
        drops=drops,
        local=local,
        pruning=proof,
        policy=info["contract"],
        compared=info.get("compare_inputs", []),
        scratch=info.get("scratch", []),
        math=info.get("math", []),
    )


def link_baselines(folder, meta, build):
    def run(*args):
        subprocess.run(args, cwd=folder, check=True)

    name = meta["entry"]
    sig = meta["signature"]
    args = [f"p{i}" for i in range(len(sig))]
    widths = [int(t[1:]) // 8 if t else 0 for t in meta["types"]]
    out = [int(i in meta["outputs"]) for i in range(len(sig))]
    values = [f"a[{i}]" if t == "ptr" else f"p{i}" for i, t in enumerate(sig)]
    timed = [
        v if t == "ptr" else "n" if t == "int" else "1.125" for v, t in zip(values, sig)
    ]
    (folder / "driver.h").write_text(
        f"""#define WOVEN {int(meta["projection"])}
#define HAS_MATH {int(bool(meta["math"]))}
#define NARG {len(sig)}
#define SIGNATURE {', '.join(('void *' if t=='ptr' else t) + ' ' + p for t,p in zip(sig,args))}
#define ARGS {', '.join(args)}
#define BUFFERS ((void *[]){{{','.join(p if t=='ptr' else '0' for t,p in zip(sig,args))}}})
#define CALL(f,a) f({', '.join(values)})
#define INVOKE(f,a,n) f({', '.join(timed)})
static const int width[NARG] = {{{','.join(map(str,widths))}}};
static const int output[NARG] = {{{','.join(map(str,out))}}};
"""
    )
    flags = ["clang-15", "-O3", "-ffp-contract=off", "-fPIC"]
    src = "closure.ll" if meta["backend"] == "effects" else "region.ll"
    run(*flags, "-shared", src, "-lm", "-Wl,-z,defs", "-o", "native.so")
    for trial in [False, True]:
        base = "fi/" if trial and meta["projection"] else ""
        files = []
        for role, source in [("local_body", "adaptive.ll"), ("raw_body", "base.ll")]:
            if role == "raw_body" and not base:
                continue
            obj = role + ".o"
            run(*flags, "-c", base + source, "-o", obj)
            run("llvm-objcopy-15", "--redefine-sym", name + "=" + role, obj)
            files.append(obj)
        symbols = ["setup", "last_status", "dual", "local"]
        symbols.extend(["arm", "hit_count", "raw"] if trial else ["timer"])
        kind = "inject" if trial else "bench"
        exports = kind + ".map"
        (folder / exports).write_text(
            "{ global: " + "; ".join(symbols) + "; local: *; };\n"
        )
        run(
            *flags,
            "-shared",
            "-I",
            folder,
            "-I",
            ROOT / "include",
            *(["-DTRIAL"] if trial else []),
            HERE / "system_ref.c",
            *files,
            build / "libatft_rt.a",
            "-lm",
            "-Wl,-z,defs,--version-script=" + exports,
            "-o",
            kind + ".so",
        )


def jobs(tmp):
    with (tmp / "cases.csv").open() as f:
        for row in csv.DictReader(f):
            if row["backend"] != "reject":
                folder = tmp / row["cohort"] / row["entry"]
                yield folder, json.loads((folder / "design.json").read_text())


def historical_build(tmp, config):
    """Extract only source files from the thesis checkpoint. Never switch branches."""
    prior = tmp / "midterm"
    prior.mkdir(exist_ok=True)
    meta = {}
    cfg = config["midterm"]
    for path in (
        "passes/AdaptiveFTPass.cpp",
        "include/atft_runtime.h",
        "runtime/atft_runtime.c",
        "experiments/measure_main_matrix.py",
        "experiments/benchmark_harness.py",
    ):
        dst = prior / Path(path).name
        dst.write_bytes(
            subprocess.check_output(
                ["git", "show", cfg["commit"] + ":" + path], cwd=ROOT
            )
        )
        meta[path] = digest(dst)
    flags = subprocess.check_output(["llvm-config-15", "--cxxflags"], text=True).split()

    def run(*args):
        subprocess.run(args, cwd=prior, check=True)

    run(
        "clang++-15",
        *flags,
        "-std=c++17",
        "-fexceptions",
        "-fno-rtti",
        "-fPIC",
        "-shared",
        "AdaptiveFTPass.cpp",
        "-o",
        "pass.so",
    )
    run(
        "clang-15",
        "-O3",
        "-march=native",
        "-fPIC",
        "-c",
        "atft_runtime.c",
        "-o",
        "rt.o",
    )
    (tmp / "midterm.json").write_text(
        json.dumps(
            dict(
                commit=cfg["commit"],
                flags=cfg["flags"],
                sources=meta,
                objects={s: digest(prior / s) for s in ("pass.so", "rt.o")},
            ),
            indent=2,
        )
        + "\n"
    )
    return prior


def historical_variant(folder, meta, prior, config):
    # This historical pass discovers bench_* entries. Only the internal name
    # of the selected function is adapted for external modules.
    entry = meta["entry"]
    name = entry if entry.startswith("bench_") else "bench_selected"
    records = []
    for trial in (False, True):
        base = "fi/" if trial and meta["projection"] else ""
        source = (
            base + "base.ll"
            if base
            else ("closure.ll" if meta["backend"] == "effects" else "region.ll")
        )
        ll = (folder / source).read_text()
        if name != entry:
            require("@" + name + "(" not in ll, "historical naming collision")
            ll = ll.replace("@" + entry + "(", "@" + name + "(")
        (folder / "historical.ll").write_text(ll)

        def run(*args, **kwargs):
            subprocess.run(args, cwd=folder, check=True, **kwargs)

        stem = "midtrial" if trial else "mid"
        with (folder / (stem + ".log")).open("w") as log:
            run(
                "opt-15",
                f"-load-pass-plugin={prior}/pass.so",
                "-passes=adaptive-ft,verify",
                *config["midterm"]["flags"],
                "-S",
                "historical.ll",
                "-o",
                "old.ll",
                stderr=log,
            )
        marks = [
            line
            for line in (folder / (stem + ".log")).read_text().splitlines()
            if line.startswith(
                (
                    "ATFT_ABFT_INSERTED,",
                    "ATFT_DMR_GENERIC,",
                    "ATFT_ADDR_DMR,",
                    "ATFT_INT_RESIDUE,",
                    "ATFT_CMP_TMR_SITES,",
                )
            )
        ]
        records.append(marks)
        if not marks:
            continue
        flags = ["clang-15", "-O3", "-ffp-contract=off", "-fPIC"]
        run(*flags, "-c", "old.ll", "-o", "old.o")
        run("llvm-objcopy-15", "--redefine-sym", name + "=local_body", "old.o")
        exports = "inject.map" if trial else "bench.map"
        run(
            *flags,
            "-I",
            prior,
            "-I",
            folder,
            "-shared",
            *(["-DTRIAL"] if trial else []),
            HERE / "system_ref.c",
            "old.o",
            *(["raw_body.o"] if base else []),
            prior / "rt.o",
            "-lm",
            "-Wl,-z,defs,--version-script=" + exports,
            "-o",
            stem + ".so",
        )
    meta["midterm"] = records
    if all(records):
        meta["arms"].insert(2, "midterm")
    (folder / "design.json").write_text(json.dumps(meta, indent=2) + "\n")
