"""Lower closed numeric call graphs to exact dual execution."""

import json
import shlex
import subprocess

from compile import HERE, Unsupported


def build_scanner(folder):
    def flags(*args):
        return shlex.split(
            subprocess.check_output(["llvm-config-15", *args], text=True)
        )

    scanner = folder / "effects"
    subprocess.run(
        [
            "clang++-15",
            *flags("--cxxflags"),
            "-std=c++17",
            "-O1",
            HERE / "Effects.cpp",
            *flags(
                "--ldflags",
                "--libs",
                "core",
                "irreader",
                "analysis",
                "transformutils",
                "--system-libs",
            ),
            "-o",
            scanner,
        ],
        check=True,
    )
    return scanner


def analyze(folder, ir, entry, scanner):
    def scan(filename, action):
        result = subprocess.run(
            [scanner, filename, entry, action],
            cwd=folder,
            capture_output=True,
            text=True,
        )
        if result.returncode == 2:
            raise Unsupported(result.stderr.strip())
        result.check_returncode()
        return result.stdout

    def run(*args):
        subprocess.run(args, cwd=folder, check=True)

    extract = ["llvm-extract-15", "-S", "--func=" + entry]
    run(*extract, "--recursive", ir, "-o", "closure.ll")
    scan("closure.ll", "--inline")
    run(*extract, "inline.ll", "-o", "only.ll")
    run(
        "opt-15",
        "-S",
        "-passes=function(early-cse,gvn,simplifycfg)",
        "only.ll",
        "-o",
        "compact.ll",
    )
    info = json.loads(scan("compact.ll", "--lower"))
    run("opt-15", "-S", "-passes=function(mem2reg,dce)", "extent.ll", "-o", "extent.ll")
    return info


def headers(folder, info):
    sig = info["signature"]
    entry = info["function"]
    names = [f"p{i}" for i in range(len(sig))]
    types = ["void *" if t == "ptr" else t for t in sig]
    params = ", ".join(f"{t} {p}" for t, p in zip(types, names))
    kinds = [
        (
            "DIM"
            if t == "int"
            else (
                "SCALAR"
                if t == "double"
                else "WRITE" if i in info["written"] else "READ"
            )
        )
        for i, t in enumerate(sig)
    ]
    widths = [int(t[1:]) // 8 if t else 0 for t in info["elements"]]

    def array(tag, ctype):
        items = ", ".join(p if t == tag else "0" for t, p in zip(sig, names))
        return "((" + ctype + "[]){" + items + "})"

    ext = ", ".join(f"d[{i}]" if t == "int" else "0" for i, t in enumerate(sig))
    call = ", ".join(
        f"{dict(ptr='a', int='d', double='s')[t]}[{i}]" for i, t in enumerate(sig)
    )
    (folder / "entry.h").write_text(
        f"""#define ORIGINAL "{entry}"
#define GUARDED protected_{entry}
#define SIGNATURE {params}
#define ARGUMENTS {', '.join(names)}
#define DIMS {array("int", "int")}
#define SCALARS {array("double", "double")}
#define BUFFERS {array("ptr", "void *")}
#define TOLERANCE {float(info["contract"]["tolerance"]).hex()}
#define MAX_DIM {info["max_dimension"]}
#define MAX_BYTES UINT64_C({info["max_snapshot_bytes"]})
#define NARG {len(sig)}
#define NSLOT {len(widths)}
enum {{ DIM, SCALAR, READ, WRITE }};
static const unsigned char kind[NARG] = {{{', '.join(kinds)}}};
static const int width[NSLOT] = {{{', '.join(map(str, widths))}}};
extern void atft_extent(SIGNATURE), atft_replay(SIGNATURE);
static void extent(int *d) {{ atft_extent({ext}); }}
static void replay(int *d, double *s, void **a) {{ atft_replay({call}); }}
"""
    )
    (folder / "protected.h").write_text(
        f"""#pragma once
#ifndef ATFT_FALLBACK_MODES
#define ATFT_FALLBACK_MODES
enum {{ ATFT_DUAL=0, ATFT_LOCAL=1, ATFT_CHECKED=2 }};
#endif
int atft_last_status(void);
int atft_set_mode(int);
int protected_{entry}({', '.join(types)}, double);
"""
    )


def generate(folder, info, *, trial=False):
    headers(folder, info)
    entry = info["function"]
    names = [entry, "protected_" + entry, "atft_last_status", "atft_set_mode"]
    if trial:
        names.extend(["arm", "hit_count", "sizes", "capture"])
    stem = "trial" if trial else "protected"
    exports = stem + ".map"
    (folder / exports).write_text("{ global: " + "; ".join(names) + "; local: *; };\n")
    subprocess.run(
        [
            "clang-15",
            "-O3",
            "-ffp-contract=off",
            "-fPIC",
            "-shared",
            "-I",
            folder,
            *(["-DTRIAL"] if trial else []),
            HERE / "effects.c",
            "replay.ll",
            "extent.ll",
            "-lm",
            "-Wl,-z,defs,--version-script=" + exports,
            "-o",
            stem + ".so",
        ],
        check=True,
        cwd=folder,
    )


def extend(
    folder, ir, entries, entry, cfg, contract, reason, *, plan=False, scanner=None
):
    try:
        info = analyze(folder, ir, entry, scanner or build_scanner(folder))
    except Unsupported as exc:
        raise Unsupported(f"{reason} | {exc}") from exc
    slots = entries[entry]["pointers"]
    info.update(
        function=entry,
        initial_rejection=str(reason),
        names=entries[entry]["names"],
        buffers=slots,
        readonly=sorted(set(slots) - set(info["written"])),
        fallback=True,
        targets="all written prefixes",
        backend="effects",
        modes=["dual"],
        default="dual",
        adaptive=[],
        budgeted=False,
        contract=contract,
        max_dimension=cfg["max_dimension"],
        max_snapshot_bytes=cfg["max_snapshot_bytes"],
    )
    if not plan:
        generate(folder, info)
    (folder / "contract.json").write_text(json.dumps(info, indent=2) + "\n")
    return info
