"""Paired single-transient classification experiment. Run from project root."""

import argparse
import ctypes as ct
import hashlib
import re
from time import perf_counter_ns

import numpy as np
from scipy.io import loadmat
from scipy.stats import beta

from region import BUILD, REGION, ROOT, build, check_variant, dispatcher, run
from class_contract import (
    ACTIONS,
    CAP,
    DIRECT,
    DIRECT_REPEAT,
    GUARD,
    LOCAL,
    NATIVE,
    REPEAT,
    SPLITS,
    SITES,
    LATE,
    configure_runtime,
    decisions,
    policies,
    save,
    orbit_trace,
)

N = 8192  # iid per split, same events for all three actions
ALPHA = 0.05 / (2 * len(ACTIONS))  # simultaneous upper bounds on both splits
SEED = 20261218


def instrument(name):
    # Restrict each insertion to one validated boundary, never to a random
    # internal instruction. ssa.ll is before the protection pass.
    ir = (BUILD / (name + ".ll")).read_text()
    for layer, fn in enumerate(("bench_cnn_conv_gemm", "bench_cnn_readout")):
        m = re.search(r"^define [^\n]* @" + fn + r"\(.*?^}", ir, re.M | re.S)
        body = m.group()
        head, body = body.split("\n", 1)
        assert re.search(r"ptr [^,]*%6, ptr [^,]*%7\)", head)
        # The injector modifies external state, unlike the original kernel.
        head = re.sub(r" #\d+ \{", " {", head.replace("writeonly ", ""))
        if layer:
            site = r"^  ret void"
        elif name == "low":
            site = r"^  (?:tail )?call void @atft_abft_post_bilinear_gen\(ptr %6,"
        else:
            # Find the unique ReLU loop taking its initial index from a
            # straight-line preheader. Match dataflow, not SSA numbering.
            use = re.search(
                r"sext i32 (%[.\w]+) to i64\n"
                r"  [^\n]*getelementptr inbounds double, ptr %6,[^\n]*\n"
                r"  [^\n]*load double,[^\n]*\n  [^\n]*fcmp olt double ",
                body,
            )
            assert use and body.count("fcmp olt double") == 1
            site = (
                r"^  br label %(\w+)\n\n\1:[^\n]*\n  "
                + re.escape(use[1])
                + r" = phi i32 \[ 0, %\w+ \]"
            )
        hook = f"  call void @test_class_flip(ptr %{6+layer}, i32 {layer})\n"
        body, count = re.subn(site, lambda x: hook + x.group(), body, flags=re.M)
        assert count == 1
        ir = ir[: m.start()] + head + "\n" + body + ir[m.end() :]
    out = name + "_class_fi.ll"
    (BUILD / out).write_text(ir + "\ndeclare void @test_class_flip(ptr, i32)\n")
    run("opt-15", "-passes=verify", "-disable-output", out)
    return out


def libraries(fi):
    pair = {}
    ptr = ct.c_void_p
    for name in ("ssa", "low"):
        module = instrument(name) if fi else name + ".ll"
        lib = dispatcher(module + ".so", module)
        lib.class_trial.argtypes = [ptr] * 4 + [ct.c_int] * 5
        lib.class_fault_batch.argtypes = [ptr] * 5 + [ct.c_int] * 3
        lib.class_entry.restype = ptr
        lib.class_trace.argtypes = [ptr] * 7 + [ct.c_int]
        lib.atft_abft_set(int(name == "low"), 0)
        pair[name] = lib
    return {a: pair["low" if a in (GUARD, LOCAL) else "ssa"] for a in range(5)}


def trial(libs, inputs, action, layer=-1, index=0, bit=0, run_no=1):
    logits = np.empty(10)
    code = libs[action].class_trial(
        *(x.ctypes.data for x in (*inputs, logits)), action, layer, index, bit, run_no
    )
    assert code >= 0, (action, layer, index, bit, run_no)
    return code % 10, code // 10, logits


def directed(libs):
    x, cw, fw = np.zeros((16, 16)), np.zeros(72), np.zeros((10, 512))
    x[4, 4] = x[10, 10] = cw[4] = 1.0
    fw[0, 18] = fw[1, 45] = 1.0
    inputs = x, cw, fw
    assert trial(libs, inputs, DIRECT)[0] == 0
    # The smallest upward bit flip at the second maximum breaks an exact tie.
    event = (0, 170, 0)
    assert trial(libs, inputs, LOCAL, *event)[:2] == (1, 1)
    assert trial(libs, inputs, GUARD, *event)[:2] == (0, 3)
    assert trial(libs, inputs, GUARD, *event, 2)[:2] == (0, 3)
    assert trial(libs, inputs, GUARD)[:2] == (0, 2)
    assert trial(libs, inputs, REPEAT, *event, 2)[:2] == (0, 3)
    fw[0, 18] = 2.0
    assert trial(libs, inputs, GUARD, *event)[:2] == (0, 1)
    assert trial(libs, inputs, GUARD, 0, 68, 63)[:2] == (0, 2)


def data():
    path = ROOT / "build/domain_data/Indian_pines_corrected.mat"
    digest = "ec2f8808710919d566f70f0d4aa885aae1ddfd42b734aba71c5e12ca65450939"
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Missing or unexpected scene {path}. See experiments/README.md")
    band = loadmat(path)["indian_pines_corrected"][:144, :144, 0]
    tiles = band.reshape(9, 16, 9, 16).transpose(0, 2, 1, 3).reshape(81, 256)
    tiles = np.ascontiguousarray((tiles - tiles.mean(axis=1, keepdims=True)) / 256.0)
    return tiles, (np.arange(72) * 5 % 11 - 5) / 8.0, (np.arange(5120) * 7 % 13 - 6) / 16.0


def verify(clean, fi, samples):
    tiles, cw, fw = samples
    labels = []
    for x in tiles:
        z = x, cw, fw
        cls, _, logits = trial(clean, z, DIRECT)
        labels.append(cls)
        for libs in (clean, fi):
            for a in ACTIONS:
                pred, _, y = trial(libs, z, a)
                assert cls == pred and logits.tobytes() == y.tobytes()
    return np.array(labels, dtype=np.int32)


def faults(fi, samples, gold, split, lo, hi, seed):
    tiles, cw, fw = samples
    rng = np.random.default_rng(seed)
    errors = np.zeros((N, 5), dtype=bool)
    calls = np.zeros((N, 5), dtype=int)
    layer = rng.integers(LATE.denominator, size=N) >= LATE.denominator - LATE.numerator
    layer = layer.astype(int)
    indices = rng.integers(lo, hi, size=N)
    positions = rng.integers(np.where(layer, SITES["logit"], SITES["conv"]))
    bits = rng.integers(64, size=N)
    second_calls = np.zeros(N, dtype=int)
    second_errors = np.zeros(N, dtype=bool)
    for i in range(N):
        k = indices[i]
        for a in (*ACTIONS, LOCAL):
            cls, n, _ = trial(fi, (tiles[k], cw, fw), a, layer[i], positions[i], bits[i])
            assert 1 <= n <= 3
            errors[i, a], calls[i, a] = cls != gold[k], n
        # Move the same single transient. Do not inject into both passes
        # or count this paired check as another independent sample.
        cls, n, _ = trial(fi, (tiles[k], cw, fw), REPEAT, layer[i], positions[i], bits[i], 2)
        second_calls[i], second_errors[i] = n, cls != gold[k]
        assert n == calls[i, REPEAT] == 2 + int(errors[i, NATIVE])
        assert second_errors[i] == errors[i, REPEAT]
    check = dict(split=split, pairs=N, flips=int(second_errors.sum()),
                 three_runs=int((second_calls == 3).sum()),
                 call_differences=int((second_calls != calls[:, REPEAT]).sum()))
    rows, risk = [], {}
    for a, name in {**ACTIONS, LOCAL: "local_only"}.items():
        s = int(errors[:, a].sum())
        # Only the three selectable actions enter the simultaneous bound.
        if a != LOCAL:
            risk[a] = float(beta.ppf(1 - ALPHA, s + 1, N - s)) if s < N else 1.0
        rows.append(
            dict(
                split=split,
                action=name,
                trials=N,
                conv_n=int(sum(layer == 0)),
                conv_flips=int(errors[layer == 0, a].sum()),
                logit_n=int(layer.sum()),
                logit_flips=int(errors[layer == 1, a].sum()),
                flips=s,
                fixed_vs_native=int((errors[:, NATIVE] & ~errors[:, a]).sum()),
                new_vs_native=int((~errors[:, NATIVE] & errors[:, a]).sum()),
                two_runs=int(sum(calls[:, a] == 2)),
                three_runs=int(sum(calls[:, a] == 3)),
                upper=risk.get(a, ""),
            )
        )
    assert not errors[:, REPEAT].any() and not errors[layer == 0, GUARD].any()
    print(split, "guard vs local changed events", sum(errors[:, GUARD] != errors[:, LOCAL]))
    events = np.column_stack((indices, layer, positions, bits)).astype(np.int32)
    return rows, risk, events, check


def recovery(fi, samples, gold, events, held):
    rng = np.random.default_rng(SEED + 4)
    args = [x.ctypes.data for x in (*samples, events, gold)]
    rows = []
    for r in range(6):
        for a in rng.permutation(list(ACTIONS)):
            times = {}
            for inject in rng.permutation(2):
                start = perf_counter_ns()
                count = fi[a].class_fault_batch(*args, N, a, inject)
                times[inject] = (perf_counter_ns() - start) / N / 1000
                assert count == (held[a - 1]["flips"] if inject else 0)
            if r:
                rows.append(
                    dict(
                        rep=r,
                        action=ACTIONS[a],
                        hook_off_us=times[0],
                        hook_on_us=times[1],
                        delta_us=times[1] - times[0],
                    )
                )
    save("recovery", rows)


def bind_guard(lib, weights, mode):
    """Bind immutable readout weights outside timing. 'guard' restores the original gate."""
    if mode not in ("guard", "cached", "projected"):
        raise ValueError(mode)
    ptr = None
    if mode != "guard":
        if weights.dtype != np.float64 or weights.size != 5120 or not weights.flags.c_contiguous:
            raise ValueError("Expected a contiguous 10x512 FP64 readout")
        ptr = weights.ctypes.data
    lib.class_prepare.argtypes = [ct.c_void_p, ct.c_int]
    lib.class_prepare.restype = None
    lib.class_prepare(ptr, mode == "projected")


def measure(clean, samples, gold, plans, lo, hi, rounds, seed, guard_modes=None):
    rng = np.random.default_rng(seed)
    native = clean[NATIVE]
    target = clean[GUARD].class_entry()
    n = len(next(iter(plans.values())))
    timings = {p: [] for p in plans}
    for r in range(rounds + 1):
        ids = rng.integers(lo, hi, size=n, dtype=np.int32)
        for p in rng.permutation(list(plans)):
            if guard_modes is not None:
                bind_guard(clean[GUARD], samples[2], guard_modes.get(p, "guard"))
            ptrs = [x.ctypes.data for x in (*samples, plans[p], ids, gold)]
            t = perf_counter_ns()
            bad = native.class_trace(target, *ptrs, n)
            elapsed = (perf_counter_ns() - t) / n / 1000
            assert bad == -1, (p, bad)
            if r:
                timings[p].append(elapsed)
    if guard_modes is not None:
        bind_guard(clean[GUARD], None, "guard")
    return timings


def compare_guard(clean, fi, samples, gold):
    """Swap only G's release test. Keep the original N/G/R solver and trial seeds."""
    rates, _ = orbit_trace()
    configs = {"guard": GUARD, "cached": GUARD, "projected": GUARD,
               "native": NATIVE, "repeat": REPEAT}
    modes = {"cached": "cached", "projected": "projected", "updated": "projected"}
    fixed = {k: np.full(512, a, np.int32) for k, a in configs.items()}
    # Independent loading cost, paid once per weight set rather than per tile.
    setup = []
    for mode in ("cached", "projected"):
        for rep in range(11):
            start = perf_counter_ns()
            bind_guard(clean[GUARD], samples[2], mode)
            setup.append(dict(mode=mode, rep=rep, us=(perf_counter_ns()-start)/1000))
        bind_guard(fi[GUARD], samples[2], mode)
        np.testing.assert_array_equal(verify(clean, fi, samples), gold)
    save("projected_setup", setup)

    def calibrate(part, seed):
        tiles = SPLITS[part]
        rows, bounds = [], {}
        for mode in ("guard", "projected"):
            bind_guard(fi[GUARD], samples[2], mode)
            obs, risk, _, _ = faults(fi, samples, gold, part, tiles.start, tiles.stop, seed)
            rows.extend(dict(mode=mode, **r) for r in obs)
            bounds[mode] = risk
        for a in (NATIVE, REPEAT):
            assert bounds["projected"][a] == bounds["guard"][a]
        bind_guard(fi[GUARD], None, "guard")
        return rows, bounds

    cal, train = calibrate("cal", SEED)
    times = measure(clean, samples, gold, fixed, 0, 27, 11, SEED+1, modes)
    plans = {k: np.full(len(rates), a, np.int32) for k, a in configs.items()}
    for mode, label in (("guard", "original"), ("projected", "updated")):
        cost = {a: np.median(times[mode if a == GUARD else name]) for a,name in ACTIONS.items()}
        chosen, _ = policies(cost, train[mode], rates)
        plans[label] = chosen["joint"]
        plans["schedule"] = chosen["schedule"]
    held, test = calibrate("held", SEED+2)
    save("projected_faults", cal + held)
    observed = measure(clean, samples, gold, plans, 27, 81, 15, SEED+3, modes)
    save("projected_times", [
        dict(split=s, plan=k, rep=i+1, us=v)
        for s,table in (("cal", times), ("held", observed))
        for k, values in table.items() for i,v in enumerate(values)])
    report = []
    for k, ids in plans.items():
        mode = modes.get(k, "guard")
        if mode == "cached":
            mode = "guard"  # same expression and peak, timing control only
        def peak(bounds):
            return max(rate*bounds[mode][a] for rate,a in zip(rates,ids))
        report.append(dict(plan=k, **{name:int(sum(ids==a)) for a,name in ACTIONS.items()},
                           cal_peak=peak(train), held_peak=peak(test), median_us=np.median(observed[k])))
    save("projected_plans", report)
    for row in report:
        print(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-guard", action="store_true")
    args = parser.parse_args()
    configure_runtime()
    samples = data()
    build()
    check_variant("region", REGION, ("im2col", "relu"))
    log = (BUILD / "low.ll.log").read_text()
    assert "ATFT_REGION,bench_cnn_conv_gemm,abft_updates=1,dmr_stores=1,dmr_branches=1," in log
    assert "ATFT_DMR_GENERIC,bench_cnn_readout," in log
    clean, fi = libraries(False), libraries(True)
    directed(fi)
    gold = verify(clean, fi, samples)
    if args.compare_guard:
        return compare_guard(clean, fi, samples, gold)
    cal_tiles, held_tiles = SPLITS["cal"], SPLITS["held"]
    cal, train, _, cal_check = faults(fi, samples, gold, "cal", cal_tiles.start, cal_tiles.stop, SEED)
    base = {p: np.full(512, a, dtype=np.int32) for a, p in ACTIONS.items()}
    train_times = measure(clean, samples, gold, base, cal_tiles.start, cal_tiles.stop, 11, SEED + 1)
    cost = {a: np.median(train_times[p]) for a, p in ACTIONS.items()}
    rates, seconds = orbit_trace()
    lam = np.array(rates)
    plans, _ = policies(cost, train, lam)
    save("decisions", decisions(lam, plans))
    # Separate timing block so the original trial order stays unchanged.
    from class_budget import budget_frontier, timing_counts
    prices = {name: cost[a] for a, name in ACTIONS.items()}
    cal_q = {name: train[a] for a, name in ACTIONS.items()}
    counts = timing_counts(budget_frontier(rates, seconds, prices, cal_q))
    order = np.argsort(-lam, kind="stable")
    sweep = {}
    for name, k in counts.items():
        sweep[name] = np.full(len(lam), NATIVE, dtype=np.int32)
        sweep[name][order[:k]] = REPEAT
    assert np.array_equal(sweep["original"], plans["schedule"])
    print("calibration us", cost, "policies frozen")
    held, test, events, held_check = faults(
        fi, samples, gold, "held", held_tiles.start, held_tiles.stop, SEED + 2
    )
    save("faults", cal + held)
    save("second_pass", [cal_check, held_check])
    # Run identical plans only once. Measurement noise cannot distinguish
    # two policies that make exactly the same decisions.
    aliases, unique = {}, {}
    for p, actions in plans.items():
        aliases[p] = next((q for q, x in unique.items() if np.array_equal(x, actions)), p)
        unique[aliases[p]] = actions
    times = measure(clean, samples, gold, unique, held_tiles.start, held_tiles.stop, 15, SEED + 3)
    save(
        "times",
        [
            dict(split=s, plan=p, rep=i + 1, us=v)
            for s, ts in [("cal", train_times), ("held", times)]
            for p, t in ts.items()
            for i, v in enumerate(t)
        ],
    )
    report = []
    for p, actions in plans.items():
        peak = lambda bounds: max(lam * [bounds[a] for a in actions])
        t = np.array(times[aliases[p]])
        baseline = np.array(times[aliases["best_fixed"]])
        report.append(
            dict(
                plan=p,
                measured_as=aliases[p],
                **{k: int(sum(actions == a)) for a, k in ACTIONS.items()},
                switches=int(sum(np.diff(actions) != 0)),
                cal_peak=peak(train),
                held_peak=peak(test),
                held_over=int(sum(lam * [test[a] for a in actions] > CAP)),
                median_us=np.median(t),
                paired_saving=np.median(1 - t / baseline),
                wins=int(sum(t < baseline)),
            )
        )
    save("plans", report)
    recovery(fi, samples, gold, events, held)
    # Timing sensitivity only. Direct convolution fuses ReLU and lacks
    # the same intermediate injection buffer. Keep the action set frozen.
    extra = {
        k: np.full(1024, a, dtype=np.int32)
        for k, a in [
            ("direct", DIRECT),
            ("direct_repeat", DIRECT_REPEAT),
            ("native", NATIVE),
            ("repeat", REPEAT),
        ]
    }
    check = measure(clean, samples, gold, extra, held_tiles.start, held_tiles.stop, 11, SEED + 5)
    save("direct", [dict(rep=i + 1, **{p: t[i] for p, t in check.items()}) for i in range(11)])
    paired = measure(clean, samples, gold, sweep, held_tiles.start, held_tiles.stop, 15, SEED + 7)
    save("budget_times", [
        dict(rep=i + 1, plan=name, repeat=counts[name], us=us)
        for name, trials in paired.items() for i, us in enumerate(trials)
    ])


if __name__ == "__main__":
    main()
