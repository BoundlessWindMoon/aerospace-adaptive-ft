"""Exercise synthesized checks inside the two existing ABFT/DMR matrix chains."""

import argparse
import csv
from dataclasses import replace
import os
from statistics import quantiles

import generated as gen
import probe
from probe import HERE, ROOT, guard
from synthesize import synthesize


def build(lib):
    probe.BUILD = guard.OUT = guard.BUILD = gen.BUILD
    gen.compile_access()

    def plan(kernel, sources, out):
        text = gen.run("./access", lib / "ssa.ll", "--expressions", "bench_pb_" + kernel)
        return synthesize(text, sources, [out])

    p2, p3 = plan("2mm", [6], 10), plan("3mm", [5, 8], 11)
    assert p2.snapshots == [10] and not p3.snapshots
    masks = tuple(sum(p.axes) for p in (p2, p3))
    assert masks == (1, 3)
    adapter = [
        '#include "project.h"',
        p2.c_code("generated2"),
        p3.c_code("generated3"),
        replace(p3, single_line=False).c_code("max3"),
        replace(p2, axes=(1, 2)).c_code("dual2"),
        (HERE / "adapter.inc").read_text(),
    ]
    (gen.BUILD / "adapter.c").write_text("\n\n".join(adapter))
    gen.run(
        "clang-15", *guard.CFLAGS, "-Djudge=legacy_judge", "-c", HERE / "check.c", "-o", "legacy.o"
    )
    # Independent replay is the original scalar region compiled without
    # contraction, FI or ABFT. It gets only pristine inputs and overwrites all
    # temporaries. The timing and injected binaries use this same object.
    gen.run(
        "llvm-extract-15",
        "--func=bench_pb_2mm",
        "--func=bench_pb_3mm",
        "-S",
        gen.BUILD / "ordered.ll",
        "-o",
        "backup.ll",
    )
    backup = (gen.BUILD / "backup.ll").read_text()
    assert not any(
        x in backup for x in ("@llvm.fmuladd", "@llvm.fma.", "@memory_event", "@edge_use")
    )
    (gen.BUILD / "replay.ll").write_text(backup.replace("@bench_pb_", "@replay_pb_"))
    probe.build(lib, masks, generated=True)


def compare(rows, ablation):
    with (probe.OUT / "fi.csv").open() as f:
        old = [
            r
            for r in csv.DictReader(f)
            if r["policy"] == ("columns" if r["kernel"] == "2mm" else "both")
        ]
    assert len(old) == len(rows) == len(ablation) == 24
    for a, b in zip(old + old, rows + ablation):
        assert all(
            a[k] == b[k]
            for k in ("kernel", "m", "n", "k", "data", "policy", "model", "events", "harmful")
        )
        assert int(b["missed"]) == 0
        assert int(b["clean"]) == (2 if b["data"] == "2" else 0)
        assert int(b["harmful"]) <= int(b["uncertain"]) + int(b["alarm"]) <= int(b["events"])

    def stats(items, group):
        agg = {
            k: sum(int(r[k]) for r in items if r["data"] in group)
            for k in ("events", "harmful", "alarm", "uncertain", "missed")
        }
        agg["replay"] = agg["alarm"] + agg["uncertain"]
        agg["benign_retry"] = agg["replay"] - agg["harmful"] + agg["missed"]
        return agg

    return [
        dict(data=group, policy=name, **stats(items, group))
        for group in ("01", "3", "013", "2")
        for name, items in [("legacy", old), ("norm_only", ablation), ("generated", rows)]
    ]


def summarize(rows):
    dims = ("kernel", "m", "n", "k", "h", "l", "data")
    groups = {}
    for r in rows:
        pool = groups.setdefault(tuple(r[k] for k in dims), {})
        key = (r["policy"], int(r["trial"]))
        assert key not in pool
        pool[key] = (float(r["ns"]), int(r["replay"]))
    assert len(groups) == 14
    result = []
    for entry, g in groups.items():
        for p in ("local", "legacy", "dual"):
            if p == "dual" and entry[0] == "3mm":
                continue

            def retry(name):
                state = {g[name, j][1] for j in range(15)}
                assert len(state) == 1
                return state.pop()

            q = quantiles(
                [g["generated", i][0] / g[p, i][0] for i in range(15)], n=4, method="inclusive"
            )
            result.append(
                dict(
                    **dict(zip(dims, entry)),
                    baseline=p,
                    replay=retry("generated"),
                    baseline_replay=retry(p),
                    q1=round(q[0], 5),
                    ratio=round(q[1], 5),
                    q3=round(q[2], 5)
                )
            )
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reuse-edge", action="store_true")
    ap.add_argument("--cpu", type=int)
    ap.add_argument("--audit", action="store_true")
    args = ap.parse_args()
    if not args.audit:
        gen.BUILD.mkdir(parents=True, exist_ok=True)
        gen.OUT.mkdir(parents=True, exist_ok=True)
        os.environ["TMPDIR"] = str(gen.BUILD)
        for key in list(os.environ):
            if key.startswith("ATFT_"):
                del os.environ[key]
        if not (gen.BUILD / "ordered.ll").is_file():
            gen.trace.fp.BUILD = gen.trace.run.BUILD = gen.BUILD
            gen.trace.fp.compile_trace()
        if args.reuse_edge:
            lib = ROOT / "build/edge"
        else:
            lib = gen.BUILD / "edge"
            lib.mkdir(exist_ok=True)
            guard.BUILD = guard.OUT = lib
            guard.build()
        build(lib)
        if args.cpu is not None:
            os.sched_setaffinity(0, {args.cpu})
        for binary, name in [("event", "fi"), ("timed", "raw")]:
            rows = list(csv.DictReader(gen.run("./" + binary).splitlines()))
            if name == "fi":
                ablation = list(csv.DictReader(gen.run("./event", "max").splitlines()))
                summary = compare(rows, ablation)
                gen.write("norm_only", ablation)
                for row in summary:
                    print(row, flush=True)
                gen.write("comparison", summary)
            else:
                gen.write("time", summarize(rows))
            gen.write(name, rows)
    for name, rows in [
        ("comparison", compare(gen.read("fi"), gen.read("norm_only"))),
        ("time", summarize(gen.read("raw"))),
    ]:
        assert gen.read(name) == [{k: str(v) for k, v in r.items()} for r in rows]
    print("FI and paired times verified")


if __name__ == "__main__":
    main()
