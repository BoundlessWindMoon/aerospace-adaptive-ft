#!/usr/bin/env python3
"""图4.4 指令级冗余新增机器码的分类归因：逐内核分解 + 表决占比分布。"""
import csv
from collections import defaultdict
from matplotlib.patches import Patch
from paper_plot_style import *

CSV = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/opt/instr_mix_exact_tmr_bybench.csv"
OH_CSV = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/opt/kernel_overhead_vs_vec_a4_t200_matrix_solid.csv"

exact_oh = {}
for r in csv.DictReader(open(OH_CSV)):
    if r["policy"] == "exact-tmr":
        exact_oh[r["benchmark"].replace("pb_", "")] = float(r["cyc_ratio"])

per = defaultdict(dict)
for r in csv.DictReader(open(CSV)):
    per[r["bench"]][r["category"]] = int(r["added"])

recs = []
for b, d in per.items():
    mov = d.get("data_mov", 0) + d.get("lane", 0)
    t = mov + d.get("arith_fp", 0) + d.get("vote", 0) + d.get("other", 0)
    if t <= 0:
        continue
    recs.append(dict(bench=b, total=t, mov=mov, fp=d.get("arith_fp", 0),
                     vote=d.get("vote", 0), other=d.get("other", 0)))
recs.sort(key=lambda r: -r["total"])
top = recs[:15]

gemm_rec = next((r for r in recs if r["bench"] == "bench_pb_gemm"), None)
if gemm_rec is not None and gemm_rec not in top:
    top = top + [gemm_rec]

agg = dict(bench="合计（46 核）", total=0, mov=0, fp=0, vote=0, other=0)
for b, d in per.items():
    agg["mov"] += d.get("data_mov", 0) + d.get("lane", 0)
    agg["fp"] += d.get("arith_fp", 0)
    agg["vote"] += d.get("vote", 0)
    agg["other"] += d.get("other", 0)
agg["total"] = agg["mov"] + agg["fp"] + agg["vote"] + agg["other"]
assert (agg["total"], agg["vote"]) == (11353, 155), agg
rows = top + [agg]
N = len(rows)


BENCH_MAP = {
    "jacobi1d": "jacobi-1d", "jacobi2d": "jacobi-2d",
    "heat3d": "heat-3d", "seidel2d": "seidel-2d", "fdtd2d": "fdtd-2d",
    "floyd_warshall": "floyd-warshall",
}


def short(b):
    s = b.replace("bench_", "").replace("pb_", "").replace("parsec_", "")
    return BENCH_MAP.get(s, s)


CATS = [
    ("mov",   "数据组装",   C_SAND),
    ("fp",    "冗余算术",   C_BLUE),
    ("vote",  "表决与比较", C_RED),
    ("other", "访存与地址", C_BLUE_M),
]

fig, (ax, ax2) = plt.subplots(
    1, 2, figsize=(7.4, 4.45), gridspec_kw=dict(width_ratios=[2.25, 1.0], wspace=0.40))

# ---- 左：逐内核 100% 归一化堆叠条 ----
style_axes(ax, grid_axis="x")
ypos = list(range(N))[::-1]
for y, r in zip(ypos, rows):
    left = 0.0
    for k, _name, color in CATS:
        frac = 100.0 * r[k] / r["total"]
        bar = ax.barh(y, frac, left=left, height=0.66, zorder=3)
        bar[0].set_facecolor(color)
        bar[0].set_edgecolor(C_SPINE)
        bar[0].set_linewidth(0.55)
        if k == "vote":
            bar[0].set_hatch("//")
            bar[0].set_edgecolor(C_INK)
        left += frac
    is_agg = r is agg
    s = short(r["bench"])
    raw_key = r["bench"].replace("bench_", "").replace("pb_", "").replace("parsec_", "")
    if is_agg:
        label = r["bench"]
        is_bold = True
        lbl_color = C_INK
    elif raw_key in exact_oh:
        label = f"{s} ({exact_oh[raw_key]:.1f}×)"
        is_bold = raw_key in ("gemm", "seidel2d")
        lbl_color = C_BLUE if is_bold else C_TEXT
    else:
        label = s
        is_bold = False
        lbl_color = C_TEXT

    ax.text(-1.8, y, label, ha="right", va="center", fontsize=FS_ANNO,
            color=lbl_color, fontweight="bold" if is_bold else "normal")
    ax.text(101.8, y, f"{r['total']:,}", ha="left", va="center",
            fontsize=FS_SMALL, color=C_MUTED)

ax.axhline(ypos[-1] + 0.5, color=C_BORDER, lw=0.85, zorder=4)
vote_frac = 100.0 * agg["vote"] / agg["total"]
seg_before = 100.0 * (agg["mov"] + agg["fp"]) / agg["total"]
ax.text(seg_before + vote_frac / 2, ypos[-1] - 0.52, f"表决 {vote_frac:.1f}%",
        ha="center", va="top", fontsize=FS_ANNO, color=C_RED, fontweight="bold")

ax.set_xlim(0, 100)
ax.set_ylim(ypos[-1] - 1.35, ypos[0] + 0.85)
ax.set_yticks([])
ax.set_xticks([0, 25, 50, 75, 100])
ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"])
ax.set_xlabel("新增机器码占比", fontsize=FS_AXIS, color=C_INK)
ax.set_title("(a) 逐内核新增机器码构成", fontsize=FS_PANEL, fontweight="bold", pad=22, color=C_INK)
ax.text(101.8, ypos[0] + 0.65, "新增条数", ha="left", va="bottom",
        fontsize=FS_SMALL, color=C_MUTED)
ax.tick_params(left=False)

handles = [Patch(facecolor=c, edgecolor=C_SPINE, lw=0.6, label=n) for _k, n, c in CATS]
handles[2].set_hatch("//")
handles[2].set_edgecolor(C_INK)
ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.50, 1.008),
          ncols=4, frameon=False, fontsize=FS_LEG, handlelength=1.15, handleheight=0.85,
          columnspacing=0.9, borderaxespad=0)

# ---- 右：表决占比逐内核分布 ----
style_axes(ax2, grid_axis="x")
vs_all = sorted((100.0 * r["vote"] / r["total"], short(r["bench"]), r["total"]) for r in recs)
micro = [v for v in vs_all if v[2] < 10]
vs = [v for v in vs_all if v[2] >= 10]
ys = list(range(len(vs)))

ax2.plot([v for v, _, _ in vs], ys, "o", ms=3.8, color=C_BLUE, alpha=0.88, zorder=3)
med = sorted(v for v, _, _ in vs)[len(vs) // 2]
ax2.axvline(med, color=C_RED, ls="--", lw=1.05, zorder=2)
ax2.text(med + 0.35, len(vs) * 0.44, f"中位 {med:.1f}%", ha="left", va="center",
         fontsize=FS_ANNO, color=C_RED, fontweight="bold")
mx_v, mx_n, mx_t = vs[-1]
ax2.annotate(f"最大 {mx_v:.1f}%\n{mx_n}, n={mx_t}", xy=(mx_v, ys[-1]),
             xytext=(3.2, len(vs) * 0.72), ha="left", va="center",
             fontsize=FS_SMALL, color=C_INK, linespacing=1.3,
             arrowprops=dict(arrowstyle="->", color=C_SUB, lw=0.7))
ax2.set_xlim(-0.3, 13.2)
ax2.set_ylim(-1.6, len(vs) + 1.2)
ax2.set_yticks([])
ax2.set_xticks([0, 4, 8, 12])
ax2.set_xticklabels(["0%", "4%", "8%", "12%"])
ax2.set_xlabel("表决与比较占比", fontsize=FS_AXIS, color=C_INK)
ax2.set_title("(b) 表决占比分布", fontsize=FS_PANEL, fontweight="bold", pad=22, color=C_INK)
ax2.tick_params(left=False)

save_fig(fig, "fig4_4_instr_mix_attribution")
