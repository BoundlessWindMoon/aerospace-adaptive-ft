#!/usr/bin/env python3
"""图4.7 普通多数决 vs 自检表决器的逃逸率（表决逻辑注入故障）。
数据：experiments/coarse_rmt.c 的 mc_voter 蒙特卡洛（投票器瞬态：翻输出一个元素）。
普通投票器 100% 静默放行；自检表决 0% 逃逸（检出 100%，全部转为 fail-stop）。

caption 占位：
图4.7 向表决逻辑注入单元素翻转故障时的错误结果逃逸率。普通多数决 100% 静默放行
错误结果；自检表决将逃逸率降至 0%，注入故障全部被检出并转为失效停止
（fail-stop）。口径：N=128 元素，2000 trials，coarse_rmt mc_voter 实测。
"""
from paper_plot_style import *

# coarse_rmt 128 5 2000 实测输出（voter-montecarlo 段）——数据不改
esc_plain, esc_sc = 100.0, 0.0

fig, ax = plt.subplots(figsize=(4.2, 3.1))
bars = ax.bar([0, 1], [esc_plain, esc_sc], width=0.5, zorder=3)
style_bar(bars[0], C_BASE)
style_bar(bars[1], C_OURS)
# 双编码：色差之外加纹理（迁移 ITHICA Fig.3 的颜色+纹理分段语言），灰度下可辨
bars[0].set_hatch("//")
bars[0].set_edgecolor("black")

# 值标签柱顶（FS 级，主结论 hero）
bar_label(ax, bars[0], f"{esc_plain:.0f}%", fs=FS)
bar_label(ax, bars[1], f"{esc_sc:.0f}%", fs=FS)

# 括号分解（迁移 ITHICA "49 (45+1+3)"）：100% 柱内白字给出检出分量
ax.text(0, esc_plain * 0.94, "检出 0%", ha="center", va="top",
        fontsize=FS_SMALL, color="white")
# 0% 柱旁（右侧，深色字，不放空柱上）：检出→失效停止的分解链
ax.text(1.38, 9, "检出 100%\n→ 全部转为失效停止", ha="left", va="center",
        fontsize=FS_SMALL, color=C_GREY_D, linespacing=1.4)

ax.set_xticks([0, 1])
ax.set_xticklabels(["普通多数决", "自检表决"], fontsize=FS)
ax.set_ylabel("逃逸率（错误结果静默放行，%）")
ax.set_ylim(0, 110)
ax.set_xlim(-0.6, 2.55)
ax.set_yticks([0, 25, 50, 75, 100])
save_fig(fig, "fig4_7_voter_escape")
