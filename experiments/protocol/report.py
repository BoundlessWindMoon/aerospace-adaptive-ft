"""Create every table from one verified run. Results are never loaded from older studies."""

from collections import Counter
import csv
import json
import numpy as np
from protocol.verify import read, times
from protocol.config import key


def table(lines, columns, records):
    lines.extend(["", "| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)])
    for record in records:
        lines.append("| " + " | ".join(map(str, record)) + " |")
    lines.append("")


def render(folder, cfg):
    stages = cfg["stages"]
    data = folder / "data"
    rt = cfg["runtime"]
    summary = cfg["statistics"]
    lines = [
        f"# 自适应容错联合实验 · {cfg['suite']}",
        "",
        f"配置指纹 \`{key(cfg)}\`。逻辑核 {rt['cpu']}，预热 {rt['warmup']} 轮，实测 {rt['rounds']} 轮。",
        "",
        "[冻结配置](resolved.json) · [运行环境与输入来源](provenance.json) · [阶段状态](status.json) · [文件清单](manifest.json)",
        "",
    ]
    if cfg["suite"] in ("smoke", "integration"):
        lines += ["**缩减验证，仅用于确认执行流程。请勿用这里的数值支持论文结论。**", ""]
    if "structure" in stages:
        root = data / "structure"
        coverage = read(root, "coverage")
        plans = read(root, "plans")
        v = read(root, "validation")
        lines += [
            "## RQ1　结构与保护决策",
            "",
            f"{len(coverage)} 个程序中，{sum(int(r['access']) for r in coverage)} 个能提取访问，"
            f"{sum(int(r['symbolic']) for r in coverage)} 个通过完整符号分析。"
            f"核对 {len(v)} 个任务与形状组合，{sum(int(r['events']) for r in v):,} 个按任务计的位翻转。"
            "分组范围验证不等价于恢复能力。",
            "",
            "[所有扫描对象与拒绝原因](data/structure/coverage.csv) · [符号关系](data/structure/plans.csv)",
        ]
        table(
            lines,
            ["程序", "允许受损", "交付", "推导结果"],
            [(r["kernel"], r["source"], r["output"], r["policy"]) for r in plans],
        )
    if "numeric" in stages:
        root = data / "numeric"
        plans = read(root, "plans")
        v = read(root, "validation")
        c = read(root, "cost")
        supported = [r for r in plans if r["policy"]]
        lines += [
            "## RQ2　从表达式生成的保护",
            "",
            f"{len(plans)} 组任务中有 {len(supported)} 组生成保护，涉及 {len({r['kernel'] for r in supported})} 个程序。"
            f"计时使用均匀输入和首档容差 {cfg['workloads']['tolerances'][0]:g}，包含入口备份与核验。"
            "比值小于 1 表示生成路径耗时更低。",
            "",
            "[所有任务与回退原因](data/numeric/plans.csv) · [交付验证](data/numeric/validation.csv) · [逐轮计时](data/numeric/cost_raw.csv)",
        ]
        rows = []
        for k in sorted({r["kernel"] for r in c}):
            ratios = [float(r["vs_duplicate"]) for r in c if r["kernel"] == k]
            rows.append(
                [k, len(ratios), sum(x < 1 for x in ratios), f"{min(ratios):.3f}–{max(ratios):.3f}"]
            )
        table(lines, ["程序", "任务 × 尺寸", "快于双算", "耗时比范围"], rows)
        rows = []
        for tol in cfg["workloads"]["tolerances"]:
            block = [r for r in v if float(r["tol"]) == tol and not int(r["pooled"])]
            rows.append(
                [
                    tol,
                    *[
                        sum(int(r[k]) for r in block)
                        for k in ("events", "harmful", "missed", "benign_retry", "delivered_bad")
                    ],
                ]
            )
        lines.append("下表按单源任务计数，组合源单独见交付验证。不同容差重复使用同一批事件。")
        table(lines, ["容差", "事件", "直接交付超限", "超限放行", "合格重算", "恢复后超限"], rows)
    if "instruction" in stages:
        rows = read(data / "instruction", "summary")
        lines += [
            "## 动态指令注错与应用基线",
            "",
            "按各版本实际可注入的动态指令抽样。保护改变了指令流，不在不同版本间强行配对。"
            "无注错位置的组合单列。汇总比例只描述这批分层抽样。"
            "[程序、策略、类别明细](data/instruction/summary.csv)",
        ]
        out = []
        for a in cfg["instruction"]["policies"]:
            block = [r for r in rows if r["policy"] == a]
            out.append(
                [
                    a,
                    sum(int(r["trials"]) == 0 for r in block),
                    *[sum(int(r[k]) for r in block) for k in ("trials", "sdc", "due", "recovered")],
                ]
            )
        table(lines, ["策略", "无位置组合", "注错数", "静默错误", "无法交付", "检出并恢复"], out)
    if "spectral" in stages:
        root = data / "spectral"
        x = read(root, "held")
        rows = read(root, "faults")
        t = read(root, "timing")
        lines += [
            "## RQ3　训练光谱分类器",
            "",
            f"Indian Pines 空间划分的 {len(x)} 个留出像素中，无故障预测与标注一致的有 "
            f"{sum(r['true_class']==r['pred_class'] for r in x)} 个。下表的类别变化均相对于无故障预测。"
            "每个动作穷举同一组指定位域。[原始计数](data/spectral/faults.csv)",
        ]
        out = []
        for a in sorted({r["policy"] for r in rows}):
            b = [r for r in rows if r["policy"] == a and r["split"] == "held"]
            vals = [float(r["ns"]) for r in t if r["policy"] == a and r["split"] == "held"]
            out.append(
                [
                    a,
                    *[sum(int(r[k]) for r in b) for k in ("events", "wrong", "full_replays")],
                    round(np.median(vals), 1),
                ]
            )
        table(lines, ["策略", "位翻转", "类别变化", "整链重跑", "中位 ns"], out)
    if cfg["jobs"]:
        lines += [
            "## 共同事件下的区域保护",
            "",
            f"每个案例每档使用 {cfg['region']['events_per_split']:,} 次校准和相同数量的留出注错。"
            f"统计校正覆盖 {summary['tests']} 个上界，置信水平 {summary['confidence']:.1%}。"
            f"要在零失效时支持条件风险上界 {summary['sample_target']:g}，单项至少需要 "
            f"{summary['zero_failure_min_samples']:,} 次。风险仅对对应输入和单故障模型成立。"
            "时间为无注错版本的实际整链调用，未叠加故障时的恢复成本。"
            "分类链为固定权重 FP64 一致性任务。",
        ]
        out = []
        for j in cfg["jobs"]:
            tag = j["id"]
            root = data / ("cnn" if j["task"] == "cnn" else "matrix") / tag
            t = times(read(root, "held_time"), rt["rounds"])
            for r in read(root, "held"):
                if r["site"] != "all":
                    continue
                a = r["policy"]
                out.append(
                    [
                        f"[{tag}]({root.relative_to(folder)}/held.csv)",
                        a,
                        r["raw_bad"],
                        r["bad"],
                        r["retry"],
                        f"{float(r['upper']):.3g}",
                        f"{np.median(t[a])/1000:.3f}",
                    ]
                )
        table(
            lines,
            ["案例", "策略", "直接交付错误", "最终错误", "复算", "条件风险上界", "中位 μs"],
            out,
        )
    if "orbit" in stages:
        lines += [
            "## RQ4　冻结轨道日程",
            "",
            "用校准代价和风险选择候选，在留出输入回放每时隙一次。选档依据为代理速率，不能当作实测在轨失效率。"
            "节时为相同轮次相对原候选自适应的配对中位数。共享日程只测一次。负数表示变慢。"
            "其余预算和强度仅计算预测及留出风险。",
        ]
        out = []
        for j in cfg["jobs"]:
            tag = j["id"]
            root = data / "orbit"
            rows = read(root, tag)
            timed = [
                r
                for r in rows
                if float(r["cap"]) == cfg["orbit"]["measured_cap"] and float(r["scale"]) == 1
            ]
            t = (
                times(read(root, tag + "_time"), rt["rounds"])
                if (root / (tag + "_time.csv")).exists()
                else {}
            )
            for r in timed:
                if r["menu"] != "joint":
                    continue
                base = next(
                    (
                        b
                        for b in timed
                        if b["menu"] == "original"
                        and b["trace"] == r["trace"]
                        and b["calibration"] == r["calibration"]
                    ),
                    None,
                )
                saved = "—"
                if base and base["measured_as"] and r["measured_as"]:
                    saved = f'{100*np.median(1-t[r["measured_as"]]/t[base["measured_as"]]):.2f}%'
                out.append(
                    [
                        f"[{tag}](data/orbit/{tag}.csv)",
                        r["trace"],
                        r["calibration"],
                        r["mix"] or "不可行",
                        r["infeasible_slots"],
                        r["held_over"] or "—",
                        saved,
                    ]
                )
        table(
            lines, ["案例", "轨迹", "风险依据", "动作分配", "无可行档", "留出上界越限", "节时"], out
        )
    (folder / "report.md").write_text("\n".join(lines) + "\n")
    print(folder / "report.md")
