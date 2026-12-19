"""Value of an environment signal at the existing CNN continuation decision."""
import ctypes as ct
import math
import os
import random
import re
from statistics import fmean, median
from time import perf_counter_ns

from region import BUILD, REGION, build, run, transform
from region_adaptive import reset, save, target
from region_online import ALARM, SIGN_ONLY, UNRESOLVED, configure, query
from region_refine import PAIRS, collision, dispatcher
from region_scale import CO, N
import atft_core as core


def timed_kernel():
    # Flip the stored final sign once, just before the existing checker.
    # The dynamic-fadd countdown in region_scale would also tax every replay.
    build()
    transform("cnn.ll", "ecc.ll", REGION)
    ir = (BUILD / "ecc.ll").read_text()
    sites = list(re.finditer(r"^  (?:tail )?call void @atft_abft_post_bilinear_gen\(ptr (%[\w.]+),", ir, re.M))
    assert len(sites) == 1
    site = sites[0]
    hook = f"""  %pos = load i64, ptr @flip_index
  store i64 -1, ptr @flip_index
  %armed = icmp sge i64 %pos, 0
  %safe = select i1 %armed, i64 %pos, i64 0
  %mask = select i1 %armed, i64 -9223372036854775808, i64 0
  %addr = getelementptr double, ptr {site[1]}, i64 %safe
  %raw = load i64, ptr %addr
  %new = xor i64 %raw, %mask
  store i64 %new, ptr %addr
"""
    (BUILD / "ecc_flip.ll").write_text(ir[:site.start()] + hook + ir[site.start():] +
                                       "\n@flip_index = global i64 -1\n")
    run("llvm-extract-15", "--delete", "--func=bench_cnn_conv_gemm",
        "low.ll", "-S", "-o", "without_cnn.ll")
    return configure(dispatcher("ecc.so", "without_cnn.ll", "ecc_flip.ll"))


def measure(lib):
    flip = ct.c_int64.in_dll(lib, "flip_index")
    cases = [(collision(i), u, target(i)) for i, (u, _) in enumerate(PAIRS)]
    rng = random.Random(2026)
    rows = []
    for r in range(-1, 15):
        rng.shuffle(cases)
        times = {(f, a): [] for f in (0, 1) for a in (0, 1)}
        exposure = []
        for args, u, expected in cases:
            order = list(times)
            rng.shuffle(order)
            for fault, columns in order:
                stats = reset(lib, str(columns))
                if r < 0:
                    flip.value = u if fault else -1
                    status = query(lib, args)
                    assert status == ((ALARM if fault else SIGN_ONLY) if columns else UNRESOLVED)
                before = list(stats)
                flip.value = u if fault else -1
                start = perf_counter_ns()
                lib.measure_guard(*args[4:], 1)
                times[fault, columns].append((perf_counter_ns() - start) / 1000)
                assert flip.value == -1 and bytes(args[6]) == expected
                runs = 2 + fault*(1-columns)
                assert stats[0] - before[0] == CO*runs + columns*(u+1 if fault else N)
                assert stats[1] - before[1] == fault*columns
            reset(lib, "0")
            start = perf_counter_ns()
            status = query(lib, args)
            exposure.append((perf_counter_ns() - start) / 1000)
            assert status == UNRESOLVED
        if r >= 0:
            clean, extra, retry, alarm = (fmean(times[key]) for key in times)
            rows.append(dict(round=r, cases=len(cases), first_us=fmean(exposure),
                             clean_row_us=clean, clean_col_us=extra,
                             fault_row_us=retry, fault_col_us=alarm,
                             cost_us=extra-clean, saved_us=retry-alarm))
    save("region_ecc_times.csv", rows)
    return tuple(median(row[key] for row in rows) for key in ("first_us", "cost_us", "saved_us"))


def modes(lib, trace, dt, seed):
    # One time unit = 1 us in the existing instruction-time SPRT. Model a
    # separate ECC counter with the same intensity, independent given phase.
    ticks = 1_000_000
    lib.atft_init_sprt(ticks/core.LAM_LEO_QUIET, core.LAM_LEO_SAA/core.LAM_LEO_QUIET, .01, .01)
    rng = random.Random(seed)
    for _, rate in trace:
        yield lib.atft_get_mode()  # only past events, sampled at interval start
        prev = 0
        event = rng.expovariate(rate)
        while event < dt:
            now = int(event*ticks)
            lib.atft_advance_insts(now-prev)
            lib.atft_report_ecc_event()
            prev = now
            event += rng.expovariate(rate)
        lib.atft_advance_insts(int(dt*ticks)-prev)


def value(groups, cost, saved):
    # groups are (mass, probability of a first-pass fault given signal).
    # q is the clean probability of seeing the ambiguous observation.
    # Favor refinement by putting every modeled fault into this observation.
    mean = sum(w*p for w, p in groups)
    def gain(p, q):
        return saved*p - cost*q*(1-p)

    def improvement(q):
        return sum(w*max(0, gain(p, q)) for w, p in groups) - max(0, gain(mean, q))

    q_star = saved*mean/(cost*(1-mean))
    bound = saved*sum(w*max(0, p-mean) for w, p in groups)/(1-mean)
    # Check tightness on the relaxed two-outcome model at the indifference point.
    assert 0 < q_star < 1 and math.isclose(improvement(q_star), bound, abs_tol=1e-12)
    assert all(-1e-12 <= improvement(q) <= bound+1e-12
               for q in (0, q_star/2, 2*q_star, 1))
    peak = max(p for w, p in groups)
    return dict(mean_p=mean, peak_p=peak, peak_q=saved*peak/(cost*(1-peak)),
                q_star=q_star, common_ns=1000*improvement(1), bound_ns=1000*bound)


def replay(lib, trace, dt, probabilities, policy):
    # One task per minute. Paired random draws across the two histories.
    stats = reset(lib, policy)
    flip = ct.c_int64.in_dll(lib, "flip_index")
    rng = random.Random(2026)
    cases = [(collision(i), u, target(i)) for i, (u, _) in enumerate(PAIRS)]
    high = faults = columns = runs = 0
    stream = modes(lib, trace, dt, 0)
    for p, mode in zip(probabilities, stream):
        assert mode == lib.atft_get_mode()
        high += mode
        args, u, expected = rng.choice(cases)
        fault = rng.random() < p
        faults += fault
        flip.value = u if fault else -1
        before = stats[0]
        lib.measure_guard(*args[4:], 1)
        assert bytes(args[6]) == expected and flip.value == -1
        work = stats[0] - before
        col = work == 2*CO + (u+1 if fault else N)
        count = 2 + (fault and not col)
        assert work == CO*count + col*(u+1 if fault else N)
        columns += col
        runs += count
    return dict(policy=policy, tasks=len(trace),
                high=high, faults=faults, columns=columns, runs=runs)


def orbit(lib, first, cost, saved):
    trace, dt = core.load_continuous_lambda("sampex")
    assert all(t == i*dt for i, (t, _) in enumerate(trace))
    assert cost > 0 and saved > 0
    p = [-math.expm1(-rate*first*1e-6) for _, rate in trace]
    print("break-even p", cost/(cost+saved), "exposure s at peak",
          math.log1p(cost/saved)/core.LAM_LEO_SAA)
    rows = []

    def add(name, groups):
        assert math.isclose(sum(w for w, _ in groups), 1)
        result = value(groups, cost, saved)
        assert math.isclose(result["mean_p"], fmean(p))
        print(name, result)
        rows.append(dict(signal=name, steps=len(trace), step_s=dt,
                         p_threshold=cost/(cost+saved), **result))

    add("pooled", [(1., fmean(p))])
    # Estimate a joint distribution of (time, mode), then optimize once,
    # without fitting separate decisions to each seed's future outcomes.
    hits = [0]*len(trace)
    seeds = 64
    for seed in range(seeds):
        for i, high in enumerate(modes(lib, trace, dt, seed)):
            hits[i] += high
    fraction = sum(hits)/(seeds*len(p))
    ph = sum(h*pi for h, pi in zip(hits, p))/sum(hits)
    pl = sum((seeds-h)*pi for h, pi in zip(hits, p))/(seeds*len(p)-sum(hits))
    print("HIGH fraction", fraction, "p_LOW", pl, "p_HIGH", ph)
    add("SPRT", [(1-fraction, pl), (fraction, ph)])
    add("known_rate", [(1/len(p), pi) for pi in p])
    assert rows[1]["bound_ns"] <= rows[2]["bound_ns"] + 1e-12
    save("region_ecc_value.csv", rows)
    actual = [replay(lib, trace, dt, p, policy) for policy in ("auto", "auto-ecc")]
    assert actual[0]["high"] == actual[1]["high"] > 0
    assert actual[0]["faults"] == actual[1]["faults"]
    if not actual[0]["faults"]:
        # All controlled inputs for this trace occupy one numerical bin.
        n = len(trace)
        h = actual[0]["high"]
        assert actual[0]["columns"] == math.ceil(n/16)
        assert actual[1]["columns"] == math.ceil(h/16) + math.ceil((n-h)/16)
    print(actual)
    save("region_ecc_replay.csv", actual)


if __name__ == "__main__":
    os.environ.update(ATFT_ABFT_NOCOPY="1", ATFT_SPRT_TIME_DRIVEN="1")
    lib = timed_kernel()
    orbit(lib, *measure(lib))
