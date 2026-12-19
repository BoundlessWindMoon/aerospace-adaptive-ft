"""Can the existing CNN guard choose the cheaper safe continuation?"""
import csv
import ctypes as ct
import os
import random
from statistics import median
from time import perf_counter_ns

from region import BUILD, REGION, build, run, transform
from region_online import buffers
from region_refine import PAIRS, TOTAL, collision, dispatcher, two_way_collision
from region_scale import CO, K, N, inject, inputs


def reset(lib, policy, enabled=True):
    os.environ["ATFT_ABFT_RELU_COLUMNS"] = policy
    lib.atft_abft_set(enabled, 0)
    lib.atft_init_sprt.argtypes = [ct.c_double]*4
    lib.atft_advance_insts.argtypes = [ct.c_uint64]
    lib.atft_init_sprt(100000, 10, .01, .01)
    return (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")


def clean(lib, cancel):
    # Same compiled kernel, shape, tolerance and UNRESOLVED row status.
    # No FI countdown or oracle reads in this binary. Include cold learning.
    cases = [cancel, two_way_collision(None)]
    expected = []
    for args in cases:
        reset(lib, "0")
        lib.measure_guard(*args[4:], 1)
        expected.append(bytes(args[6]))
    rng = random.Random(2026)
    rows = []
    for r in range(15):
        trace = [0, 1]*96
        rng.shuffle(trace)
        policies = ["0", "1", "auto"]
        rng.shuffle(policies)
        for policy in policies:
            stats = reset(lib, policy)
            elapsed, columns = [0, 0], [0, 0]
            for i in trace:
                args = cases[i]
                before = stats[0]
                t = perf_counter_ns()
                lib.measure_guard(*args[4:], 1)
                elapsed[i] += perf_counter_ns() - t
                assert bytes(args[6]) == expected[i] and not stats[1]
                # Row only always rechecks. Columns save one execution on
                # cancel, while the two-way collision still requires two.
                work = stats[0] - before
                assert work in (2*CO, (1+i)*CO+N)
                columns[i] += work > 2*CO
            if policy != "auto":
                assert columns == [int(policy)*96]*2
            rows.append(dict(round=r, policy=policy, per_case=96,
                             cancel_columns=columns[0], pair_columns=columns[1],
                             cancel_us=elapsed[0]/96000, pair_us=elapsed[1]/96000,
                             mixed_us=sum(elapsed)/192000))
    for p in ("0", "1", "auto"):
        print(p, {k: round(median(row[k] for row in rows if row["policy"] == p), 2)
                  for k in list(rows[0])[3:]})
    pairs = {(row["round"], row["policy"]): row["mixed_us"] for row in rows}
    savings = [pairs[r, "1"] - pairs[r, "auto"] for r in range(15)]
    print("auto vs fixed columns", sum(d > 0 for d in savings), "wins, median paired us", median(savings))
    return rows


def guarded(lib, left, args, start):
    left.value = start
    lib.measure_guard(*args[4:], 1)
    runs, remainder = divmod(start - left.value, TOTAL*K)
    assert not remainder
    return runs


def check_fallback(lib, left, suite):
    for enabled in (False, True):
        stats = reset(lib, "auto", enabled)
        before = stats[0]
        assert guarded(lib, left, suite, -1) == (1 if enabled else 2)
        assert stats[0] - before == enabled*CO
        if not enabled:
            expected = bytes(suite[6])
        assert bytes(suite[6]) == expected
    reset(lib, "auto", False)
    for run_index in (0, 1):
        args = collision(0)
        start = (run_index*TOTAL + PAIRS[0][0]+1)*K - 1
        assert guarded(lib, left, args, start) == 3
        assert bytes(args[6]) == target(0)
    reset(lib, "auto")
    # A fault on the comparison run must cause a third call. Both
    # collisions require comparison for a clean first call even with columns.
    for make in (collision, two_way_collision):
        for i, (u, _) in enumerate(PAIRS):
            args = make(i)
            for run_index in (0, 1):
                start = (run_index*TOTAL + u+1)*K - 1
                runs = guarded(lib, left, args, start)
                assert runs == 3 or (make == collision and not run_index and runs == 2)
                assert args[6][u] == 0 and sum(args[6]) == 64
                assert bytes(args[6]) == target(i)
    print("Checked fallback without ABFT, direct release and 256 first/replay faults")


def target(i):
    result = (ct.c_double*TOTAL)()
    result[0] = 1
    for j, (u, _) in enumerate(PAIRS):
        result[u] = float(i != j)
    return bytes(result)


def stress(lib, left):
    # The task stream is identical across policies and ECC streams. The first
    # row observations are byte-identical in the existing collision proof.
    # Artificial perfect correlation is a sensitivity test, not a rate model.
    rows = []
    for policy, signal in [("0", "aligned"), ("1", "aligned"), ("auto", "aligned"),
                           ("auto-ecc", "constant"), ("auto-ecc", "balanced"),
                           ("auto-ecc", "aligned")]:
        stats = reset(lib, policy)
        for phase in range(8):
            fault = phase % 2
            lib.atft_advance_insts(200000)
            # In the balanced control each mode sees equally many clean
            # and faulty tasks. The task order is identical in every run.
            high = {"constant": 0, "aligned": fault, "balanced": phase//2 % 2}[signal]
            if high:
                for _ in range(5):
                    lib.atft_report_ecc_event()
            mode = lib.atft_get_mode()
            assert mode == high
            columns = calls = 0
            for j in range(32):
                i = (phase//2 * 32 + j) % len(PAIRS) if fault else None
                args = collision(i)
                u = PAIRS[i][0] if fault else -1
                before = list(stats)
                runs = guarded(lib, left, args, (u+1)*K-1)
                extra = stats[0] - before[0] - CO*runs
                assert extra in (0, u+1 if fault else N)
                assert stats[1] - before[1] == (fault and extra > 0)
                assert runs == 2 + (fault and not extra)
                assert bytes(args[6]) == target(i)
                columns += extra > 0
                calls += runs
            if policy == "auto-ecc" and signal == "aligned" and not fault:
                assert columns == 2  # first probe, then every 16th
            rows.append(dict(policy=policy, ecc=signal, phase=phase,
                             fault=fault, mode=mode, tasks=32, columns=columns, runs=calls))
        print(policy, "ECC", signal, "columns by phase", [r["columns"] for r in rows[-8:]],
              "total runs", sum(r["runs"] for r in rows[-8:]))
    return rows


def save(name, rows):
    BUILD.mkdir(parents=True, exist_ok=True)
    with (BUILD / name).open("w", newline="") as out:
        writer = csv.DictWriter(out, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    os.environ.update(ATFT_ABFT_NOCOPY="1", ATFT_SPRT_TIME_DRIVEN="1")
    build()
    cases = {name: buffers(x, w, power) for name, power, x, w in inputs() if not power}
    transform("cnn.ll", "adaptive.ll", REGION)
    (BUILD / "adaptive_fi.ll").write_text(inject((BUILD / "adaptive.ll").read_text()))
    run("llvm-extract-15", "--delete", "--func=bench_cnn_conv_gemm",
        "low.ll", "-S", "-o", "without_cnn.ll")
    fi = dispatcher("adaptive_fi.so", "without_cnn.ll", "adaptive_fi.ll")
    left = ct.c_int64.in_dll(fi, "remaining")
    check_fallback(fi, left, cases["suite"])
    save("region_adaptive_fi.csv", stress(fi, left))
    save("region_adaptive_times.csv", clean(dispatcher("adaptive.so", "low.ll"), cases["cancel_36"]))
