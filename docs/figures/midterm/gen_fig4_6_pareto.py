#!/usr/bin/env python3
"""图4.6 自适应选档的可靠性–开销 Pareto 前沿。
横轴采用对数坐标 [0.98, 2.05]，清晰拉开 1.00×–1.15× 拐点区间。
"""
import csv
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from paper_plot_style import *

OPT = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/opt"
rows = list(csv.DictReader(open(f"{OPT}/capstone_pareto.csv")))
x = [float(r["adaptive_overhead"]) for r in rows]
y = [float(r["budget_fail"]) for r in rows]

cont = {r["orbit"]: r for r in csv.DictReader(open(f"{OPT}/capstone_continuous.csv"))}
leo = cont["leo_cont"]
wx, wy = float(leo["ratecap_overhead"]), float(leo["budget_fail"])

X_STATIC = 1.64

fig, ax = plt.subplots(figsize=(5.8, 3.6))
style_axes(ax, grid_axis="both")

# 阴影区
ax.fill_betweenx(y, x, X_STATIC, color=C_BLUE, alpha=0.09, lw=0, zorder=1)

# 主曲线：自适应 Pareto 前沿
ax.plot(x, y, "o-", color=C_BLUE, lw=1.7, ms=4.5, mfc=C_BLUE, mec="white", mew=0.5,
        zorder=4, label="自适应选档（Pareto 前沿）")
ax.plot([x[-1]], [y[-1]], "o", ms=6.8, mfc="white", mec=C_BLUE, mew=1.4, clip_on=False, zorder=5)

# 近地轨道实测工作点（去 AI 味）
ax.scatter([wx], [wy], marker="D", s=46, color=C_GREEN, edgecolor="white", lw=0.7,
           zorder=6, label="近地轨道实测工作点（1.03×）")

# 静态基线竖线
ax.axvline(X_STATIC, color=C_RED, ls="--", lw=1.1, zorder=3, label="静态全程高档（1.64×）")

# 拐点客观数值标注
ax.annotate(f"({x[1]:.2f}×, {y[1]:.1f} 次)", xy=(x[1], y[1]), xytext=(1.08, 28.0),
            ha="left", va="center", fontsize=7.6, color="#4B5563",
            arrowprops=dict(arrowstyle="->", lw=0.7, color="#6B7280"), zorder=5)

# 轴外进程级软件三模基线提示（去掉“文献”二字）
ax.annotate("", xy=(2.02, 19.5), xytext=(1.70, 19.5),
            arrowprops=dict(arrowstyle="->", lw=0.85, color="#6B7280"), zorder=5)
ax.text(1.85, 21.5, "进程级软件三模\n3.17×（轴域外）", ha="center", va="bottom",
        fontsize=7.3, color="#4B5563", linespacing=1.25, zorder=5)

ax.set_xscale("log")
ax.set_xlim(0.98, 2.05)
ax.set_xticks([1.0, 1.1, 1.2, 1.4, 1.6, 2.0])
ax.set_xticklabels(["1.0", "1.1", "1.2", "1.4", "1.6", "2.0"])
ax.xaxis.set_minor_locator(mticker.FixedLocator([1.05, 1.15, 1.3, 1.5, 1.8]))
ax.xaxis.set_minor_formatter(mticker.NullFormatter())
ax.tick_params(axis="x", which="minor", length=2.0, width=0.55, color=C_SPINE)

ax.set_ylim(-1.0, 50.0)
ax.set_yticks([0, 10, 20, 30, 40, 50])
ax.set_xlabel("任务平均开销（×）", fontsize=FS_AXIS)
ax.set_ylabel("任务期望失效数（次）", fontsize=FS_AXIS)

ax.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#D1D5DB",
          framealpha=0.96, fontsize=FS_LEG, borderpad=0.45, labelspacing=0.35)

fig.tight_layout()
save_fig(fig, "fig4_6_pareto")
