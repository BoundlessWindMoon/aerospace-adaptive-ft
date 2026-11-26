#!/usr/bin/env python3
"""图1.4 优化编译对常规冗余与存活构造的数据流图对照。
直接对标 Chang et al., SC'19 FTXS (ir_selective_dup) Fig. 1：
三列同构数据流图（DFG）并排：(a) 原始冗余 IR（双链+比对） → (b) 无存活构造经 -O3（GVN/DCE 折叠为单链）
→ (c) 带空内联汇编屏障经 -O3（保留独立影链与表决）。
每列底部简洁给出对应实测机器码条数与 SDC 率。
"""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Circle
from paper_plot_style import *

fig, ax = plt.subplots(figsize=(8.2, 3.68))
ax.set_xlim(0, 12.6)
ax.set_ylim(0, 5.5)
ax.axis("off")

C_INK = "#111827"
C_SUB = "#4B5563"
C_LINE = "#374151"
C_PRIM_F = "#F8F9FA"
C_PRIM_E = "#374151"
C_DUP_F = "#EBF3FA"
C_DUP_E = "#1F4E79"
C_BAR_F = "#1F4E79"
C_CHK_F = "#E8F5E9"
C_CHK_E = "#2E7D32"
C_DEL_F = "#FDF2F0"
C_DEL_E = "#C0392B"
C_PANEL = "#D1D5DB"


def node(cx, cy, w, h, text, fill, edge, text_color=C_INK, lw=0.95, ls="-", fs=7.5, bold=False):
    p = FancyBboxPatch((cx - w / 2, cy - h / 2), w, h,
                       boxstyle="round,pad=0.02,rounding_size=0.08",
                       facecolor=fill, edgecolor=edge, linewidth=lw, linestyle=ls, zorder=4)
    ax.add_patch(p)
    ax.text(cx, cy, text, ha="center", va="center", fontsize=fs,
            fontweight="bold" if bold else "normal", color=text_color, zorder=5)


def edge(x0, y0, x1, y1, color=C_LINE, lw=0.9, ls="-"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1),
                                 arrowstyle="-|>,head_length=3.8,head_width=2.2",
                                 color=color, linewidth=lw, linestyle=ls, zorder=3))


def panel(x, title, footer_top, footer_bot, footer_col):
    ax.add_patch(FancyBboxPatch((x, 0.25), 3.75, 5.00,
                                boxstyle="round,pad=0.02,rounding_size=0.08",
                                facecolor="white", edgecolor=C_PANEL, linewidth=0.85, zorder=1))
    ax.text(x + 1.875, 5.02, title, ha="center", va="top",
            fontsize=8.3, fontweight="bold", color=C_INK, zorder=4)
    # 底部实测分隔线与结果
    ax.plot([x + 0.18, x + 3.57], [0.98, 0.98], color="#E5E7EB", lw=0.8, zorder=2)
    if footer_bot:
        ax.text(x + 1.875, 0.72, footer_top, ha="center", va="center",
                fontsize=7.6, fontweight="bold", color=footer_col, zorder=4)
        ax.text(x + 1.875, 0.44, footer_bot, ha="center", va="center",
                fontsize=7.2, color=C_SUB, zorder=4)
    else:
        ax.text(x + 1.875, 0.60, footer_top, ha="center", va="center",
                fontsize=7.6, fontweight="bold", color=footer_col, zorder=4)


# ============================================================
# Panel (a): 编译前插入的冗余 IR 数据流图
# ============================================================
x0 = 0.20
panel(x0, "(a) 编译前冗余 IR", "主链 + 影子链 + 比对", None, C_INK)
cxL, cxR = x0 + 1.10, x0 + 2.65

node(cxL, 4.30, 1.15, 0.42, "load a, b", C_PRIM_F, C_PRIM_E)
node(cxR, 4.30, 1.15, 0.42, "load a', b'", C_DUP_F, C_DUP_E)

node(cxL, 3.35, 1.15, 0.42, "v0 = fmul", C_PRIM_F, C_PRIM_E, bold=True)
node(cxR, 3.35, 1.15, 0.42, "v1 = fmul", C_DUP_F, C_DUP_E, bold=True)

node(cxL, 2.40, 1.15, 0.42, "s0 = fadd", C_PRIM_F, C_PRIM_E)
node(cxR, 2.40, 1.15, 0.42, "s1 = fadd", C_DUP_F, C_DUP_E)

node(x0 + 1.875, 1.50, 1.55, 0.42, "fcmp / 表决", C_CHK_F, C_CHK_E, bold=True)

edge(cxL, 4.08, cxL, 3.57)
edge(cxR, 4.08, cxR, 3.57, C_DUP_E)
edge(cxL, 3.13, cxL, 2.62)
edge(cxR, 3.13, cxR, 2.62, C_DUP_E)
edge(cxL, 2.18, x0 + 1.45, 1.72)
edge(cxR, 2.18, x0 + 2.30, 1.72, C_DUP_E)

# ============================================================
# Panel (b): 无存活构造经 clang-15 -O3（GVN/DCE 折叠）
# ============================================================
x1 = 4.42
panel(x1, "(b) 无存活构造 (-O3 后)", "SDC 7.78%", None, C_DEL_E)
cxL, cxR = x1 + 1.10, x1 + 2.65

node(cxL, 4.30, 1.15, 0.42, "load a, b", C_PRIM_F, C_PRIM_E)
node(cxR, 4.30, 1.15, 0.42, "已消除", C_DEL_F, C_DEL_E, text_color=C_DEL_E, ls="--", fs=7.2)

node(cxL, 3.35, 1.15, 0.42, "v0 = fmul", C_PRIM_F, C_PRIM_E, bold=True)
node(cxR, 3.35, 1.15, 0.42, "已消除", C_DEL_F, C_DEL_E, text_color=C_DEL_E, ls="--", fs=7.2)

node(cxL, 2.40, 1.15, 0.42, "s0 = fadd", C_PRIM_F, C_PRIM_E)
node(cxR, 2.40, 1.15, 0.42, "已消除", C_DEL_F, C_DEL_E, text_color=C_DEL_E, ls="--", fs=7.2)

node(cxL, 1.50, 1.15, 0.42, "store s0", C_PRIM_F, C_PRIM_E)
node(cxR, 1.50, 1.15, 0.42, "比对折叠", C_DEL_F, C_DEL_E, text_color=C_DEL_E, ls="--", fs=7.2)

edge(cxL, 4.08, cxL, 3.57)
edge(cxL, 3.13, cxL, 2.62)
edge(cxL, 2.18, cxL, 1.72)
# 红虚线箭头标示等价折叠指向主链
edge(cxR - 0.58, 4.30, cxL + 0.59, 4.30, C_DEL_E, lw=0.75, ls=":")
edge(cxR - 0.58, 3.35, cxL + 0.59, 3.35, C_DEL_E, lw=0.75, ls=":")
edge(cxR - 0.58, 2.40, cxL + 0.59, 2.40, C_DEL_E, lw=0.75, ls=":")

# ============================================================
# Panel (c): 带空内联汇编屏障经 clang-15 -O3（保留独立影链）
# ============================================================
x2 = 8.64
panel(x2, "(c) 带存活构造 (-O3 后)", "SDC 0.00%", None, C_DUP_E)
cxL, cxR = x2 + 1.10, x2 + 2.65

node(cxL, 4.30, 1.15, 0.40, "load a, b", C_PRIM_F, C_PRIM_E)
node(cxR, 4.30, 1.15, 0.40, "load a', b'", C_DUP_F, C_DUP_E)

# 存活构造屏障（实心深钢蓝高亮节点）
node(cxR, 3.66, 1.25, 0.34, "asm volatile 屏障", C_BAR_F, C_DUP_E, text_color="white", fs=6.8, bold=True)

node(cxL, 2.95, 1.15, 0.40, "v0 = fmul", C_PRIM_F, C_PRIM_E, bold=True)
node(cxR, 2.95, 1.15, 0.40, "v1 = fmul", C_DUP_F, C_DUP_E, bold=True)

node(cxL, 2.18, 1.15, 0.40, "s0 = fadd", C_PRIM_F, C_PRIM_E)
node(cxR, 2.18, 1.15, 0.40, "s1 = fadd", C_DUP_F, C_DUP_E)

node(x2 + 1.875, 1.42, 1.55, 0.40, "表决并 store", C_CHK_F, C_CHK_E, bold=True)

edge(cxL, 4.09, cxL, 3.16)
edge(cxR, 4.09, cxR, 3.84, C_DUP_E)
edge(cxR, 3.48, cxR, 3.16, C_DUP_E)
edge(cxL, 2.74, cxL, 2.39)
edge(cxR, 2.74, cxR, 2.39, C_DUP_E)
edge(cxL, 1.97, x2 + 1.45, 1.63)
edge(cxR, 1.97, x2 + 2.30, 1.63, C_DUP_E)

# 面板间宽连接箭头（标示 -O3 变换）
edge(3.98, 2.95, 4.39, 2.95, C_LINE, lw=1.2)
ax.text(4.185, 3.18, "-O3", ha="center", va="bottom", fontsize=7.4, fontweight="bold", color=C_SUB)
edge(8.20, 2.95, 8.61, 2.95, C_DUP_E, lw=1.2)
ax.text(8.405, 3.16, "+屏障\n-O3", ha="center", va="bottom", fontsize=6.6, fontweight="bold", color=C_DUP_E)

fig.tight_layout(pad=0.15)
save_fig(fig, "fig1_4_fake_vs_true_protection")
