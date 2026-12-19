"""Bound an upstream-only classifier guard without building or timing that guard."""

import argparse
import ctypes as ct
from bisect import bisect_left
from fractions import Fraction as F
from statistics import median

import numpy as np

from region import BUILD, build_native, run
from region_class import data
from class_contract import configure_runtime, LATE as P, SITES, SPLITS, cutoffs, conditional_rates, paired_costs, save

ROOT_FN = "bench_cnn_classifier_decision"
TARGET = F(1, 100)  # design example, relative to the best two-action schedule


def prefix():
    build_native()

    def extract(src, dst):
        return run(
            "opt-15",
            "-load-pass-plugin=./libAdaptiveFTPass.so",
            "-passes=atft-decision-prefix<cnn_argmax>,verify",
            "-S",
            src,
            "-o",
            dst,
        ).stderr

    marker = f"ATFT_DECISION_PREFIX,{ROOT_FN},cnn_argmax,__atft_prefix_{ROOT_FN}"
    if marker not in extract("ssa.ll", "prefix.ll").splitlines():
        raise RuntimeError("Unrecognized score boundary. Keep candidate.")
    run(
        "clang-15",
        "-O3",
        "-march=native",
        "-shared",
        "-fPIC",
        "prefix.ll",
        "libatft_rt.a",
        "-Wl,-Bsymbolic",
        "-lm",
        "-o",
        "prefix.so",
    )
    lib = ct.CDLL(str(BUILD / "prefix.so"))
    fn = getattr(lib, "__atft_prefix_" + ROOT_FN)
    fn.argtypes = [ct.c_int] * 5 + [ct.c_void_p] * 7
    fn.restype = None
    tiles, cw, fw = data()
    conv, pool, unused = np.empty(2048), np.empty(512), np.full(1, np.nan)
    logits = np.full((len(tiles), 10), np.nan)
    for x, y in zip(tiles, logits):
        fn(1, 8, 16, 16, 10, *(v.ctypes.data for v in (x, cw, fw, conv, pool, y, unused)))
    assert np.isnan(unused[0]) and np.isfinite(logits).all()
    return logits


def unavoidable(y):
    """One changed FP64 score. A wrong decision with no smaller finite margin
    must be accepted if the clean instance is accepted by a monotone gate.
    Only three clean order statistics are needed, even for a changed winner.
    """
    n = len(y)
    if n < 3 or not np.isfinite(y).all():
        return np.zeros((n, 64), dtype=bool)
    third, second, first = np.partition(y, (n - 3, n - 2, n - 1))[-3:]
    g = first - second
    if not np.isfinite(g) or g <= 0:
        return np.zeros((n, 64), dtype=bool)
    i = int(np.argmax(y))
    masks = np.uint64(1) << np.arange(64, dtype=np.uint64)
    z = (y.view(np.uint64)[:, None] ^ masks).view(np.float64)
    with np.errstate(invalid="ignore", over="ignore"):
        # A challenger must overtake the old winner by at least g.
        gap = z - first
        # If the winner falls, the old runner-up competes with both the
        # new value and the old third. A tied runner-up cannot certify g.
        gap[i] = second - np.maximum(z[i], third)
        return np.isfinite(z) & np.isfinite(gap) & (gap >= g)


def baseline(split):
    # Endpoints only. No guard counts, guard times or guard status.
    early, late = conditional_rates(split, ("native",))["native"]
    qn = (1 - P) * early + P * late
    pairs = [(r["native"], r["repeat"]) for r in paired_costs(split, ("native", "repeat"), F)]
    return qn, pairs


def screen(counts, cuts, qn, cn, cr, target):
    """Exempt k clean tiles in the most favorable order. Every other tile
    must accept its clean decision. Costs are model inputs, not lower bounds
    proved by LLVM. Assume a clean replay costs at least a double run.
    """
    ordered = sorted(counts, reverse=True)
    n = len(ordered)
    expensive = bisect_left(cuts, qn)
    base = (len(cuts) - expensive) * cn + expensive * cr
    out = []
    remaining = sum(ordered)
    for k in range(n + 1):
        floor = P * F(remaining, n * SITES["logit"] * 64)
        slots = max(0, expensive - bisect_left(cuts, floor))
        cost_floor = cn + (cr - cn) * F(k, n)
        bound = slots * (cr - cost_floor) / base
        out.append(
            dict(
                replay_tiles=k,
                witnesses=remaining,
                q_floor=float(floor),
                max_slots=slots,
                cost_floor_us=float(cost_floor),
                saving_upper=float(bound),
                extra_us_allowed=float(cr - cost_floor - target * base / slots) if slots else "",
                exclude=int(bound < target),
            )
        )
        if k < n:
            remaining -= ordered[k]
    return out


def verify_structure():
    # Neither another score buffer nor a post-decision operation permits
    # the split. The producer name is deliberately unrelated to the CNN.
    src = """
    declare void @produce(ptr)
    define internal void @cnn_argmax(i32 %n, ptr %v, ptr %out) { ret void }
    define void @renamed(i32 %n, ptr %other, ptr %v, ptr %out) {
      call void @produce(ptr %v)
      call void @cnn_argmax(i32 %n, ptr %v, ptr %out)
      ret void
    }
    """
    for label, ir, ok in (
        ("valid", src, True),
        ("crossed", src.replace("@produce(ptr %v)", "@produce(ptr %other)"), False),
        (
            "post",
            src.replace("      ret void", "      store double 0.0, ptr %out\n      ret void"),
            False,
        ),
    ):
        (BUILD / "score_test.ll").write_text(ir)
        log = run(
            "opt-15",
            "-load-pass-plugin=./libAdaptiveFTPass.so",
            "-passes=atft-decision-prefix<cnn_argmax>,verify",
            "-disable-output",
            "score_test.ll",
        ).stderr
        assert ("ATFT_DECISION_PREFIX,renamed," in log) == ok, label


def check_mask(y, mask):
    # Independent full sorting implements the ideal gate with access to
    # the clean gap. Verify exactness, not just absence of false positives.
    assert np.isfinite(y).all()
    g = np.diff(np.sort(y)[-2:])[0]
    if g <= 0:
        assert not mask.any()
        return
    m = y.size * 64
    variants = np.tile(y, (m, 1))
    variants.view(np.uint64)[np.arange(m), np.arange(m) // 64] ^= np.uint64(1) << (
        np.arange(m, dtype=np.uint64) % 64
    )
    with np.errstate(invalid="ignore", over="ignore"):
        gaps = np.diff(np.sort(variants, axis=1)[:, -2:], axis=1).ravel()
        admitted = (gaps >= g) & np.isfinite(gaps) & np.isfinite(variants).all(axis=1)
        assert np.array_equal(mask.ravel(), admitted & (variants.argmax(1) != y.argmax()))


def validate(logits, masks):
    # This is the first point where the protected path is built or queried.
    from region import build
    from region_class import libraries, trial, GUARD

    verify_structure()
    for scores in (
        [3.0, 2.0, 1.0],
        [1.0, 1.0, 0.0],
        [4.0, 3.0, 3.0],
        [-5.0, -3.0, -4.0],
        [0.0, -1.0, -2.0],
    ):
        v = np.array(scores)
        check_mask(v, unavoidable(v))
    build()
    fi = libraries(True)
    tiles, cw, fw = data()
    rows = []
    for k, (x, y, mask) in enumerate(zip(tiles, logits, masks)):
        check_mask(y, mask)
        inputs = x, cw, fw
        cls, n, clean = trial(fi, inputs, GUARD)
        assert n == 1 and cls == np.argmax(y) and clean.tobytes() == y.tobytes(), k
        wrong = missed = 0
        for j in range(len(y)):
            for b in range(64):
                pred, runs, _ = trial(fi, inputs, GUARD, 1, j, b)
                wrong += int(pred != cls)
                if mask[j, b] and (pred == cls or runs != 1):
                    missed += 1
        assert missed == 0, (k, missed)
        rows.append(
            dict(
                split="cal" if k in SPLITS["cal"] else "held",
                tile=k,
                witnesses=int(mask.sum()),
                actual_flips=wrong,
                false_witnesses=missed,
            )
        )
    save("witness", rows)
    for split in ("cal", "held"):
        print(
            "validation",
            split,
            {
                key: sum(r[key] for r in rows if r["split"] == split)
                for key in ("witnesses", "actual_flips", "false_witnesses")
            },
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--validate", action="store_true", help="build the candidate after screening")
    args = ap.parse_args()
    configure_runtime()
    y = prefix()
    masks = np.array([unavoidable(row) for row in y])
    cuts = cutoffs()
    output = []
    for split, tiles in SPLITS.items():
        subset = masks[tiles]
        counts = [int(mask.sum()) for mask in subset]
        qn, pairs = baseline(split)
        cn, cr = map(median, zip(*pairs))
        if cn >= cr:
            raise ValueError("Median costs do not support the screening bound")
        rows = screen(counts, cuts, qn, cn, cr, TARGET)
        paired = [screen(counts, cuts, qn, u, v, TARGET) for u, v in pairs if u < v]
        for i, r in enumerate(rows):
            r["rounds"] = len(pairs)
            r["excluded_rounds"] = sum(t[i]["exclude"] for t in paired)
            r["worst_upper"] = max(t[i]["saving_upper"] for t in paired) if len(paired) == len(pairs) else ""
            r["exclude_all_rounds"] = int(r["excluded_rounds"] == len(pairs))
        output.extend(dict(split=split, **r) for r in rows)
        print(split, "direct clean acceptance", rows[0])
        print(split, "allow replay", max(rows, key=lambda r: r["saving_upper"]))
        print(
            split,
            "max extra cost allowing target",
            max(r["extra_us_allowed"] for r in rows if r["extra_us_allowed"] != ""),
        )
    save("screen", output)
    if args.validate:
        validate(y, masks)


if __name__ == "__main__":
    main()
