#!/usr/bin/env python3
"""图4.2 校验开销随矩阵规模的变化（1×2 并排双子图隔离测量口径）。
统一顶会风格：四框细黑边、浅灰虚线网格、高对比印刷色、简洁标注。
"""
import csv
import numpy as np
import matplotlib.pyplot as plt
from paper_plot_style import *

CSV = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/opt/freivalds_overhead_vs_n.csv"
data = {}
for r in csv.DictReader(open(CSV)):
    data.setdefault(r["kernel"], []).append((int(r["n"]), float(r["overhead_x"])))


def fit_c_over_n(pts):
    n = np.array([p[0] for p in pts], dtype=float)
    y = np.array([p[1] for p in pts]) - 1.0
    x = 1.0 / n
    c = float((x * y).sum() / (x * x).sum())
    return c


fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.4, 3.05), gridspec_kw=dict(wspace=0.25))

for ax in (ax1, ax2):
    style_axes(ax, grid_axis="both")

# (a) 自动插桩：gemm（硬件周期口径）
pts_g = sorted(data["gemm"])
c_g = fit_c_over_n(pts_g)
ng = np.linspace(min(p[0] for p in pts_g), max(p[0] for p in pts_g), 200)
ax1.plot(ng, 1.0 + c_g / ng, color="#1F4E79", lw=1.6, zorder=2, label=f"拟合 1 + {c_g:.1f}/N")
ax1.scatter([p[0] for p in pts_g], [p[1] for p in pts_g],
            s=36, color="#1F4E79", edgecolor="white", lw=0.6, zorder=4, label="gemm 实测")
ax1.axhline(1.0, color="#6B7280", ls=":", lw=0.8, zorder=1)
# 标注 N=256 端点
p_end = pts_g[-1]
ax1.annotate(f"N={p_end[0]}: {p_end[1]:.2f}×", xy=p_end, xytext=(-48, 16),
             textcoords="offset points", fontsize=7.6, fontweight="bold", color="#1F4E79",
             arrowprops=dict(arrowstyle="->", lw=0.7, color="#1F4E79"))
ax1.set_xlabel("矩阵规模 N", fontsize=FS_AXIS)
ax1.set_ylabel("相对周期开销（×）", fontsize=FS_AXIS)
ax1.set_ylim(0.95, 1.85)
ax1.set_title("(a) 编译期自动插桩（硬件周期口径）", fontsize=FS_PANEL, fontweight="bold", pad=6, color=C_INK)
ax1.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#D1D5DB", fontsize=FS_LEG)

def fit_a_plus_c_over_n(pts):
    """两参数最小二乘拟合 a + c/N（包含小规模固定启动项与 O(1/N) 阶项）。"""
    n = np.array([p[0] for p in pts], dtype=float)
    y = np.array([p[1] for p in pts], dtype=float)
    X = np.vstack([np.ones_like(n), 1.0 / n]).T
    a, c = np.linalg.lstsq(X, y, rcond=None)[0]
    return float(a), float(c)


# (b) 通用随机投影原语：Cholesky / LU（独立程序墙钟口径）
for kern, lbl, col, mk, ls in [
    ("cholesky", "Cholesky", "#C0392B", "o", "-"),
    ("lu",       "LU",       "#2E7D32", "s", "--"),
]:
    pts = sorted(data[kern])
    a, c = fit_a_plus_c_over_n(pts)
    nn = np.linspace(min(p[0] for p in pts), max(p[0] for p in pts), 200)
    ax2.plot(nn, a + c / nn, color=col, ls=ls, lw=1.5, zorder=2)
    ax2.scatter([p[0] for p in pts], [p[1] for p in pts],
                s=34, marker=mk, facecolor="white", edgecolor=col, lw=1.2, zorder=4,
                label=f"{lbl}（{a:.2f} + {c:.1f}/N）")

ax2.axhline(1.20, color="#555555", ls="-.", lw=0.85, zorder=1)
ax2.text(max(p[0] for p in data["cholesky"]), 1.215, "1.20×", ha="right", va="bottom",
         fontsize=7.3, color="#444444")
ax2.axhline(1.0, color="#6B7280", ls=":", lw=0.8, zorder=1)
ax2.set_xlabel("矩阵规模 N", fontsize=FS_AXIS)
ax2.set_ylabel("相对墙钟开销（×）", fontsize=FS_AXIS)
ax2.set_ylim(0.95, 1.45)
ax2.set_title("(b) 通用随机投影原语（墙钟口径）", fontsize=FS_PANEL, fontweight="bold", pad=6, color=C_INK)
ax2.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#D1D5DB", fontsize=FS_LEG)

fig.tight_layout()
save_fig(fig, "fig4_2_verify_overhead_vs_n")
