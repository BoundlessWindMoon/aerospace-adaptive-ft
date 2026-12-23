#!/usr/bin/env python3
"""Rebuild the chapter's figures, data tables and editable Word draft from verified archives."""
import argparse
import csv
import re
import sys
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/chapter5"
RESULTS = ROOT / "results"
MAIN = RESULTS / "thesis/data"
CROSS = RESULTS / "thesis-cross/data/matrix"
CASES = ("matrix24_2mm", "matrix24_3mm", "positive16_2mm", "positive16_3mm",
         "signs16_2mm", "signs16_3mm", "original_cnn", "select_cnn")
LABELS = ("2MM 均匀", "3MM 均匀", "2MM 正值", "3MM 正值",
          "2MM 近抵消", "3MM 近抵消", "CNN 分支", "CNN 选择")
INK, BLUE, RED, TEAL, GRAY = "#183247", "#35659e", "#bf5527", "#007967", "#657782"


def read(path):
    with path.open(encoding="utf-8") as src:
        return list(csv.DictReader(src))


def one(rows, **keys):
    matches = [r for r in rows if all(r[k] == v for k, v in keys.items())]
    if len(matches) != 1:
        raise ValueError(f"Expected 1 record for {keys}, got {len(matches)}")
    return matches[0]


def ratio(path, candidate, reference):
    t = defaultdict(dict)
    for r in read(path / "held_time.csv"):
        t[r["policy"]][r["round"]] = int(r["elapsed_ns"]) / int(r["length"])
    a, b = t[candidate], t[reference]
    if len(a) != 15 or a.keys() != b.keys():
        raise ValueError(f"Incomplete paired rounds in {path}")
    return median(a[i] / b[i] for i in a)


def tradeoff():
    styles = [
        ("native", "原生", "o", GRAY),
        ("dmr", "通用 DMR", "v", BLUE),
        ("local", "局部组合", "s", "#936496"),
        ("repeat", "整链双算", "D", RED),
        ("proposed", "本文组合", "P", TEAL),
    ]
    fig, axes = plt.subplots(4, 2, figsize=(7.2, 6.28), sharex=True, sharey=True)
    fig.subplots_adjust(left=.124, right=.985, bottom=.108, top=.914, wspace=.09, hspace=.45)
    for ax, case, label in zip(axes.flat, CASES, LABELS):
        cnn = case.endswith("cnn")
        path = MAIN / ("cnn" if cnn else "matrix") / case
        rows = read(path / "held.csv")
        for name, _, mark, col in styles:
            policy = ("task" if cnn else "hybrid") if name == "proposed" else name
            row = one(rows, policy=policy, site="all")
            x = ratio(path, policy, "native")
            y = float(row["upper"]) * 100
            ax.scatter(x, y, marker=mark, s=60 if mark == "P" else 42, color=col,
                       linewidths=.5, edgecolors="white", zorder=3)
        ax.set_title(label, fontsize=11, loc="left", pad=3)
        ax.set_yscale("log")
        ax.set(ylim=(.012, 60), xlim=(.86, 2.53))
        ax.set_yticks([.03, 1, 30], ["0.03", "1", "30"])
        ax.set_xticks([1, 1.5, 2, 2.5])
        ax.minorticks_off()
        ax.grid(which="major")
    fig.text(.012, .51, "条件错误率上界（%，对数刻度）", rotation=90, va="center")
    fig.text(.55, .022, "无故障耗时 / 原生耗时", ha="center")
    handles = [Line2D([], [], ls="", marker=m, color=c, ms=7, label=l) for _, l, m, c in styles]
    fig.legend(handles=handles, loc="upper center", ncol=5, columnspacing=1.25, handletextpad=.2)
    return fig


def by_site():
    data = read(MAIN / "cnn/original_cnn/held.csv")
    sites = ("patch", "conv", "relu", "logit")
    policies = ("native", "abft", "local", "gen", "hybrid", "projected", "task")
    labels = ["原生", "局部\nABFT", "局部\n组合", "生成\n校验", "生成＋\n剩余冗余", "固定阈值\n＋末端", "类别判定\n＋末端"]
    counts = np.array([[int(one(data, site=s, policy=a)["bad"]) for a in policies] for s in sites])
    totals = counts.sum(axis=0)
    if any(t != int(one(data, site="all", policy=a)["bad"]) for t, a in zip(totals, policies)):
        raise ValueError("Per-site counts do not match the totals")
    fig, ax = plt.subplots(figsize=(7.2, 3.55))
    fig.subplots_adjust(left=.226, right=.994, bottom=.14, top=.795)
    ax.set(xlim=(-.5, 6.5), ylim=(4.45, -.5))
    for i, row in enumerate(counts):
        for j, value in enumerate(row):
            col = "#eef4f5" if not value else ("#ffebcf" if value <= 5 else ("#9ccbc9" if value < 150 else "#20646e"))
            ax.add_patch(plt.Rectangle((j-.485, i-.48), .97, .96, color=col, lw=0))
            ax.text(j, i, str(value), ha="center", va="center", fontsize=12,
                    color="white" if value >= 150 else RED if 0 < value <= 5 else INK)
    for j, v in enumerate(totals):
        ax.text(j, 4, str(v), color=INK, fontsize=12, weight="bold", ha="center", va="center")
    ax.set_xticks(range(len(labels)), labels, fontsize=10.4)
    ax.xaxis.tick_top()
    names = ["展开输入", "卷积结果", "ReLU 判定", "末端分数"]
    ns = [int(one(data, site=s, policy="native")["n"]) for s in sites]
    ax.set_yticks(range(5), [f"{l}  ({n:,})" for l, n in zip(names, ns)] + ["合计  (32,768)"])
    ax.tick_params(length=0, pad=6)
    ax.spines[:].set_visible(False)
    fig.text(.5, .035, "括号内为注错数，格内为最终错类次数。浅橙色标出剩余的 5 次错误。", ha="center", fontsize=10)
    return fig


def by_schedule(orbit):
    fig, axes = plt.subplots(1, 4, figsize=(7.2, 4.65), sharey=True)
    fig.subplots_adjust(left=.17, right=.987, bottom=.23, top=.86, wspace=.12)
    for ax, (trace, mode) in zip(axes, [(tr, mo) for tr in ("sampex", "alsat1")
                                        for mo in ("pooled", "worst_site")]):
        for i, case in enumerate(CASES):
            row = one(orbit, case=case, trace=trace, calibration=mode, base="original")
            x, y = [float(row[f"{p}_saved_pct"]) for p in ("first", "second")]
            if i % 2 == 0:
                ax.axhspan(i-.5, i+.5, color="#eff4f7", zorder=0)
            ax.plot([x, y], [i-.1, i+.1], color=GRAY, lw=1.15, zorder=2)
            ax.plot(x, i-.1, marker="o", ms=5.7, mec="white", mew=.45, color=TEAL, zorder=3)
            ax.plot(y, i+.1, marker="D", ms=5.1, mec="white", mew=.45, color=RED, zorder=3)
        ax.set(ylim=(7.5, -.5), xlim=(-4.2, 17.3))
        ax.set_title(("SAMPEX" if trace == "sampex" else "ALSAT-1") +
                     ("\n混合" if mode == "pooled" else "\n最差位置"), fontsize=10.5)
        ax.axvline(0, color=INK, lw=.9)
        ax.set_xticks([0, 5, 10, 15])
        ax.grid(axis="x")
        ax.set_yticks(range(8), LABELS)
        ax.tick_params(axis="y", length=0)
    fig.text(.57, .1, "完整候选相对原自适应候选的节时（%）", ha="center")
    fig.legend(handles=[Line2D([], [], ls="", marker=m, color=c, ms=6, label=l)
                        for m, c, l in [("o", TEAL, "逻辑核 0"), ("D", RED, "逻辑核 52")]],
               loc="lower center", ncol=2, handletextpad=.25)
    return fig


def by_size():
    rows = read(MAIN / "numeric/cost.csv")
    plans = read(MAIN / "numeric/plans.csv")
    sizes = sorted({int(r["n"]) for r in rows})
    modes = [(False, BLUE, "o", "可合并（12 项）"), (True, TEAL, "^", "逐元素（4 项）")]
    bins = defaultdict(list)
    for r in rows:
        plan = one(plans, **{key: r[key] for key in ("kernel", "source", "output")})
        if not plan["policy"]:
            raise ValueError("Timing a rejected contract")
        bins[int(r["n"]), plan["policy"] == "per_element"].append(float(r["vs_duplicate"]))
    print("Grouped and per-element median ratios:",
          [round(median(v for n in sizes for v in bins[n, each]), 5) for each in (False, True)])
    fig, ax = plt.subplots(figsize=(7.2, 4.3))
    fig.subplots_adjust(left=.132, right=.973, bottom=.234, top=.972)
    for i, n in enumerate(sizes):
        for each, col, mark, _ in modes:
            values = sorted(bins[n, each])
            if len(values) != (4 if each else 12):
                raise ValueError(f"Incomplete contracts at {n}")
            # Offsets separate the two groups and keep ties visible.
            xs = np.linspace(.16, .34, 4) if each else np.linspace(-.36, .045, 12)
            ax.scatter(i + xs, values, facecolors=col if each else "white", marker=mark,
                       edgecolors=col, linewidths=1, s=24, zorder=2)
        m = median(bins[n, True] + bins[n, False])
        ax.hlines(m, i-.39, i+.39, colors=RED, lw=1.7, zorder=3)
        ax.text(i, .412, f"{m:.3f}", ha="center", color=RED, fontsize=10)
    ax.set(ylim=(.38, 1.04), xlim=(-.5, 4.5))
    ax.set_xticks(range(len(sizes)), sizes)
    ax.set_yticks([.5, .6, .7, .8, .9, 1])
    ax.grid(axis="y")
    ax.axhline(1, ls="--", color=INK, lw=1)
    ax.set_ylabel("生成保护耗时 / 双算耗时")
    ax.set_xlabel("计时尺寸 n")
    handles = [Line2D([], [], ls="", marker=m, mec=c, mfc=c if e else "white", label=l)
               for e, c, m, l in modes]
    handles.extend([Line2D([], [], lw=2, color=RED, label="总体中位数"),
                    Line2D([], [], ls="--", color=INK, lw=1, label="与双算等时")])
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=10,
               columnspacing=.8, handletextpad=.4)
    return fig


def chain_tables():
    source = RESULTS / "thesis-chain"
    counts = read(source / "summary.csv")
    perf = read(source / "cost.csv")
    replica = read(RESULTS / "thesis-chain-replica/cost.csv")
    faults = [["案例", "策略", "共同位置", "无害告警", "版本内", "恢复中"]]
    costs = [["案例", "策略", "正常 0 / 52", "恢复中位 / P95", "代码", "额外空间"]]
    for i in (0, 1, 6, 7):
        case = CASES[i]
        label = ("2MM", "3MM", "分支", "选择")[(0, 1, 6, 7).index(i)]
        candidates = [("local", "局部")]
        if i < 2:
            candidates.append(("hybrid", "混合"))
        else:
            candidates += [("legacy", "原分类"), ("task", "类别")]
        for policy, name in candidates + [("repeat", "双算")]:
            key = dict(case=case, policy=policy)
            modes = [one(counts, **key, mode=m) for m in ("shared", "version", "recovery")]
            if [int(r["n"]) for r in modes] != [6000, 6000, 768]:
                raise ValueError("Revisit the chapter's injection counts")
            shared, version, recovery = (r["bad"] + " / " + r["due"] for r in modes)
            faults.append([label, name, shared, modes[0]["benign_alarm"], version, recovery])
            normal, forced = [one(perf, **key, force=f) for f in ("0","1")]
            other = one(replica, **key, force="0")
            us = lambda r, k="median_ns": f"{float(r[k])/1000:.2f}"
            costs.append([label, name, us(normal) + " / " + us(other),
                          us(forced) + " / " + us(forced, "p95_ns"),
                          f"{int(normal['text'])/1024:.2f}", f"{int(normal['extra_vs_native'])/1024:.2f}"])
    return faults, costs


def validation_tables():
    sys.path.insert(0, str(ROOT / "tools/validation"))
    from review import summarize
    result = summarize(RESULTS / "validation")
    if not result["design_match"] or not result["binary_match"]:
        raise ValueError("Unexpected revision for chapter tables")
    arms = [["程序", "局部校验", "保留位置", "均匀超差", "居中超差", "耗时比"]]
    for key, title, sites in [("bench_pb_3mm", "3MM", "E F G"), ("fork_flat", "四乘积", "T E F Y")]:
        r = result["column"][key]
        for arm, label, kept in [("full", "全保留", sites), ("selective", "按需保留", r["keep"]),
                                 ("blind", "全删除", "无")]:
            if arm == "selective":
                kept = " ".join(s for s in sites.split() if s in kept.split())
            arms.append([title, label, kept, f'{r[arm+"_uniform"]:,} / {r["uniform"]:,}',
                         f'{r[arm+"_centered"]:,} / {r["centered"]:,}', f"{r[arm]:.3f}"])
    cohorts = [["样本组", "分析通过", "接入原系统", "逐位事件", "原生超差", "保护超差"]]
    for group, label in [("formula", "算式写法"), ("external", "外部函数"), ("previous", "原扫描余集")]:
        c = result["cohorts"][group]
        values = ([str(c["adaptive"]), f'{c["trials"]:,}', f'{c["raw_bad"]:,}', str(c["bad"])]
                  if group != "previous" else ["—"] * 4)
        cohorts.append([label, f'{c["analyzed"]} / {c["n"]}', *values])
    return arms, cohorts


def tables(orbit):
    cov = read(MAIN / "structure/coverage.csv")
    plans = read(MAIN / "numeric/plans.csv")
    names = {"one": "单组", "by_i": "按行", "by_j": "按列", "both": "行列联合",
             "per_element": "逐元素", "": "拒绝"}
    reasons = {"unresolved inter-statement recurrence": "跨语句递推",
               "not a rectangular full domain": "非矩形域"}
    scope = [["证据层次", "观察对象", "主要指标"],
             ["程序分析", f"{len(cov)} 个 PolyBench 程序", "访问提取与符号分析覆盖"],
             ["生成保护", f"{len(set(r['kernel'] for r in plans))} 个程序，{len(plans)} 个任务声明", "生成结果、超限放行与代价"],
             ["整链交付", "两条矩阵链和一条分类链", "最终错误率上界与耗时比"],
             ["动态指令", "四个配置，三类指令", "错误交付、中断与时空开销"],
             ["应用补充", "一个训练光谱模型", "类别变化与整链重跑次数"],
             ["自适应选档", "8 个案例，2 条轨迹，2 种口径", "可行性与配对节时"]]
    grouping = [["程序", "故障源 → 交付", "校验分组或拒绝原因"]]
    for kernel in dict.fromkeys(r["kernel"] for r in plans):
        group = [r for r in plans if r["kernel"] == kernel]
        tasks = "，".join(r["source"] + "→" + r["output"] for r in group)
        def describe(r):
            if r["reason"]:
                return reasons[r["reason"]]
            if r["policy"] == "by_i" and r["output"] in ("qs", "xy"):
                return "按向量"
            return names[r["policy"]]
        desc = "，".join(describe(r) for r in group)
        grouping.append([kernel.upper() if kernel != "jacobi2d" else "Jacobi2D", tasks, desc])

    savings = [["对照候选", "核 0 节时", "核 52 节时", "均快", "均平", "均慢", "反转"]]
    for base, label in [("fixed", "固定一档"), ("binary", "原生与双算"), ("original", "原自适应"),
                        ("numeric", "加入生成组合"), ("projection", "再加末端复核")]:
        sub = [r for r in orbit if r["base"] == base]
        if len(sub) != 32 or any(int(r[k]) for r in sub for k in ("first_held_over", "second_held_over")):
            raise ValueError(f"Review schedule comparison for {base}")
        a, b = np.array([[float(r[k]) for k in ("first_saved_pct", "second_saved_pct")] for r in sub]).T
        signs = [sum((a > 0) & (b > 0)), sum((a == 0) & (b == 0)), sum((a < 0) & (b < 0)), sum(a*b < 0)]
        if sum(signs) != 32:
            raise ValueError("One-sided ties need their own column")
        savings.append([label, f"{median(a):.2f}%", f"{median(b):.2f}%", *map(str, signs)])

    cross = [["输入分布", "容差", "无故障重算", "无害重算 / 合格事件", "节时"]]
    events = {}
    overlaps = {"positive_e3_3mm": "positive16_3mm", "alternating_e4_3mm": "signs16_3mm"}
    for dist, label in [("uniform", "均匀"), ("positive", "正值"), ("alternating", "近抵消")]:
        for e, tol in [(2, "1%"), (3, "0.1%"), (4, "0.01%")]:
            case = CROSS / f"{dist}_e{e}_3mm"
            clean = one(read(case / "clean.csv"), policy="hybrid")
            held = one(read(case / "held.csv"), policy="hybrid", site="all")
            for split in ("cal", "held"):
                with np.load(case / f"{split}.npz") as f:
                    seq = f["events"]
                    if not np.array_equal(seq, events.setdefault(split, seq)):
                        raise ValueError(f"Event mismatch for {case} on {split}")
                    if case.name in overlaps:
                        path = MAIN / "matrix" / overlaps[case.name] / f"{split}.npz"
                        with np.load(path) as original:
                            indices = [original["actions"].tolist().index(a) for a in f["actions"]]
                            if (not np.array_equal(seq, original["events"]) or
                                    not np.array_equal(f["fields"], original["fields"]) or
                                    not np.array_equal(f["stats"], original["stats"][indices])):
                                raise ValueError(f"Overlapping cases disagree in {case} and {path}")
            if int(held["bad"]) or int(clean["wrong"]) or int(clean["clean_calls"]) != 81:
                raise ValueError(f"Review delivery conclusions for {case}")
            passed = int(held["n"]) - int(held["raw_bad"])
            cross.append([label, tol, f"{clean['repeat_calls']} / 81",
                          f"{int(held['harmless_retry']):,} / {passed:,}",
                          f"{100*(1-ratio(case,'hybrid','repeat')):.2f}%"])
    return scope, grouping, *chain_tables(), savings, cross, *validation_tables()


def fill_tables(prose, data):
    for i, table in enumerate(data, 1):
        lines = ["| " + " | ".join(row) + " |" for row in table]
        lines.insert(1, "|" + "---|" * len(table[0]))
        tag = f"<!-- table {i} -->"
        pattern = f"{tag}.*?<!-- end -->"
        prose, count = re.subn(pattern, tag + "\n\n" + "\n".join(lines) + "\n\n<!-- end -->",
                               prose, flags=re.S)
        if count != 1:
            raise ValueError(f"Missing table marker {tag}")
    return prose


def word(prose, graphics):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    doc.core_properties.title = "第5章　实验与分析"
    doc.core_properties.author = ""
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(3.17)
    s.top_margin = s.bottom_margin = Cm(2.54)
    s.header_distance, s.footer_distance = Cm(1.45), Cm(1.55)

    def font(p, text, size=12, bold=False, color="111111"):
        r = p.add_run(text)
        r.bold = bold
        r.font.size = Pt(size)
        r.font.name = "Times New Roman"
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体" if bold else "宋体")
        r.font.color.rgb = RGBColor.from_string(color)
        return r

    def style(p, align=Align.CENTER, spacing=18, before=0, after=0):
        p.alignment = align
        fmt = p.paragraph_format
        fmt.space_after, fmt.space_before = Pt(after), Pt(before)
        fmt.line_spacing = Pt(spacing)
        fmt.widow_control = True

    h, f = s.header.paragraphs[0], s.footer.paragraphs[0]
    style(h)
    font(h, "自适应容错　　实验与分析", 9, color="53616D")
    style(f)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    f._p.append(field)
    widths = [[3, 6, 5.6], [3, 5.3, 6.3], [1.9, 2, 2.8, 2.6, 2.65, 2.65],
              [1.65, 1.85, 3.35, 3.45, 1.9, 2.4], [3.5, 2.25, 2.25, 1.65, 1.65, 1.65, 1.65],
              [2.25, 1.8, 3, 5.45, 2.1], [1.75, 2.15, 2.1, 3.45, 3.45, 1.7],
              [2.65, 2.25, 2.55, 2.45, 2.35, 2.35]]
    idx = 0
    for page, part in enumerate(prose.split("<!-- page -->")):
        start = True
        for block in part.strip().split("\n\n"):
            b = block.strip()
            if not b or b.startswith("<!--"):
                continue
            if b.startswith("|"):
                values = [[v.strip() for v in line.strip("|").split("|")]
                          for j, line in enumerate(b.splitlines()) if j != 1]
                t = doc.add_table(rows=0, cols=len(values[0]))
                t.alignment = WD_TABLE_ALIGNMENT.CENTER
                t.autofit = False
                for c, w in zip(t.columns, widths[idx]):
                    c.width = Cm(w)
                for i, row in enumerate(values):
                    cells = t.add_row().cells
                    for c, v, w in zip(cells, row, widths[idx]):
                        c.width = Cm(w)
                        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                        p = c.paragraphs[0]
                        style(p, spacing=15 if idx in (2, 3) else 17, before=2, after=2)
                        font(p, v, 10 if idx >= 2 else 10.5, i == 0)
                        if i in (0, len(values)-1):
                            edges = OxmlElement("w:tcBorders")
                            for edge in (["top", "bottom"] if not i else ["bottom"]):
                                item = OxmlElement("w:" + edge)
                                item.set(qn("w:val"), "single")
                                item.set(qn("w:sz"), "6" if not i and edge == "bottom" else "10")
                                edges.append(item)
                            c._tc.get_or_add_tcPr().append(edges)
                idx += 1
                continue
            if b.startswith("#"):
                title, line = b.split(" ", 1)
                level = len(title)
                p = doc.add_paragraph(style=f"Heading {level}")
                style(p, Align.CENTER if level == 1 else Align.LEFT, 24, 0 if start else 6, 6)
                font(p, line, [15, 14, 12][level-1], True)
            elif b.startswith("!["):
                caption, name = re.fullmatch(r"!\[(.+?)\]\((.+?)\)", b).groups()
                p = doc.add_paragraph()
                p.alignment = Align.CENTER
                p.paragraph_format.space_before = Pt(6)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.keep_with_next = True
                p.add_run().add_picture(BytesIO(graphics[name]), width=Cm(14.52))
                cap = doc.add_paragraph()
                style(cap, after=6)
                font(cap, caption, 10.5)
            elif b.startswith("表5-"):
                p = doc.add_paragraph()
                style(p, before=5, after=3)
                p.paragraph_format.keep_with_next = True
                font(p, b, 10.5)
            else:
                p = doc.add_paragraph()
                style(p, Align.JUSTIFY, 20, before=4, after=2)
                p.paragraph_format.first_line_indent = Pt(24)
                font(p, b)
            if start:
                p.paragraph_format.page_break_before = bool(page)
                start = False
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the artifacts without writing")
    args = parser.parse_args()
    plt.rcParams.update({"font.family": "WenQuanYi Micro Hei", "font.size": 11,
                         "legend.frameon": False, "xtick.labelsize": 10, "ytick.labelsize": 10,
                         "axes.spines.right": False, "axes.spines.top": False,
                         "axes.edgecolor": "#a6b5bf", "axes.axisbelow": True, "axes.labelcolor": INK,
                         "grid.color": "#dce3e9", "grid.linewidth": .65, "text.color": INK,
                         "xtick.color": INK, "ytick.color": INK, "axes.unicode_minus": False})
    orbit = [r for r in read(RESULTS / "thesis_comparison.csv")
             if r["measurement"] == "orbit" and r["candidate"] == "joint"]
    prose = fill_tables((OUT / "chapter5.md").read_text(encoding="utf-8"), tables(orbit))
    files = {}
    for i, make in enumerate((tradeoff, by_site, lambda: by_schedule(orbit), by_size), 1):
        fig = make()
        buf = BytesIO()
        fig.savefig(buf, dpi=240, facecolor="white")
        plt.close(fig)
        files[f"fig5-{i}.png"] = buf.getvalue()
    files["chapter5.docx"] = word(prose, files)
    files["chapter5.md"] = prose.encode("utf-8")
    for name, content in files.items():
        path = OUT / name
        if not args.check:
            path.write_bytes(content)
        elif name.endswith(".docx"):
            with ZipFile(path) as old, ZipFile(BytesIO(content)) as new:
                if set(old.namelist()) != set(new.namelist()) or any(
                        old.read(n) != new.read(n) for n in new.namelist() if n != "docProps/core.xml"):
                    raise ValueError("Rebuild Word document from chapter5.md")
        elif path.read_bytes() != content:
            raise ValueError(f"Rebuild {name}")
    print("Verified" if args.check else "Wrote", *files)


if __name__ == "__main__":
    main()
