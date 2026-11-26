#!/usr/bin/env python3
"""图3.2 编译期可校验性判定与代表性低开销校验机制。"""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Polygon, Rectangle
from paper_plot_style import *

fig, ax = plt.subplots(figsize=(8.2, 4.15))
ax.set_xlim(0, 11.4)
ax.set_ylim(0, 5.45)
ax.axis("off")

C_INK = "#111827"
C_SUB = "#4B5563"
C_LINE = "#374151"
C_ACC_E = "#1F4E79"
C_ACC_F = "#EBF3FA"
C_ACC_S = "#B9D3E9"
C_NEU_F = "#F7F8FA"
C_NEU_E = "#6B7280"
C_CONT = "#D1D5DB"
C_RED = "#C0392B"


def panel(x, y, w, h, title):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=0.02,rounding_size=0.07",
                                facecolor="white", edgecolor=C_CONT, lw=0.85, zorder=1))
    ax.text(x + 0.16, y + h - 0.16, title, ha="left", va="top",
            fontsize=8.1, fontweight="bold", color=C_INK, zorder=4)


def box(x, y, w, h, title, sub=None, fill=C_NEU_F, edge=C_NEU_E, lw=0.9, bold=False, tc=C_INK):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=0.02,rounding_size=0.06",
                                facecolor=fill, edgecolor=edge, lw=lw, zorder=3))
    if sub:
        ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center",
                fontsize=7.8, fontweight="bold" if bold else "normal", color=tc, zorder=4)
        ax.text(x + w / 2, y + h * 0.27, sub, ha="center", va="center",
                fontsize=6.9, color=C_SUB, zorder=4)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center",
                fontsize=7.8, fontweight="bold" if bold else "normal", color=tc, zorder=4)


def arrow(x0, y0, x1, y1, color=C_LINE, lw=0.95, ls="-"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1),
                                 arrowstyle="-|>,head_length=4.0,head_width=2.3",
                                 color=color, lw=lw, linestyle=ls, zorder=5))


# ============================================================
# 左侧面板：(a) 编译期可校验性判定（精简版，留白充足）
# ============================================================
panel(0.15, 0.20, 4.05, 5.05, "(a) 编译期可校验性判定")

# 输入
box(0.50, 4.08, 3.35, 0.56, "循环巢与数组下标分析",
    r"提取主计算阶 $C_{\mathrm{main}}$ 与代数运算", fill=C_NEU_F, edge=C_NEU_E, bold=True)

# 判定 1
box(0.60, 3.00, 3.15, 0.60, "判定 1：域上线性 / 多线性？",
    "半环（如 Floyd-Warshall）→ 否", fill=C_ACC_F, edge=C_ACC_E, lw=0.95)

# 判定 2
box(0.60, 1.88, 3.15, 0.60, r"判定 2：$C_{\mathrm{chk}} / C_{\mathrm{main}} \to 0$ ？",
    "校验阶严格低于主计算", fill=C_ACC_F, edge=C_ACC_E, lw=0.95)

# 底部出口（II / III 类）
box(0.42, 0.42, 1.65, 0.68, "第二类 · O(1)", "jacobi / Floyd\n低开销冗余复制",
    fill=C_NEU_F, edge=C_NEU_E, lw=0.85)
box(2.28, 0.42, 1.65, 0.68, "第三类 · 不完备", "非线性负载\n界校验 + 复制",
    fill=C_NEU_F, edge=C_NEU_E, lw=0.85)

# 内部连线
arrow(2.175, 4.08, 2.175, 3.62)
arrow(2.175, 3.00, 2.175, 2.50, color=C_ACC_E)
ax.text(2.28, 2.75, "是", ha="left", va="center", fontsize=7.3, fontweight="bold", color=C_ACC_E)

# 判定 1 否 → 第三类
ax.plot([3.75, 3.98, 3.98, 3.10], [3.30, 3.30, 1.32, 1.32], color=C_RED, lw=0.85, ls="--", zorder=4)
arrow(3.10, 1.32, 3.10, 1.12, color=C_RED, lw=0.85, ls="--")
ax.text(3.87, 3.39, "否", ha="center", va="bottom", fontsize=7.1, color=C_RED, fontweight="bold")

# 判定 2 否 → 第二类
arrow(1.24, 1.88, 1.24, 1.12, color=C_RED, lw=0.85, ls="--")
ax.text(1.13, 1.50, "否", ha="right", va="center", fontsize=7.1, color=C_RED, fontweight="bold")

# 判定 2 是 → 右侧第一类合成（三个分支：归约 / 分解 / 其它可扩展）
ax.plot([3.75, 4.58], [2.18, 2.18], color=C_ACC_E, lw=1.15, zorder=4)
ax.plot([4.58, 4.58], [0.52, 4.10], color=C_ACC_E, lw=1.15, zorder=4)
arrow(4.58, 4.10, 4.92, 4.10, color=C_ACC_E, lw=1.15)
arrow(4.58, 2.05, 4.92, 2.05, color=C_ACC_E, lw=1.15)
arrow(4.58, 0.52, 4.92, 0.52, color=C_ACC_E, lw=1.0, ls="--")
ax.text(4.42, 2.40, "第一类\nO(1/N)", ha="center", va="bottom", fontsize=7.1, fontweight="bold",
        color=C_ACC_E, bbox=dict(boxstyle="square,pad=0.05", facecolor="white", edgecolor="none"), zorder=6)

# ============================================================
# 右上面板：(b) 归约型（如 GEMM）：行列校验和
# ============================================================
panel(4.95, 3.05, 6.30, 2.20, "(b) 归约型（如 GEMM）：行列校验和")

ax.add_patch(Rectangle((5.22, 3.68), 0.76, 0.76, facecolor=C_NEU_F, edgecolor=C_LINE, lw=0.85, zorder=3))
ax.add_patch(Rectangle((5.22, 3.46), 0.76, 0.22, facecolor=C_ACC_S, edgecolor=C_ACC_E, lw=0.85, zorder=3))
ax.text(5.60, 4.06, "A", ha="center", va="center", fontsize=8.6, fontweight="bold", color=C_INK, zorder=4)
ax.text(5.60, 3.57, "行和", ha="center", va="center", fontsize=6.5, color=C_ACC_E, fontweight="bold", zorder=4)

ax.text(6.16, 3.98, "×", ha="center", va="center", fontsize=9.2, color=C_INK)

ax.add_patch(Rectangle((6.34, 3.68), 0.76, 0.76, facecolor=C_NEU_F, edgecolor=C_LINE, lw=0.85, zorder=3))
ax.add_patch(Rectangle((7.10, 3.68), 0.24, 0.76, facecolor=C_ACC_S, edgecolor=C_ACC_E, lw=0.85, zorder=3))
ax.text(6.72, 4.06, "B", ha="center", va="center", fontsize=8.6, fontweight="bold", color=C_INK, zorder=4)
ax.text(7.22, 4.06, "列和", ha="center", va="center", fontsize=6.3, color=C_ACC_E, fontweight="bold", rotation=90, zorder=4)

ax.text(7.55, 3.98, "=", ha="center", va="center", fontsize=9.2, color=C_INK)

ax.add_patch(Rectangle((7.78, 3.68), 0.82, 0.76, facecolor=C_NEU_F, edgecolor=C_LINE, lw=0.85, zorder=3))
ax.add_patch(Rectangle((7.78, 3.46), 0.82, 0.22, facecolor=C_ACC_S, edgecolor=C_ACC_E, lw=0.85, zorder=3))
ax.add_patch(Rectangle((8.60, 3.68), 0.24, 0.76, facecolor=C_ACC_S, edgecolor=C_ACC_E, lw=0.85, zorder=3))
ax.text(7.96, 4.26, "C", ha="center", va="center", fontsize=8.2, fontweight="bold", color=C_INK, zorder=4)
ex, ey = 8.26, 3.96
ax.plot([7.78, 8.84], [ey, ey], color=C_RED, ls="--", lw=0.95, zorder=5)
ax.plot([ex, ex], [3.46, 4.44], color=C_RED, ls="--", lw=0.95, zorder=5)
ax.scatter([ex], [ey], s=26, color=C_RED, zorder=6)
ax.text(8.31, 3.34, "交叉定位单错 (i, j)", ha="center", va="top", fontsize=6.9, color=C_RED, fontweight="bold")

ax.text(9.15, 4.28, "代价：O(N²) vs O(N³)", ha="left", va="center", fontsize=7.3, fontweight="bold", color=C_ACC_E)
ax.text(9.15, 3.96, "状态：需输入校验和快照", ha="left", va="center", fontsize=7.1, color=C_INK)
ax.text(9.15, 3.64, "纠错：行列交叉就地修正", ha="left", va="center", fontsize=7.1, color=C_INK)

# ============================================================
# 右中面板：(c) 分解型（如 Cholesky / LU）：随机投影原语
# ============================================================
panel(4.95, 1.05, 6.30, 1.82, "(c) 分解型（如 Cholesky / LU）：随机投影原语")

ax.add_patch(Rectangle((5.22, 1.62), 0.74, 0.74, facecolor=C_NEU_F, edgecolor=C_LINE, lw=0.85, zorder=3))
ax.text(5.59, 1.99, "A", ha="center", va="center", fontsize=8.6, fontweight="bold", color=C_INK, zorder=4)
ax.add_patch(Rectangle((6.06, 1.62), 0.18, 0.74, facecolor=C_ACC_S, edgecolor=C_ACC_E, lw=0.85, zorder=3))
ax.text(6.15, 1.99, "r", ha="center", va="center", fontsize=7.6, fontweight="bold", color=C_ACC_E, zorder=4)

ax.text(6.48, 1.94, "=", ha="center", va="center", fontsize=10.2, color=C_INK)
ax.text(6.48, 2.10, "?", ha="center", va="center", fontsize=6.9, fontweight="bold", color=C_INK)

tri_L = Polygon([[6.72, 1.62], [6.72, 2.36], [7.46, 1.62]], closed=True,
                facecolor=C_ACC_F, edgecolor=C_ACC_E, lw=0.9, zorder=3)
ax.add_patch(tri_L)
ax.text(6.98, 1.84, "L", ha="center", va="center", fontsize=8.0, fontweight="bold", color=C_ACC_E, zorder=4)

tri_U = Polygon([[7.62, 2.36], [8.36, 2.36], [8.36, 1.62]], closed=True,
                facecolor=C_ACC_F, edgecolor=C_ACC_E, lw=0.9, zorder=3)
ax.add_patch(tri_U)
ax.text(8.11, 2.13, r"$L^{\mathsf{T}}$", ha="center", va="center", fontsize=7.8, fontweight="bold", color=C_ACC_E, zorder=4)

ax.add_patch(Rectangle((8.46, 1.62), 0.18, 0.74, facecolor=C_ACC_S, edgecolor=C_ACC_E, lw=0.85, zorder=3))
ax.text(8.55, 1.99, "r", ha="center", va="center", fontsize=7.6, fontweight="bold", color=C_ACC_E, zorder=4)

ax.text(6.92, 1.32, r"相对残差  $\|Ar - L(L^{\mathsf{T}}r)\| / (\|A\|\cdot\|r\|) \leq \tau$",
        ha="center", va="center", fontsize=7.1, color=C_SUB)

ax.text(9.15, 2.22, "代价：两次 O(N²) 矩阵乘向量", ha="left", va="center", fontsize=7.2, fontweight="bold", color=C_ACC_E)
ax.text(9.15, 1.92, "状态：无需保存输入快照", ha="left", va="center", fontsize=7.1, color=C_INK)
ax.text(9.15, 1.62, "复用：替换分解因子算子", ha="left", va="center", fontsize=7.1, color=C_INK)

# ============================================================
# 右底扩展带：体现其余可校验代数结构（开放集合）
# ============================================================
ax.add_patch(FancyBboxPatch((4.95, 0.20), 6.30, 0.66,
                            boxstyle="round,pad=0.02,rounding_size=0.06",
                            facecolor=C_NEU_F, edgecolor=C_CONT, lw=0.9, ls="--", zorder=2))
ax.text(5.12, 0.53, "其它可扩展结构：", ha="left", va="center",
        fontsize=7.2, fontweight="bold", color=C_SUB, zorder=4)
ax.text(6.62, 0.53, "正交变换（范数守恒） · 卷积/FFT · 其它线性不变量 …",
        ha="left", va="center", fontsize=6.9, color=C_SUB, zorder=4)

fig.tight_layout(pad=0.15)
save_fig(fig, "fig3_2_judgement_flow")
