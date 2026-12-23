"""Private LLVM pilot for the two available matrix-chain contracts."""

import argparse
import csv
import io
import os
from pathlib import Path
import re
from statistics import quantiles
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "results/coimpact"
BUILD = ROOT / "build/coimpact"
sys.path.insert(0, str(ROOT / "experiments/edge_guard"))
import run as guard


def select(kernel, source):
    with (OUT / "groups.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if (r["kernel"], r["source"]) == (kernel, source)]
    assert len(rows) == 6
    # These are the two separable sums supported by the prototype.
    assert all(r["either_axis_per_source"] == "1" for r in rows)
    if all(r["by_j"] == "1" for r in rows):
        return 1
    if all(r["by_i"] == "1" for r in rows):
        return 2
    return 3


def masks_from_ir(lib):
    from infer import BUILD as static_build, parse, dependence, task, choose

    def mask(name, source, output):
        # The caller declares only which arguments can be faulty and which
        # one is delivered. Infer the axes from the actual pre-ABFT IR.
        text = guard.run(static_build / "access", lib / "ssa.ll", "bench_pb_" + name)
        entries, _ = parse(text.stdout)
        h = task(dependence(entries), source, [output])
        assert not h.is_empty()
        return {"by_j": 1, "by_i": 2, "both": 3}[choose(h)]

    return mask("2mm", [6], 10), mask("3mm", [5, 8], 11)


def build(lib, masks, *, generated=False):
    p2, p3 = masks
    print("selected masks", p2, p3, flush=True)
    probe = (guard.HERE / "probe.c").read_text()
    common = probe.split("static void execute(")[0]
    common += "static void flip(" + probe.split("static void flip(")[1].split("#ifdef FI_BUILD")[0]
    (BUILD / "pilot.c").write_text(common + (HERE / "trial.inc").read_text())
    for fi in (True, False):
        name = "event" if fi else "timed"
        guard.run(
            "llvm-extract-15",
            "--func=bench_pb_2mm",
            "--func=bench_pb_3mm",
            "-S",
            lib / ("fi.ll" if fi else "original.ll"),
            "-o",
            "before.ll",
        )
        ir = (BUILD / "before.ll").read_text()
        if fi:
            # Retain only the actual FI callbacks, not edge runtime actions.
            ir, n = re.subn(r"(?m)^  call void @edge_open\(.*$", "", ir)
            assert n == 3
            ir, n = re.subn(r"(?m)^(  %\d+ = )call i32 @edge_close\(.*$", r"\1add i32 0, 0", ir)
            assert n == 2
        (BUILD / "local.ll").write_text(ir)
        # Fixed ABI adapter in isolated copies. Keep DMR and pre_region snapshot.
        ir = ir.replace("@bench_pb_", "@merged_pb_")
        assert "ptr %11, ptr %5, ptr %8," in ir and "ptr %10, ptr %6, ptr %9," in ir
        snap = re.findall(r"call void @atft_abft_post_gemm\(.*?, ptr (%\d+)\)", ir)
        assert len(snap) == 1
        ir, n = re.subn(
            r"(?m)^  (?:tail )?call void @atft_abft_check_matrix_const\(ptr %(?:6|5|8),.*$", "", ir
        )
        assert n == 3
        ir, n = re.subn(
            r"(?m)^  (?:tail )?call void @atft_abft_post_gemm\(.*$",
            "  call void @judge(i32 %0, i32 %1, i32 %2, i32 %3, i32 0, double %4, double %5, ptr %7, ptr %8, ptr %9, ptr null, ptr "
            + snap[0]
            + ", ptr %10)",
            ir,
        )
        assert n == 1
        ir, n = re.subn(
            r"(?m)^  (?:tail )?call void @atft_abft_check_matrix_const\(ptr %11,.*$",
            "  call void @judge(i32 %0, i32 %1, i32 %2, i32 %3, i32 %4, double 1.0, double 0.0, ptr %6, ptr %7, ptr %9, ptr %10, ptr null, ptr %11)",
            ir,
        )
        assert n == 1
        if generated:
            # Post-gemm was the only reader of precomputed row sums. Preserve
            # the entry snapshot for the new independent reference and replay.
            assert ir.count("@atft_abft_pre_region(") == 2
            ir = ir.replace("@atft_abft_pre_region(", "@save_entry(")
        ir += "\ndeclare void @judge(i32,i32,i32,i32,i32,double,double,ptr,ptr,ptr,ptr,ptr,ptr)\n"
        (BUILD / "merged.ll").write_text(ir)
        for path in ("merged.ll", "local.ll"):
            guard.run("opt-15", "-passes=verify", "-disable-output", path)
        guard.run(
            "clang-15",
            *guard.CFLAGS,
            "-I" + str(guard.HERE),
            "-Wno-unused-function",
            "-Wno-unused-variable",
            "-DPLAN2=" + str(p2),
            "-DPLAN3=" + str(p3),
            *(["-DSYNTHESIZED", "-I" + str(HERE)] if generated else []),
            "-DFI_BUILD" if fi else "-DTIMING",
            "local.ll",
            "merged.ll",
            "pilot.c",
            *(["adapter.c", "legacy.o", "replay.ll"] if generated else [HERE / "check.c"]),
            lib / "libatft_rt.a",
            "-lm",
            "-o",
            name
        )


def summarize(raw):
    dims = ("kernel", "m", "n", "k", "h", "l")
    groups = {}
    for r in raw:
        g = groups.setdefault(tuple(r[k] for k in dims), {})
        assert (r["policy"], int(r["trial"])) not in g
        g[r["policy"], int(r["trial"])] = float(r["ns"])
    result = []
    for key, g in groups.items():
        assert len(g) == (45 if key[0] == "2mm" else 30)
        q = quantiles([g["merged", i] / g["local", i] for i in range(15)], n=4, method="inclusive")
        other = (
            quantiles([g["merged", i] / g["both", i] for i in range(15)], n=4, method="inclusive")
            if key[0] == "2mm"
            else [1.0] * 3
        )
        result.append(
            dict(
                **dict(zip(dims, key)),
                ratio=round(q[1], 5),
                q1=round(q[0], 5),
                q3=round(q[2], 5),
                vs_both=round(other[1], 5),
                vs_both_q1=round(other[0], 5),
                vs_both_q3=round(other[2], 5)
            )
        )
    assert len(result) == 10
    return result


def verify(rows, masks):
    ref = ROOT / "results/edge_rounds/locator/observe.csv"
    with ref.open() as f:
        previous = [
            r for r in csv.DictReader(f) if r["kernel"] != "conv" and r["model"] != "pulses"
        ]
    local = [r for r in rows if r["policy"] == "local" and r["data"] != "3"]
    assert len(previous) == len(local) == 18
    for a, b in zip(previous, local):
        assert all(a[k] == b[k] for k in ("kernel", "model", "data", "events", "harmful", "missed"))
    assert len(rows) == 96
    names = {1: "columns", 2: "rows", 3: "both"}
    choice = [names[p] for p in masks]
    for i in range(0, len(rows), 8):
        for j in [0, 1]:
            matches = rows[i + j : i + 8 : 2]
            assert len({(r["events"], r["harmful"]) for r in matches}) == 1
            assert [
                r["missed"]
                for r in matches
                if r["policy"] == choice[int(matches[0]["kernel"] != "2mm")]
            ] == ["0"]
    for data in ("01", "2", "3"):
        selected = [
            r
            for r in rows
            if r["data"] in data and r["policy"] == choice[int(r["kernel"] != "2mm")]
        ]
        stats = {
            k: sum(int(r[k]) for r in selected)
            for k in ("events", "harmful", "missed", "alarm", "uncertain", "harmful_uncertain")
        }
        expected = {
            "01": (363776, 64608, 0, 92900, 0, 0),
            "2": (745856, 253627, 0, 118074, 627782, 135553),
            "3": (276480, 58752, 0, 80256, 0, 0),
        }
        assert tuple(stats.values()) == expected[data]
        assert all(int(r["clean"]) == (2 if data == "2" else 0) for r in selected)
        print(data, stats, flush=True)
    for role in ("2mm", "3mm_L", "3mm_R"):
        for p in ("columns", "rows", "both"):
            sample = [
                r for r in rows if r["data"] == "3" and r["kernel"] == role and r["policy"] == p
            ]
            assert sum(int(r["events"]) for r in sample) == 92160
            assert sum(int(r["harmful"]) for r in sample) == 19584
            blind = "columns" if role == "3mm_R" else "rows"
            assert sum(int(r["missed"]) for r in sample) == (8384 if p == blind else 0)


def main():
    global BUILD
    ap = argparse.ArgumentParser()
    ap.add_argument("--cpu", type=int)
    ap.add_argument("--reuse-edge", action="store_true")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument(
        "--from-ir",
        action="store_true",
        help="infer directions from the target IR and compare FI against saved results without replacing them",
    )
    args = ap.parse_args()
    if args.from_ir and args.audit:
        ap.error("choose one mode")
    masks = None if args.from_ir else (select("2mm", "T"), select("3mm", "E+F"))
    if args.audit:

        def load(name):
            with (OUT / (name + ".csv")).open() as f:
                return list(csv.DictReader(f))

        groups = load("groups")
        subset = [r for r in groups if "+" not in r["source"]]
        assert len(groups) == 72 and len(subset) == 66
        assert sum(int(r["events"]) for r in subset) == 10008
        assert sum(int(r["changed"]) for r in subset) == 9885
        assert all(
            int(r["collisions"]) == 0 and int(r["groups"]) >= int(r["largest"]) for r in groups
        )
        verify(load("fi"), masks)
        assert [{k: str(v) for k, v in row.items()} for row in summarize(load("raw"))] == load(
            "time"
        )
        return
    if args.from_ir:
        BUILD = ROOT / "build/coimpact_static/pilot"
    BUILD.mkdir(exist_ok=True, parents=True)
    OUT.mkdir(exist_ok=True, parents=True)
    os.environ["TMPDIR"] = str(BUILD)
    for k in list(os.environ):
        if k.startswith("ATFT_"):
            del os.environ[k]
    guard.BUILD = guard.OUT = BUILD
    if not args.reuse_edge:
        guard.build()
    lib = ROOT / "build/edge" if args.reuse_edge else BUILD
    if args.from_ir:
        masks = masks_from_ir(lib)
    build(lib, masks)
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    for name, out in (("event", "fi"), ("timed", "raw")):
        data = subprocess.check_output(["./" + name], cwd=BUILD, text=True)
        rows = list(csv.DictReader(io.StringIO(data)))
        if name == "event":
            verify(rows, masks)
            if args.from_ir:
                assert data == (OUT / "fi.csv").read_text()
                print("All FI rows match the previous trace-driven reference.")
                return
        else:
            summary = summarize(rows)
            with (OUT / "time.csv").open("w") as f:
                w = csv.DictWriter(f, fieldnames=summary[0], lineterminator="\n")
                w.writeheader()
                w.writerows(summary)
        (OUT / (out + ".csv")).write_text(data)


if __name__ == "__main__":
    main()
