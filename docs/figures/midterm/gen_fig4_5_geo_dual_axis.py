#!/usr/bin/env python3
"""图4.5 地球同步轨道上保护档位随辐射日程的自动切换（双轴 + 右侧降档窗口放大）。"""
import csv
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from paper_plot_style import *

CSV = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/opt/capstone_trace_geo_flare_serial.csv"
rows = list(csv.DictReader(open(CSV)))
t = [float(r["t_s"]) / 3600.0 for r in rows]
lam = [float(r["lambda_fps"]) for r in rows]
oa = [float(r["overhead_adaptive"]) for r in rows]
oh = [float(r["overhead_always_high"]) for r in rows]

fig = plt.figure(figsize=(7.4, 3.35))
ax1 = fig.add_axes([0.09, 0.16, 0.51, 0.75])
ax2 = ax1.twinx()

style_axes(ax1, grid_axis="x")
for sp in ("top", "right", "bottom", "left"):
    ax2.spines[sp].set_visible(True)
    ax2.spines[sp].set_linewidth(0.75)
    ax2.spines[sp].set_color(C_SPINE)

# 耀斑增强期阴影
lam_gm = (max(lam) * min(lam)) ** 0.5
flare_t = [ti for ti, l in zip(t, lam) if l > lam_gm]
ax1.axvspan(flare_t[0], flare_t[-1], color=C_BG_S, alpha=0.80, lw=0, zorder=0)

# 升/降档时刻竖虚线
t_up = next(ti for ti, o in zip(t, oa) if o > 1.0)
t_dn = next(ti for ti, o in zip(t, oa) if ti > t_up and o <= 1.0)
for ts in (t_up, t_dn):
    ax1.axvline(ts, color=C_MUTED, ls=(0, (4, 2)), lw=0.85, zorder=2)

# 左轴：故障率 λ(t)（中性黑轴 + 图例区分曲线）
ax1.semilogy(t, lam, color=C_RED, lw=1.65, ls="-", zorder=3, label="故障率 λ(t)（左轴）")
ax1.set_xlabel("任务时间（小时）", fontsize=FS_AXIS, color=C_INK)
ax1.set_ylabel("故障率 λ(t)（次/秒）", fontsize=FS_AXIS, color=C_INK)
ax1.tick_params(axis="y", labelsize=FS_TICK, labelcolor=C_INK, colors=C_SPINE, width=0.75, length=3.0)
ax1.set_xlim(t[0], t[-1])
ax1.set_ylim(1e-7, 3.5e-2)
ax1.set_xticks(range(0, int(t[-1]) + 1, 12))
ax1.set_title("(a) 地球同步轨道全周期切换过程", fontsize=FS_PANEL, fontweight="bold", pad=6, color=C_INK)

# 右轴：自适应保护开销（阶梯）与静态高档参考线
ax2.step(t, oa, where="post", color=C_BLUE, lw=1.75, zorder=4, label="保护开销比（右轴）")
ax2.axhline(oh[0], color=C_MUTED, ls="--", lw=0.95, zorder=1)
ax2.set_ylabel("保护开销比（×）", fontsize=FS_AXIS, color=C_INK)
ax2.tick_params(axis="y", labelsize=FS_TICK, labelcolor=C_INK, colors=C_SPINE, width=0.75, length=3.0)
ax2.set_ylim(0.76, 1.86)
ax2.set_yticks([1.0, 1.2, 1.4, 1.6, 1.8])

# 简洁直接标注
ax1.text(0.5 * (flare_t[0] + flare_t[-1]), 0.94, "耀斑增强期",
         transform=ax1.get_xaxis_transform(), ha="center", va="top",
         fontsize=FS_ANNO, fontweight="bold", color=C_SUB)
ax1.text(t_up + 0.6, 0.04, "升档", transform=ax1.get_xaxis_transform(),
         ha="left", va="bottom", fontsize=FS_ANNO, color=C_SUB)
ax1.text(t_dn + 0.6, 0.04, "降档", transform=ax1.get_xaxis_transform(),
         ha="left", va="bottom", fontsize=FS_ANNO, color=C_SUB)
ax1.text(2.5, 2.2e-7, "GEO 背景辐射", ha="left", va="bottom",
         fontsize=FS_ANNO, color=C_RED)
ax2.text(2.5, 1.03, "自适应低档 1.00×", ha="left", va="bottom",
         fontsize=FS_ANNO, fontweight="bold", color=C_BLUE)
ax2.text(2.0, oh[0] + 0.025, f"静态全程高档 {oh[0]:.2f}×",
         ha="left", va="bottom", fontsize=FS_ANNO, color=C_SUB)

x_gap = 66.5
ax2.annotate("", xy=(x_gap, oh[0]), xytext=(x_gap, 1.0),
             arrowprops=dict(arrowstyle="<->", color=C_SUB, lw=0.85))
save_pct = (1.0 - 1.0 / oh[0]) * 100.0
ax2.text(x_gap - 1.5, 0.5 * (1.0 + oh[0]), f"静默期 −{save_pct:.0f}%",
         ha="right", va="center", fontsize=FS_ANNO, fontweight="bold", color=C_SUB)

# 图例置于主图右下角（位于 1.00× 线下方空白区，零遮挡）
h1, l1 = ax1.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax2.legend(h1 + h2, l1 + l2, loc="lower right", bbox_to_anchor=(0.99, 0.02),
           ncol=2, frameon=True, facecolor="white", edgecolor="#D1D5DB", framealpha=0.96,
           fontsize=6.8, borderpad=0.28, handlelength=1.3, columnspacing=0.8)

# 右侧放大面板：降档窗口
W0, W1 = t_dn - 2.5, t_dn + 7.5
axi = fig.add_axes([0.76, 0.16, 0.21, 0.75])
axi2 = axi.twinx()
style_axes(axi, grid_axis="x")
for sp in ("top", "right", "bottom", "left"):
    axi2.spines[sp].set_visible(True)
    axi2.spines[sp].set_linewidth(0.75)
    axi2.spines[sp].set_color(C_SPINE)

w = [i for i, ti in enumerate(t) if W0 <= ti <= W1]
tw = [t[i] for i in w]
axi.semilogy(tw, [lam[i] for i in w], color=C_RED, lw=1.45, zorder=3)
axi.axvline(t_dn, color=C_MUTED, ls=(0, (4, 2)), lw=0.85, zorder=2)
axi2.step(tw, [oa[i] for i in w], where="post", color=C_BLUE, lw=1.55, zorder=4)
axi2.axhline(oh[0], color=C_MUTED, ls="--", lw=0.85, zorder=1)
axi.set_xlim(W0, W1)
axi.set_ylim(1e-6, 3.5e-2)
axi2.set_ylim(0.92, 1.78)
axi.set_xticks([round(t_dn - 2), round(t_dn + 1), round(t_dn + 4), round(t_dn + 7)])
axi.set_yticks([1e-6, 1e-4, 1e-2])
axi2.set_yticks([1.0, 1.3, 1.6])
axi.tick_params(axis="x", labelsize=FS_SMALL, colors=C_INK, width=0.75, length=2.5)
axi.tick_params(axis="y", labelsize=FS_SMALL, labelcolor=C_INK, colors=C_SPINE, width=0.75, length=2.5)
axi2.tick_params(axis="y", labelsize=FS_SMALL, labelcolor=C_INK, colors=C_SPINE, width=0.75, length=2.5)
axi.set_xlabel("任务时间（小时）", fontsize=FS_AXIS, color=C_INK)
axi.set_title("(b) 降档窗口放大", fontsize=FS_PANEL, fontweight="bold", pad=6, color=C_INK)

# 放大框（不在两图间拉穿轴标签的长连接线，用同色虚框标明放大窗口）
Y0, Y1 = 1e-6, 3.5e-2
ax1.add_patch(Rectangle((W0, Y0), W1 - W0, Y1 - Y0, fill=False,
                        edgecolor=C_SUB, lw=0.9, ls=(0, (3, 2)), zorder=5))
ax1.text(0.5 * (W0 + W1), 1.4e-6, "(b)", ha="center", va="bottom",
         fontsize=FS_SMALL, fontweight="bold", color=C_SUB, zorder=6)

save_fig(fig, "fig4_5_geo_dual_axis")
