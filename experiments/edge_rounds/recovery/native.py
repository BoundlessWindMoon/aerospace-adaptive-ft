"""Generate native straight-line recovery slices. Measure cold replay work only."""

import csv
import random
from statistics import median
import subprocess
from study import Trace, Task, BUILD, OUT, ct, write, read, word

HEADER = r"""
#include <stdint.h>
#include <time.h>
typedef void (*act_t)(const double*,const double*,double*);
static double now(void) {
    struct timespec z;
    clock_gettime(CLOCK_MONOTONIC,&z);
    return z.tv_sec+z.tv_nsec*1e-9;
}
double batch(act_t fn,const double *live,const double *save,double *out) {
    int n=0;
    double t0=now(),elapsed;
    do {
        for (int j=0;j<128;j++) {
            fn(live,save,out);
            __asm__ volatile ("" ::: "memory");
        }
        n+=128;
        elapsed=now()-t0;
    } while (elapsed<.001);
    return elapsed*1e9/n;
}
"""


def generate(task, name, group, positions):
    outputs, nodes, reuse, saved = task.plan(group, "survive")
    values = {v: f"alive[{positions[task.t.ptr[v]]}]" for v in reuse}
    values.update({v: f"backup[{positions[task.t.ptr[v]]}]" for v in saved})
    src = [
        f"void {name}(const double *restrict alive,const double *restrict backup,double *restrict out) {{"
    ]
    for v in nodes:
        stack = []
        for op, x in task.t.expr[v]:
            if op == 0:
                stack.append(x.hex())
            elif op == 1:
                stack.append(values[x])
            else:
                b, a = stack.pop(), stack.pop()
                stack.append("(" + a + ("*" if op == 3 else "+") + b + ")")
        assert len(stack) == 1
        values[v] = f"v{v}"
        src.append(f"double v{v}={stack[0]};")
    for v in outputs:
        src.append(f"out[{positions[task.t.ptr[v]]}]={values[v]};")
    src.append("}")
    return "\n".join(src), saved, len(nodes)


def main():
    api = ct.CDLL(str(BUILD / "trace.so"))
    blocks = [HEADER]
    cases = []
    inputs = []
    for kind in ("budget", "constrained"):
        with open(OUT / (kind + ".csv")) as f:
            for meta in csv.DictReader(f):
                # Include both positive and negative cases, including identical policies.
                if (meta["kernel"], meta["source"]) not in {
                    ("3mm", "F"),
                    ("atax", "T"),
                    ("gemver", "x"),
                    ("bicg", "A"),
                }:
                    continue
                if meta["kernel"] == "bicg" and (meta["output"] != "qs" or meta["budget"] != "2"):
                    continue
                shape = tuple(map(int, meta["shape"].split("x")))
                t = Trace(api, meta["kernel"], shape, int(meta["seed"]))
                task = Task(t, meta["source"], meta["output"])
                positions = {
                    p: i for i, p in enumerate(p for cols in t.addr.values() for p in cols)
                }
                codes = list(map(int, meta["labels"].split()))
                for code in sorted(set(codes) - {0}):
                    mask = sum(1 << i for i, c in enumerate(codes) if c == code)
                    name = f"slice_{len(cases)}"
                    src, saved, cost = generate(task, name, mask, positions)
                    blocks.append(src)
                    cases.append(
                        dict(
                            kernel=t.kernel,
                            shape=meta["shape"],
                            source=task.source,
                            output=task.out,
                            plan=kind,
                            bits=meta["budget"],
                            group=code,
                            source_words=mask.bit_count(),
                            nodes=cost,
                        )
                    )
                    inputs.append((task, positions, mask, saved, name))
    (BUILD / "slices.c").write_text("\n".join(blocks))
    subprocess.run(
        [
            "clang-15",
            "-O3",
            "-march=native",
            "-ffp-contract=off",
            "-Werror",
            "-shared",
            "-fPIC",
            "slices.c",
            "-o",
            "slices.so",
        ],
        check=True,
        cwd=BUILD,
    )
    native = ct.CDLL(str(BUILD / "slices.so"))
    native.batch.restype = ct.c_double
    bench = []
    checked = 0
    for task, positions, mask, saved, name in inputs:
        t = task.t
        buf = ct.c_double * len(positions)
        action = getattr(native, name)
        action.restype = None
        for i, v in enumerate(task.src):
            if not mask >> i & 1:
                continue
            for bit in (63, 60, 50, 7):
                t.reset()
                backup = buf()
                for u in saved:
                    p = t.ptr[u]
                    backup[positions[p]] = read(p)
                api.start_trace(None, max(v, 0), bit, None)
                if v < 0:
                    ct.c_uint64.from_address(t.ptr[v]).value ^= 1 << bit
                t.fn(*t.args)
                assert word(read(t.ptr[v])) == t.clean[t.ptr[v]] ^ (1 << bit)
                alive = buf(*[read(p) for p in positions])
                out = buf.from_buffer_copy(alive)
                action(alive, backup, out)
                assert all(word(out[positions[t.ptr[y]]]) == t.clean[t.ptr[y]] for y in task.dst)
                checked += 1
        bench.append((action, alive, backup, out))
    ids = list(range(len(bench)))
    rng = random.Random(63413)
    times = [[] for _ in ids]
    for trial in range(17):
        rng.shuffle(ids)
        for i in ids:
            times[i].append(native.batch(*bench[i]))
    for row, t in zip(cases, times):
        row.update(median_ns=round(median(t), 4))
        row.update({f"t{i}": round(v, 4) for i, v in enumerate(t)})
    write("slices", cases)
    keys = ["kernel", "shape", "source", "output", "plan", "bits"]
    grouped = {}
    for row in cases:
        key = tuple(row[k] for k in keys)
        grouped.setdefault(key, []).append(row)
    summary = []
    for key, group in grouped.items():
        summary.append(
            dict(
                **dict(zip(keys, key)),
                worst_nodes=max(r["nodes"] for r in group),
                max_median_ns=max(r["median_ns"] for r in group),
                mean_median_ns=round(
                    sum(r["median_ns"] * r["source_words"] for r in group)
                    / sum(r["source_words"] for r in group),
                    4,
                ),
            )
        )
    write("slices_summary", summary)
    print("Generated", len(cases), "native actions verified", checked, "injections")


if __name__ == "__main__":
    main()
