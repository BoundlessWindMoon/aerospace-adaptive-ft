"""Use the existing delivery compiler first, then a replayable numeric fallback."""

import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory

import yaml
import compile as front
import direct
from compile import HERE, ROOT, require, Unsupported


class ReplayDeclined(Unsupported):
    """The single-function scanner declined a valid external entry."""


def settings(path):
    cfg = yaml.safe_load(path.read_text())
    require(
        type(cfg["max_dimension"]) is int and 1 <= cfg["max_dimension"] <= 1024,
        "invalid dimension bound",
    )
    require(
        type(cfg["max_snapshot_bytes"]) is int
        and 8 <= cfg["max_snapshot_bytes"] < 2**63,
        "invalid snapshot limit",
    )
    return cfg, front.policy(path.parent / cfg["contract"])


def compile_footprint(d):
    flags = lambda *args: shlex.split(
        subprocess.check_output(["llvm-config-15", *args], text=True)
    )
    exe = d / "footprint"
    subprocess.run(
        [
            "clang++-15",
            *flags("--cxxflags"),
            "-std=c++17",
            "-O1",
            HERE / "Footprint.cpp",
            *flags(
                "--ldflags", "--libs", "core", "irreader", "analysis", "--system-libs"
            ),
            "-o",
            exe,
        ],
        check=True,
    )
    return exe


def inspect(folder, ir, entries, entry, tool, cause):
    require(
        entry in entries
        and re.fullmatch(r"[a-zA-Z_]\w*", entry, re.ASCII)
        and not entry.startswith("atft_"),
        "unsupported external entry",
    )
    subprocess.run(
        ["llvm-extract-15", "--func=" + entry, "-S", ir, "-o", "region.ll"],
        cwd=folder,
        check=True,
    )
    scan = subprocess.run(
        [tool, "region.ll", entry, "replay.ll", "extent.ll"],
        capture_output=True,
        text=True,
        cwd=folder,
    )
    if scan.returncode != 0:
        if scan.returncode != 2:
            raise RuntimeError(scan.stderr or "footprint tool failed")
        raise ReplayDeclined(f"{cause} | {scan.stderr.strip()}")
    info = json.loads(scan.stdout)
    slots = entries[entry]["pointers"]
    info.update(
        function=entry,
        initial_rejection=str(cause),
        names=entries[entry]["names"],
        buffers=slots,
        readonly=sorted(set(slots) - set(info["written"])),
        fallback=True,
        targets="all written prefixes",
    )
    return info


def header(info, cfg, contract):
    sig = info["signature"]
    labels = [f"p{i}" for i in range(len(sig))]
    cat = lambda i: (
        "DIM"
        if sig[i] == "int"
        else (
            "SCALAR"
            if sig[i] == "double"
            else "WRITE" if i in info["written"] else "READ"
        )
    )
    types = {"ptr": "double *", "int": "int", "double": "double"}
    params = ", ".join(types[t] + " " + p for t, p in zip(sig, labels))
    arr = (
        lambda t, ctype: "(("
        + ctype
        + "[]){"
        + ",".join(p if k == t else "0" for k, p in zip(sig, labels))
        + "})"
    )
    ext = ", ".join(
        f"&lens[{i}]" if t == "ptr" else f"d[{i}]" if t == "int" else "0.0"
        for i, t in enumerate(sig)
    )
    call = ", ".join(
        f"a[{i}]" if t == "ptr" else f"d[{i}]" if t == "int" else f"s[{i}]"
        for i, t in enumerate(sig)
    )
    sizes = ", ".join("uint64_t *" if t == "ptr" else types[t] for t in sig)
    return f"""#define ORIGINAL "{info['function']}"
#define GUARDED protected_{info['function']}
#define SIGNATURE {params}
#define ARGUMENTS {', '.join(labels)}
#define DIMS {arr("int","int")}
#define SCALARS {arr("double","double")}
#define BUFFERS {arr("ptr","double*")}
#define TOLERANCE {float(contract['tolerance']).hex()}
#define MAX_DIM {cfg['max_dimension']}
#define MAX_BYTES UINT64_C({cfg['max_snapshot_bytes']})
#define HAS_LOCAL {int(bool(info["adaptive"]))}
#define ALLOW_LOCAL {int(info["budgeted"])}
#define NARG {len(sig)}
enum {{ DIM,SCALAR,READ,WRITE }};
static const unsigned kind[NARG]={{{','.join(cat(i) for i in range(len(sig)))}}};
extern void atft_extent({sizes});
extern void atft_body(SIGNATURE), atft_replay(SIGNATURE);
static void extent(int *d,uint64_t *lens) {{ atft_extent({ext}); }}
static void primary(int *d,double *s,double **a) {{ atft_body({call}); }}
static void replay(int *d,double *s,double **a) {{ atft_replay({call}); }}
"""


def generate(folder, info, cfg, contract, build, *, budgeted=False, trial=False):
    entry = info["function"]
    cmd = [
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
        "region.ll",
        "-o",
        "adaptive.ll",
    ]
    with (folder / "adaptive.log").open("w") as log:
        subprocess.run(cmd, check=True, cwd=folder, stderr=log)
    tags = ("ATFT_ABFT_INSERTED", "ATFT_REGION", "ATFT_DMR_GENERIC")
    active = [
        s
        for s in (folder / "adaptive.log").read_text().splitlines()
        if s.startswith(tuple(f"{tag},{entry}," for tag in tags))
    ]
    modes = (
        ["dual"]
        + (["checked"] if active else [])
        + (["local"] if active and budgeted else [])
    )
    info.update(
        adaptive=active,
        budgeted=budgeted,
        modes=modes,
        default="dual",
        backend="fallback",
        contract=contract,
        max_dimension=cfg["max_dimension"],
        max_snapshot_bytes=cfg["max_snapshot_bytes"],
    )
    (folder / "entry.h").write_text(header(info, cfg, contract))
    (folder / "protected.h").write_text(
        "#pragma once\n#ifndef ATFT_FALLBACK_MODES\n#define ATFT_FALLBACK_MODES\n"
        "enum { ATFT_DUAL=0, ATFT_LOCAL=1, ATFT_CHECKED=2 };\n#endif\n"
        "int atft_last_status(void);\nint atft_set_mode(int);\n"
        + f"int protected_{entry}("
        + ", ".join("double *" if t == "ptr" else t for t in info["signature"])
        + ", double);\n"
    )
    names = [entry, "protected_" + entry, "atft_last_status", "atft_set_mode"]
    run = lambda *args: subprocess.run(args, cwd=folder, check=True)
    flags = ["clang-15", "-O3", "-fPIC", "-ffp-contract=off"]
    run(*flags, "-c", "adaptive.ll", "-o", "primary.o")
    run("llvm-objcopy-15", "--redefine-sym", entry + "=atft_body", "primary.o")
    run(*flags, "-c", "replay.ll", "-o", "replay.o")
    run(*flags, "-c", "extent.ll", "-o", "extent.o")
    for test in [False, True] if trial else [False]:
        symbols = names + (["arm", "hit_count", "sizes"] if test else [])
        exports = "trial.map" if test else "exports.map"
        (folder / exports).write_text(
            "{ global: " + "; ".join(symbols) + "; local: *; };\n"
        )
        run(
            *flags,
            "-I",
            ROOT / "include",
            "-I",
            folder,
            "-shared",
            *(["-DTRIAL"] if test else []),
            HERE / "fallback.c",
            "primary.o",
            "extent.o",
            "replay.o",
            build / "libatft_rt.a",
            "-lm",
            "-Wl,-z,defs,--version-script=" + exports,
            "-o",
            "trial.so" if test else "protected.so",
        )
    (folder / "contract.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def link_primary(folder, build, entry, source, output):
    """Bind another certified primary to the unchanged delivery/replay wrapper."""
    obj = output + ".o"
    subprocess.run(
        ["clang-15", "-O3", "-ffp-contract=off", "-fPIC", "-c", source, "-o", obj],
        check=True,
        cwd=folder,
    )
    subprocess.run(
        ["llvm-objcopy-15", "--redefine-sym", entry + "=atft_body", obj],
        check=True,
        cwd=folder,
    )
    front.prune.link(folder, build, obj, output)


def residual_proof(analysis, contract):
    """Separate persistent, immutable entry events from single-cell store events.

    Keep the existing memcmp and its trusted snapshots in the real guard.
    Only the proof for the disjoint remaining event set sees the smaller plan.
    """
    info, text, plans, merged = analysis
    compared = set(info["compare_inputs"])
    if not (
        contract["local_model"] == "cell"
        and contract["sources"] == "all_inputs"
        and compared
        and len(plans) == 1
        and info["sources"]
    ):
        return None
    plan = plans[0]
    require(
        compared == set(info["entry_inputs"])
        and compared.isdisjoint(merged.written)
        and compared <= set(merged.inputs)
        and set(plan.backup) | compared
        == set(merged.backup)
        == set(info["checker_backup"])
        and set(plan.snapshots) | compared
        == set(merged.snapshots)
        == set(info["checker_snapshots"])
        and set(info["event_slots"])
        == set(info["sources"] + info["outputs"]) | compared,
        "incomplete immutable input coverage",
    )
    residual = dict(
        info,
        entry_inputs=[],
        checker_backup=plan.backup,
        checker_snapshots=plan.snapshots,
    )
    proof = front.prune.certify(text, residual, "cell")
    proof["compared_inputs"] = sorted(compared)
    return proof


def project(
    folder, ir, analysis, contract, build, tools, *, hooks=False, limit=268435456
):
    choice = direct.choose(analysis, limit)
    analysis[0]["selection"] = choice
    exact = choice["method"] == "exact"
    info = front.emit(
        folder, ir, analysis, contract, build, tools, hooks=hooks, exact=exact
    )
    if exact:
        return info
    try:
        proof = residual_proof(analysis, contract)
    except (Unsupported, front.prune.isl.Error) as exc:
        info["pruning"]["reason"] = str(exc)
        proof = None
    if proof:
        entry = info["function"]
        proof["actions"] = front.prune.transform(tools[2], folder, entry, proof)
        if any(a[0] == "drop" for a in proof["actions"]):
            link_primary(folder, build, entry, "pruned.ll", "protected.so")
        info["pruning"] = proof
    (folder / "contract.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def resolve(
    folder,
    ir,
    entries,
    entry,
    tools,
    foot,
    cfg,
    contract,
    build,
    *,
    budgeted=False,
    plan=False,
    scanner=None,
):
    try:
        analysis = front.analyze(ir, entries, entry, tools, contract)
    except Unsupported as reason:
        try:
            info = inspect(folder, ir, entries, entry, foot, reason)
        except ReplayDeclined as rejected:
            from effects import extend

            return extend(
                folder,
                ir,
                entries,
                entry,
                cfg,
                contract,
                rejected,
                plan=plan,
                scanner=scanner,
            )
        if not plan:
            return generate(folder, info, cfg, contract, build, budgeted=budgeted)
    else:
        info = analysis[0]
        if not plan:
            return project(
                folder,
                ir,
                analysis,
                contract,
                build,
                tools,
                limit=cfg["max_snapshot_bytes"],
            )
        info["selection"] = direct.choose(analysis, cfg["max_snapshot_bytes"])
    (folder / "contract.json").write_text(
        json.dumps(dict(info, contract=contract), indent=2) + "\n"
    )
    return info


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--entry")
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--config", type=Path, default=HERE / "fallback.yaml")
    cli.add_argument(
        "--adaptive-build", type=Path, default=ROOT / "build/auto/adaptive"
    )
    cli.add_argument("--plan", action="store_true")
    cli.add_argument(
        "--budgeted",
        action="store_true",
        help="allow calibrated callers to opt into local checks only",
    )
    args = cli.parse_args()
    try:
        cfg, contract = settings(args.config)
        out = args.out.resolve()
        require(not out.exists(), "use a new output path")
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as tmp:
            d = Path(tmp)
            tools = front.build_tools(d)
            ir, entries = front.normalize(args.source.resolve(), d, tools)
            require(
                args.entry or len(entries) == 1,
                "select an exported function using --entry",
            )
            work = d / "result"
            work.mkdir()
            info = resolve(
                work,
                ir,
                entries,
                args.entry or next(iter(entries)),
                tools,
                compile_footprint(d),
                cfg,
                contract,
                args.adaptive_build.resolve(),
                budgeted=args.budgeted,
                plan=args.plan,
            )
            work.rename(out)
            print(
                info["function"],
                info.get("backend", "analysis"),
                info.get("default", ""),
                out,
            )
            if info.get("fallback"):
                print("Projection declined:", info["initial_rejection"])
                print("Written argument indices:", info["written"])
    except (
        ValueError,
        Unsupported,
        RuntimeError,
        OSError,
        subprocess.CalledProcessError,
        yaml.YAMLError,
    ) as exc:
        cli.exit(2, f"Protection unavailable: {exc}\n")


if __name__ == "__main__":
    main()
