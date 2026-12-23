"""Rebuild the original two-site grid and a separate held-out coverage audit."""

import argparse
import ctypes as ct
import multiprocessing as mp
import os
import re

import numpy as np

from region_class import (
    GUARD,
    LOCAL,
    NATIVE,
    REPEAT,
    build,
    bind_guard,
    data,
    directed,
    libraries,
    trial,
    verify,
)

from class_contract import configure_runtime, ACTIONS, AUDIT_SITES, SPLITS, SITES, event_bits, save
from region import BUILD, dispatcher, primary_site, run

ALL = {**ACTIONS, LOCAL: "local_only"}


def audit_library(source):
    """Add the same two primary probes to both the original and protected IR."""
    guarded = source == "low"
    ir = (BUILD / (source + "_class_fi.ll")).read_text()
    match = re.search(r"^define [^\n]* @bench_cnn_conv_gemm\(.*?^}", ir, re.M | re.S)
    body = match.group()
    assert body.count("@atft_loop_vote_commit(") == int(guarded)
    body = body.replace("@atft_loop_vote_commit(", "@test_region_vote(")
    for layer, stage in enumerate(("im2col", "relu"), 2):
        if guarded:
            name, rhs, ty = primary_site(body, stage)
        else:
            # SSA before the Pass has no checksum boundaries. The first
            # patch store follows the sole valid image load. ReLU follows FI.
            if stage == "im2col":
                part, pattern, ty = body.split("store double", 1)[0], "load double,", "double"
            else:
                part, pattern, ty = body.split("@test_class_flip(")[1], "fcmp olt double", "i1"
            (name, rhs), = re.findall(r"^  (%[.\w]+) = (" + pattern + ".*)$", part, re.M)
        raw = f"%primary.{stage}"
        lines = [f"{raw} = {rhs}"]
        if rhs.startswith("load i64"):
            lines.append(f"{name} = call i64 @test_primary(i64 {raw}, i32 {layer})")
        else:
            op = "zext" if ty == "i1" else "bitcast"
            back = "trunc" if ty == "i1" else "bitcast"
            lines.extend([
                f"{raw}.bits = {op} {ty} {raw} to i64",
                f"{raw}.flip = call i64 @test_primary(i64 {raw}.bits, i32 {layer})",
                f"{name} = {back} i64 {raw}.flip to {ty}",
            ])
        body = body.replace(f"{name} = {rhs}\n", "\n  ".join(lines) + "\n", 1)
    ir = ir[:match.start()] + body + ir[match.end():]
    module = source + "_vote.ll"
    (BUILD / module).write_text(ir + "\ndeclare i64 @test_primary(i64, i32)\n"
                                "declare void @test_region_vote(i32)\n")
    run("opt-15", "-passes=verify", "-disable-output", module)
    lib = dispatcher(module + ".so", "-DATFT_REGION_ABLATION", module)
    lib.class_trial.argtypes = [ct.c_void_p] * 4 + [ct.c_int] * 5
    lib.class_fault_batch.argtypes = [ct.c_void_p] * 5 + [ct.c_int] * 3
    lib.atft_abft_set(int(guarded), 0)
    ct.c_int.in_dll(lib, "use_region_alarm").value = 1
    return lib


def check_sites(k):
    # Compare the complete clean dynamic streams before pairing by index.
    inputs = samples[0][k], *samples[1:]
    for action in (NATIVE, GUARD):
        assert trial(audit, inputs, action)[:2] == (gold[k], 1)
    for site, name in (("im2col", "clean_loads"), ("relu", "clean_tests")):
        stream = ct.c_uint64 * AUDIT_SITES[site]
        assert bytes(stream.in_dll(audit[NATIVE], name)) == bytes(stream.in_dll(audit[GUARD], name))


def events_for(k, layer, name, width):
    bits = event_bits(name)
    events = np.empty((bits * width, 4), dtype=np.int32)
    events[:, 0] = k
    events[:, 1] = layer
    events[:, 2] = np.repeat(np.arange(width), bits)
    events[:, 3] = np.tile(np.arange(bits), width)
    return events


def projection_counts(k):
    """Rerun only the modified G arm. Also remeasure the original late-site controls."""
    held = k in SPLITS["held"]
    lib = (audit if held else fi)[GUARD]
    rows = []
    for layer, (name, width) in enumerate((AUDIT_SITES if held else SITES).items()):
        events = events_for(k, layer, name, width)
        args = [x.ctypes.data for x in (*samples, events, gold)]
        for mode in (("guard", "cached", "projected") if name == "logit" else ("projected",)):
            bind_guard(lib, samples[2], mode)
            failures = lib.class_fault_batch(*args, len(events), GUARD, 1)
            if not 0 <= failures <= len(events):
                raise RuntimeError((k, layer, mode, failures))
            retries = ct.c_int.in_dll(lib, "batch_retries").value if held else ""
            rows.append(dict(split="held" if held else "cal", tile=k, site=name, mode=mode,
                             events=len(events), wrong=failures, retries=retries))
    bind_guard(lib, None, "guard")
    return rows


def tile_counts(k):
    # Fork after building the DSOs. Each worker owns its serial runtime state.
    held = k in SPLITS["held"]
    libs = audit if held else fi
    if held:
        check_sites(k)
    rows, coverage = [], []
    for layer, (name, width) in enumerate((AUDIT_SITES if held else SITES).items()):
        events = events_for(k, layer, name, width)
        args = [x.ctypes.data for x in (*samples, events, gold)]
        row = dict(split="held" if held else "cal", tile=k, layer=name, n=len(events))
        for a, policy in (ALL if name in SITES else ACTIONS).items():
            failures = libs[a].class_fault_batch(*args, len(events), a, 1)
            if not 0 <= failures <= len(events):
                raise RuntimeError((k, layer, policy, failures))
            row[policy] = failures
            if held and a == GUARD:
                active_retries = ct.c_int.in_dll(libs[a], "batch_retries").value
        if held:
            vote = ct.c_int.in_dll(libs[GUARD], "use_region_alarm")
            vote.value = 0
            muted = libs[GUARD].class_fault_batch(*args, len(events), GUARD, 1)
            vote.value = 1
            assert 0 <= muted <= len(events)
            coverage.append(dict(tile=k, site=name, events=len(events), native=row["native"],
                                 guard=row["guard"], repeat=row["repeat"], muted=muted,
                                 active_retries=active_retries,
                                 muted_retries=ct.c_int.in_dll(libs[GUARD], "batch_retries").value))
        if name not in SITES:
            continue
        # A post-check logit fault is outside the convolution proof.
        # Cross-check whether the final decision gate happens to catch it.
        if layer == 1:
            z = samples[0][k], *samples[1:]
            fixed = new = 0
            for _, _, index, bit in events:
                native, _, _ = trial(fi, z, NATIVE, 1, index, bit)
                local, _, _ = trial(fi, z, LOCAL, 1, index, bit)
                guarded, runs, _ = trial(fi, z, GUARD, 1, index, bit)
                assert native == local
                if guarded != local:
                    assert runs == 3
                    fixed += int(native != gold[k] and guarded == gold[k])
                    new += int(native == gold[k] and guarded != gold[k])
            assert fixed - new == row["local_only"] - row["guard"] and new == 0
        rows.append(row)
    return rows, coverage


def main():
    global samples, gold, fi, audit
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projected", action="store_true", help="audit the optional G readout check")
    args = parser.parse_args()
    configure_runtime()
    samples = data()
    build()
    clean, fi = libraries(False), libraries(True)
    directed(fi)
    gold = verify(clean, fi, samples)
    native, guard = audit_library("ssa"), audit_library("low")
    audit = {NATIVE: native, GUARD: guard, REPEAT: native, LOCAL: guard}
    rows, coverage = [], []
    jobs = min(len(os.sched_getaffinity(0)), int(os.getenv("GRID_JOBS", "8")))
    with mp.get_context("fork").Pool(jobs) as pool:
        if args.projected:
            for block in pool.imap_unordered(projection_counts, range(len(gold))):
                rows.extend(block)
            rows.sort(key=lambda r: (r["tile"], r["site"], r["mode"]))
            save("projected_grid", rows)
            return
        for block, extra in pool.imap_unordered(tile_counts, range(len(gold))):
            rows.extend(block)
            coverage.extend(extra)
            if len(rows) % 18 == 0:
                print("tiles completed", len(rows) // 2, flush=True)
    rows.sort(key=lambda r: (r["tile"], r["layer"]))
    assert len(rows) == len(gold) * len(SITES)
    save("grid", rows)
    coverage.sort(key=lambda r: (r["tile"], r["site"]))
    assert len(coverage) == len(SPLITS["held"]) * len(AUDIT_SITES)
    save("coverage", coverage)
    for s in ("cal", "held"):
        for site in ("conv", "logit"):
            part = [r for r in rows if (r["split"], r["layer"]) == (s, site)]
            print(s, site, {key: sum(r[key] for r in part) for key in ("n", *ALL.values())})


if __name__ == "__main__":
    main()
