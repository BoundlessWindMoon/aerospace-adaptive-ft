"""Reproduce residual DMR source selection on four existing PolyBench kernels."""
import argparse
import csv
import ctypes as ct
import os
import random
import re
from pathlib import Path
from statistics import median

import numpy as np

from region import BUILD, HERE, HIGH, REGION, ROOT, build_native, run, transform
import atft_core

KERNELS = ("gemm", "2mm", "syrk", "syr2k")
MODES = ("reload", "base", "fused", "snapshot")
SITES = ("before_pre", "after_pre", "scale")
OUT = BUILD / "shadow"
FI_N, FI_K = 16, 4
CAP = 1e-4


def write(name, rows):
    with (OUT / (name + ".csv")).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def instrument(ir):
    # After pass O3. Follow only FP multiplications feeding both a bitwise
    # mismatch comparison and an output store. Never perturb the replicas.
    def kernel(match):
        body = match[0]
        pre = r"(?m)^  .*call (?:void|ptr) @atft_abft_pre_(?:copy|region|bilinear_gen|bilinear_source)\(ptr (%[\w.]+),.*$"
        body, n = re.subn(pre, lambda m: m[0] + "\n  call void @after_pre(ptr " + m[1] + ")", body)
        assert n == 1, (body[:200], n)
        emitted = 0

        def inject(m):
            nonlocal emitted
            name, expr, ty, lanes = m.groups()
            if f"store {ty} {name}," not in body or f"bitcast {ty} {name} to" not in body:
                return m[0]
            emitted += 1
            x = f"%raw.{emitted}"
            lines = [f"{x} = {expr}"]
            if not lanes:
                lines.append(f"{name} = call double @scale_value(double {x})")
            else:
                v = x
                for i in range(int(lanes)):
                    dst = name if i+1 == int(lanes) else f"{x}.v{i}"
                    lines += [f"{x}.a{i} = extractelement {ty} {x}, i32 {i}",
                              f"{x}.b{i} = call double @scale_value(double {x}.a{i})",
                              f"{dst} = insertelement {ty} {v}, double {x}.b{i}, i32 {i}"]
                    v = dst
            return "  " + "\n  ".join(lines)

        body = re.sub(r"(?m)^  (%[\w.]+) = (fmul (double|<(\d+) x double>) .*)$", inject, body)
        assert emitted > 0
        return body
    ir, count = re.subn(r"(?ms)^define [^\n]* @bench_pb_.*?^\}", kernel, ir)
    assert count == len(KERNELS)
    return ir + "\ndeclare void @after_pre(ptr)\ndeclare double @scale_value(double)\n"


def compile_lib(name, ir):
    ll = OUT / (name + ".ll")
    ll.write_text(ir)
    so = ll.with_suffix(".so")
    run("opt-15", "-passes=verify", "-disable-output", ll)
    run("clang-15", "-O3", "-march=native", "-ffp-contract=off", "-shared", "-fPIC",
        ll, HERE / "region_shadow.c", "-I" + str(ROOT / "include"),
        "-I" + str(ROOT / "benchmarks"), "libatft_rt.a", "-Wl,-Bsymbolic", "-lm", "-o", so)
    lib = ct.CDLL(str(so))
    lib.atft_abft_set(1, 0)
    lib.prepare.restype = ct.c_void_p
    lib.sweep.argtypes = [ct.c_int, ct.c_void_p, ct.c_void_p]
    lib.measure.restype = ct.c_double
    lib.play.argtypes = [ct.c_void_p, ct.c_int, ct.c_void_p, ct.c_void_p]
    lib.play.restype = ct.c_double
    return lib


def build():
    build_native()
    OUT.mkdir(exist_ok=True)
    libs, faults = {}, {}
    run("llvm-extract-15", *("--func=bench_pb_" + op for op in KERNELS),
        "ssa.ll", "-S", "-o", "shadow/kernels.ll")
    for mode in MODES:
        flags = REGION + ["-atft-region-shadow=" + mode]
        log = transform("shadow/kernels.ll", f"shadow/{mode}_opt.ll", flags, "approx-simd")
        lines = [l for l in log.splitlines() if l.startswith("ATFT_REGION,")]
        assert len(lines) == 4 and all("dmr_stores=1" in l and "reloads=1" in l and
                                       "shadow_arith=1" in l for l in lines)
        if mode != "reload":
            assert all("rebound=1" in l for l in lines)
        ir = (OUT / (mode + "_opt.ll")).read_text()
        libs[mode] = compile_lib(mode, ir)
        faults[mode] = compile_lib(mode + "_fi", instrument(ir))
    return libs, faults


def prepare(libs, op, n, k, cancel):
    clean = [ct.string_at(lib.prepare(op, n, k, cancel), n*n*8) for lib in libs]
    assert len(set(clean)) == 1
    return clean[0]


def sweep(lib, op, where):
    size = (FI_N**2 if op < 2 else FI_N*(FI_N+1)//2)*64
    codes, words = np.zeros(size, np.uint8), np.zeros(size, np.uint64)
    lib.sweep(where, codes.ctypes.data, words.ctypes.data)
    return codes, words


def inject(libs, faults):
    rows = []
    for op, kernel in enumerate(KERNELS):
        for cancel, data in enumerate(("polybench", "cancel")):
            prepare([*libs.values(), *faults.values()], op, FI_N, FI_K, cancel)
            for where, site in enumerate(SITES):
                for mode, lib in faults.items():
                    codes, values = sweep(lib, op, where)
                    if mode == "reload":
                        old, expected = codes, values
                    assert np.array_equal(values, expected)
                    assert np.array_equal(codes & 13, old & 13)
                    if mode != "snapshot" or site != "after_pre":
                        assert np.array_equal(codes, old)
                    else:
                        assert np.all((codes & 2) >= (old & 2))
                    missed = (codes & 3) == 0
                    changed, severe = codes & 4 != 0, codes & 8 != 0
                    if site == "scale" or (mode == "snapshot" and site == "after_pre"):
                        assert not np.any(changed & missed)
                    rows.append(dict(kernel=kernel, data=data, site=site, mode=mode,
                                     events=len(codes), changed=sum_int(changed),
                                     severe=sum_int(severe), abft=sum_int(codes & 1),
                                     dmr=sum_int(codes & 2), missed=sum_int(changed & missed),
                                     severe_missed=sum_int(severe & missed)))
    write("faults", rows)
    return rows


def sum_int(x):
    return int(np.count_nonzero(x))


def witness(faults):
    rows = []
    for mode, lib in faults.items():
        for after in (0, 1):
            seen = (ct.c_double * 3)()
            alarm = lib.observe_case(after, seen)
            rows.append(dict(mode=mode, case="fault" if after else "clean",
                             rowsum=seen[0].hex(), copy=seen[1].hex(), output=seen[2].hex(),
                             dmr=alarm))
    write("witness", rows)


def timing(libs):
    rng = random.Random(20261222)
    rows = []
    for op, kernel in enumerate(KERNELS):
        for n, k in ((FI_N, FI_K), (128, 4), (128, 32), (128, 128)):
            prepare(libs.values(), op, n, k, 0)
            repeats = max(4, min(10000, int(4500/libs["reload"].measure(20))))
            for lib in libs.values():
                lib.measure(repeats)
            for r in range(21):
                for mode in rng.sample(MODES, len(MODES)):
                    us = libs[mode].measure(repeats)
                    rows.append(dict(kernel=kernel, n=n, k=k, round=r, mode=mode,
                                     repeats=repeats, us=round(us, 6)))
            print(kernel, n, k, {mode: round(median(x["us"] for x in rows
                  if (x["kernel"], x["n"], x["k"], x["mode"]) == (kernel, n, k, mode)), 3)
                  for mode in MODES}, flush=True)
    write("times", rows)
    return rows


def fallback_tests(faults):
    flag = "-atft-region-shadow=snapshot"
    log = transform("ssa.ll", "shadow/high.ll", HIGH+[flag], "approx-simd")
    for name, expected in (("cnn_conv_gemm", 0), ("pb_3mm", 0),
                           *(("pb_"+op, 1) for op in KERNELS)):
        line, = [l for l in log.splitlines() if l.startswith("ATFT_REGION,bench_"+name+",")]
        assert line.endswith("rebound="+str(expected))
        if name == "cnn_conv_gemm":
            assert "dmr_stores=1,dmr_branches=1" in line and "reloads=2" in line
    run("clang-15", "-O0", "-Xclang", "-disable-O0-optnone", "-ffp-contract=off",
        "-emit-llvm", "-S", HERE / "region_shadow_cases.c", "-o", "shadow/cases.ll")
    run("opt-15", "-passes=sroa,mem2reg,loop-simplify", "-S", "shadow/cases.ll",
        "-o", "shadow/cases_ssa.ll")
    for variant, extra in (("regular", []), ("column", ["-atft-abft-colcheck"]),
                           ("line", ["-atft-abft-line-repair"])):
        log = transform("shadow/cases_ssa.ll", "shadow/"+variant+".ll", REGION+[flag]+extra)
        assert "ATFT_ABFT_SKIP,bench_shorter,init-count" in log
        assert "ATFT_DMR_GENERIC,bench_shorter," in log
        for name in ("dense", "padded", "exposed", "called"):
            line, = [l for l in log.splitlines() if l.startswith("ATFT_REGION,bench_"+name+",")]
            assert line.endswith("rebound="+str(int(not extra and name in ("dense", "padded"))))
    (OUT/"touch.c").write_text("void touch(double *p) { (void)p; }\n")
    run("clang-15", "-O3", "-march=native", "-ffp-contract=off", "-shared", "-fPIC",
        "shadow/regular.ll", "shadow/touch.c", "libatft_rt.a", "-Wl,-Bsymbolic", "-lm",
        "-o", "shadow/cases.so")
    case = ct.CDLL(str(OUT/"cases.so"))
    case.atft_abft_set(1, 0)
    for name, pitch in (("dense", 5), ("padded", 7)):
        x = np.arange(4*pitch, dtype=float).reshape(4, pitch)
        a = np.arange(12, dtype=float).reshape(4, 3)
        b = np.arange(15, dtype=float).reshape(3, 5)
        correct = x.copy()
        correct[:, :5] = 2*x[:, :5] + a@b
        getattr(case, "bench_"+name)(ct.c_void_p(x.ctypes.data), ct.c_void_p(a.ctypes.data),
                                     ct.c_void_p(b.ctypes.data), ct.c_double(2.), None)
        assert np.array_equal(x, correct) and not case.atft_dmr_take_flag()
    # Warm scratch with different data first. A stale reference would cause
    # clean alarms. An optimized-away fallback load would miss SCALE faults.
    for disabled in (True, False):
        if not disabled:
            os.environ["ATFT_ABFT_NOCOPY"] = "1"  # only the generalized ABI
        for op in range(0 if disabled else 2, 4):
            pair = (faults["reload"], faults["snapshot"])
            for lib in pair:
                lib.atft_abft_set(not disabled, 0)
            prepare(pair, op, FI_N, FI_K, 1)
            for where in (1, 2):
                old, values = sweep(pair[0], op, where)
                new, other = sweep(pair[1], op, where)
                assert np.array_equal(values, other) and np.array_equal(old, new)
                assert np.all((new & 2) == (2 if where == 2 else 0))
        os.environ.pop("ATFT_ABFT_NOCOPY", None)
    for lib in faults.values():
        lib.atft_abft_set(1, 0)
    print("Checked high policy, CNN/3mm boundaries, padded stride, unsupported shapes,"
          " column/line protection, ABFT off and missing copies", flush=True)


def decisions(times, faults):
    # Two deployable actions. base and fused isolate causes only. No runtime
    # access to a reference, the input class or an oracle about fault sites.
    modes = ("reload", "snapshot")
    series, _ = atft_core.load_continuous_lambda("sampex")
    rates = [v for _, v in series]
    rows, plans = [], {}
    for kernel in KERNELS:
        cost = {m: median(r["us"] for r in times if r["kernel"] == kernel and
                          r["mode"] == m and (r["n"], r["k"]) == (FI_N, FI_K)) for m in modes}
        for scope in ("polybench", "both_inputs", "include_before"):
            risk = {m: max(r["severe_missed"]/r["events"] for r in faults
                           if r["kernel"] == kernel and r["mode"] == m
                           and (scope == "include_before" or r["site"] != "before_pre")
                           and (scope != "polybench" or r["data"] == "polybench")) for m in modes}
            curve = atft_core.protection_curve(cost, risk)
            feasible = [v for v in rates if atft_core.cheapest_feasible(curve, v, CAP)]
            # Keep infeasible slots visible. Never charge a zero cost for them.
            choices = atft_core.adaptive_plan(curve, feasible, CAP)
            fixed = atft_core.cheapest_feasible(curve, max(rates), CAP)
            if fixed:
                assert len(choices) == len(rates)
                assert all(v*risk[m] <= CAP for v, m in zip(rates, choices))
                if scope == "both_inputs":
                    plans[kernel] = (fixed["policy"], choices)
            rows.append(dict(kernel=kernel, scope=scope, reload_us=cost["reload"],
                             snapshot_us=cost["snapshot"], q_reload=risk["reload"],
                             q_snapshot=risk["snapshot"], fixed=fixed["policy"] if fixed else "none",
                             reload=choices.count("reload"), snapshot=choices.count("snapshot"),
                             infeasible=len(rates)-len(feasible), slots=len(rates)))
    assert len(plans) == len(KERNELS)
    return rows, plans


def timed_plans(libs, plans):
    rng = random.Random(814)
    driver = libs["reload"]
    rows = []
    for op, kernel in enumerate(KERNELS):
        fixed, choices = plans[kernel]
        schedules = {name: np.array([m == "snapshot" for m in plan], dtype=np.uint8)
                     for name, plan in (("fixed", [fixed]*len(choices)), ("adaptive", choices))}
        for cancel, data in enumerate(("polybench", "cancel")):
            prepare(libs.values(), op, FI_N, FI_K, cancel)
            for r in range(-1, 15):
                for name in rng.sample(list(schedules), 2):
                    plan = schedules[name]
                    us = driver.play(plan.ctypes.data, len(plan), driver.checked_call,
                                     libs["snapshot"].checked_call)
                    if r >= 0:
                        rows.append(dict(kernel=kernel, data=data, round=r, strategy=name,
                                         slots=len(plan), us=round(us, 6)))
    write("replay", rows)


def report(folder, common=None):
    def read(name):
        source = common if common and name in ("faults", "witness") else folder
        with (source/(name+".csv")).open(newline="") as f:
            return list(csv.DictReader(f))

    def typed(name, keys):
        return [{k: float(v) if k == "us" else int(v) if k in keys else v
                 for k, v in row.items()} for row in read(name)]

    counts = typed("faults", {"events", "changed", "severe", "abft", "dmr", "missed", "severe_missed"})
    times = typed("times", {"n", "k", "round", "repeats"})
    replay = typed("replay", {"round", "slots"})
    observed = typed("witness", {"dmr"})
    assert {(r["mode"], r["case"]) for r in observed} == {
        (m,c) for m in MODES for c in ("clean", "fault")}
    for r in observed:
        fault = r["case"] == "fault"
        assert float.fromhex(r["rowsum"]) == 16
        assert float.fromhex(r["copy"]) == (1 if fault else 1 + 2.**-50)
        assert float.fromhex(r["output"]) == 2.**-49 + 2.**-51
        assert r["dmr"] == int(fault and r["mode"] == "snapshot")
    assert len(counts) == 4*2*3*4 and len(times) == 4*4*4*21 and len(replay) == 4*2*15*2
    by_key = {(r["kernel"], r["data"], r["site"], r["mode"]): r for r in counts}
    for op, kernel in enumerate(KERNELS):
        for data in ("polybench", "cancel"):
            for site in SITES:
                old, base, fused, new = (by_key[kernel, data, site, mode] for mode in MODES)
                assert old["events"] == 64*(FI_N**2 if op < 2 else FI_N*(FI_N+1)//2)
                for key in ("events", "changed", "severe", "abft", "dmr", "missed", "severe_missed"):
                    assert old[key] == base[key] == fused[key]
                    if site != "after_pre" or key in ("events", "changed", "severe", "abft"):
                        assert old[key] == new[key]
                if site != "before_pre":
                    assert new["missed"] == new["severe_missed"] == 0
    rows, plans = decisions(times, counts)
    assert read("plans") == [{k: str(v) for k, v in r.items()} for r in rows]

    def paired(records, key, first, second, rounds):
        a, b = ({r["round"]: r["us"] for r in records if r[key] == m} for m in (first, second))
        assert set(a) == set(b) == set(range(rounds))
        return median(100*(1-b[i]/a[i]) for i in a)

    lines = ["## 矩阵区域中的独立读取与选档", "",
             "ABFT 拍下旧矩阵后，DMR 可以从快照读取缩放输入。"
             "下表统计各核有效区域的逐位注错，严重指相对 Frobenius 误差超过 1% 或出现非有限值。",
             "", "| 位置 | 输入 | 事件 | 原版漏检 | 复用后漏检 | 原版严重漏检 | 复用后严重漏检 |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for site, label in zip(SITES, ("快照前", "快照后", "主缩放结果")):
        for data in ("polybench", "cancel"):
            subset = [r for r in counts if r["data"] == data and r["site"] == site]
            def total(key, mode):
                return sum(r[key] for r in subset if r["mode"] == mode)
            values = [total("events", "reload")] + [total(k,m) for k in ("missed", "severe_missed")
                                                     for m in ("reload", "snapshot")]
            lines.append(f"| {label} | {data} | " + " | ".join(map(str,values)) + " |")
    if common:
        lines = ["", "### 第二个 CPU 核上的独立校准和回放"]
    else:
        lines += ["", "以下日程覆盖两组输入、快照后与主缩放结果两种位置。"
                  "原选档器按各组严重漏检率最大值筛选，再比较校准时间。最后一列单独计入快照前错误。"]
    lines += ["", "| 核 | 快照版相对原版节时 128×128 K=4 | 原版时段 | 快照时段 | 自适应相对可行固定档节时（常规 / 相消） | 扩大范围后无解时段 |",
              "|---|---:|---:|---:|---:|---:|"]
    for op in KERNELS:
        for n, k in ((FI_N, FI_K), (128, 4), (128, 32), (128, 128)):
            t = [r for r in times if (r["kernel"],r["n"],r["k"]) == (op,n,k)]
            saving = paired(t, "mode", "reload", "snapshot", 21)
            paired(t, "mode", "base", "fused", 21)
            if (n, k) == (128, 4):
                short = saving
        fixed, schedule = plans[op]
        benefits = []
        for data in ("polybench", "cancel"):
            seq = [r for r in replay if (r["kernel"], r["data"]) == (op, data)]
            assert all(r["slots"] == len(schedule) for r in seq)
            v = paired(seq, "strategy", "fixed", "adaptive", 15)
            benefits.append("同日程" if set(schedule) == {fixed} else f"{v:.2f}%")
        expanded, = [r for r in rows if r["kernel"] == op and r["scope"] == "include_before"]
        lines.append(f"| {op} | {short:.2f}% | {schedule.count('reload')} | {schedule.count('snapshot')} | "
                     + " / ".join(benefits) + f" | {expanded['infeasible']} |")
    lines += ["", "日程和注错使用 16×16 输出及 K=4。计时列为逐轮配对节时中位数。"
              "轨道速率取 SAMPEX 代理序列，预算为每活跃秒 10⁻⁴。"
              "未包含故障恢复成本。矩阵误差与分类错类率分别统计。"]
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="audit the recorded tables without LLVM")
    parser.add_argument("--report", type=Path, help="also write a Markdown summary")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Checks require Python assertions")
    if args.replay:
        folder = ROOT / "results/region_shadow"
    else:
        for name in list(os.environ):
            if name.startswith("ATFT_"):
                del os.environ[name]
        libs, faults = build()
        witness(faults)
        counts = inject(libs, faults)
        fallback_tests(faults)
        times = timing(libs)
        rows, plans = decisions(times, counts)
        write("plans", rows)
        timed_plans(libs, plans)
        folder = OUT
    summary = report(folder)
    if args.replay:
        summary += report(folder / "cpu74", common=folder)
    if args.report:
        args.report.write_text(summary)
    print(summary, "Results in", folder)


if __name__ == "__main__":
    main()
