"""Distinguish loose row bounds from identical row observations in the compiled CNN."""
import csv
import ctypes as ct
import os
import re
import random
import statistics
from time import perf_counter_ns
from collections import Counter

from region import BUILD, REGION, ROOT, build, dispatcher, library, run, transform
from region_online import ALARM, LABELS, SIGN_ONLY, SINGLE, UNRESOLVED, buffers, configure, query
from region_scale import CI, CO, H, K, N, W, inject, inputs

TOTAL = CO*N
INTERIOR = [p for p in range(N) if 0 < p//W < H-1 and 0 < p%W < W-1]
PAIRS = list(zip(INTERIOR[:64], INTERIOR[64:128]))


def set_policy(lib, columns):
    os.environ["ATFT_ABFT_RELU_COLUMNS"] = str(int(columns))
    lib.atft_abft_set(1, 0)


def observe(ir):
    # Snapshot the actual pre-ReLU matrix for scoring only. The runtime
    # never reads this copy. Subjects all have the fixed suite dimensions.
    site = re.search(r"^  (?:tail )?call void @atft_abft_post_bilinear_gen\(ptr (%[\w.]+),", ir, re.M)
    assert site
    copy = (f"  call void @llvm.memcpy.p0.p0.i64(ptr @observed, ptr {site[1]}, "
            f"i64 {8*TOTAL}, i1 false)\n")
    return (ir[:site.start()] + copy + ir[site.start():] +
            f"\n@observed = global [{TOTAL} x double] zeroinitializer\n"
            "declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1 immarg)\n")


def collision(which):
    x, a = [0.]*(CI*N), [0.]*(CO*K)
    for i, (u, v) in enumerate(PAIRS):
        x[v] = x[2*N+v] = 1
        x[N+u], x[N+v] = (2, 2) if which == i else (4, 0)
        x[3*N+u] = -3
    x[4*N] = 1                          # anchor, visible in both runs
    a[4], a[13], a[22], a[31], a[40] = 2.**54, 1., -2.**54, 1., 1.
    return buffers(x, a, 0)


def two_way_collision(which):
    # The changing coefficient has zero sum across output channels. Its
    # absolute value is unchanged. Only the first channel exposes position u.
    x, a = [0.]*(CI*N), [0.]*(CO*K)
    for i, (u, v) in enumerate(PAIRS):
        x[v] = x[3*N+v] = 1
        x[N+u] = x[N+v] = x[4*N+u] = x[4*N+v] = 1
        x[2*N+u], x[2*N+v] = (-1, 1) if which == i else (1, -1)
    x[5*N] = 1
    m = 2.**55
    a[4], a[22], a[31], a[49] = m, 1., -m, 1.
    a[K+13], a[K+22], a[K+40] = m, -1., -m
    return buffers(x, a, 0)


def trial(lib, args, pos):
    countdown = ct.c_int64.in_dll(lib, "remaining")
    stats = (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")
    before = list(stats)
    start = (pos+1)*K - 1
    countdown.value = start
    status = query(lib, args)
    assert countdown.value == start - TOTAL*K
    assert stats[1] - before[1] == (status == ALARM) and not stats[2]
    return status, stats[0] - before[0]


def check_collisions(lib, make, channel, both):
    lib.atft_abft_scratch.argtypes = [ct.c_int, ct.c_long]
    lib.atft_abft_scratch.restype = ct.c_void_p
    observed = (ct.c_double * TOTAL).in_dll(lib, "observed")
    clean = make(None)

    def snapshot(columns):
        # Slot 8 contains sum(B), sum(abs(B)), s, b. Column refinement
        # reuses the first two vectors for A and stores column s,b in slot 9.
        length = 2*K + 2*CO
        data = ct.string_at(lib.atft_abft_scratch(8, length), length*8)
        extra = ct.string_at(lib.atft_abft_scratch(9, 2*N), 2*N*8) if columns else b""
        return bytes(observed), data, extra

    set_policy(lib, False)
    assert trial(lib, clean, -1) == (UNRESOLVED, CO)
    assert sum(clean[6]) == 65 and list(observed) == list(clean[6])
    base = snapshot(False)
    if not both:
        assert base[1][2*K*8:(2*K+CO)*8] == bytes(CO*8)
    supports = set()
    for i, (u, v) in enumerate(PAIRS):
        args = make(i)
        assert trial(lib, args, -1)[0] == UNRESOLVED
        assert observed[u] == -1 and sum(args[6]) == 64
        target = list(args[6])
        assert trial(lib, args, u) == (UNRESOLVED, CO)
        assert snapshot(False) == base and bytes(args[6]) == bytes(clean[6])
        assert sum((a-b)**2 for a, b in zip(target, args[6])) == 1
        assert sum(y*y for y in target) == 64
        changed = {p for p, (a,b) in enumerate(zip(args[7],clean[7])) if a != b}
        assert len(changed) == 18 and not supports.intersection(changed)
        assert channel*N+u in changed and channel*N+v in changed
        supports.update(changed)
    set_policy(lib, True)
    assert trial(lib, clean, -1) == (UNRESOLVED if both else SIGN_ONLY, CO+N)
    base = snapshot(True)
    for i, (u, _) in enumerate(PAIRS):
        status = trial(lib, make(i), u)
        if both:
            assert status == (UNRESOLVED, CO+N) and snapshot(True) == base
        else:
            assert status == (ALARM, CO+u+1)
    print(make.__name__, "verified", len(PAIRS), "disjoint alternatives")
    return dict(family=make.__name__, alternatives=len(PAIRS), changed_per_patch=18,
                disjoint_reads=len(supports)//18, relative_error=1/8,
                identical_row=len(PAIRS), identical_both=len(PAIRS) if both else 0)


def check_endpoints(lib):
    set_policy(lib, False)
    # Row 0 always stays negative throughout its admissible interval.
    # Row 1 carries the nonzero output norm.
    for name, _, x, w in inputs():
        if name not in ("cancel_34", "cancel_35"):
            continue
        w[K:] = [0.] * (len(w)-K)
        w[22], w[K+22] = -2., 1.
        args = buffers(x, w, 0)
        assert trial(lib, args, -1) == (SINGLE, CO)
        assert args[6][:2*N] == [0.]*N + [1.]*N
        assert trial(lib, args, 0) == (ALARM, CO)
    print("2 endpoint releases without columns, both sign flips detected")


def check_preconditions(lib):
    set_policy(lib, True)
    # A zero row sum does not imply zero initial columns.
    p, i, l, d = ct.c_void_p, ct.c_int, ct.c_long, ct.c_double
    pre = lib.atft_abft_pre_bilinear_gen
    post = lib.atft_abft_post_bilinear_gen
    pre.argtypes = [p, i, i, l, l, i, p, p]
    post.argtypes = [p]*5 + [i]*3 + [l]*10 + [d, d, i, i, d, p, p]
    pre.restype = post.restype = None
    a = (d*3)(2.**45, -2.**45, 1.)
    b, c, rs = (d*6)(*([1.]*6)), (d*2)(1., -1.), (d*1)()
    stats = (ct.c_uint64*3).in_dll(lib, "g_atft_abft")
    before = list(stats)
    lib.atft_abft_relu_begin(c, 1, 2, .01)
    pre(c, 1, 2, 2, 1, 0, rs, None)
    assert rs[0] == 0
    c[0], c[1] = 2., 0.
    post(c, a, b, None, None, 1, 2, 3, 2, 1, 3, 1, 2, 1, 0, 0, 0, 0,
         1., 1., 0, 0, 0., rs, None)
    assert lib.atft_abft_relu_end() in (SIGN_ONLY, UNRESOLVED)
    assert stats[0] == before[0] + 1 and stats[1] == before[1]

    # Force the column path on non-exact data. It must not raise alarms.
    rng = random.Random(2026)
    for _ in range(32):
        x = [rng.uniform(-1, 1) for _ in range(CI*N)]
        w = [rng.uniform(-1, 1) for _ in range(CO*K)]
        for power in (-200, 0, 200):
            before = list(stats)
            ct.c_int64.in_dll(lib, "remaining").value = -1
            status = query(lib, buffers(x, w, power), 1e-15)
            assert status in (SINGLE, SIGN_ONLY, UNRESOLVED)
            assert stats[0] == before[0] + CO+N and stats[1] == before[1]


def check_columns(lib, bit, case, power, x, w):
    args = buffers(x, w, power)
    set_policy(lib, False)
    prior, _ = trial(lib, args, -1)
    set_policy(lib, True)
    clean, checks = trial(lib, args, -1)
    assert clean == SINGLE and checks == (CO if case == "suite" else CO+N)
    counts = Counter()
    if case != "suite":
        assert list(args[6]) == [1.]*TOTAL
        expected = type(args[6])(*args[6])
        for pos in range(TOTAL):
            status, work = trial(lib, args, pos)
            expected[pos] = 0. if bit == 63 else 1/16
            assert bytes(args[6]) == bytes(expected)
            expected[pos] = 1.
            assert status == ALARM
            counts["row" if work == CO else "column"] += 1
            assert work == (CO if bit == 63 and case != "cancel_36" else CO+pos%N+1)
    return dict(case=case, exp2=power, bit=bit, clean_row=LABELS[prior],
                clean_refined=LABELS[clean], clean_checks=checks, events=sum(counts.values()),
                row_alarm=counts["row"], column_alarm=counts["column"])


def check_replay():
    run("llvm-extract-15", "--delete", "--func=bench_cnn_conv_gemm",
        "low.ll", "-S", "-o", "without_cnn.ll")
    lib = dispatcher("dispatch_fi.so", "without_cnn.ll", "refine_bit63.ll")
    set_policy(lib, True)
    left = ct.c_int64.in_dll(lib, "remaining")
    for make, runs in ((collision, 2), (two_way_collision, 3)):
        for i, (u, _) in enumerate(PAIRS):
            args = make(i)
            for inject_run in (0, 1):
                start = (inject_run*TOTAL + u+1)*K - 1
                left.value = start
                lib.measure_guard(*args[4:], 1)
                # With a fault-free first result, a mismatch on replay
                # requires a third call even for the row-only collision.
                expected_runs = 3 if inject_run else runs
                assert left.value == start - expected_runs*TOTAL*K
                assert args[6][u] == 0 and sum(args[6]) == 64
                expected = type(args[6])()
                expected[0] = 1
                for j, (p, _) in enumerate(PAIRS):
                    expected[p] = float(i != j)
                assert list(args[6]) == list(expected)
    print("256 first-run and replay faults recovered")


def measure():
    # No injection, output snapshots or reference data in the timed binary.
    lib = dispatcher("dispatch.so", "low.ll")
    rows = []
    workloads = {name: buffers(x, w, exp) for name, exp, x, w in inputs() if not exp}
    workloads["pair"] = two_way_collision(None)
    for name, args in workloads.items():
        baseline = None
        for r in range(16):
            row = dict(case=name, round=r)
            for columns in (r % 2, 1 - r % 2):
                set_policy(lib, columns)
                stats = (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")
                before = stats[0]
                start = perf_counter_ns()
                lib.measure_guard(*args[4:], 32)
                elapsed = (perf_counter_ns() - start) / 32000
                if baseline is None:
                    baseline = bytes(args[6])
                assert bytes(args[6]) == baseline and not stats[1]
                # Inconclusive clean calls execute a second time. Only the
                # first, scoped call can request a column projection.
                checks = CO
                if name != "suite":
                    checks += columns*N
                    if not columns or name == "pair":
                        checks += CO
                assert stats[0] - before == checks * 32
                row["columns_us" if columns else "row_us"] = elapsed
            if r:
                rows.append(row)
        print(name, "median us", *(round(statistics.median(r[tag] for r in rows[-15:]), 2)
                                  for tag in ("row_us", "columns_us")))
    return rows


if __name__ == "__main__":
    os.environ["ATFT_ABFT_NOCOPY"] = "1"
    build()
    transform("cnn.ll", "refine.ll", REGION)
    ir = (BUILD / "refine.ll").read_text()
    rows = []
    for bit in (63, 54):
        lib = configure(library(f"refine_bit{bit}", observe(inject(ir, bit))))
        if bit == 63:
            pairs = [check_collisions(lib, collision, 13, False),
                     check_collisions(lib, two_way_collision, 22, True)]
            check_endpoints(lib)
            check_preconditions(lib)
        for data in inputs():
            if bit == 54 and data[0] != "cancel_35":
                continue
            row = check_columns(lib, bit, *data)
            rows.append(row)
            print(row, flush=True)
    check_replay()
    for stem, data in (("region_refine", rows), ("region_pairs", pairs),
                       ("region_refine_times", measure())):
        with (BUILD / (stem + ".csv")).open("w", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=data[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
