"""Which columns are necessary for the existing single-entry ReLU guarantee?"""
import ctypes as ct
import os
import random
from statistics import median
from time import perf_counter_ns

from region import BUILD, REGION, build, run, transform
from region_adaptive import guarded, reset, save, target
from region_online import ALARM, SINGLE, UNRESOLVED, buffers, configure, query
from region_refine import (INTERIOR, PAIRS, TOTAL, collision, dispatcher, observe,
                           trial, two_way_collision)
from region_scale import CI, CO, K, N, inject, inputs

ORDER = INTERIOR.copy()
random.Random(2026).shuffle(ORDER)
SIZES = (2, 8, 32, 64, 128, 195)


def family(d, flip=None):
    # All alternatives share v. At v, binary64 rounds M+2 back to M.
    assert 2 <= d < len(ORDER)
    x, a = [0.]*(CI*N), [0.]*(CO*K)
    x[3*N:4*N] = [-8192.]*N
    v = ORDER[-1]
    x[v] = x[2*N+v] = 1.
    for u in ORDER[:d]:
        x[N+u], x[3*N+u] = 4., -3.
    if flip is not None:
        assert flip in ORDER[:d]
        x[N+flip] = x[N+v] = 2.
    a[4], a[13], a[22], a[31] = 2.**54, 1., -2.**54, 1.
    return buffers(x, a, 0)


def verify_family(lib, d):
    observed = (ct.c_double * TOTAL).in_dll(lib, "observed")
    lib.atft_abft_scratch.argtypes = [ct.c_int, ct.c_long]
    lib.atft_abft_scratch.restype = ct.POINTER(ct.c_double)

    def snapshot(args):
        # Read slot 8 before refinement reuses sum(B),sum(abs(B)).
        size = 2*K + 2*CO
        return bytes(observed), ct.string_at(lib.atft_abft_scratch(8, size), 8*size), bytes(args[5])

    def projection(args):
        # Independent replay of the only four nonzero weights, in order,
        # including columns AFTER the alarm where runtime exits early.
        a, patch = args[5], args[7]
        values = []
        for j in range(N):
            rhs = mass = 0.
            for k in (4, 13, 22, 31):
                value = a[k]*patch[k*N+j]
                rhs += value
                mass += abs(value)
            values.append((rhs, mass))
        return values

    clean = family(d)
    reset(lib, "0")
    assert trial(lib, clean, -1) == (UNRESOLVED, CO)
    base, sums = snapshot(clean), projection(clean)
    assert sum(clean[6]) == d
    columns = sorted(ORDER[:d])
    for policy, want in (("1", N), ("needed", d)):
        reset(lib, policy)
        assert trial(lib, clean, -1) == (SINGLE, CO+want)
        bounds = lib.atft_abft_scratch(9, 2*N)
        measured = [j for j in range(N) if bounds[N+j] >= 0]
        assert measured == (columns if policy == "needed" else list(range(N)))
    for rank, u in enumerate(columns, 1):
        args = family(d, u)
        reset(lib, "0")
        assert trial(lib, args, -1)[0] == UNRESOLVED
        expected = list(clean[6])
        expected[u] = 0.
        assert list(args[6]) == expected
        assert trial(lib, args, u) == (UNRESOLVED, CO)
        assert snapshot(args) == base and bytes(args[6]) == bytes(clean[6])
        assert [j for j, pair in enumerate(projection(args)) if pair != sums[j]] == [u]
        reset(lib, "needed")
        assert trial(lib, args, u) == (ALARM, CO+rank)
    return dict(required=d, full=N, needed=d, alternatives=d, relative_error=1/(d-1)**.5)


def verify_cache(lib):
    # The first row needs positions 0..31 in ORDER, the second 16..47.
    # Cached intersections must be reused, and the second row still has
    # uncovered columns after every position of the first row is safe.
    args = family(32)
    x, a = args[4], args[5]
    a[K+4], a[K+40], a[K+22], a[K+49] = 2.**54, 1., -2.**54, 1.
    x[5*N:6*N] = [-8192.]*N
    for u in ORDER[16:48]:
        x[4*N+u], x[5*N+u] = 4., -3.
    reset(lib, "needed")
    assert trial(lib, args, -1) == (SINGLE, CO+48)
    for u in ORDER[16:48]:
        assert trial(lib, args, N+u)[0] == ALARM

    # Compare the acceptance bit on non-exact inputs at several scales,
    # including cases where even all columns cannot certify the result.
    rng = random.Random(2026)
    for _ in range(12):
        x = [rng.uniform(-1, 1) for _ in range(CI*N)]
        a = [rng.uniform(-1, 1) for _ in range(CO*K)]
        for power in (-200, 0, 200):
            args = buffers(x, a, power)
            for tol in (1e-15, 1e-13, 1e-12, .01):
                reset(lib, "1")
                full = query(lib, args, tol)
                reset(lib, "needed")
                needed = query(lib, args, tol)
                assert ALARM not in (full, needed)
                assert (full == SINGLE) == (needed == SINGLE)
    print("48 distinct columns across two rows, 32 sign flips, 144 clean comparisons")


def verify_replay(lib):
    # Reversing spatial order puts a permanently ambiguous column before
    # the true alarm. Early exit must cause comparison, never release.
    left = ct.c_int64.in_dll(lib, "remaining")
    for i, (u, _) in enumerate(PAIRS):
        args = collision(i)
        x = args[4]
        for p in range(0, len(x), N):
            x[p:p+N] = x[p:p+N][::-1]
        expected = (ct.c_double * TOTAL).from_buffer_copy(target(i))
        expected[:N] = expected[:N][::-1]
        for policy in ("1", "needed"):
            reset(lib, policy)
            pos = N-1-u
            status, work = trial(lib, args, pos)
            assert status == (ALARM if policy == "1" else UNRESOLVED)
            if policy == "1":
                assert work == CO+pos+1
            else:
                assert work < CO+pos+1
            for run_index in (0, 1):
                start = (run_index*TOTAL + pos+1)*K-1
                count = guarded(lib, left, args, start)
                assert count == (2 if policy == "1" and not run_index else 3)
                assert bytes(args[6]) == bytes(expected)
    print("64 delayed alarms, 256 first/replay injections recovered")


def measure(cases):
    lib = dispatcher("needed_clean.so", "low.ll")
    rng, rows = random.Random(2026), []
    reps = 24
    for name, args in cases.items():
        baseline = None
        for r in range(-1, 15):
            row = dict(case=name, round=r)
            policies = ["1", "needed"]
            rng.shuffle(policies)
            for policy in policies:
                stats = reset(lib, policy)
                before = list(stats)
                start = perf_counter_ns()
                lib.measure_guard(*args[4:], reps)
                us = (perf_counter_ns()-start)/(1000*reps)
                if baseline is None:
                    baseline = bytes(args[6])
                assert bytes(args[6]) == baseline and stats[1] == before[1]
                runs = 2 if name in ("collision", "two_way") else 1
                checks, rem = divmod(stats[0]-before[0], reps)
                assert not rem and CO*runs <= checks <= CO*runs+N
                tag = "full" if policy == "1" else "needed"
                row[tag+"_us"], row[tag+"_columns"] = us, checks-CO*runs
            if r >= 0:
                rows.append(row)
        recent = rows[-15:]
        gains = [z["full_us"]-z["needed_us"] for z in recent]
        print(name, row["needed_columns"], *(round(median(z[k] for z in recent), 2)
              for k in ("full_us", "needed_us")), round(median(gains), 2), sum(g>0 for g in gains))
    return rows


if __name__ == "__main__":
    os.environ["ATFT_ABFT_NOCOPY"] = "1"
    build()
    transform("cnn.ll", "needed.ll", REGION)
    (BUILD / "needed_fi.ll").write_text(observe(inject((BUILD / "needed.ll").read_text())))
    run("opt-15", "-passes=verify", "-disable-output", "needed_fi.ll")
    run("llvm-extract-15", "--delete", "--func=bench_cnn_conv_gemm",
        "low.ll", "-S", "-o", "without_cnn.ll")
    fi = configure(dispatcher("needed_fi.so", "without_cnn.ll", "needed_fi.ll"))
    proof = [verify_family(fi, d) for d in SIZES]
    print(proof)
    verify_cache(fi)
    verify_replay(fi)
    save("region_needed.csv", proof)
    cases = {str(d): family(d) for d in SIZES}
    cases.update(collision=collision(None), two_way=two_way_collision(None))
    cases.update({name: buffers(x, w, exp) for name, exp, x, w in inputs()
                  if name == "cancel_36"})
    save("region_needed_times.csv", measure(cases))
