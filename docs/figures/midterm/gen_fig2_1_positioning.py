#!/usr/bin/env python3
"""图2.1 四条研究线在"开销×外部依赖"平面上的位置与本课题目标区。
出版级重绘：白底、稀疏刻度；文献点统一深灰（颜色不承担含义，故无图例）、
点旁直接标名称；目标区淡绿椭圆＋深色墨直接标注；EDDI/SWIFT 标注错开。
"""
from matplotlib.patches import Ellipse
from paper_plot_style import *

INK = "#1A1A1A"
C_PT = C_GREY_D                     # 文献点统一中性深灰
F_ZONE, E_ZONE = "#DFF0E5", "#2E7D4F"  # 目标区淡绿（语义：本课题目标）

# (名称, 开销×, 依赖等级, 标注偏移pt, 水平对齐)
# 依赖等级：0=纯软件自动，1=编译器深度定制，2=ISA/向量扩展，3=专用硬件或逐算法手工设计
WORKS = [
    ("EDDI", 1.95, 0, (0, 9), "center"),
    ("SWIFT", 2.0, 0, (9, -13), "left"),
    ("COAST", 2.5, 1, (8, 6), "left"),
    ("CONDA", 1.58, 1, (8, 6), "left"),
    ("Elzar", 1.9, 2, (8, 5), "left"),
    ("ABFT 族", 1.1, 3, (8, -3), "left"),
    ("CHREC", 2.0, 3, (8, -3), "left"),
]

fig, ax = plt.subplots(figsize=(5.6, 3.8))

# 目标区（淡绿椭圆＋直接标注）：口径 1.0–1.7×、低依赖（y∈[-0.2,0.75]，不吞 CONDA）
ax.add_patch(Ellipse((1.35, 0.28), 0.7, 0.95, fc=F_ZONE, ec=E_ZONE,
                     lw=1.2, alpha=0.85, zorder=1))
ax.text(1.35, 0.28, "本课题\n目标区", ha="center", va="center",
        fontsize=FS - 1, color=INK, zorder=2)

# 文献点：统一深灰、加粗白边（EDDI/SWIFT 坐标相近时仍可分辨为两点）、直接标注
for name, ox, dep, off, ha in WORKS:
    ax.scatter([ox], [dep], s=46, color=C_PT, edgecolor="white",
               linewidth=1.4, zorder=3)
    ax.annotate(name, (ox, dep), textcoords="offset points", xytext=off,
                fontsize=FS - 1, color=INK, ha=ha, zorder=4)

ax.set_xscale("log")
ax.set_xlim(0.7, 3.4)
ax.set_xticks([1.0, 1.5, 2.0, 3.0])
ax.set_xticklabels(["1.0×", "1.5×", "2.0×", "3.0×"])
ax.minorticks_off()                     # 稀疏刻度：去掉对数 minor ticks
ax.set_ylim(-0.55, 3.45)
ax.set_yticks([0, 1, 2, 3])
ax.set_yticklabels(["无（纯软件）", "编译器定制", "ISA 扩展", "专用硬件/手工设计"],
                   fontsize=FS - 1)
ax.set_xlabel("保护开销（×，对数）")
ax.set_ylabel("外部依赖")
save_fig(fig, "fig2_1_positioning")
