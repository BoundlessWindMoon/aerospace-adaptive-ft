"""Replay the scalar dataflow of existing PolyBench programs after native LLVM FI."""

import argparse
import csv
import ctypes as ct
import os
from pathlib import Path
import random
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = ROOT / "build/rounds_recovery"
OUT = ROOT / "results/edge_rounds/recovery"
sys.path.insert(0, str(ROOT / "experiments/edge_guard"))
import run
import footprint as fp

# Imported compiler, adapters and callbacks are unchanged. Keep *all* generated
# artifacts outside the mainline and the previous study's build/output dirs.
fp.BUILD = run.BUILD = BUILD
fp.OUT = run.OUT = OUT
BUILD.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(BUILD)
word = fp.word


def write(name, rows):
    with (OUT / (name + ".csv")).open("w", newline="") as f:
        obj = csv.DictWriter(f, rows[0], lineterminator="\n")
        obj.writeheader()
        obj.writerows(rows)


def codes_library():
    subprocess.run(
        [
            "clang-15",
            "-O2",
            "-march=native",
            "-fPIC",
            "-shared",
            "-ffp-contract=off",
            "trace.ll",
            HERE / "trace_codes.c",
            "-Wl,-Bsymbolic",
            "-o",
            "trace_codes.so",
        ],
        check=True,
        cwd=BUILD,
    )
    return ct.CDLL(str(BUILD / "trace_codes.so"))


def read(p):
    return ct.c_double.from_address(p).value


class Trace:
    def __init__(self, lib, kernel, shape, seed, distribution="uniform"):
        self.lib = lib
        self.kernel = kernel
        self.shape = shape
        self.seed = seed
        args, sizes, self.tasks = fp.layout(kernel, *shape)
        rng = random.Random(seed)
        self.arrays = {
            n: (ct.c_double * l)(*[rng.uniform(-1, 1) for _ in range(l)]) for n, l in sizes.items()
        }
        if distribution not in ("uniform","positive","alternating"):
            raise ValueError(distribution)
        if distribution!="uniform":
            for arr in self.arrays.values():
                for j,v in enumerate(arr):
                    arr[j] = abs(v) if distribution=="positive" else (-1. if j%2 else 1.)+v*2**-16
        self.addr = {
            n: [ct.addressof(a) + 8 * j for j in range(len(a))] for n, a in self.arrays.items()
        }
        self.initial = {n: bytes(a) for n, a in self.arrays.items()}  # Harness reset only.
        self.fn = getattr(lib, "bench_pb_" + kernel)
        self.fn.restype = None
        self.args = [self.arrays[x] if isinstance(x, str) else x for x in args]
        events = []
        callback = fp.Callback(lambda op, p, x: events.append((op, p, x)))
        lib.start_trace(callback, -1, 0, None)
        self.fn(*self.args)
        # Positive IDs are write versions, negative ones designate entry words.
        flat = [p for seq in self.addr.values() for p in seq]
        self.clean = {p: word(read(p)) for p in flat}  # Used only by assertions/scoring.
        self.ptr = {-i: p for i, p in enumerate(flat, 1)}
        self.last = {p: v for v, p in self.ptr.items()}
        self.expr = {}
        self.parents = {}
        expr = []
        for op, p, x in events:
            if op == 4:
                v = len(self.expr) + 1
                self.ptr[v] = p
                self.last[p] = v
                self.expr[v] = expr
                self.parents[v] = [x for op, x in expr if op == 1]
                expr = []
            elif op == 1:
                expr.append((op, self.last[p]))
            else:
                expr.append((op, x if op == 0 else None))
        assert not expr and self.expr
        self.live = set(self.last.values())

    def reset(self):
        for n, a in self.arrays.items():
            ct.memmove(a, self.initial[n], len(self.initial[n]))


class Task:
    def __init__(self, t, source, out):
        self.t = t
        self.source = source
        self.out = out
        self.src = [t.last[p] for p in t.addr[source]]
        self.dst = [t.last[p] for n in out for p in t.addr[n]]
        self.key = dict(
            kernel=t.kernel,
            shape="x".join(map(str, t.shape)),
            seed=t.seed,
            source=source,
            output=out,
        )
        # Each version keeps a bitset of possibly contaminating source words.
        self.impact = dict.fromkeys(t.ptr, 0)
        for i, v in enumerate(self.src):
            self.impact[v] = 1 << i
        for v, parents in t.parents.items():
            for u in parents:
                self.impact[v] |= self.impact[u]
        # A corruption must not change another source before its signature is recorded.
        assert all(self.impact[v] == 1 << i for i, v in enumerate(self.src))
        self.reach = [
            tuple(y for y in self.dst if self.impact[y] >> i & 1) for i in range(len(self.src))
        ]

    def codes(self, mode):
        groups = {(): 0}
        result = []
        for i, outputs in enumerate(self.reach):
            key = (i,) if mode == "word" and outputs else outputs
            result.append(groups.setdefault(key, len(groups)))
        return result

    def obligations(self):
        # For each version v, propagate *which* fault alternatives force
        # replay or require a backup. A clean final version cuts a path;
        # an overwritten version must be derived regardless of its taint.
        t = self.t
        needed = dict.fromkeys(t.ptr, 0)
        for v in self.dst:
            needed[v] = self.impact[v]
        for v in reversed(t.ptr):
            if v in t.live:
                needed[v] &= self.impact[v]
            for u in t.parents.get(v, ()):
                needed[u] |= needed[v]
        return needed

    def plan(self, mask, policy):
        """Backward from affected outputs, stop only at a usable address-version."""
        t = self.t
        pending = [v for v in self.dst if self.impact[v] & mask]
        outputs = list(pending)
        nodes = set()
        reuse = set()
        saved = set()
        while pending:
            v = pending.pop()
            if v in nodes or v in reuse or v in saved:
                continue
            if policy == "stale" and not self.impact[v] & mask:
                # Negative control. Dereference overwritten addresses.
                reuse.add(v)
            elif policy == "blind" and v in t.live and v not in self.dst:
                # Negative control after direct repair. Overtrust descendants.
                reuse.add(v)
            elif policy in ("fixed", "blind") and v in self.src:
                reuse.add(v)
            elif policy != "entry" and v in t.live and not self.impact[v] & mask:
                reuse.add(v)
            elif v < 0:
                saved.add(v)
            else:
                nodes.add(v)
                pending.extend(t.parents[v])
        return outputs, sorted(nodes), reuse, saved

    def run(self, policy, mode, bits, codes=None):
        t = self.t
        codes = codes if codes is not None else self.codes(mode)
        scheduled = (ct.c_int * (len(t.expr) + 1))()
        direct = policy in ("fixed", "blind")
        ordinals = (ct.c_int * (len(t.expr) + 1))()
        at_entry = (ct.c_int * len(self.src))()
        entry = []
        groups = {0: 0}
        for i, (v, c) in enumerate(zip(self.src, codes)):
            groups[c] = groups.get(c, 0) | (1 << i)
            if v < 0:
                at_entry[i] = 1
                entry.append((c, t.ptr[v]))
            else:
                scheduled[v] = c
                ordinals[v] = i + 1
        plans = {c: self.plan(mask, policy) for c, mask in groups.items()}
        if policy == "survive":
            required = self.obligations()
            for c, mask in groups.items():
                assert set(plans[c][1]) | plans[c][3] == {
                    u for u, need in required.items() if need & mask
                }
        # One common, statically selected checkpoint must cover all possible signals.
        backups = set().union(*(p[3] for p in plans.values()))
        events = changed = errors = stores = worst = 0
        for i, v in enumerate(self.src):
            for bit in bits:
                t.reset()
                checkpoint = {u: read(t.ptr[u]) for u in backups}
                scheduled[0] = 0
                for label, address in entry:
                    if word(read(address)).bit_count() & 1:
                        scheduled[0] ^= label
                t.lib.start_trace(None, max(v, 0), bit, None if direct else scheduled)
                if direct:
                    t.lib.record(ordinals, at_entry, t.arrays[self.source], len(self.src))
                if v < 0:
                    ct.c_uint64.from_address(t.ptr[v]).value ^= 1 << bit
                t.fn(*t.args)
                assert word(read(t.ptr[v])) == t.clean[t.ptr[v]] ^ (1 << bit)
                if direct:
                    # This path uses only its own bit-position syndrome.
                    decoded = t.lib.correct(t.arrays[self.source], len(self.src))
                    assert decoded >= 0
                    signal = codes[decoded]
                    assert decoded == i and word(read(t.ptr[v])) == t.clean[t.ptr[v]]
                else:
                    signal = t.lib.read_seal() ^ fp.signature(codes, t.arrays[self.source])
                assert signal == codes[i]
                outputs, nodes, reuse, saved = plans[signal]
                observed = {u: read(t.ptr[u]) for u in self.dst}
                changed += any(word(x) != t.clean[t.ptr[u]] for u, x in observed.items())
                values = {u: read(t.ptr[u]) for u in reuse}
                values.update({u: checkpoint[u] for u in saved})
                for u in nodes:
                    stack = []
                    for op, x in t.expr[u]:
                        if op == 1:
                            stack.append(values[x])
                        elif op == 0:
                            stack.append(x)
                        else:
                            b, a = stack.pop(), stack.pop()
                            stack.append(a * b if op == 3 else a + b)
                    assert len(stack) == 1
                    values[u] = stack[0]
                for u in outputs:
                    observed[u] = values[u]
                errors += any(word(x) != t.clean[t.ptr[u]] for u, x in observed.items())
                events += 1
                stores += len(nodes)
                worst = max(worst, len(nodes))
        assert policy in ("stale", "blind") or errors == 0
        return dict(
            **self.key,
            policy=policy,
            mode=mode,
            events=events,
            changed=changed,
            errors=errors,
            worst_stores=worst,
            replayed_stores=stores,
            signal_bits=(
                (len(self.src) - 1).bit_length() + 7 if direct else max(codes).bit_length()
            ),
            backup_words=len(backups),
            full_stores=len(t.expr)
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse", action="store_true")
    args = parser.parse_args()
    lib = ct.CDLL(str(BUILD / "trace.so")) if args.reuse else fp.compile_trace()
    rows = []
    for shape in [(5, 7, 4), (8, 11, 6), (3, 4, 2)]:
        for k in fp.KERNELS:
            for seed in (781, 782):
                t = Trace(lib, k, shape, seed)
                for src, out in t.tasks:
                    task = Task(t, src, out)
                    for policy, mode in (
                        ("entry", "output"),
                        ("survive", "output"),
                        ("survive", "word"),
                    ):
                        rows.append(task.run(policy, mode, [63, 60, 50, 7]))
                    if seed == 781 and shape == (5, 7, 4):
                        print(
                            k,
                            src,
                            out,
                            [(r["worst_stores"], r["backup_words"]) for r in rows[-3:]],
                            flush=True,
                        )
    write("r1", rows)
    for i in range(3):
        print(
            rows[i]["policy"],
            rows[i]["mode"],
            {
                key: sum(r[key] for r in rows[i::3])
                for key in ["events", "changed", "errors", "replayed_stores", "backup_words"]
            },
        )


if __name__ == "__main__":
    main()
