"""Paired post-pass sign flips on every final GEMM update of the existing CNN."""
import csv
import ctypes as ct
import math
import os
import random

from region import BUILD, REGION, build, library, primary_site, time_clean, transform

CI, CO, H, W = 8, 16, 16, 16
K, N = CI * 9, H * W
WEIGHTS = [((i * 5) % 11 - 5) / 8 for i in range(CO * K)]
INPUT = [((i * 7) % 13 - 6) / 4 for i in range(CI * N)]


def inject(ir, bit=63):
    # Countdown to one dynamic scalar fadd, before both store and comparison.
    # fneg flips only the sign bit, including for zero.
    assert 0 <= bit < 64
    flip = "fneg double %raw" if bit == 63 else "bitcast i64 %flipped.bits to double"
    bits = "" if bit == 63 else f"""  %bits = bitcast double %raw to i64
  %flipped.bits = xor i64 %bits, {1 << bit}
"""
    name, rhs, ty = primary_site(ir, "gemm")
    assert ty == "double"
    site = f"  {name} = {rhs}\n"
    assert ir.count(site) == 1
    return ir.replace(site, f"""  %raw = {rhs}
  %left = load i64, ptr @remaining
  %next = sub i64 %left, 1
  store i64 %next, ptr @remaining
  %flip = icmp eq i64 %left, 0
{bits}  %changed = {flip}
  {name} = select i1 %flip, double %changed, double %raw
""") + "\n@remaining = global i64 -1\n"


def inputs():
    for exp in (0, -40, -44):
        yield "suite", exp, INPUT, WEIGHTS
    # All three contractions produce +1 at every output, exactly. Only
    # the mass of the first two (cancelling) channel contributions changes.
    for p in (34, 35, 36):
        x = [1.] * (CI*N)
        kernel = [0.] * K
        kernel[4], kernel[13], kernel[22] = 2.**p, -2.**p, 1.
        yield f"cancel_{p}", 0, x, kernel * CO


def cases():
    for name, exp, x, weights in inputs():
        raw, bounds = reference(x, weights)
        if name.startswith("cancel_"):
            assert raw == [1.] * (CO*N)
        yield name, exp, x, weights, raw, bounds


def reference(xin, weights):
    # All inputs and intermediate sums here are exact binary fractions.
    patch = []
    for r in range(K):
        row = []
        for p in range(N):
            y, x = p // W + r // 3 % 3 - 1, p % W + r % 3 - 1
            row.append(xin[r // 9 * N + y * W + x] if 0 <= y < H and 0 <= x < W else 0.)
        patch.append(row)
    raw, bounds = [], []
    colsum = [sum(row) for row in patch]
    mass = [sum(map(abs, row)) for row in patch]
    for i in range(CO):
        a = weights[i*K:(i+1)*K]
        out = [sum(a[r] * patch[r][p] for r in range(K)) for p in range(N)]
        raw.extend(out)
        z = sum(map(abs, out))
        t = sum(abs(a[r]) * mass[r] for r in range(K))
        bounds.append((K * max(map(abs, a)) * max(map(abs, colsum)), abs(sum(out)), z+t))
    return raw, bounds


def relu(x):
    return 0. if x < 0 else x


def check_rounding(lib):
    """Exercise roundoff with nontrivial mantissas, disabled repair and no FI."""
    rng = random.Random(8729)
    stats = (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")
    workspace = (ct.c_double * (K*N))()
    y = (ct.c_double * (CO*N))()
    for _ in range(32):
        weights = (ct.c_double * (CO*K))(*(rng.uniform(-1, 1) for _ in WEIGHTS))
        values = [rng.uniform(-1, 1) for _ in INPUT]
        for power in (0, -200, 200):
            x = (ct.c_double * len(values))(*(math.ldexp(v, power) for v in values))
            before = list(stats)
            lib.bench_cnn_conv_gemm(CI, CO, H, W, x, weights, y, workspace)
            assert stats[0] - before[0] == CO and stats[1] == stats[2] == 0
            assert not lib.atft_dmr_take_flag()
            if power == 0:
                reference_y = list(y)
            else:
                assert list(y) == [math.ldexp(v, power) for v in reference_y]


def sweep(lib, tag, case, exponent, xin, coeffs, raw, bounds):
    scale = 2. ** exponent
    x = (ct.c_double * len(xin))(*(v * scale for v in xin))
    weights = (ct.c_double * len(coeffs))(*coeffs)
    patch = (ct.c_double * (K*N))()
    y = (ct.c_double * (CO*N))()
    expected = type(y)(*(relu(v) * scale for v in raw))
    energy = sum(relu(v)**2 for v in raw)
    # A sign flip preserves the absolute row mass. Predict all thresholds
    # before injection. On these dyadic inputs the clean syndrome is zero.
    if tag == "row_bound":
        coeff = 2 * (N + 2*K + 8) * 2.**-53 * 1.0001
        thresholds = [coeff * mass * scale for _, _, mass in bounds]
    else:
        thresholds = [32 * 2.**-52 * (product*scale + N*max(1., rhs*scale))
                      for product, rhs, _ in bounds]
    # In the sign-flip model, ReLU changes by |v| and the syndrome by 2|v|.
    ceiling = max(thresholds) / (2 * scale * math.sqrt(energy))
    # Tighten using attainable output values rather than a continuous interval.
    # Both predictions use the clean trace only, before calling the FI binary.
    predicted_abft_misses = sum(10000*v*v > energy and 2*abs(v)*scale <= thresholds[p//N]
                                for p, v in enumerate(raw))
    decision = ("bound" if ceiling <= .01 else
                "trace" if not predicted_abft_misses else "keep_dmr")
    remaining = ct.c_int64.in_dll(lib, "remaining")
    stats = (ct.c_uint64 * 3).in_dll(lib, "g_atft_abft")
    counts = dict(events=0, changed=0, severe=0, abft=0, dmr=0, missed_severe=0)
    max_miss, abft_misses = 0., 0
    for pos in range(-1, CO*N):
        # pos=-1 tests a fault-free run of the same instrumented binary.
        start = (pos+1)*K - 1
        remaining.value = start
        baseline = list(stats)
        lib.bench_cnn_conv_gemm(CI, CO, H, W, x, weights, y, patch)
        assert remaining.value == start - CO*N*K
        assert stats[0] - baseline[0] == CO and stats[2] == 0
        alarm, dmr = stats[1] - baseline[1], lib.atft_dmr_take_flag()
        if pos == -1:
            assert not alarm and not dmr and bytes(y) == bytes(expected)
            continue
        # Check the entire output, including the sign of zero.
        v = raw[pos]
        expected[pos] = relu(-v) * scale
        assert bytes(y) == bytes(expected), (tag, exponent, pos, v, y[pos])
        expected[pos] = relu(v) * scale
        tol = thresholds[pos // N]
        assert alarm == int(2*abs(v)*scale > tol), (tag, exponent, pos, alarm, tol)
        assert dmr == int(tag == "overlap")
        severe = 10000*v*v > energy
        counts["events"] += 1
        counts["changed"] += v != 0
        counts["severe"] += severe
        counts["abft"] += alarm
        counts["dmr"] += dmr
        abft_misses += severe and not alarm
        if not (alarm or dmr):
            counts["missed_severe"] += severe
            max_miss = max(max_miss, abs(v) / math.sqrt(energy))
    assert max_miss <= ceiling
    assert predicted_abft_misses == abft_misses
    if case == "suite":
        assert counts["severe"] == 3402
        missed = tag == "region" and exponent == -44
    else:
        assert counts["severe"] == CO*N
        missed = tag == "region" or (tag == "row_bound" and case == "cancel_36")
    assert counts["missed_severe"] == (counts["severe"] if missed else 0)
    assert ceiling > .01 or counts["missed_severe"] == 0
    return dict(policy=tag, case=case, exp2=exponent, decision=decision,
                predicted_abft_misses=predicted_abft_misses, **counts, max_missed_rel=round(max_miss, 9),
                abft_sign_ceiling=f"{ceiling:.9g}")


if __name__ == "__main__":
    os.environ["ATFT_ABFT_KAPPA"] = "32"
    build()
    data = list(cases())
    rows, libs = [], {}
    for tag, extra in [("region", []), ("row_bound", []), ("overlap", ["-atft-region-include-updates"])]:
        os.environ["ATFT_ABFT_ROW_BOUND"] = str(int(tag == "row_bound"))
        name = "scale_" + tag
        transform("cnn.ll", name + ".ll", REGION + extra)
        ir = (BUILD / (name + ".ll")).read_text()
        if tag == "row_bound":
            assert ir == (BUILD / "scale_region.ll").read_text()
        libs[tag] = library(name + "_clean", ir)
        if tag == "row_bound":
            check_rounding(libs[tag])
        lib = library(name + "_fi", inject(ir))
        for case in data:
            row = sweep(lib, tag, *case)
            print(row, flush=True)
            rows.append(row)
    times = time_clean(libs)
    with (BUILD / "region_scale_times.csv").open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([tag + "_us" for tag in times])
        writer.writerows(zip(*times.values()))
    with (BUILD / "region_scale.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
