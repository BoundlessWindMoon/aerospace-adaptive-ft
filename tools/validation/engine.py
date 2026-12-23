"""Measure frozen protection binaries. This module never changes protection decisions."""

import csv
import ctypes as ct
import gzip
import itertools
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import subprocess
from hashlib import sha256

import numpy as np
import yaml

from programs import kernel, layout, oracle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools/automation"))
import prune as p
import study
from prune_study import arrays, restore, named_ir, compile_cwd, PTR
from closed_loop.protect import discover, protect


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def signature(info):
    return [
        dict(int=ct.c_int, ptr=PTR, double=ct.c_double)[t]
        for t in info["signature"].split(",")
    ]


def call_from(path, info, native=False):
    lib = ct.CDLL(str(path.resolve()))
    fn = getattr(lib, ("" if native else "protected_") + info["function"])
    fn.argtypes = signature(info) + ([] if native else [ct.c_double])
    fn.restype = None if native else ct.c_int
    return fn


def normalize(d, source, basename):
    ir = d / (basename + ".ll")
    raw = d / (basename + ".raw.ll")
    compile_cwd(
        d,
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
    )
    compile_cwd(
        d,
        "opt-15",
        "-passes=always-inline,sroa,mem2reg,loop-simplify",
        "-S",
        raw,
        "-o",
        ir,
    )
    return ir


def native(d, info):
    compile_cwd(
        d,
        "clang-15",
        "-O3",
        "-ffp-contract=off",
        "-shared",
        "-fPIC",
        "region.ll",
        "-lm",
        "-Wl,-z,defs",
        "-o",
        "native.so",
    )
    return call_from(d / "native.so", info, True)


def functional_grid(config, ir, base):
    """Check every equivalent C body first, including those the compiler rejects."""
    compile_cwd(
        base,
        "clang-15",
        "-ffp-contract=off",
        "-O3",
        "-shared",
        "-fPIC",
        ir,
        "-o",
        "grid.so",
    )
    lib = ct.CDLL(str(base / "grid.so"))
    rows = []
    for family, spec in config["formulas"].items():
        shapes = layout(spec)
        keys = list(dict.fromkeys("".join(shapes.values())))
        for dims in config["validation"]["dimensions"]:
            env = dict(zip(keys, dims))
            rng = np.random.default_rng(config["seed"])
            init = {
                k: rng.uniform(-1, 1, (env[m], env[n])) for k, (m, n) in shapes.items()
            }
            gold = oracle(spec, init)
            last = spec["products"][-1][0]
            baseline = None
            for form in config["forms"]:
                args = {k: a.copy() for k, a in init.items()}
                entry = family + "_" + form
                fn = getattr(lib, entry)
                fn.argtypes = [ct.c_int] * len(keys) + [PTR] * len(shapes)
                fn.restype = None
                fn(*env.values(), *(a.ctypes.data_as(PTR) for a in args.values()))
                out = args[last]
                check(
                    np.allclose(out, gold, rtol=1e-12, atol=1e-12),
                    f"incorrect formula {entry}",
                )
                if baseline is None:
                    baseline = out.copy()
                check(
                    out.tobytes() == baseline.tobytes(),
                    f"non-equivalent C program {entry}",
                )
                rows.append(
                    dict(
                        family=family,
                        form=form,
                        shape="x".join(map(str, env.values())),
                        sha=sha256(out.tobytes()).hexdigest(),
                        max_abs_error=float(np.abs(out - gold).max()),
                    )
                )
    return rows


def batch_call(d, info):
    # Measure only the direct C call. Array resets and Python stay outside the timer.
    kinds = info["signature"].split(",")
    types = ", ".join("double *" if k == "ptr" else k for k in kinds)
    args = ", ".join(
        "n" if k == "int" else "1.31" if k == "double" else f"a[{i}]"
        for i, k in enumerate(kinds)
    )
    resets = "\n".join(
        f"memcpy(a[{i}],old[{i}],sizeof(double)*{'n*n' if len(v)==2 else 'n'});"
        for i, v in info["shapes"].items()
    )
    src = f"""
#include <time.h>
#include <string.h>
#include <stdint.h>
typedef void (*original)({types});
typedef int (*guard)({types},double);
static uint64_t now(void) {{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW,&t);
    return t.tv_sec*1000000000ULL+t.tv_nsec;
}}
double measure(void *fn,int plain,double **a,double **old,int n,int count,double tol) {{
    uint64_t total=0;
    for (int r=0;r<count;r++) {{
        {resets}
        uint64_t t=now();
        int status=0;
        if (plain) ((original)fn)({args});
        else status=((guard)fn)({args},tol);
        total+=now()-t;
        if (status) return -1;
    }}
    return (double)total/count;
}}
"""
    (d / "clock.c").write_text(src)
    compile_cwd(d, "clang-15", "-O3", "-fPIC", "-shared", "clock.c", "-o", "clock.so")
    measure = ct.CDLL(str(d / "clock.so")).measure
    measure.restype = ct.c_double
    measure.argtypes = [
        ct.c_void_p,
        ct.c_int,
        ct.POINTER(PTR),
        ct.POINTER(PTR),
        ct.c_int,
        ct.c_int,
        ct.c_double,
    ]
    return measure


def timing(config, d, info, stage, arms):
    clock = batch_call(d, info)
    rt = config["timing"]
    rows = []
    previous = os.sched_getaffinity(0)
    kinds = info["signature"].split(",")
    try:
        for cpu in rt["cpus"]:
            os.sched_setaffinity(0, {cpu})
            rng = np.random.default_rng(config["seed"] + cpu)
            for n in config[stage]["cost_sizes"]:
                _, _, a = arrays(info, [n] * len(kinds), config["seed"])
                old = {i: v.copy() for i, v in a.items()}

                def ptr(data):
                    return (PTR * len(kinds))(
                        *(
                            data[i].ctypes.data_as(PTR) if i in data else None
                            for i in range(len(kinds))
                        )
                    )

                arg, saved = ptr(a), ptr(old)
                gold = None
                for rnd in range(-1, rt["rounds"]):
                    order = list(rng.permutation(list(arms)))
                    for pos, name in enumerate(order):
                        ns = clock(
                            arms[name],
                            name == "native",
                            arg,
                            saved,
                            n,
                            rt["warmup"] if rnd < 0 else rt["batch"],
                            config["tolerance"],
                        )
                        check(ns > 0, "invalid clean call for " + info["function"])
                        y = a[info["output"]]
                        if gold is None:
                            gold = y.copy()
                        check(np.array_equal(gold, y), "clean timing outputs differ")
                        if rnd >= 0:
                            rows.append(
                                dict(
                                    stage=stage,
                                    entry=info["function"],
                                    cpu=cpu,
                                    n=n,
                                    round=rnd,
                                    position=pos,
                                    arm=name,
                                    ns=ns,
                                )
                            )
    finally:
        os.sched_setaffinity(0, previous)
    return rows


def matrix_probe(d, tools, build, info, proof, arm):
    name = info["function"]
    rows = p.transform(tools[1], d, name, proof, name=arm + "-probe.ll", probe=True)
    actions = [r for r in rows if r[0] != "site"]
    check(actions == proof["actions"], "probe modified pruning decision")
    p.link(d, build, arm + "-probe.ll", arm + "-probe.so", probe=True)
    lib = ct.CDLL(str(d / (arm + "-probe.so")))
    lib.arm_column.argtypes = [ct.c_int, ct.c_int, ct.c_int, ct.c_double, ct.c_double]
    lib.arm_column.restype = None
    call = getattr(lib, "protected_" + name)
    call.argtypes = signature(info) + [ct.c_double]
    return lib, call


def selective(config, d, entry, source, build, tools, out):
    """Paired three-arm challenge. Use identical observations even for dropped checks."""
    opt = config["selective"]
    info, proof = p.generate(source, entry, d, build, opt["model"], tools=tools)
    slots = info["sources"] + [info["output"]]
    full = dict(eligible=[])
    # The blind arm requests deletion of every known post-check, independent
    # of fault model and even if this violates the coverage certificate.
    blind = dict(
        eligible=slots, trusted_operands=sorted(set(info["shapes"]) - set(slots))
    )
    proofs = dict(full=full, selective=proof, blind=blind)
    full["actions"] = p.transform(tools[1], d, entry, full, name="full.ll")
    blind["actions"] = p.transform(tools[1], d, entry, blind, name="blind.ll")
    for name, cert in proofs.items():
        check(
            sorted(int(r[1]) for r in cert["actions"]) == sorted(slots),
            "unknown check sites",
        )
        num = sum(r[0] == "drop" for r in cert["actions"])
        check(
            (
                num == 0
                if name == "full"
                else num == len(slots) if name == "blind" else 0 < num < len(slots)
            ),
            f"not a three-way comparison {entry} {name} {num}",
        )
    p.link(d, build, "blind.ll", "blind.so")
    ref = native(d, info)
    clean = dict(
        native=ref,
        full=call_from(d / "protected.so", info),
        selective=call_from(d / "pruned.so", info),
        blind=call_from(d / "blind.so", info),
    )
    times = timing(config, d, info, "selective", clean)
    (d / "probe.c").write_text((HERE / "matrix_probe.c").read_text())
    (d / "probe.map").write_text(
        "{ global: protected_*; arm_column; hit_count; local: *; };\n"
    )
    arms = {
        name: matrix_probe(d, tools, build, info, cert, name)
        for name, cert in proofs.items()
    }
    # Independently compile the unprotected region to establish gold. The
    # same injected word offsets are used for every arm and every input.
    record = dict(params=info["params"], sites=slots, proofs=proofs)
    (out / (entry + ".json")).write_text(json.dumps(record, indent=2) + "\n")
    tol = config["tolerance"]
    rows = []
    for n, seed, dist in itertools.product(opt["sizes"], opt["seeds"], opt["inputs"]):
        args, _, data = arrays(info, [n] * len(info["params"]), seed)
        factor = info["params"].index(opt["kernels"][entry])
        if dist == "centered":
            a = data[factor].reshape(n, n)
            a -= a.mean(axis=1, keepdims=True)
        reset = restore(data)
        ref(*args)
        gold = data[info["output"]].copy()
        limit = tol * np.linalg.norm(gold)
        check(np.isfinite(limit) and limit > 0, "degenerate reference")
        for lib, fn in arms.values():
            reset()
            lib.arm_column(-1, 0, 0, 0, 0)
            check(
                fn(*args, tol) == 0
                and lib.hit_count() == 0
                and np.array_equal(data[info["output"]], gold),
                "invalid control",
            )
        for slot in slots:
            check(data[slot].size == n * n, "wrong probe shape")
            for i, j in itertools.combinations(range(n), 2):
                for col, sign in itertools.product(range(n), opt["perturbations"]):
                    row = dict(
                        entry=entry,
                        n=n,
                        seed=seed,
                        dist=dist,
                        buffer=info["params"][slot],
                        first=i,
                        second=j,
                        column=col,
                        sign=sign,
                    )
                    for arm, (lib, fn) in arms.items():
                        reset()
                        mag = opt["magnitude"]
                        lib.arm_column(
                            slot,
                            i * n + col,
                            j * n + col,
                            mag,
                            mag if sign == "common" else -mag,
                        )
                        status = fn(*args, tol)
                        err = np.linalg.norm(data[info["output"]] - gold)
                        check(
                            lib.hit_count() == 1 and status in (0, 1, 2), "missed event"
                        )
                        check(not status or err == 0, "incorrect replay")
                        row[arm] = int(status) + 4 * int(not err <= limit)
                    rows.append(row)
    print(
        entry,
        "column",
        len(rows),
        "bad",
        {k: sum(r[k] >= 4 for r in rows) for k in arms},
        flush=True,
    )
    return rows, times


def plan_case(case, src, tools, base, build, config, plans):
    group, family, form, entry, spec = case
    row = dict(
        cohort=group,
        family=family,
        form=form,
        entry=entry,
        policy="",
        mode="reject",
        reason="",
        drop="",
        keep="",
        fi_drop="",
        fi_keep="",
    )
    try:
        desc, _, _ = discover(tools[0], src, entry, **spec)
    except p.Unsupported as e:
        row["reason"] = str(e)
        return row, [], []
    row["policy"] = desc["policy"]
    if group == "previous":
        row["mode"] = "static"
        return row, [], []

    def emit(hooks):
        d = base / (("fi-" if hooks else "clean-") + entry)
        try:
            info, cert = p.generate(
                src, entry, d, build, "cell", tools=tools, test_hooks=hooks, **spec
            )
            return d, info, cert, "pruned.so"
        except p.Unsupported as exc:
            if str(exc) != "AdaptiveFT produced no protection for this entry":
                raise
            d = d.with_name(d.name + "-projection")
            info = protect(src, entry, d, exe=tools[0], test_hooks=hooks, **spec)
            return d, info, dict(actions=[], reason=str(exc)), "protected.so"

    try:
        d, info, cert, soname = emit(False)
        fi, probe, proof, library = emit(True)
    except p.Unsupported as e:
        row.update(mode="unsupported", reason=str(e))
        return row, [], []
    check(soname == library, "different FI backend")
    for k in (
        "params",
        "signature",
        "policy",
        "shapes",
        "event_slots",
        "checker_snapshots",
        "checker_backup",
    ):
        check(info[k] == probe[k], "unexpected FI plan change")
    row["mode"] = "adaptive" if soname == "pruned.so" else "projection"
    row["reason"] = cert.get("reason", "")
    for tag, plan in [("", cert), ("fi_", proof)]:
        for action in ("drop", "keep"):
            row[tag + action] = " ".join(
                sorted(
                    info["params"][int(r[1])] for r in plan["actions"] if r[0] == action
                )
            )
    plans[entry] = dict(
        info=info, clean=cert, fi=proof, fi_tags=probe.get("adaptive", [])
    )
    clean = dict(native=native(d, info), guard=call_from(d / soname, info))
    times = timing(config, d, info, "validation", clean)
    replay = base / ("paired-" + entry)
    replay.mkdir()
    for name in ("region.ll", "base.ll"):
        shutil.copyfile(fi / name, replay / name)
    shutil.copyfile(fi / library, replay / "protected.so")
    settings = dict(
        config["validation"], seed=config["seed"], tolerance=config["tolerance"]
    )
    events = study.exercise(replay, probe, settings)
    return row, events, times


def measure(config, cases, out, build, upstream):
    with tempfile.TemporaryDirectory(prefix="validation-") as tmp:
        base = Path(tmp).resolve()
        tools = (p.compile_regions(base), p.compile_pruner(base))
        bench = named_ir(base)
        contracts = normalize(base, out / "contracts.c", "contracts")
        external = normalize(base, upstream / "r8lib.c", "r8lib")
        study.save(out / "equivalence.csv", functional_grid(config, contracts, base))
        sources = dict(formula=contracts, external=external, previous=bench)
        rows, times, events, plans = [], [], [], {}
        (base / "traces").mkdir()
        for case in cases:
            row, ev, t = plan_case(
                case, sources[case[0]], tools, base, build, config, plans
            )
            print(
                case[3],
                row["mode"],
                row["policy"],
                row["drop"],
                row["reason"],
                flush=True,
            )
            rows.append(row)
            events.extend(ev)
            times.extend(t)
        study.save(out / "cohorts.csv", rows)
        study.save(out / "events.csv", events)
        (out / "plans.json").write_text(json.dumps(plans, indent=2) + "\n")
        trace = b"".join((base / "traces" / r["trace"]).read_bytes() for r in events)
        (out / "traces.gz").write_bytes(gzip.compress(trace, mtime=0))
        columns = []
        for entry in config["selective"]["kernels"]:
            src = bench if entry.startswith("bench_pb_") else contracts
            paired, t = selective(config, base / entry, entry, src, build, tools, out)
            times.extend(t)
            columns.extend(paired)
        study.save(base / "column.csv", columns)
        (out / "column.csv.gz").write_bytes(
            gzip.compress((base / "column.csv").read_bytes(), mtime=0)
        )
        study.save(out / "timing.csv", times)
