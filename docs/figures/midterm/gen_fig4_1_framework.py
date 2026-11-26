#!/usr/bin/env python3
"""图4.1 容错编译框架的实现结构（极简顶刊工程架构图）。
风格：纯白底 + 细黑/深灰线框 + 仅 1 种极淡蓝底区分本文新增组件 + 清晰单向数据流。
"""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle
from paper_plot_style import *

fig, ax = plt.subplots(figsize=(8.2, 4.1))
ax.set_xlim(0, 10.4)
ax.set_ylim(0, 5.2)
ax.axis("off")

C_INK = "#111827"
C_SUB = "#4B5563"
C_LINE = "#374151"
C_ACC_EDGE = "#1F4E79"
C_ACC_FILL = "#EBF3FA"
C_NEU_FILL = "#F7F8FA"
C_NEU_EDGE = "#6B7280"
C_CONT = "#9CA3AF"
C_RED = "#C0392B"


def box(x, y, w, h, title, sub=None, ours=False, bold=False):
    fill = C_ACC_FILL if ours else C_NEU_FILL
    edge = C_ACC_EDGE if ours else C_NEU_EDGE
    lw = 1.0 if ours else 0.85
    p = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.02,rounding_size=0.06",
        facecolor=fill, edgecolor=edge, linewidth=lw, zorder=3
    )
    ax.add_patch(p)
    if sub:
        ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center",
                fontsize=8.1, fontweight="bold" if bold else "normal", color=C_INK, zorder=4)
        ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center",
                fontsize=7.1, color=C_SUB, zorder=4)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center",
                fontsize=8.1, fontweight="bold" if bold else "normal", color=C_INK, zorder=4)


def container(x, y, w, h, label):
    p = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.02,rounding_size=0.07",
        facecolor="white", edgecolor=C_CONT, linewidth=0.8, linestyle="--", zorder=1
    )
    ax.add_patch(p)
    ax.text(x + 0.12, y + h - 0.12, label, ha="left", va="top",
            fontsize=8.0, fontweight="bold", color=C_SUB, zorder=2)


def arrow(x0, y0, x1, y1, color=C_LINE, lw=0.95, ls="-", label=None, lx=None, ly=None):
    a = FancyArrowPatch(
        (x0, y0), (x1, y1),
        arrowstyle="-|>,head_length=4.2,head_width=2.5",
        color=color, linewidth=lw, linestyle=ls, zorder=5
    )
    ax.add_patch(a)
    if label:
        tx = (x0 + x1) / 2 if lx is None else lx
        ty = (y0 + y1) / 2 if ly is None else ly
        ax.text(tx, ty, label, ha="center", va="center", fontsize=7.1, color=C_SUB,
                bbox=dict(boxstyle="square,pad=0.06", facecolor="white", edgecolor="none"), zorder=6)


# 顶部极简图例（2 项）
ax.add_patch(Rectangle((0.20, 4.86), 0.22, 0.16, facecolor=C_NEU_FILL, edgecolor=C_NEU_EDGE, lw=0.85))
ax.text(0.48, 4.94, "已有基础设施", ha="left", va="center", fontsize=7.6, color=C_SUB)
ax.add_patch(Rectangle((1.65, 4.86), 0.22, 0.16, facecolor=C_ACC_FILL, edgecolor=C_ACC_EDGE, lw=1.0))
ax.text(1.93, 4.94, "本文新增组件", ha="left", va="center", fontsize=7.6, color=C_ACC_EDGE, fontweight="bold")

# ---- 左侧：保护侧（三横层）----
# 层 1：生成层
container(0.20, 3.28, 6.75, 1.42, "生成层（LLVM 中端 Pass 管线）")
box(0.36, 3.46, 1.05, 0.86, "LLVM IR", "Clang 前端", ours=False)
box(1.66, 3.46, 1.15, 0.86, "1. 判定", "SCEV / 代价比", ours=True, bold=True)
box(3.04, 3.46, 1.15, 0.86, "2. 合成注入", "校验 / 五类载体", ours=True, bold=True)
box(4.42, 3.46, 1.10, 0.86, "3. 存活构造", "空内联汇编屏障", ours=True, bold=True)
box(5.75, 3.46, 1.05, 0.86, "4. 档位生成", "双版本 + 分派", ours=True, bold=True)

arrow(1.41, 3.89, 1.64, 3.89)
arrow(2.81, 3.89, 3.02, 3.89)
arrow(4.19, 3.89, 4.40, 3.89)
arrow(5.52, 3.89, 5.73, 3.89)

# 层 2：运行时层
container(0.20, 1.88, 6.75, 1.16, "运行时层（C 运行时库）")
box(0.42, 2.04, 1.92, 0.68, "校验例程", "行列和 / 随机投影原语", ours=True)
box(2.62, 2.04, 1.92, 0.68, "表决例程", "精确多数决 / 自检 / 签名", ours=True)
box(4.82, 2.04, 1.92, 0.68, "档位例程", "全局状态与入口分派", ours=True)

# 层 3：调度层
container(0.20, 0.48, 6.75, 1.16, "调度层（离线 + 在线）")
box(0.42, 0.64, 1.65, 0.68, "轨道辐射日程", "LEO / SSO / GEO", ours=False)
box(2.42, 0.64, 2.05, 0.68, "离线解析控制器", r"二分反解 $\mu$ 与门限 $\lambda_i^*$", ours=True)
box(4.82, 0.64, 1.92, 0.68, "在线切档 + SPRT", "日程推进 / 耀斑后备", ours=True)

arrow(2.07, 0.98, 2.40, 0.98)
arrow(4.47, 0.98, 4.80, 0.98, label="档位表", ly=1.15)

# 层间竖向连接（对齐、极简）
arrow(3.61, 3.46, 3.61, 2.74, color=C_ACC_EDGE, ls="--", label="静态链接", lx=3.61, ly=3.14)
arrow(5.78, 1.32, 5.78, 2.02, color=C_ACC_EDGE, ls="-", label="状态更新", lx=5.78, ly=1.72)

# ---- 中间：保护侧与评测侧分隔 ----
ax.plot([7.42, 7.42], [0.48, 4.70], color=C_CONT, ls="--", lw=0.95, zorder=2)

# ---- 右侧：离线评测层 ----
container(7.80, 0.48, 2.42, 4.22, "离线评测层")
box(8.02, 0.72, 1.98, 0.86, "故障注入 Pass", "七类指令单比特翻转", ours=False)
box(8.02, 2.04, 1.98, 0.86, "隔离执行与超时控制", "独立子进程 · 超时回收", ours=False)
box(8.02, 3.46, 1.98, 0.86, "硬件 PMU 计量", "退休指令 / 周期 / 五类结局", ours=False)

arrow(9.01, 1.58, 9.01, 2.02)
arrow(9.01, 2.90, 9.01, 3.44)

# 唯一交接物：双档可执行文件（走顶部右侧独立净空走廊，绝不穿任何框）
ax.plot([6.80, 7.18, 7.18, 7.18], [3.89, 3.89, 0.22, 0.22], color=C_LINE, ls=":", lw=1.15, zorder=4)
ax.plot([7.18, 9.01], [0.22, 0.22], color=C_LINE, ls=":", lw=1.15, zorder=4)
arrow(9.01, 0.22, 9.01, 0.70, color=C_LINE, ls=":", lw=1.15)
ax.text(8.10, 0.14, "被测双档 ELF 二进制", ha="center", va="top", fontsize=7.4, color=C_INK, fontweight="bold")

fig.tight_layout(pad=0.2)
save_fig(fig, "fig4_1_framework")
