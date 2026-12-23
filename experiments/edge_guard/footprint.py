"""Infer recovery requirements from scalar store dependencies, then check them on native FI.

An offline experiment for data-independent accesses. The replay interpreter has
access to entry inputs and scalar IR, never to reference intermediate values.
"""

from collections import Counter
import ctypes as ct
from functools import lru_cache
import os
import random
import shlex
import struct
from run import BUILD, HERE, ROOT, OUT, BENCH_INCLUDE_DIRS, inc_flags, run, write

KERNELS = ("2mm", "3mm", "bicg", "atax", "jacobi2d", "gemver")
Callback = ct.CFUNCTYPE(None, ct.c_int, ct.c_void_p, ct.c_double)


def compile_trace():
    run(
        "clang++-15",
        *shlex.split(run("llvm-config-15", "--cxxflags").stdout),
        "-std=c++17",
        "-fno-rtti",
        "-shared",
        "-fPIC",
        "-O1",
        HERE / "TracePass.cpp",
        "-o",
        "trace_pass.so"
    )
    run(
        "clang-15",
        "-O1",
        "-ffp-contract=off",
        "-Xclang",
        "-disable-llvm-passes",
        "-S",
        "-emit-llvm",
        ROOT / "benchmarks/benchmarks.c",
        *inc_flags([ROOT / d for d in BENCH_INCLUDE_DIRS]),
        "-o",
        "scalar.ll"
    )
    run(
        "llvm-extract-15",
        *("--func=bench_pb_" + k for k in KERNELS),
        "--recursive",
        "-S",
        "scalar.ll",
        "-o",
        "kernels.ll"
    )
    run(
        "opt-15",
        "-passes=always-inline,sroa,mem2reg,loop-simplify",
        "-S",
        "kernels.ll",
        "-o",
        "ordered.ll",
    )
    run(
        "opt-15",
        "-load-pass-plugin=./trace_pass.so",
        "-passes=function(trace-stores),verify",
        "-S",
        "ordered.ll",
        "-o",
        "trace.ll",
    )
    run(
        "clang-15",
        "-O2",
        "-fPIC",
        "-shared",
        "-ffp-contract=off",
        "trace.ll",
        HERE / "trace.c",
        "-Wl,-Bsymbolic",
        "-o",
        "trace.so",
    )
    return ct.CDLL(str(BUILD / "trace.so"))


def layout(kernel, m, n, k):
    # The task supplies input/output names and shapes, not the access pattern.
    if kernel == "2mm":
        return (
            [m, k, 3, n, ct.c_double(1.4), ct.c_double(0.8), "T", "A", "B", "C", "Y"],
            dict(T=m * k, A=m * 3, B=3 * k, C=k * n, Y=m * n),
            [("T", "Y")],
        )
    if kernel == "3mm":
        return (
            [m, k, 3, n, 4, "E", "A", "B", "F", "C", "D", "Y"],
            dict(E=m * k, A=m * 3, B=3 * k, F=k * n, C=k * 4, D=4 * n, Y=m * n),
            [("E", "Y"), ("F", "Y")],
        )
    if kernel == "bicg":
        return (
            [n, m, "A", "s", "q", "p", "r"],
            dict(A=m * n, s=n, q=m, p=n, r=m),
            [("A", "q"), ("A", "s"), ("A", "qs")],
        )
    if kernel == "atax":
        return [m, n, "A", "x", "y", "T"], dict(A=m * n, x=n, y=n, T=m), [("T", "y")]
    if kernel == "gemver":
        return (
            [n, ct.c_double(1.1), ct.c_double(0.9), "A", "u", "v", "p", "r", "w", "x", "y", "z"],
            dict(A=n * n, u=n, v=n, p=n, r=n, w=n, x=n, y=n, z=n),
            [("A", "x"), ("A", "w"), ("x", "w")],
        )
    if kernel == "jacobi2d":
        return [1, n, "A", "B"], dict(A=n * n, B=n * n), [("B", "A")]


def word(x):
    return struct.unpack("Q", struct.pack("d", x))[0]


def signature(codes, data):
    acc = 0
    for label, value in zip(codes, data):
        if word(value).bit_count() & 1:
            acc ^= label
    return acc


def plans(labels, store, last):
    """Minimise worst-case backwards slice size for a signal of b bits.

    Exact set partition on small instances. Cost is the cardinality of the
    union of required store nodes, counting shared ancestors only once.
    """
    patterns = list(labels)[1:]
    count = len(patterns)
    if count > 12 or count < 1:
        return

    @lru_cache(None)
    def ancestors(idx):
        mask = 1 << idx
        for op, _, prev in store[idx][1]:
            if op == 1 and prev:
                mask |= ancestors(prev)
        return mask

    full = (1 << count) - 1
    cost = [0] * (full + 1)
    for subset in range(1, full + 1):
        mask = 0
        for j, pattern in enumerate(patterns):
            if (subset >> j) & 1:
                for q in pattern:
                    if q in last:
                        mask |= ancestors(last[q])
        cost[subset] = mask.bit_count()

    @lru_cache(None)
    def best(mask, slots):
        if slots == 1:
            return cost[mask], (mask,)
        if mask.bit_count() <= slots:
            groups = tuple(1 << j for j in range(count) if mask >> j & 1)
            return max(cost[g] for g in groups), groups
        pivot = mask & -mask
        opt = (cost[mask], (mask,))
        # Every partition has one group containing the lowest set bit.
        other = mask ^ pivot
        sub = other
        while True:
            group = pivot | sub
            if cost[group] < opt[0]:
                rest, g = best(mask ^ group, slots - 1)
                if max(rest, cost[group]) < opt[0]:
                    opt = max(rest, cost[group]), (group,) + g
            if not sub:
                break
            sub = (sub - 1) & other
        return opt

    for bits in range(1, count.bit_length() + 1):
        optimum, groups = best(full, (1 << bits) - 1)
        assignment = {(): 0}
        decode = {0: ()}
        for label, group in enumerate(groups, 1):
            action = {}
            for j, pattern in enumerate(patterns):
                if group >> j & 1:
                    assignment[pattern] = label
                    action.update(dict.fromkeys(pattern))
            decode[label] = tuple(action)
        assert len(assignment) == len(labels)
        yield bits, optimum, assignment, decode


def evaluate(lib, kernel, shape, seed):
    args, sizes, tasks = layout(kernel, *shape)
    rng = random.Random(seed)
    arrays = {
        name: (ct.c_double * size)(*[rng.uniform(-1, 1) for _ in range(size)])
        for name, size in sizes.items()
    }
    addr = {name: [ct.addressof(a) + 8 * i for i in range(len(a))] for name, a in arrays.items()}
    inputs = {p: x for name, a in arrays.items() for p, x in zip(addr[name], a)}
    fn = getattr(lib, "bench_pb_" + kernel)
    fn.restype = None
    arguments = [arrays[x] if isinstance(x, str) else x for x in args]
    events = []
    callback = Callback(lambda op, p, x: events.append((op, p, x)))
    lib.start_trace(callback, -1, 0, None)
    fn(*arguments)
    clean = {p: x for name, a in arrays.items() for p, x in zip(addr[name], a)}
    # Keep addresses and SSA operations. Stored values are discarded.
    store = [None]
    expr = []
    last = {}
    for op, p, x in events:
        if op == 4:
            store.append((p, expr))
            last[p] = len(store) - 1
            expr = []
        elif op == 1:
            expr.append((op, p, last.get(p, 0)))
        else:
            expr.append((op, x, None))
    assert not expr and len(store) > 1
    for source, delivery in tasks:
        sources = addr[source]
        outputs = [p for name in delivery for p in addr[name]]
        # At each source word, the fault begins just after its final write,
        # or at entry for an input. Repeated uses retain the same fault tag.
        live = {p: {p} for p in sources if p not in last}
        for idx, (dst, ops) in enumerate(store[1:], 1):
            tags = set()
            for op, p, _ in ops:
                if op == 1:
                    tags.update(live.get(p, ()))
            if dst in sources and last[dst] == idx:
                tags.add(dst)
            live[dst] = tags
        labels = {(): 0}
        footprints = []
        for p in sources:
            support = tuple(q for q in outputs if p in live.get(q, ()))
            labels.setdefault(support, len(labels))
            footprints.append(support)
        options = [
            (
                "precise",
                (len(labels) - 1).bit_length(),
                None,
                labels,
                {v: k for k, v in labels.items()},
            )
        ]
        if shape == (3, 4, 2):
            options.extend(("budget", *row) for row in plans(labels, store, last))
        for kind, bits, optimum, assignment, decode in options:
            codes = [assignment[p] for p in footprints]
            scheduled = (ct.c_int * len(store))()
            initial = [code if p not in last else 0 for p, code in zip(sources, codes)]
            for p, code in zip(sources, codes):
                if p in last:
                    scheduled[last[p]] = code
            input_copy = {}
            for name, a in arrays.items():
                input_copy[name] = bytes((ct.c_double * len(a))(*(inputs[p] for p in addr[name])))
            trials = changed = mismatches = stores = selected = worst = 0
            for pos, p in enumerate(sources):
                for bit in (63, 60, 50, 7):
                    trials += 1
                    for name, a in arrays.items():
                        ct.memmove(a, input_copy[name], len(input_copy[name]))
                    index = last.get(p, 0)
                    scheduled[0] = signature(initial, arrays[source])
                    lib.start_trace(None, index, bit, scheduled)
                    if not index:
                        ct.c_uint64.from_address(p).value ^= 1 << bit
                    fn(*arguments)
                    assert word(arrays[source][pos]) == word(clean[p]) ^ (1 << bit)
                    observed = {q: ct.c_double.from_address(q).value for q in outputs}
                    syndrome = lib.read_seal() ^ signature(codes, arrays[source])
                    repair = decode[syndrome]
                    assert set(footprints[pos]).issubset(repair)
                    selected += len(repair)
                    actual = {q for q in outputs if word(observed[q]) != word(clean[q])}
                    changed += bool(actual)
                    assert actual.issubset(repair)

                    @lru_cache(None)
                    def replay(idx):
                        stack = []
                        for op, v, prev in store[idx][1]:
                            if op == 0:
                                stack.append(v)
                            elif op == 1:
                                stack.append(replay(prev) if prev else inputs[v])
                            else:
                                b, a = stack.pop(), stack.pop()
                                stack.append(a * b if op == 3 else a + b)
                        assert len(stack) == 1
                        return stack[0]

                    for dst in repair:
                        observed[dst] = replay(last[dst]) if dst in last else inputs[dst]
                    stores += replay.cache_info().currsize
                    worst = max(worst, replay.cache_info().currsize)
                    mismatches += any(word(observed[q]) != word(clean[q]) for q in outputs)
            assert not mismatches
            assert optimum is None or optimum == worst
            counts = Counter(map(len, footprints))
            yield dict(
                plan=kind,
                signal_bits=bits,
                groups=len(decode) - 1,
                worst_stores=worst,
                kernel=kernel,
                shape="x".join(map(str, shape)),
                seed=seed,
                source=source,
                output=delivery,
                cells=len(sources),
                live=len(sources) - counts[0],
                classes=len(labels) - 1,
                label_bits=(len(labels) - 1).bit_length(),
                output_words=len(outputs),
                max_scope=max(counts),
                events=trials,
                changed=changed,
                residual=mismatches,
                replayed_outputs=selected,
                replayed_stores=stores,
                all_stores=len(store) - 1,
                labels=" ".join(map(str, codes)),
            )


def main():
    BUILD.mkdir(exist_ok=True, parents=True)
    OUT.mkdir(exist_ok=True, parents=True)
    os.environ["TMPDIR"] = str(BUILD)
    lib = compile_trace()
    rows = []
    for shape in [(5, 7, 4), (8, 11, 6), (3, 4, 2)]:
        for kernel in KERNELS:
            for seed in (781, 782):
                rows.extend(evaluate(lib, kernel, shape, seed))
    write("footprint.csv", [r for r in rows if r["plan"] == "precise"])
    write("frontier.csv", [r for r in rows if r["plan"] == "budget"])
    print(
        len(rows),
        "cases",
        sum(r["events"] for r in rows),
        "events",
        sum(r["residual"] for r in rows),
        "residual",
    )


if __name__ == "__main__":
    main()
