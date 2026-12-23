"""Report frozen IR checks, classifier protection and orbital schedules."""

import argparse
from collections import Counter
from fractions import Fraction
import csv
from itertools import groupby
import os
from pathlib import Path
import shutil
import subprocess
import sys
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "experiments/structural_audit"
REFERENCE = ROOT / "results/classification"
SITE_LABELS = {"im2col": "输入重排", "relu": "ReLU 判断", "conv": "卷积校验前", "logit": "分数写回后"}


def read_table(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def structure_report():
    """The historical comparison uses a separate Git baseline and build."""
    cases = {(r["name"], r["policy"]): r for r in read_table(SRC / "semantics.csv")}
    accepted = ("mul", "swap", "scale")
    rejected = ("add", "bias", "two")
    for name in accepted + rejected:
        old, new, gate = (cases[name, policy] for policy in ("old", "new", "gate"))
        assert int(old["wrong"]) == (64 if name in rejected else 0)
        assert new["wrong"] == gate["wrong"] == "0"
        assert int(new["checks"]) == (8 if name in accepted else 0)
        if name in rejected:
            assert gate["generic"] == "True"
    regression = read_table(SRC / "regression.csv")
    assert regression and all(r["old"] == r["new"] for r in regression)
    return [
        "## 1　结构判定与分派",
        "",
        "独立的冻结归约回归，对照基线 e27f0d0。当前规则接受乘积、交换因子和单系数乘积。"
        "对加法、带偏置乘积和双系数乘积，旧版每例误改 64 个正常输出，新版拒绝套用该校验，"
        "组合模式交给通用双模冗余。拒绝只表示此模板未获证明。",
        f"另有 {len(regression)} 条既有插桩记录前后一致。独立复测命令见项目实验说明。",
    ]


def budget_report(rows, shifts, curve):
    data = {r["plan"]: r for r in rows}
    base = data["schedule"]
    n, k, dt = int(base["slots"]), int(base["repeat"]), float(base["step_s"])
    assert len(shifts) == n and all(int(r["lag_steps"]) == i for i, r in enumerate(shifts))
    assert shifts[0]["held_over"] == base["held_over"]
    cap_total = float(data["integrated_cap_fixed"]["count_budget"])
    lines = [
        "",
        "## 同样的复算次数，用在什么时刻？",
        "",
        f"两档日程用 {k/n:.2%} 的时段覆盖 {float(shifts[0]['exposure_share']):.2%} 的代理故障暴露。"
        f"将同一份日程循环平移，共 {n} 种偏移，按留出集风险有 "
        f"{sum(int(r['held_over']) == 0 for r in shifts)} 种满足全部逐点约束。"
        f"提前和推迟 {dt:g} 秒分别有 {shifts[-1]['held_over']}、{shifts[1]['held_over']} 个越限点。",
        f"在连续暴露假设下，循环平移的平均期望错类次数为 "
        f"{sum(float(r['held_expected']) for r in shifts)/n:.4f}，原日程为 {float(base['held_expected']):.4f}。",
        "",
        "![轨道风险集中度和日程偏移](region_class_alignment.png)",
        "",
        "## 累计预算与逐时刻上限",
        "",
        f"按每个采样点代表 {dt:g} 秒连续暴露计算，累计值是 {dt*n/3600:g} 小时的模型期望错类次数。"
        "累计对照按校准值离线求解，未改变主日程。这里的耗时是校准成本预测。",
        "",
        "| 约束与选档 | 单执行 | 区域保护 | 双执行 | 校准期望次数 | 留出期望次数 | 留出逐点越限 | 预测 μs/任务 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, label in [
        ("best_fixed", "逐点上限，固定档"),
        ("schedule", "逐点上限，两档"),
        ("joint", "逐点上限，三档"),
        ("integrated_cap_fixed", f"仅累计 ≤ {cap_total:g}，固定档"),
        ("integrated_cap_joint", f"仅累计 ≤ {cap_total:g}，三档"),
        ("one_fixed", "示例累计 ≤ 1，固定档"),
        ("one_two", "示例累计 ≤ 1，两档"),
        ("one_joint", "示例累计 ≤ 1，三档"),
    ]:
        r = data[key]
        lines.append(f"| {label} | {r['native']} | {r['guard']} | {r['repeat']} | "
                     f"{float(r['cal_expected']):.4f} | {float(r['held_expected']):.4f} | "
                     f"{r['held_over']} | {float(r['cal_us']):.3f} |")
    # Two guards can be exchanged for repeat on the riskier slot and
    # native on the other, under the sufficient conditions below.
    cn, cg, cr = (float(curve[a]["cal_us"]) for a in ("native", "guard", "repeat"))
    qn, qg, qr = (float(curve[a]["cal_upper"]) for a in ("native", "guard", "repeat"))
    if cn <= min(cg, cr) and qr <= qg <= qn and cn + cr < 2 * cg and qn + qr <= 2 * qg:
        limit = max(0.0, cr - cg) / (n * cn)
        lines += [
            "",
            "按本轮校准值，任意两次区域保护都能改为高风险时双执行、低风险时单执行，"
            "降低成本且不增加累计风险。只限累计时，最优日程至多使用一次区域保护，"
            f"相对两档的全程节时上界为 {limit:.6%}。逐点约束不允许这样转移风险。",
        ]
    return lines


def frontier_report(frontier, trials, budgets):
    """Report measured schedules separately from the entire calibrated curve."""
    assert all(int(r["repeat"]) == k for k, r in enumerate(frontier))
    native, repeat = frontier[0], frontier[-1]
    paired = {}
    for row in trials:
        name, rep = row["plan"], int(row["rep"])
        values = paired.setdefault(name, {})
        assert rep not in values and float(row["us"]) > 0
        values[rep] = float(row["us"])
    baseline = paired["repeat"]
    points = {r["plan"]: int(r["repeat"]) for r in trials}
    assert all(points[r["plan"]] == int(r["repeat"]) for r in trials)
    counts = {r["plan"]: int(r["repeat"]) for r in budgets}
    assert points["original"] == counts["schedule"]
    assert points["cumulative"] == counts["one_two"]
    assert points["repeat"] == len(frontier) - 1
    assert points["strict"] == next(i for i, r in enumerate(frontier) if r["cal_peak"] == repeat["cal_peak"])
    assert points["relaxed"] == next(i for i, r in enumerate(frontier) if r["cal_peak"] != native["cal_peak"])
    lines = [
        "",
        "## 两档收益是否依赖预算选点？",
        "",
        f"按校准风险，逐点上限低于 {float(repeat['cal_peak']):.6g}/s 时，双执行也无法通过校准。"
        f"从 {float(native['cal_peak']):.6g}/s 起，固定单执行即达标。"
        f"只约束累计量时，相应边界为 {float(repeat['cal_expected']):.5f} 和 {float(native['cal_expected']):.5f} 次。",
        "",
        "下表采用独立的一组配对计时，比较单执行和双执行组成的日程与全程双执行。"
        "宽松端按校准上界选定，留出穷举下固定单执行已达标。",
        "",
        "| 选点 | 双执行次数 | 模型节时 | 配对节时中位数 | 节时轮数 |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, label in (("strict", "最严可行逐点上限"), ("original", "原逐点上限"),
                        ("relaxed", "单执行通过校准前的最少复算"), ("cumulative", "示例累计上限 1 次")):
        k = points[name]
        assert paired[name].keys() == baseline.keys()
        gains = [1 - paired[name][i] / baseline[i] for i in baseline]
        lines.append(f"| {label} | {k} | {float(frontier[k]['saving_vs_repeat']):.2%} | "
                     f"{median(gains):.2%} | {sum(x > 0 for x in gains)}/{len(gains)} |")
    lines += [
        "",
        "![两种预算下的两档节时范围](region_class_budget_frontier.png)",
    ]
    return lines


def load_report(loads, limits, rounds, checks, faults, historical, shifts):
    trials = {r["split"]: r for r in faults if r["action"] == "repeat"}
    assert len(checks) == len(trials) == 2 and {r["split"] for r in checks} == trials.keys()
    for r in checks:
        old = trials[r["split"]]
        assert r["pairs"] == old["trials"] and r["three_runs"] == old["three_runs"]
        assert r["flips"] == old["flips"] == "0" and r["call_differences"] == "0"
    base = limits[0]
    assert len(limits) == int(historical["slots"]) + 1
    assert all(int(r["repeat"]) == i for i, r in enumerate(limits))
    for a in ("peak", "expected"):
        field = a + "_limit_hz"
        assert all(float(x[field]) <= float(y[field]) for x, y in zip(limits, limits[1:]))
    for row in loads:
        if row["peak_k"] and row["expected_k"]:
            assert int(row["joint_k"]) == max(int(row["peak_k"]), int(row["expected_k"]))
        else:
            assert not row["joint_k"]
    lines = [
        "",
        "## 相同吞吐量下，什么时候需要双执行？",
        "",
        "以下只对两档做模型换算。每秒均匀处理相同数量的图块，只在无故障执行期间暴露。"
        "逐点上限按每个采样段的墙钟秒计算。累计上限仍用 72 小时内期望 1 次作示例。",
        f"按校准中位耗时，固定单执行满足逐点和累计约束各自的吞吐量上限约为 "
        f"{float(base['peak_limit_hz']):,.0f} 和 {float(base['expected_limit_hz']):,.0f} 块/秒。"
        f"单核两档共同的名义容量为 {float(base['capacity_hz']):,.0f} 块/秒。",
        "",
        "| 图块/秒 | 单执行峰值 /s | 单执行累计期望次数 | 仅逐点 | 仅累计 | 联合 |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for r in loads:
        counts = " | ".join(r[f + "_k"] or "不可行" for f in ("peak", "expected", "joint"))
        lines.append(f"| {float(r['hz']):,.6g} | {float(r['native_peak']):.5g} | "
                     f"{float(r['native_expected']):.5g} | {counts} |")
    lines += [
        "",
        "后三列为必须采用双执行的最少时段数，每段包含该分钟内全部图块。"
        "最后一行采用中位耗时推得的理论容量，未预留调度和恢复时间。",
        f"将同一批 {sum(int(r['pairs']) for r in checks):,} 个故障从第一遍移到第二遍，"
        "最终类别和执行遍数逐个一致。只覆盖两个软件注错位置，不含空闲驻留、比较器和共享输入。",
    ]
    usable = [r for r in rounds if r["capacity_hz"]]
    if len(usable) < len(rounds):
        lines.append(f"共 {len(rounds)} 轮，其中 {len(rounds) - len(usable)} 轮不满足耗时或暴露风险排序，"
                     "保留原始计时，不参与逐轮负载换算。")
    if usable and all(r["peak_k"] for r in usable):
        counts = [int(r["peak_k"]) for r in usable]
        lines.append(f"按 {len(usable)} 轮配对校准耗时分别代入，各自满载时仅逐点约束需 "
                     f"{min(counts)} 至 {max(counts)} 个双执行采样点。原持续暴露日程为 {historical['repeat']} 个。")
    k = int(historical["repeat"])
    en, er = (float(limits[i]["expected_per_hz"]) for i in (0, -1))
    aligned = 1 - float(limits[k]["expected_per_hz"]) / en
    shifted = [(1 - er / en) * float(s["exposure_share"]) for s in shifts]
    assert abs(shifted[0] - aligned) < 1e-12
    average = sum(shifted) / len(shifted)
    assert abs(average - (1 - er / en) * k / len(shifts)) < 1e-12
    lines += [
        "",
        "![吞吐量与双执行分钟数](region_class_load.png)",
        "",
        f"固定原来的 {k} 个双执行采样点，相对全程单执行，按校准模型算出的累计期望错类数"
        f"减少 {aligned:.2%}，全部循环平移的平均降幅为 {average:.2%}。"
        "均匀负载下两者的相对降幅都与每秒图块数无关。",
    ]
    return lines


def coverage_report(rows):
    totals = {site: Counter() for site in SITE_LABELS}
    for row in rows:
        totals[row["site"]].update({k: int(v) for k, v in row.items() if k not in ("tile", "site")})
    lines = [
        "",
        "## 2　候选实现与分类结果",
        "",
        "单执行和双执行使用同一个普通版本。区域保护使用 Pass 生成的卷积校验与剩余写回保护，再由评测器复核类别。",
        "留出集逐位穷举。表中各档均统计最终错类次数。屏蔽告警仅关闭卷积冗余告警对恢复的触发，保留原有计算。",
        "",
        "| 注错位置 | 事件数 | 单执行 | 区域保护（屏蔽告警） | 区域保护 | 双执行 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for site, label in SITE_LABELS.items():
        r = totals[site]
        lines.append(
            f"| {label} | {r['events']} | {r['native']} | {r['muted']} | {r['guard']} | {r['repeat']} |"
        )
    return lines


def coverage_bounds_report(bounds):
    by_action = {r["maximize"]: r for r in bounds}
    full, vote = by_action["native"], by_action["muted"]
    lines = [
        "",
        "## 四位置权重对替代次数的影响",
        "",
        "以下计算允许四个位置采用任意固定权重，位置内均匀抽取事件。使用留出集风险与各档中位耗时作事后分析，不改动原日程。",
        "",
        f"- 区域保护最多在 {full['guard_slots']} 个采样点满足替代条件。"
        f"一组达到上限的权重为分数写回后 {float(Fraction(full['logit_weight'])):.4%}，其余在{SITE_LABELS[full['early_site']]}。"
        f"按实测中位成本，模型最多节时 {float(full['saving']):.5%}。即使区域保护与单执行同价，也至多节时 {float(full['ceiling']):.3%}。",
        f"- 单独最大化依赖冗余告警的替代次数，上限为 {vote['vote_slots']} 个采样点。"
        f"一组达到上限的权重为分数写回后 {float(Fraction(vote['logit_weight'])):.4%}，其余在{SITE_LABELS[vote['early_site']]}。"
        "原日程的两个位置中，屏蔽告警不改变分类错误率。两个上限不能相加。",
    ]
    if full.get("rounds"):
        lines.append(f"- 分别代入 {full['rounds']} 轮留出计时，节时上限从 {float(full['round_min']):.5%} 到 {float(full['round_max']):.5%}。")
    if full["guard_us_for_one_percent"]:
        limit = float(full["guard_us_for_one_percent"])
        lines.append(f"- 以全程再节时 1% 为例，即使采用最有利的分布，区域保护耗时也需低至每任务 {limit:.3f} μs 或更低。")
    return lines


def summarize(out, mode, grid_source):
    def rows(name):
        return read_table(out / f"region_class_{name}.csv")

    plans = {r["plan"]: r for r in rows("plans")}
    audit = {r["plan"]: r for r in rows("audit")}
    times = rows("times")
    curve = {r["action"]: r for r in rows("tradeoff")}

    def timings(name):
        return {
            int(r["rep"]): float(r["us"])
            for r in times
            if r["plan"] == plans[name]["measured_as"] and r["split"] == "held"
        }

    def saving(a, b):
        x, y = timings(a), timings(b)
        assert x.keys() == y.keys() and x
        return median(1 - x[i] / y[i] for i in x)

    # Verify the per-tile guard experiment is consistent with exhaustive
    # evaluation, and retain separate call counts for equal-cost plans.
    grid = {(r["split"], r["tile"]): r for r in rows("grid") if r["layer"] == "logit"}
    witness = rows("witness")
    assert len(grid) == len(witness)
    for r in witness:
        assert int(r["false_witnesses"]) == 0
        assert r["actual_flips"] == grid[r["split"], r["tile"]]["guard"]
    held = [r for r in witness if r["split"] == "held"]
    hits = sum(int(r["witnesses"]) for r in held)
    flips = sum(int(r["actual_flips"]) for r in held)
    screened = next(r for r in rows("screen") if r["split"] == "held" and r["replay_tiles"] == "0")
    assert hits == int(screened["witnesses"])
    decisions = rows("reconstructed" if mode == "replay" else "decisions")
    schedule = plans["schedule"]
    joint = plans["joint"]
    groups = groupby(decisions, key=lambda row: row["schedule"])
    repeats = [len(list(group)) for action, group in groups if action == "repeat"]
    assert sum(repeats) == int(schedule["repeat"])
    replaced = sum(r["schedule"] == "repeat" and r["joint"] == "guard" for r in decisions)
    segments = f"，每段 {min(repeats)} 至 {max(repeats)} 个采样点" if repeats else ""
    labels = {"native": "单执行", "repeat": "双执行", "guard": "区域保护"}
    guard = curve["guard"]
    cost = {a: float(row["cal_us"]) for a, row in curve.items()}
    for a, row in curve.items():
        assert int(row["selected"]) == int(joint[a])
    base = sum(cost[r["schedule"]] for r in decisions)
    predicted = 1 - sum(cost[r["joint"]] for r in decisions) / base
    lines = [
        "# 结构判定、分类保护与轨道自适应",
        "",
        *structure_report(),
        *coverage_report(rows("coverage")),
        "",
        f"留出集分数写回后的 {flips:,} 次区域保护漏检中，分差判据提前识别 {hits:,} 次。"
        f"此上界仅针对保持正常分数逐位一致、正常输入一次放行、仅凭前两名分差单调放行且耗时不低于单执行的候选。"
        f"按留出中位成本和两位置等概率模型，相对两档日程的节时上界为 {float(screened['saving_upper']):.3%}。",
        "",
        "## 3　轨道风险如何改变选档",
        "",
        "固定档到两档的差值衡量调度收益。两档到三档的差值衡量区域保护的增量。",

        "",
        (
            "历史记录回放。逐点选择由原校准数据重建。"
            if mode == "replay"
            else "本次重新测量。逐点选择在留出评估前保存。"
        ),
        "SAMPEX 代理轨迹上逐点限制每活跃秒的错类速率，实验上限为 10⁻⁴/s。固定档按峰值选取。自适应日程按各时刻的代理故障率和校准风险上界筛选，再选校准耗时最低的可行档。",
        "",
        f"两档日程在 {len(decisions)} 个采样点中有 {schedule['native']} 次单执行、{schedule['repeat']} 次双执行。"
        f"双执行分布在 {len(repeats)} 个连续时段{segments}。",
        f"以{labels[plans['best_fixed']['measured_as']]}为固定基线，两档日程的配对节时中位数为 {saving('schedule','best_fixed'):.2%}。",
        "",
        "| 策略 | 单执行 | 区域保护 | 双执行 | 切换次数 | 每任务中位 μs | 留出统计上界越限点 | 有限集合穷举越限点 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, label in [
        ("best_fixed", "可行固定档"),
        ("schedule", "两档日程"),
        ("joint", "允许区域保护"),
    ]:
        p = plans[key]
        assert abs(saving(key, "best_fixed") - float(p["paired_saving"])) < 1e-10
        assert abs(median(timings(key).values()) - float(p["median_us"])) < 1e-8
        lines.append(
            f"| {label} | {p['native']} | {p['guard']} | {p['repeat']} | "
            f"{p['switches']} | {float(p['median_us']):.3f} | {p['held_over']} | {audit[key]['exact_over']} |"
        )
    lines += [
        "",
        "### 加入区域保护后，日程和耗时如何变化？",
        "",
        "各档成本和风险均来自校准集。区间表示该档在全部候选中成本最低且满足预算的代理故障率范围。",
        "",
        "| 候选 | 校准中位 μs | 条件风险上界 | 选用区间（每秒） | 选用次数 |",
        "|---|---:|---:|---|---:|",
    ]
    for a, row in curve.items():
        interval = "被支配"
        if int(row["retained"]):
            lower = row["rate_above"]
            left = f"({float(lower):.6g}" if lower else "[0"
            interval = f"{left}, {float(row['rate_through']):.6g}]"
        lines.append(
            f"| {labels[a]} | {cost[a]:.3f} | {float(row['cal_upper']):.4%} | "
            f"{interval} | {row['selected']} |"
        )
    lines += [
        "",
        f"在 {guard['cal_rounds']} 轮配对校准中，区域保护有 {guard['faster_than_repeat']} 轮快于双执行。"
        f"按各档中位成本选档，{replaced} 个采样点从双执行改为区域保护。"
        f"区域保护在 {guard['strict_wins']} 个采样点严格降低两档方案的成本，预测全程节时 {predicted:.4%}。",
    ]
    if joint["measured_as"] == plans["schedule"]["measured_as"]:
        lines.append("允许区域保护后逐点选择完全相同，两种策略共用计时，增量为零。")
    else:
        lines.append(
            f"允许区域保护后，相对两档日程的配对节时中位数为 {saving('joint','schedule'):+.2%}。"
        )
    lines += [
        "",
        f"分类穷举数据来自{grid_source}，仅用于事后复核。选档时卷积校验前与分数写回后各占一半。"
        "计时来自无故障回放。代理速率与注错分布均不能给出真实在轨故障率。",
    ]
    summary = "\n".join(lines) + "\n"
    (out / "summary.md").write_text(summary)
    print(summary, flush=True)


def summarize_sensitivity(out):
    def rows(name):
        return read_table(out / f"region_class_{name}.csv")

    curve = {r["action"]: r for r in rows("tradeoff")}
    budgets = rows("budget")
    shifts = rows("alignment")
    details = [
        "# 分类实验的适用条件",
        "",
        "[返回主结果](summary.md)",
        *budget_report(budgets, shifts, curve),
        *frontier_report(rows("budget_frontier"), rows("budget_times"), budgets),
        *load_report(rows("load"), rows("load_frontier"), rows("load_rounds"),
                     rows("second_pass"), rows("faults"),
                     next(r for r in budgets if r["plan"] == "schedule"), shifts),
        *coverage_bounds_report(rows("coverage_bound")),
    ]
    (out / "sensitivity.md").write_text("\n".join(details) + "\n")
    with (out / "summary.md").open("a") as stream:
        stream.write("\n[时机、预算、吞吐量和故障位置的敏感性分析](sensitivity.md)\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("replay", "run"), nargs="?", default="replay")
    parser.add_argument("--region-shadow", action="store_true",
                        help="also audit ABFT snapshot reuse in residual DMR and replay its schedules")
    parser.add_argument(
        "--exhaustive", action="store_true", help="repeat all single-bit events during run"
    )
    args = parser.parse_args()
    if args.exhaustive and args.mode != "run":
        parser.error("--exhaustive requires run")
    if not __debug__:
        parser.error("Verification requires Python assertions")
    out = ROOT / "build/mainline" / args.mode
    out.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ,
        ATFT_CLASS_DIR=str(out),
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MPLBACKEND="Agg",
    )
    env.pop("PYTHONOPTIMIZE", None)

    def stage(script, *flags):
        print(f"Running {script}", flush=True)
        log = out / ("sensitivity.log" if "sensitivity" in flags else script + ".log")
        with log.open("w") as f:
            result = subprocess.run(
                [sys.executable, "-u", str(SRC / (script + ".py")), *flags],
                cwd=ROOT,
                env=env,
                stdout=f,
                stderr=subprocess.STDOUT,
            )
        if result.returncode:
            raise SystemExit(f"{script} failed ({log})\n{log.read_text()[-2500:]}")

    def reference(key):
        name = f"region_class_{key}.csv"
        shutil.copyfile(REFERENCE / name, out / name)

    # An interrupted run must not leave a previous success summary.
    for report in ("summary.md", "sensitivity.md", "region_shadow.md"):
        (out / report).unlink(missing_ok=True)
    if args.mode == "replay":
        for key in ("times", "plans", "faults", "witness", "screen", "budget_times", "second_pass"):
            reference(key)
    else:
        stage("region_class")
    if args.exhaustive:
        stage("region_class_grid")
    else:
        reference("grid")
        reference("coverage")
    if args.mode == "run":
        stage("region_class_screen", "--validate")
    stage("region_class_value", "--phase", "primary")
    summarize(out, args.mode, "本次重新注错" if args.exhaustive else "仓库冻结记录")
    print("Saved", out / "summary.md", flush=True)
    # Keep the verified primary report even if an optional model is inapplicable.
    stage("region_class_value", "--phase", "sensitivity")
    summarize_sensitivity(out)
    print("Saved", out / "sensitivity.md")
    if args.region_shadow:
        flags = ["--replay"] if args.mode == "replay" else []
        stage("region_shadow", *flags, "--report", str(out / "region_shadow.md"))
        with (out / "summary.md").open("a") as stream:
            stream.write("\n" + (out / "region_shadow.md").read_text())
        print("Saved", out / "region_shadow.md")


if __name__ == "__main__":
    main()
