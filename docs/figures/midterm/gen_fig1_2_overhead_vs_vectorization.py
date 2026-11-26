#!/usr/bin/env python3
"""图1.2 三种指令级冗余配置的周期开销与内核平均向量宽度的关系（n=9）。
统一顶会标准：纯学术中文术语（零代码标识符），四框细黑边，高对比色+双编码，清晰留白。
"""
import csv
import math
import statistics
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from paper_plot_style import *

OPT = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/opt"
all_rows = list(csv.DictReader(open(f"{OPT}/kernel_overhead_vs_vec_a4_t200_matrix_solid.csv")))


def spearman_tie(x, y):
    def rank_avg(v):
        s = sorted((val, i) for i, val in enumerate(v))
        r = [0.0] * len(v)
        i = 0
        while i < len(s):
            j = i
            while j + 1 < len(s) and s[j + 1][0] == s[i][0]:
                j += 1
            avg = (i + j) / 2.0
            for k in range(i, j + 1):
                r[s[k][1]] = avg
            i = j + 1
        return r
    rx, ry = rank_avg(x), rank_avg(y)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / (
        sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)
    ) ** 0.5


# 纯学术命名（无代码标识符）
SERIES_CFG = [
    ("exact-tmr", "标量三模冗余",   C_BLUE,  "o", 40, "-"),
    ("opt_base",  "通用双模冗余",   C_RED,   "s", 34, "--"),
    ("simd_tmr",  "向量通道三模",   C_GREEN, "^", 38, ":"),
]

fig, ax = plt.subplots(figsize=(5.8, 3.6))
style_axes(ax, grid_axis="both")

for pol, label, color, mk, sz, ls in SERIES_CFG:
    sub = [r for r in all_rows if r["policy"] == pol]
    xs = [float(r["mean_vec_width"]) for r in sub]
    ys = [float(r["cyc_ratio"]) for r in sub]
    rho = spearman_tie(xs, ys)
    geo = statistics.geometric_mean(ys)

    lny = [math.log(v) for v in ys]
    mx, ml = statistics.mean(xs), statistics.mean(lny)
    slope = sum((a - mx) * (b - ml) for a, b in zip(xs, lny)) / sum((a - mx) ** 2 for a in xs)
    inter = ml - slope * mx
    tx = [0.98, 1.52]
    ty = [math.exp(inter + slope * t) for t in tx]
    ax.plot(tx, ty, color=color, ls=ls, lw=1.15, alpha=0.65, zorder=2)

    ax.scatter(
        xs, ys, s=sz, marker=mk, facecolor=color, edgecolor="white",
        linewidth=0.6, zorder=4,
        label=f"{label}（ρ = {rho:.2f}，均值 {geo:.1f}×）"
    )

exact_rows = [r for r in all_rows if r["policy"] == "exact-tmr"]
ANN = {
    "pb_gemm":       ("gemm (32.5×)",    (-6, 5),   "right", "bottom"),
    "pb_heat3d":     ("heat-3d (20.8×)", (-6, 5),   "right", "bottom"),
    "pb_jacobi2d":   ("jacobi-2d",       (-6, -8),  "right", "top"),
    "pb_covariance": ("covariance",      (7, 5),    "left",  "bottom"),
    "pb_2mm":        ("2mm",             (7, -4),   "left",  "top"),
    "pb_cholesky":   ("3mm, cholesky",   (7, 3),    "left",  "bottom"),
    "pb_lu":         ("lu",              (7, 0),    "left",  "center"),
    "pb_seidel2d":   ("seidel-2d (3.0×)", (7, -2),  "left",  "center"),
}
for r in exact_rows:
    b = r["benchmark"]
    if b == "pb_3mm":
        continue
    xi, yi = float(r["mean_vec_width"]), float(r["cyc_ratio"])
    txt, (dx, dy), ha, va = ANN[b]
    weight = "bold" if b in ("pb_gemm", "pb_seidel2d") else "normal"
    ax.annotate(
        txt, (xi, yi), xytext=(dx, dy), textcoords="offset points",
        ha=ha, va=va, fontsize=7.5, fontweight=weight, color="#1F2937",
        arrowprops=dict(arrowstyle="-", lw=0.45, color="#9CA3AF") if abs(dx) > 6 or abs(dy) > 6 else None,
        zorder=5
    )

ax.axhline(3.17, color="#555555", ls="-.", lw=0.85, zorder=1)
ax.text(1.535, 3.28, "进程级软件三模 3.17× [2]", ha="right", va="bottom", fontsize=7.2, color="#444444")

ax.axhline(1.41, color="#888888", ls=":", lw=0.85, zorder=1)
ax.text(1.535, 1.45, "SWIFT 1.41× [1]", ha="right", va="bottom", fontsize=7.2, color="#666666")

ax.set_yscale("log")
ax.set_ylim(1.15, 72)
ax.set_yticks([1, 2, 5, 10, 20, 50])
ax.set_yticklabels(["1", "2", "5", "10", "20", "50"])
ax.yaxis.set_minor_locator(mticker.LogLocator(base=10.0, subs=range(2, 10)))
ax.yaxis.set_minor_formatter(mticker.NullFormatter())
ax.tick_params(axis="y", which="minor", length=2.0, width=0.55, color=C_SPINE)

ax.set_xlim(0.95, 1.56)
ax.set_xticks([1.0, 1.1, 1.2, 1.3, 1.4, 1.5])
ax.set_xlabel("内核平均向量宽度", fontsize=FS_AXIS)
ax.set_ylabel("周期开销比（×）", fontsize=FS_AXIS)

ax.legend(
    loc="upper left", frameon=True, facecolor="white", edgecolor="#D1D5DB",
    framealpha=0.96, fontsize=FS_LEG, borderpad=0.45, handletextpad=0.35, labelspacing=0.3
)

fig.tight_layout()
save_fig(fig, "fig1_2_overhead_vs_vectorization")
