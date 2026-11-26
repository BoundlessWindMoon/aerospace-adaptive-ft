#!/usr/bin/env python3
"""图3.1 自适应容错方法的总体框架（顶刊极简三层架构图）。
风格对齐 CHREC (ACM TRETS'12) Fig.1 & ASPLOS/ISCA 系统图：
白底、纯黑/深灰细线框、仅 1 种极淡蓝底标示本文核心模块、无花哨彩虹色块、清晰数学接口。
"""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from paper_plot_style import *

fig, ax = plt.subplots(figsize=(8.2, 3.95))
ax.set_xlim(0, 10)
ax.set_ylim(0, 5.2)
ax.axis("off")

C_INK = "#111827"
C_SUB = "#4B5563"
C_LINE = "#374151"
C_ACC_EDGE = "#1F4E79"
C_ACC_FILL = "#EBF3FA"
C_NEU_FILL = "#F8F9FA"
C_NEU_EDGE = "#6B7280"
C_CONT_EDGE = "#9CA3AF"


def box(x, y, w, h, title, sub=None, fill="white", edge=C_LINE, lw=0.95, bold=False, r=0.08):
    p = FancyBboxPatch(
        (x, y), w, h,
        boxstyle=f"round,pad=0.02,rounding_size={r}",
        facecolor=fill, edgecolor=edge, linewidth=lw, zorder=3
    )
    ax.add_patch(p)
    if sub:
        ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center",
                fontsize=8.6, fontweight="bold" if bold else "normal", color=C_INK, zorder=4)
        ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center",
                fontsize=7.5, color=C_SUB, zorder=4)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center",
                fontsize=8.5, fontweight="bold" if bold else "normal", color=C_INK, zorder=4)


def container(x, y, w, h, label):
    p = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.02,rounding_size=0.08",
        facecolor="white", edgecolor=C_CONT_EDGE, linewidth=0.85, linestyle="--", zorder=1
    )
    ax.add_patch(p)
    ax.text(x + 0.14, y + h - 0.16, label, ha="left", va="top",
            fontsize=8.2, fontweight="bold", color=C_SUB, zorder=2)


def arrow(x0, y0, x1, y1, color=C_LINE, lw=1.0, ls="-", label=None, lx=None, ly=None, ha="center", va="center"):
    a = FancyArrowPatch(
        (x0, y0), (x1, y1),
        arrowstyle="-|>,head_length=4.5,head_width=2.6",
        color=color, linewidth=lw, linestyle=ls, zorder=5
    )
    ax.add_patch(a)
    if label:
        tx = (x0 + x1) / 2 if lx is None else lx
        ty = (y0 + y1) / 2 if ly is None else ly
        ax.text(tx, ty, label, ha=ha, va=va, fontsize=7.4, color=C_SUB,
                bbox=dict(boxstyle="square,pad=0.08", facecolor="white", edgecolor="none"), zorder=6)


# ---- 左侧输入区 ----
container(0.15, 0.35, 1.80, 4.55, "系统输入")
box(0.32, 3.45, 1.46, 0.78, "待保护源程序", "负载集合 P", fill=C_NEU_FILL, edge=C_NEU_EDGE, lw=0.85)
box(0.32, 2.00, 1.46, 0.78, "星历辐射日程", "时变故障率 λ(t)", fill=C_NEU_FILL, edge=C_NEU_EDGE, lw=0.85)
box(0.32, 0.75, 1.46, 0.78, "任务可靠性预算", "容许失效率 B", fill=C_NEU_FILL, edge=C_NEU_EDGE, lw=0.85)

# ---- 上层容器：离线编译期 ----
container(2.35, 2.55, 7.45, 2.35, "离线编译期：分层保护构造")

# 代数结构判定模块
box(2.58, 3.40, 3.10, 0.96, "基于代数结构的可校验性判定",
    r"SCEV 步长分析 · 代价比 $C_{\mathrm{chk}}/C_{\mathrm{main}}$", fill=C_ACC_FILL, edge=C_ACC_EDGE, lw=1.05, bold=True)
# 空闲资源复制模块
box(6.40, 3.40, 3.18, 0.96, "空闲资源低开销冗余复制",
    "浮点 / 整数 / 分支 / 地址 / 写回分派", fill=C_ACC_FILL, edge=C_ACC_EDGE, lw=1.05, bold=True)

# 底部横贯：可信性约束
box(2.58, 2.72, 7.00, 0.44, "可信性约束：空内联汇编存活构造  +  自检表决器（最小可信基）",
    fill="white", edge=C_ACC_EDGE, lw=0.9)

# 编译期内流向
arrow(1.78, 3.84, 2.56, 3.84, color=C_LINE, lw=1.0)
arrow(5.68, 3.88, 6.38, 3.88, color=C_LINE, lw=1.0, label="II/III 类", ly=4.08)
# 向下标注 I 类产出 + 双档产出
arrow(4.13, 3.40, 4.13, 3.18, color=C_ACC_EDGE, lw=0.85)
arrow(7.99, 3.40, 7.99, 3.18, color=C_ACC_EDGE, lw=0.85)

# ---- 下层容器：运行期选档 ----
container(2.35, 0.35, 7.45, 1.72, "在轨运行期：约束驱动自适应选档")

box(2.58, 0.62, 2.55, 0.96, "离线解析求解器",
    r"按预算反解逐负载切档阈值 $\lambda_i^*$", fill=C_ACC_FILL, edge=C_ACC_EDGE, lw=1.05, bold=True)
box(5.68, 0.62, 2.35, 0.96, "在线档位调度",
    "日程切档 + SPRT 耀斑后备", fill=C_ACC_FILL, edge=C_ACC_EDGE, lw=1.05, bold=True)
box(8.45, 0.68, 1.15, 0.84, "自适应保护\n执行轨迹",
    fill=C_NEU_FILL, edge=C_LINE, lw=0.95, bold=True)

# 跨层箭头（离线 → 在线）
arrow(3.85, 2.72, 3.85, 1.60, color=C_ACC_EDGE, lw=1.05, label=r"逐负载标注 $(o_i, e_i)$", lx=3.85, ly=2.28)
arrow(6.85, 2.72, 6.85, 1.60, color=C_ACC_EDGE, lw=1.05, label="I 类校验 + 低/高双档二进制", lx=6.85, ly=2.28)

# 左侧日程与预算接入求解器（干净正交折线）
ax.plot([1.78, 2.15, 2.15], [2.39, 2.39, 1.25], color=C_LINE, lw=0.9, zorder=4)
arrow(2.15, 1.25, 2.56, 1.25, color=C_LINE, lw=0.9)
ax.plot([1.78, 2.05, 2.05], [1.14, 1.14, 0.92], color=C_LINE, lw=0.9, zorder=4)
arrow(2.05, 0.92, 2.56, 0.92, color=C_LINE, lw=0.9)

# 下层横向箭头
arrow(5.13, 1.10, 5.66, 1.10, color=C_LINE, lw=1.0, label=r"阈值 $\lambda_i^*$", ly=1.28)
arrow(8.03, 1.10, 8.43, 1.10, color=C_LINE, lw=1.0)

fig.tight_layout(pad=0.2)
save_fig(fig, "fig3_1_overview")
