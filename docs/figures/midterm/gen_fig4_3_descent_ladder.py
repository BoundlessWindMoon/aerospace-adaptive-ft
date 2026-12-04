#!/usr/bin/env python3
"""图4.3 低开销冗余复制的分步优化与全浮点核周期开销分布（1×2 非等宽组合图）。
统一顶会标准：四框细黑边、浅灰网格、Highlight Ours 克制配色、纯学术命名。
"""
import json
import statistics
import matplotlib.pyplot as plt
from paper_plot_style import *

JSON_PATH = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/opt/dmr_generic_per_bench.json"
raw = json.load(open(JSON_PATH))
fp_rows = [r for r in raw if r["fp_base"] > 0]
fp_rows.sort(key=lambda r: r["ratio_vs_base"])
geo_fp31 = statistics.geometric_mean([r["ratio_vs_base"] for r in fp_rows])


BENCH_MAP = {
    "jacobi1d": "jacobi-1d", "jacobi2d": "jacobi-2d",
    "heat3d": "heat-3d", "seidel2d": "seidel-2d", "fdtd2d": "fdtd-2d",
    "floyd_warshall": "floyd-warshall",
}


def short_name(b):
    for p in ("pb_", "parsec_", "dsp_", "axc_"):
        if b.startswith(p):
            b = b[len(p):]
            break
    return BENCH_MAP.get(b, b)


fig, (ax1, ax2) = plt.subplots(
    1, 2, figsize=(7.6, 3.25),
    gridspec_kw=dict(width_ratios=[1.0, 2.45], wspace=0.22)
)

for ax in (ax1, ax2):
    style_axes(ax, grid_axis="y")

# ---- (a) jacobi-1d 分步优化 ----
stages = ["通道内复制", "签名批量化", "联合向量化"]
vals = [6.54, 4.40, 1.65]
cols = ["#B8CDE0", "#6B96BC", "#1F4E79"]
xs1 = [0, 1, 2]
bars1 = ax1.bar(xs1, vals, width=0.52, color=cols, edgecolor="#222222", lw=0.7, zorder=3)

for i, v in enumerate(vals):
    ax1.text(i, v + 0.14, f"{v:.2f}×", ha="center", va="bottom",
             fontsize=8.2, fontweight="bold" if i == 2 else "normal", color="#111827")

# 步间降幅标注
for i, drop in [(0, "−33%"), (1, "−63%")]:
    ax1.annotate("", xy=(i + 0.78, vals[i + 1] + 0.35), xytext=(i + 0.22, vals[i] - 0.15),
                 arrowprops=dict(arrowstyle="->", lw=0.8, color="#4B5563", connectionstyle="arc3,rad=-0.18"),
                 zorder=4)
    ax1.text(i + 0.54, (vals[i] + vals[i + 1]) / 2 + 0.42, drop,
             ha="center", va="center", fontsize=7.2, color="#4B5563")

ax1.axhline(2.00, color="#C0392B", ls="--", lw=0.95, zorder=2)
ax1.text(2.46, 7.30, "双模复制参考 2.00×", ha="right", va="top", fontsize=6.8, color="#C0392B", fontweight="bold", zorder=6)
ax1.axhline(1.00, color="#6B7280", ls=":", lw=0.8, zorder=1)

ax1.set_xticks(xs1)
ax1.set_xticklabels(stages, fontsize=FS_SMALL)
ax1.set_xlim(-0.55, 2.52)
ax1.set_ylim(0, 7.6)
ax1.set_ylabel("周期开销比（×）", fontsize=FS_AXIS)
ax1.set_title("(a) jacobi-1d 分步优化", fontsize=FS_PANEL, fontweight="bold", pad=6, color=C_INK)

# ---- (b) 全浮点核开销分布（n=31）+ 几何平均 ----
HIGHLIGHT = {"gemm", "jacobi-1d", "jacobi-2d", "heat-3d"}
names = [short_name(r["benchmark"]) for r in fp_rows]
ratios = [r["ratio_vs_base"] for r in fp_rows]

n = len(names)
xs2 = list(range(n)) + [n + 1.0]
all_vals = ratios + [geo_fp31]
all_labels = names + ["几何平均"]

bar_cols = []
for nm in names:
    bar_cols.append("#3B73A5" if nm in HIGHLIGHT else "#C7D6E5")
bar_cols.append("#1F4E79")

ax2.bar(xs2, all_vals, width=0.72, color=bar_cols, edgecolor="#222222", lw=0.55, zorder=3)
# 汇总柱前细分隔竖线
ax2.axvline(n + 0.05, color="#9CA3AF", ls=":", lw=0.75, zorder=1)

# 2.00× 理论下界与 1.00× 基线
ax2.axhline(2.00, color="#C0392B", ls="--", lw=1.0, zorder=2)
ax2.text(0.4, 2.04, "双模复制参考 2.00×", ha="left", va="bottom",
         fontsize=7.5, color="#C0392B", fontweight="bold")
ax2.axhline(1.00, color="#6B7280", ls=":", lw=0.8, zorder=1)

# 汇总柱顶加粗数值
ax2.text(n + 1.0, geo_fp31 + 0.04, f"{geo_fp31:.2f}×", ha="center", va="bottom",
         fontsize=8.2, fontweight="bold", color="#1F4E79")

# 关键核标注（零重叠错位）
KEY_POS = {
    "gemm":      (-12, 16),
    "jacobi-1d": (-40, 12),
    "jacobi-2d": (-20, 26),
    "heat-3d":   (-4, 24),
}
for i, (nm, v) in enumerate(zip(names, ratios)):
    if nm in KEY_POS:
        dx, dy = KEY_POS[nm]
        ax2.annotate(f"{nm} {v:.2f}×", xy=(i, v), xytext=(dx, dy),
                     textcoords="offset points", ha="center", va="bottom",
                     fontsize=6.9, color="#1F4E79", fontweight="bold",
                     bbox=dict(boxstyle="square,pad=0.05", facecolor="white", edgecolor="none", alpha=0.85),
                     arrowprops=dict(arrowstyle="-", lw=0.5, color="#6B7280"))

ax2.set_xticks(xs2)
ax2.set_xticklabels(all_labels, rotation=58, ha="right", fontsize=6.4)
# 加粗最后一个“几何平均”标签
ax2.get_xticklabels()[-1].set_fontweight("bold")
ax2.get_xticklabels()[-1].set_color("#1F4E79")
ax2.set_xlim(-0.8, n + 2.0)
ax2.set_ylim(0, 2.48)
ax2.set_ylabel("相对周期开销（×）", fontsize=FS_AXIS)
ax2.set_title("(b) 全浮点负载开销分布", fontsize=FS_PANEL, fontweight="bold", pad=6, color=C_INK)

fig.tight_layout()
save_fig(fig, "fig4_3_descent_ladder")
