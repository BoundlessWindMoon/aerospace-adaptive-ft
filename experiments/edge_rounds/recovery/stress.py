"""Test version-sensitive obligations, compact labels, and negative controls."""

from functools import lru_cache
from study import Trace, Task, codes_library, fp, write


def solve(task, by_output=False):
    """Enumerate small partitions globally; no grouping by kernel names."""
    need = task.obligations()
    # One bit per distinct, nonempty set of required write nodes. Costs
    # ignore checkpoints, so distinguish the two metrics in the report.
    paths = [
        sum(1 << v for v, s in need.items() if v > 0 and s >> i & 1) for i in range(len(task.src))
    ]
    replay_classes = len(set(paths) - {0})
    if not 0 < replay_classes <= 12:
        return
    if by_output:
        merged = {}
        for scope, path in zip(task.reach, paths):
            merged[scope] = merged.get(scope, 0) | path
        paths = [merged[scope] for scope in task.reach]
    labels = {0: 0}
    ids = []
    for i, path in enumerate(paths):
        assert path or not task.reach[i]
        ids.append(labels.setdefault(path, len(labels)))
    shapes = list(labels)[1:]
    n = len(shapes)
    if not 0 < n <= 12:
        return
    cost = []
    unions = []
    for mask in range(1 << n):
        if mask:
            sets = unions[mask & (mask - 1)] | shapes[(mask & -mask).bit_length() - 1]
        else:
            sets = 0
        unions.append(sets)
        cost.append(sets.bit_count())

    @lru_cache(None)
    def best(mask, slots):
        if slots <= 1:
            return cost[mask], (mask,)
        if mask.bit_count() <= slots:
            groups = tuple(1 << i for i in range(n) if mask >> i & 1)
            return max(cost[g] for g in groups), groups
        result = cost[mask], (mask,)
        pivot = mask & -mask
        other = mask ^ pivot
        sub = other
        while True:
            group = pivot | sub
            if cost[group] < result[0]:
                rest, groups = best(mask ^ group, slots - 1)
                if max(rest, cost[group]) < result[0]:
                    result = max(rest, cost[group]), groups + (group,)
            if sub == 0:
                break
            sub = (sub - 1) & other
        return result

    # Independent direct traversal of *all* groups verifies the union identity.
    for group, union in enumerate(unions):
        fault_mask = sum(1 << i for i, code in enumerate(ids) if code and group >> (code - 1) & 1)
        _, nodes, _, saved = task.plan(fault_mask, "survive")
        assert union == sum(1 << v for v in nodes)
        assert saved == {v for v, f in need.items() if v < 0 and f & fault_mask}
    for bits in range(1, replay_classes.bit_length() + 1):
        optimum, groups = best((1 << n) - 1, (1 << bits) - 1)
        remap = {0: 0}
        for index, group in enumerate(groups, 1):
            for i in range(n):
                if group >> i & 1:
                    remap[i + 1] = index
        codes = [remap[x] for x in ids]
        row = task.run(
            "survive", "output_budget" if by_output else "budget", [63, 60, 50, 7], codes
        )
        assert row["worst_stores"] == optimum
        yield dict(
            **row,
            budget=bits,
            output_classes=len(set(task.reach) - {()}),
            replay_classes=replay_classes,
            groups_tested=len(unions),
            labels=" ".join(map(str, codes))
        )


def main():
    lib = codes_library()
    rows = []
    optimal = []
    constrained = []
    for shape in [(3, 4, 2), (5, 7, 4), (8, 11, 6)]:
        for kernel in fp.KERNELS:
            for seed in (781, 782):
                t = Trace(lib, kernel, shape, seed)
                for src, out in t.tasks:
                    task = Task(t, src, out)
                    for policy in ("fixed", "stale", "blind"):
                        rows.append(task.run(policy, "word", [63, 60, 50, 7]))
                    if shape == (5, 7, 4) and seed == 781:
                        print(
                            kernel,
                            src,
                            out,
                            [
                                (r["worst_stores"], r["backup_words"], r["errors"])
                                for r in rows[-3:]
                            ],
                            flush=True,
                        )
                    if seed == 781:
                        optimal.extend(solve(task))
                        constrained.extend(solve(task, True))
    write("r2", rows)
    # All 64 bits on a common shape, including NaN/Inf-producing events.
    all_bits = []
    for kernel in fp.KERNELS:
        t = Trace(lib, kernel, (5, 7, 4), 781)
        for src, out in t.tasks:
            task = Task(t, src, out)
            all_bits.append(task.run("fixed", "word", range(64)))
    print(
        "64-bit sweep",
        sum(r["events"] for r in all_bits),
        "errors",
        sum(r["errors"] for r in all_bits),
    )
    write("all_bits", all_bits)
    write("budget", optimal)
    assert len(optimal) == len(constrained)
    for a, b in zip(optimal, constrained):
        assert a["worst_stores"] <= b["worst_stores"]
    write("constrained", constrained)
    for i in range(3):
        print(
            rows[i]["policy"],
            {
                key: sum(r[key] for r in rows[i::3])
                for key in ["events", "changed", "errors", "replayed_stores", "backup_words"]
            },
        )
    print(
        "budget",
        len(optimal),
        "distinct subset checks",
        sum(r["groups_tested"] for r in optimal if r["budget"] == 1),
        "FI cases",
        sum(r["events"] for r in optimal),
    )


if __name__ == "__main__":
    main()
