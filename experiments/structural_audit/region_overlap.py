"""Hold all row summaries fixed and change only the overlap of required columns."""
import ctypes as ct
import math
import os
import random
from statistics import fmean, median
from time import perf_counter_ns

from region import BUILD, HERE, REGION, build, run, transform
from region_adaptive import reset, save
from region_online import SINGLE, UNRESOLVED, buffers, configure, query
from region_refine import TOTAL, dispatcher, observe
from region_scale import CI, CO, K, N, H, W


def locations():
    # Within each padding class every patch offset counts the same pixels.
    rng = random.Random(2026)
    groups = {}
    for j in range(N):
        y, x = divmod(j, W)
        groups.setdefault((int(y == 0)-int(y == H-1), int(x == 0)-int(x == W-1)), []).append(j)
    pairs, corners = [], []
    for g in groups.values():
        rng.shuffle(g)
        if len(g) == 1:
            corners.extend(g)
        else:
            assert len(g) % 2 == 0
            pairs.extend(zip(g[::2], g[1::2]))
    rng.shuffle(pairs)
    return pairs, corners


PAIRS, CORNERS = locations()


def overlapping(count, pairs=PAIRS):
    a = set(CORNERS[:2]) | {u for u, v in pairs}
    b = set(CORNERS[2:]) | {u if k < count else v for k, (u, v) in enumerate(pairs)}
    assert len(a) == len(b) == N//2 and len(a & b) == count
    x = [1.]*(2*N) + [1. if j in mask else -4. for mask in (a, b) for j in range(N)]
    x.extend([0.]*((CI-4)*N))
    w = [0.]*(CO*K)
    for i in range(2):
        w[K*i+4], w[K*i+13], w[K*i+22+9*i] = 2.**36, -2.**36, 1.
    return buffers(x, w, 0), a | b


def verify(lib):
    configure(lib)
    lib.atft_abft_scratch.argtypes = [ct.c_int, ct.c_long]
    lib.atft_abft_scratch.restype = ct.POINTER(ct.c_double)
    observed = (ct.c_double * TOTAL).in_dll(lib, "observed")
    lib.check_cell.argtypes = [ct.c_double]*5
    lib.time_count.argtypes = [ct.c_void_p]*3 + [ct.c_double]*2 + [ct.c_int]*2
    lib.time_count.restype = ct.c_double
    plans = {}
    rng = random.Random(421)
    for index in range(2*(len(PAIRS)+1)):
        count = index % (len(PAIRS)+1)
        pairs = PAIRS
        if index > len(PAIRS):
            pairs = [pair if rng.getrandbits(1) else pair[::-1] for pair in PAIRS]
            rng.shuffle(pairs)
        args, want = overlapping(count, pairs)
        reset(lib, "0")
        assert query(lib, args) == UNRESOLVED
        size = 2*K + 2*CO
        snapshot = (bytes(args[5]), ct.string_at(lib.atft_abft_scratch(8, size), 8*size),
                    [sorted(observed[i*N:i*N+N]) for i in range(CO)])
        if index == 0:
            base = snapshot
        assert snapshot == base and sum(x*x for x in args[6]) == N
        # Freeze the exact pre-activation and row state before the next
        # query reuses slot 8. The planning pass sees no column summaries.
        summary = lib.atft_abft_scratch(8, size)
        plan = (type(observed).from_buffer_copy(observed),
                (ct.c_double * CO)(*summary[2*K:2*K+CO]),
                (ct.c_double * CO)(*summary[2*K+CO:size]),
                sum(x*x for x in args[6]), .01, len(want))
        assert lib.time_count(*plan, 1) >= 0
        plans.setdefault(count, plan)
        expected = bytes(args[6])
        for policy, work in (("1", N), ("needed", len(want))):
            stats = reset(lib, policy)
            before = list(stats)
            assert query(lib, args) == SINGLE and bytes(args[6]) == expected
            assert stats[0] - before[0] == CO+work and stats[1] == before[1]
            if policy == "needed":
                cache = lib.atft_abft_scratch(9, 2*N)
                assert {j for j in range(N) if cache[N+j] >= 0} == want
    print(2*len(plans), "identical summaries, exact column sets verified")
    rng = random.Random(420)
    for _ in range(4096):
        eps = rng.choice((1e-8, .01, .2, .5, .9))
        scale = 2.**rng.randint(-200, 200)
        a, b = (eps*scale*2**rng.uniform(-5, 5) for _ in range(2))
        # Include the ReLU boundary, the negative cutoff and its neighbors.
        edge = eps*scale/math.sqrt(1-eps*eps) - a
        for z in (0., -a, b, edge, math.nextafter(edge, -math.inf),
                  math.nextafter(edge, math.inf), rng.uniform(-scale, scale)):
            assert lib.check_cell(z, a, b, scale*scale, eps)
    print("28672 interval comparisons passed")
    return plans


def measure(lib, audit, plans):
    reps = 32
    rng, rows = random.Random(2026), []
    cases = {n: overlapping(n)[0] for n in (0, 16, 32, 48, 64, 96, 126)}
    for r in range(-1, 15):
        order = list(cases)
        rng.shuffle(order)
        for count in order:
            args = cases[count]
            row = dict(round=r, overlap=count, columns=N-count)
            policies = ["1", "needed"]
            rng.shuffle(policies)
            for policy in policies:
                stats = reset(lib, policy)
                before = list(stats)
                t = perf_counter_ns()
                lib.measure_guard(*args[4:], reps)
                row["full_us" if policy == "1" else "needed_us"] = (perf_counter_ns()-t)/(1000*reps)
                assert stats[0] - before[0] == reps*(CO+N-(count if policy == "needed" else 0))
                assert stats[1] == before[1] and sum(args[6]) == N
            row["plan_us"] = audit.time_count(*plans[count], 512)
            assert row["plan_us"] > 0
            if r >= 0:
                rows.append(row)
    return rows


def report(rows):
    # Freeze per-condition medians before choosing. Individual timing
    # fluctuations are not observable by the dispatch policy.
    delta, plan = [], []
    for n in sorted({row["overlap"] for row in rows}):
        part = [z for z in rows if z["overlap"] == n]
        gains = [z["full_us"]-z["needed_us"] for z in part]
        delta.append(median(gains))
        plan.append(median(z["plan_us"] for z in part))
        print(n, round(delta[-1], 3), sum(x > 0 for x in gains), round(plan[-1], 3))
    for ids in (list(range(len(delta))), [0, len(delta)-1]):
        oracle = fmean(max(0, delta[i]) for i in ids) - max(0, fmean(delta[i] for i in ids))
        print("cases", len(ids), "free choice us", oracle, "scan us", fmean(plan[i] for i in ids))


if __name__ == "__main__":
    os.environ["ATFT_ABFT_NOCOPY"] = "1"
    build()
    transform("cnn.ll", "overlap.ll", REGION)
    (BUILD / "overlap_obs.ll").write_text(observe((BUILD / "overlap.ll").read_text()))
    run("llvm-extract-15", "--delete", "--func=bench_cnn_conv_gemm",
        "low.ll", "-S", "-o", "without_cnn.ll")
    audit = dispatcher("overlap_obs.so", "without_cnn.ll", "overlap_obs.ll", HERE / "region_overlap.c")
    plans = verify(audit)
    for filename in ("region_overlap_times.csv", "region_overlap_repeat.csv"):
        rows = measure(dispatcher("overlap.so", "low.ll"), audit, plans)
        report(rows)
        save(filename, rows)
