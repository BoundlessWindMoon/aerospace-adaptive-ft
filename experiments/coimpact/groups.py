"""Infer which delivered values a single source may corrupt together.

The injection part tests the support model, not an implemented checker.
"""

import csv
import ctypes as ct
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build/coimpact"
OUT = ROOT / "results/coimpact"
sys.path.insert(0, str(ROOT / "experiments/edge_rounds/recovery"))
import study as trace


def partition(keys, axes):
    """Use only the source bit masks, plus the layout of the output."""
    sources = set()
    for mask in keys:
        while mask:
            b = mask & -mask
            sources.add(b)
            mask ^= b
    largest = max(sum(bool(mask & b) for mask in keys) for b in sources)
    # Try index-based layouts first, including a cyclic diagonal partition.
    # The bound on groups in this pilot is small. Fall back to singletons.
    for g in range(largest, min(len(keys), 24) + 1):
        for a in range(g):
            for b in range(g):
                used = [0] * g
                labels = []
                for (i, j), mask in zip(axes, keys):
                    c = (a * i + b * j) % g
                    if used[c] & mask:
                        break
                    used[c] |= mask
                    labels.append(c)
                else:
                    return labels, largest, f"({a}*i+{b}*j)%{g}"
    return list(range(len(keys))), largest, "singletons"


def sweep(task, labels):
    t = task.t
    events = changed = 0
    gold = [t.clean[t.ptr[y]] for y in task.dst]
    for i, v in enumerate(task.src):
        for bit in (63, 60, 50, 7):
            t.reset()
            t.lib.start_trace(None, max(v, 0), bit, None)
            if v < 0:
                ct.c_uint64.from_address(t.ptr[v]).value ^= 1 << bit
            t.fn(*t.args)
            assert trace.word(trace.read(t.ptr[v])) == t.clean[t.ptr[v]] ^ (1 << bit)
            affected = [
                j for j, y in enumerate(task.dst) if trace.word(trace.read(t.ptr[y])) != gold[j]
            ]
            assert all(task.impact[task.dst[j]] & (1 << i) for j in affected)
            assert len({labels[j] for j in affected}) == len(affected)
            changed += bool(affected)
            events += 1
    return events, changed


def study(lib):
    rows = []
    for shape in [(5, 7, 4), (8, 11, 6), (3, 4, 2)]:
        for kernel in trace.fp.KERNELS:
            for seed in (781, 782):
                t = trace.Trace(lib, kernel, shape, seed)
                cases = [([s], o) for s, o in t.tasks]
                if kernel == "3mm":
                    cases.append((["E", "F"], "Y"))
                for src, out in cases:
                    tasks = [trace.Task(t, s, out) for s in src]
                    dst = tasks[0].dst
                    keys = [0] * len(dst)
                    for task in tasks:
                        assert task.dst == dst
                        keys = [
                            (mask << len(task.src)) | task.impact[y] for mask, y in zip(keys, dst)
                        ]
                    # Interface layout only. No kernel-specific grouping rule.
                    if kernel in ("2mm", "3mm", "jacobi2d"):
                        axes = [divmod(j, shape[1]) for j in range(len(dst))]
                    else:
                        axes = [
                            (i, j) for i, name in enumerate(out) for j in range(len(t.addr[name]))
                        ]
                    labels, lb, formula = partition(keys, axes)

                    def ok(support, axis):
                        return len({axes[j][axis] for j in support}) == len(support)

                    positions = {y: j for j, y in enumerate(dst)}
                    ranges = [
                        [positions[y] for y in reach] for task in tasks for reach in task.reach
                    ]
                    for f in ranges:
                        assert len(set(labels[j] for j in f)) == len(f)
                    assert max(map(len, ranges)) == lb
                    modes = [all(ok(f, i) for f in ranges) for i in (0, 1)]
                    axis_pair = all(ok(f, 0) or ok(f, 1) for f in ranges)
                    counts = [sweep(task, labels) for task in tasks]
                    rows.append(
                        dict(
                            kernel=kernel,
                            shape="x".join(map(str, shape)),
                            seed=seed,
                            source="+".join(src),
                            output=out,
                            outputs=len(keys),
                            reachable=sum(map(bool, keys)),
                            largest=lb,
                            groups=len(set(labels)),
                            formula=formula,
                            by_i=int(modes[0]),
                            by_j=int(modes[1]),
                            either_axis_per_source=int(axis_pair),
                            events=sum(s[0] for s in counts),
                            changed=sum(s[1] for s in counts),
                            collisions=0,
                        )
                    )
    return rows


if __name__ == "__main__":
    for d in (BUILD, OUT):
        d.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(BUILD)
    trace.run.BUILD = trace.fp.BUILD = BUILD
    lib = trace.fp.compile_trace()
    rows = study(lib)
    with (OUT / "groups.csv").open("w") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(
        len(rows),
        "configurations,",
        sum(s["events"] for s in rows if "+" not in s["source"]),
        "unpooled events",
    )
