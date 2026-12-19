"""Online single-entry and sign-only checks. Oracle data are used only for scoring."""
import csv
import ctypes as ct
import math
import os
import random
from collections import Counter

from region import BUILD, HERE, REGION, ROOT, build, library, run, transform
from region_scale import CI, CO, H, K, N, W, inject, inputs, reference, relu

UNAVAILABLE, ALARM, UNRESOLVED, SINGLE, SIGN_ONLY = range(5)
LABELS = ["unavailable", "alarm", "unresolved", "single", "sign_only"]


def buffers(x, w, power):
    return (CI, CO, H, W, (ct.c_double * len(x))(*(math.ldexp(v, power) for v in x)),
            (ct.c_double * len(w))(*w), (ct.c_double * (CO*N))(), (ct.c_double * (K*N))())


def configure(lib):
    lib.atft_abft_relu_begin.argtypes = [ct.c_void_p, ct.c_int, ct.c_int, ct.c_double]
    lib.atft_abft_relu_begin.restype = None
    lib.atft_abft_relu_end.restype = ct.c_int
    return lib


def query(lib, args, rtol=.01):
    # Only the output address, shape and accuracy contract enter the guard.
    lib.atft_abft_relu_begin(args[6], CO, N, rtol)
    lib.bench_cnn_conv_gemm(*args)
    status = lib.atft_abft_relu_end()
    assert not lib.atft_dmr_take_flag()
    return status


def sweep(lib, bit, case, power, x, weights):
    args = buffers(x, weights, power)
    y = args[6]
    left = ct.c_int64.in_dll(lib, "remaining")
    stats = (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")
    # Independent scoring data, never stored in any buffer passed to the guard.
    raw, _ = reference(x, weights)
    target = [math.ldexp(relu(v), power) for v in raw]
    energy = sum(v*v for v in target)
    expected = type(y)(*target)
    counts = Counter()
    severe = false_single = sign_unsafe = 0
    for p in range(-1, CO*N):
        start = (p+1)*K - 1
        left.value = start
        before = list(stats)
        status = query(lib, args)
        assert left.value == start - CO*N*K
        assert stats[0] - before[0] == CO and stats[2] == 0
        assert stats[1] - before[1] == int(status == ALARM)
        assert status != UNAVAILABLE
        if p < 0:
            assert status != ALARM and bytes(y) == bytes(expected)
            clean = LABELS[status]
            continue
        counts[status] += 1
        if bit == 63:
            expected[p] = math.ldexp(relu(-raw[p]), power)
        elif bit == 54:
            # Negative control. A single exponent bit changes 1.0 to 1/16.
            assert bit == 54 and raw[p] == 1 and not power
            expected[p] = 1/16
        else:
            assert bit == 0 and raw[p] == 1 and not power
            expected[p] = 1. + 2.**-52
        assert bytes(y) == bytes(expected), (case, bit, p, y[p], expected[p])
        harmful = (y[p] - target[p])**2 * 10000 > energy
        expected[p] = target[p]
        severe += harmful
        false_single += harmful and status == SINGLE
        sign_unsafe += harmful and status == SIGN_ONLY
    assert not false_single
    if bit == 63:
        assert not sign_unsafe
        assert counts[UNRESOLVED if case == "cancel_36" else ALARM] == (4036 if case == "suite" else CO*N)
        if case == "suite":
            assert counts[SINGLE] == 60
    elif bit == 54:
        assert sign_unsafe == CO*N
    else:
        assert counts[SINGLE] == CO*N and not severe
    return dict(case=case, exp2=power, bit=bit, clean=clean, severe=severe,
                **{label: counts[i] for i, label in enumerate(LABELS)},
                severe_single=false_single, severe_sign_only=sign_unsafe)


def controls(lib):
    # No matching post, incorrect scope, non-finite target, zero norm, and
    # repeated posts must never inherit an earlier successful assessment.
    lib.atft_abft_relu_begin(None, CO, N, .01)
    assert lib.atft_abft_relu_end() == UNAVAILABLE
    _, _, x, weights = next(inputs())
    args = buffers(x, weights, 0)
    for eps in (0, -1, 1, float("nan"), float("inf")):
        assert query(lib, args, eps) == UNAVAILABLE
    assert query(lib, args) == SINGLE
    assert lib.atft_abft_relu_end() == UNAVAILABLE
    for rows, runs in ((CO, 0), (CO - 1, 1), (CO, 2)):
        lib.atft_abft_relu_begin(args[6], rows, N, .01)
        for _ in range(runs):
            lib.bench_cnn_conv_gemm(*args)
        assert lib.atft_abft_relu_end() == UNAVAILABLE
    assert query(lib, buffers([0.]*len(x), weights, 0)) == UNAVAILABLE
    lib.atft_abft_set(0, 0)
    assert query(lib, args) == UNAVAILABLE
    lib.atft_abft_set(1, 0)
    _, _, v, a = list(inputs())[-1]
    # Same observed output. Only the caller's quality requirement changes.
    cancel = buffers(v, a, 0)
    assert query(lib, cancel, .01) == UNRESOLVED
    assert query(lib, cancel, .02) == SIGN_ONLY
    assert query(lib, cancel, .06) == SINGLE
    rng = random.Random(8729)
    for _ in range(32):
        a = [rng.uniform(-1, 1) for _ in weights]
        v = [rng.uniform(-1, 1) for _ in x]
        for exp in (0, -200, 200):
            assert query(lib, buffers(v, a, exp)) == SINGLE


def check_dispatch():
    run("cmake", "--build", ".", "--target", "harness_rt")
    run("llvm-extract-15", "--delete", "--func=bench_cnn_conv_gemm",
        "ssa.ll", "-S", "-o", "others.ll")
    run("clang-15", "-O1", "-march=native", "-c", "others.ll", "-o", "others.o")
    for bit, power in ((63, 36), (54, 35)):
        run("clang-15", "-O2", "-march=native", f"-DPOWER={power}", HERE / "region_retry.c",
            f"online_bit{bit}.ll", "others.o", "libatft_rt.a", "libharness_rt.a",
            *(f"-I{ROOT / d}" for d in ("include", "harness", "benchmarks")), "-lm", "-o", "retry")
        run("./retry")


if __name__ == "__main__":
    os.environ["ATFT_ABFT_ROW_BOUND"] = "0"  # the query requests a local bound
    os.environ["ATFT_ABFT_RELU_COLUMNS"] = "0"  # row-only control
    os.environ["ATFT_ABFT_NOCOPY"] = "1"
    build()
    transform("cnn.ll", "online.ll", REGION)
    ir = (BUILD / "online.ll").read_text()
    controls(configure(library("online_clean", ir)))
    results = []
    for bit in (63, 54, 0):
        lib = configure(library(f"online_bit{bit}", inject(ir, bit)))
        data = list(inputs())
        if bit == 54:
            data = [case for case in data if case[0] == "cancel_35"]
        elif bit == 0:
            # A nonzero, harmless change to every candidate position in turn.
            data = [("unit", 0, [1.]* (N*CI), ([0.]*4 + [1.] + [0.]*(K-5))*CO)]
        for case in data:
            result = sweep(lib, bit, *case)
            print(result, flush=True)
            results.append(result)
    check_dispatch()
    with (BUILD / "region_online.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
