"""Paired local-check removal: declared boundary events, scalar IR probes, clean cost."""

import argparse
from collections import Counter
import csv
import ctypes as ct
import gzip
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
import yaml

import prune as p
import study
from prune import ROOT, HERE, Unsupported

PTR = ct.POINTER(ct.c_double)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def compile_cwd(folder, *cmd):
    subprocess.run(cmd, cwd=folder, check=True)


def named_ir(folder):
    compile_cwd(
        folder,
        "clang-15",
        "-O1",
        "-fno-discard-value-names",
        "-ffp-contract=off",
        "-Xclang",
        "-disable-llvm-passes",
        "-S",
        "-emit-llvm",
        ROOT / "benchmarks/benchmarks.c",
        *study.inc_flags([ROOT / d for d in study.BENCH_INCLUDE_DIRS]),
        "-o",
        "raw.ll",
    )
    compile_cwd(
        folder,
        "opt-15",
        "-passes=always-inline,sroa,mem2reg,loop-simplify",
        "-S",
        "raw.ll",
        "-o",
        "ssa.ll",
    )
    return folder / "ssa.ll"


def arrays(info, dims, seed):
    rng = np.random.default_rng(seed)
    sizes = iter(dims)
    kinds = info["signature"].split(",")
    args = [next(sizes) if t == "int" else 1.31 if t == "double" else None for t in kinds]
    buffers = {}
    for i, shape in sorted(info["shapes"].items()):
        length = math.prod(args[int(p[1:])] for p in shape)
        x = rng.uniform(-1.0, 1.0, length).astype(np.float64)
        buffers[i] = x
        args[i] = x.ctypes.data_as(PTR)
    types = [dict(int=ct.c_int, ptr=PTR, double=ct.c_double)[t] for t in kinds]
    return args, types, buffers


def restore(buffers):
    original = {i: x.copy() for i, x in buffers.items()}

    def reset():
        for i, x in buffers.items():
            x[:] = original[i]

    return reset


def load_probe(pruner, build, d, info, proof, tag):
    module = tag + ".ll"
    library = tag + ".so"
    rows = p.transform(pruner, d, info["function"], proof, name=module, probe=True)
    sites = [(int(r[1]), r[2]) for r in rows if r[0] == "site"]
    check(sites, "no scalar probes")
    (d / "probe.c").write_text(f"#define NUM_SITES {len(sites)}\n" + (HERE / "probe.c").read_text())
    (d / "probe.map").write_text(
        "{ global: protected_*; arm; arm_column; hit_count; reached; local: *; };\n"
    )
    p.link(d, build, module, library, probe=True)
    lib = ct.CDLL(str(d / library))
    lib.arm.restype = lib.arm_column.restype = None
    call = getattr(lib, "protected_" + info["function"])
    return lib, call, sites


def challenge(pruner, build, d, info, versions, tol):
    """E=I, F=[[1,-1],[0,1]]. A column perturbation of E hides in both sums."""
    expr = (d / "expressions.txt").read_text()
    cert = p.certify(expr, info, "column")
    col = load_probe(pruner, build, d, info, cert, "column")
    args, types, data = arrays(info, [2] * 5, 0)
    slots = dict(zip(info["params"], range(len(info["params"]))))
    for name in ("A", "B", "C"):
        data[slots[name]][:] = [1, 0, 0, 1]
    data[slots["D"]][:] = gold = np.array([1.0, -1.0, 0.0, 1.0])
    reset = restore(data)
    result = []
    for label, (lib, guard, _) in zip(("full", "cell_outside_model", "column"), [*versions, col]):
        guard.argtypes = types + [ct.c_double]
        reset()
        lib.arm_column(slots["E"], 0, 2)
        status = guard(*args, tol)
        check(lib.hit_count() == 1 and status in (0, 1, 2), "challenge probe missed")
        diff = data[info["output"]] - gold
        result.append(
            dict(
                variant=label,
                status=status,
                delta=diff.tolist(),
                relative_error=float(np.linalg.norm(diff) / np.linalg.norm(gold)),
            )
        )
    return result


def stress(pruner, build, d, info, cert, opts, cfg, out):
    name = info["function"]
    tol = cfg["tolerance"]
    versions = [
        load_probe(pruner, build, d, info, proof, tag)
        for proof, tag in [({"eligible": []}, "full_probe"), (cert, "cut_probe")]
    ]
    check(versions[0][2] == versions[1][2], "IR site list differs")
    args, types, data = arrays(info, opts["shape"], cfg["seed"])
    reset = restore(data)
    compile_cwd(
        d, "clang-15", "-O3", "-ffp-contract=off", "-shared", "-fPIC", "region.ll", "-o", "ref.so"
    )
    reference = getattr(ct.CDLL(str(d / "ref.so")), name)
    reference.argtypes = types
    reference.restype = None
    reference(*args)
    gold = data[info["output"]].copy()
    limit = np.linalg.norm(gold) * tol
    activity = []
    for lib, guard, sites in versions:
        guard.argtypes = types + [ct.c_double]
        reset()
        lib.arm(-1, 0, 0)
        check(
            guard(*args, tol) == 0 and np.array_equal(data[info["output"]], gold),
            "invalid probe control",
        )
        activity.append([lib.reached(s) for s, _ in sites])
    check(activity[0] == activity[1], "dynamic site counts differ")
    rows = []
    traces = bytearray()
    for (site, op), visits in zip(versions[0][2], activity[0]):
        if not visits:
            continue
        counts = Counter()
        for index in range(visits):
            for bit in range(64):
                pair = []
                for tag, (lib, guard, _) in zip(("full", "cut"), versions):
                    reset()
                    lib.arm(site, index, bit)
                    status = guard(*args, tol)
                    check(lib.hit_count() == 1 and status in (0, 1, 2), "invalid dynamic injection")
                    with np.errstate(all="ignore"):
                        error = np.linalg.norm(data[info["output"]] - gold)
                    check(not status or error == 0, "incorrect replay")
                    bad = int(not error <= limit)
                    counts[tag + "_bad"] += bad
                    counts[tag + "_retry"] += int(bool(status))
                    pair.append(status + 4 * bad)
                counts["new_bad"] += int(pair[0] < 4 <= pair[1])
                counts["avoided_retry"] += int((pair[0] & 3) != 0 and pair[1] == 0)
                counts["added_retry"] += int((pair[1] & 3) != 0 and pair[0] == 0)
                traces.append(pair[0] * 16 + pair[1])
        rows.append(dict(function=name, site=site, op=op, trials=visits * 64, **counts))
    (out / (name + ".gz")).write_bytes(gzip.compress(bytes(traces), mtime=0))
    if name == opts["cancellation"]:
        result = challenge(pruner, build, d, info, versions, tol)
        (out / "cancellation.json").write_text(json.dumps(result, indent=2) + "\n")
        print("column challenge", result, flush=True)
    return rows


def measure(d, info, cfg, options):
    # Time a direct C function-pointer call. Restore old values outside each
    # timed interval. Both versions use the identical typed wrapper and data.
    kinds = info["signature"].split(",")
    args = [
        "a[%d]" % i if t == "ptr" else "1.31" if t == "double" else "n" for i, t in enumerate(kinds)
    ]
    sig = ", ".join(["double *" if t == "ptr" else t for t in kinds] + ["double"])
    restores = "\n".join(
        f"memcpy(a[{i}],old[{i}],sizeof(double)*{('n*n' if len(info['shapes'][i])==2 else 'n')});"
        for i in info["shapes"]
    )
    code = f"""
#include <time.h>
#include <string.h>
#include <stdint.h>
typedef int (*kernel)({sig});
static uint64_t now(void) {{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW,&t);
    return (uint64_t)t.tv_sec*1000000000ULL + t.tv_nsec;
}}
double batch(kernel fn, double **a, double **old,int n,int count,double tol) {{
    uint64_t elapsed=0;
    for (int r=0;r<count;r++) {{
        {restores}
        uint64_t start=now();
        int code=fn({', '.join(args)},tol);
        elapsed+=now()-start;
        if(code!=0) return -1;
    }}
    return (double)elapsed/count;
}}
"""
    (d / "measure.c").write_text(code)
    compile_cwd(d, "clang-15", "-O3", "-shared", "-fPIC", "measure.c", "-o", "measure.so")
    batch = ct.CDLL(str(d / "measure.so")).batch
    batch.restype = ct.c_double
    batch.argtypes = [
        ct.c_void_p,
        ct.POINTER(PTR),
        ct.POINTER(PTR),
        ct.c_int,
        ct.c_int,
        ct.c_double,
    ]
    fn = {
        tag: getattr(ct.CDLL(str(d / (so + ".so"))), "protected_" + info["function"])
        for tag, so in (("full", "protected"), ("cut", "pruned"))
    }
    rng = np.random.default_rng(cfg["seed"])
    rows = []
    for n in options["sizes"]:
        _, _, data = arrays(info, [n] * len(kinds), cfg["seed"])
        old = {i: x.copy() for i, x in data.items()}

        def ptr(a):
            return (PTR * len(kinds))(
                *(a[i].ctypes.data_as(PTR) if i in a else None for i in range(len(kinds)))
            )

        a, b = ptr(data), ptr(old)
        gold = None
        for r in range(-1, options["rounds"]):
            order = list(rng.permutation(["full", "cut"]))
            row = dict(function=info["function"], n=n, round=r, first=order[0])
            for tag in order:
                ns = batch(
                    fn[tag],
                    a,
                    b,
                    n,
                    options["warmup"] if r < 0 else options["batch"],
                    cfg["tolerance"],
                )
                check(ns > 0, "non-PASS clean timing call")
                result = data[info["output"]]
                if gold is None:
                    gold = result.copy()
                check(np.array_equal(gold, result), "changed clean output")
                row[tag + "_ns"] = ns
            if r >= 0:
                rows.append(row)
    return rows


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(args):
    spec = yaml.safe_load(args.config.read_text())
    source_cfg = ROOT / spec["contracts"]
    cfg = yaml.safe_load(source_cfg.read_text())
    baseline = ROOT / spec["baseline"]
    check(cfg == yaml.safe_load((baseline / "study.yaml").read_text()), "baseline mismatch")
    manifest = json.loads((baseline / "manifest.json").read_text())
    for key, folder in (("sources", ROOT), ("results", baseline)):
        for f, sha in manifest[key].items():
            check(digest(folder / f) == sha, f"changed {f}")
    build = args.adaptive_build.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "pruning.yaml").write_bytes(args.config.read_bytes())
    timing = spec["timing"]
    cpu = min(os.sched_getaffinity(0)) if timing["cpu"] == "auto" else int(timing["cpu"])
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            os.environ.pop(key)
    details = []
    probes = []
    times = []
    plans = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        tools = (p.compile_regions(base), p.compile_pruner(base))
        ir = named_ir(base)
        (base / "traces").mkdir()
        for name, case in cfg["cases"].items():
            argspec = dict(case)
            source = ROOT / argspec.pop("source") if "source" in argspec else ir
            d = base / name
            try:
                info, cert = p.generate(
                    source, name, d, build, spec["model"], tools=tools, **argspec
                )
            except Unsupported as e:
                plans.append(
                    dict(function=name, model=spec["model"], drop="", keep="", reason=str(e))
                )
                continue
            expr = (d / "expressions.txt").read_text()
            proofs = {}
            for model in spec["sensitivity"]:
                proof = p.certify(expr, info, model)
                actions = p.transform(tools[1], d, name, proof, name="sensitivity.ll")
                proofs[model] = dict(**proof, actions=actions)

                def names(choice):
                    return " ".join(
                        info["params"][int(r[1])] if r[1] != "-" else "-"
                        for r in actions
                        if r[0] == choice
                    )

                plans.append(
                    dict(
                        function=name,
                        model=model,
                        drop=names("drop"),
                        keep=names("keep"),
                        reason=proof["reason"] or ("" if actions else "no local ABFT post-check"),
                    )
                )
            (out / (name + ".json")).write_text(json.dumps(proofs, indent=2) + "\n")
            fidir = base / (name + "-fi")
            _, test = p.generate(
                source, name, fidir, build, spec["model"], tools=tools, test_hooks=True, **argspec
            )
            check(cert["actions"] == test["actions"], "clean and FI removal mismatch")
            # The frozen protocol driver loads protected.so. Give it an isolated
            # directory containing the pruned module with the identical ABI.
            replay = base / (name + "-replay")
            replay.mkdir()
            for f in ("region.ll", "base.ll"):
                shutil.copyfile(fidir / f, replay / f)
            shutil.copyfile(fidir / "pruned.so", replay / "protected.so")
            details.extend(study.exercise(replay, info, cfg))
            removed = sum(r[0] == "drop" for r in cert["actions"])
            print(name, removed, "removed", flush=True)
            if removed:
                probes.extend(stress(tools[1], build, d, info, cert, spec["probe"], cfg, out))
                affinity = os.sched_getaffinity(0)
                try:
                    os.sched_setaffinity(0, {cpu})
                    times.extend(measure(d, info, cfg, timing))
                finally:
                    os.sched_setaffinity(0, affinity)
        study.save(out / "actions.csv", plans)
        study.save(out / "timing.csv", times)
        study.save(out / "sites.csv", probes)
        study.save(out / "events.csv", details)
        new = b"".join((base / "traces" / r["trace"]).read_bytes() for r in details)
        (out / "traces.gz").write_bytes(gzip.compress(new, mtime=0))
    old = gzip.decompress((baseline / "traces.gz").read_bytes())
    with (baseline / "events.csv").open() as f:
        paired = list(csv.DictReader(f))
    check(
        len(paired) == len(details)
        and len(old) == len(new)
        and all(
            str(r[k]) == b[k]
            for r, b in zip(details, paired)
            for k in ("function", "shape", "distribution", "site", "buffer", "trials", "trace")
        ),
        "different boundary events",
    )
    check(all((x & 8) == (y & 8) for x, y in zip(old, new)), "unprotected control changed")
    print("boundary", len(new), Counter(zip(old, new)))
    print(
        "scalar",
        {
            k: sum(r[k] for r in probes)
            for k in ("trials", "full_bad", "cut_bad", "full_retry", "cut_retry", "new_bad")
        },
    )
    for name in sorted({r["function"] for r in times}):
        print(
            name,
            [
                round(
                    100
                    * np.median(
                        [
                            1 - r["cut_ns"] / r["full_ns"]
                            for r in times
                            if r["n"] == n and r["function"] == name
                        ]
                    ),
                    2,
                )
                for n in timing["sizes"]
            ],
        )
    deps = [HERE / f for f in ("Prune.cpp", "prune.py", "probe.c", "prune_study.py")]
    binaries = {f: digest(build / f) for f in manifest["adaptive_binaries"]}
    meta = dict(
        cpu=cpu,
        build=binaries,
        baseline_binaries_match=binaries == manifest["adaptive_binaries"],
        baseline=digest(baseline / "manifest.json"),
        sources={str(f.relative_to(ROOT)): digest(f) for f in deps},
        results={q.name: digest(q) for q in sorted(out.iterdir())},
    )
    (out / "manifest.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    check(
        not any(r["bad"] for r in details) and not any(r["new_bad"] for r in probes),
        "delivery regression, review evidence before enabling",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, default=HERE / "pruning.yaml")
    cli.add_argument("--adaptive-build", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    run(cli.parse_args())
