#!/usr/bin/env python3
"""图1.3 近地轨道故障率 λ(t) 随在轨时间的变化与累积期望故障数 N(t)。
对标 CHREC (ACM TRETS'12) Fig.7 & FPL'09 Fig.3：
统一四框细黑边、清除 STIX 混排、规范中文字体与对齐排版、留白均衡。
"""
import csv
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from paper_plot_style import *

TS = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/results/rq9_orbit_timeseries.csv"
B_THRESH, L_MAX = 26000.0, 2.0
LAM_QUIET, RATIO = 4.31008e-05, 200.0

rows = [r for r in csv.DictReader(open(TS)) if r["orbit"] == "sampex"]
T = [float(r["t_s"]) for r in rows]
B = [float(r["b_nt"]) for r in rows]
L = [float(r["l_shell"]) for r in rows]
belt = [b for b, l in zip(B, L) if l < L_MAX and b < B_THRESH]
b_min = min(belt)
span = B_THRESH - b_min


def lam(b, l):
    if l < L_MAX and b < B_THRESH:
        depth = min(1.0, max(0.0, (B_THRESH - b) / span))
    else:
        depth = 0.0
    return LAM_QUIET * RATIO ** depth, depth


LAMS, DEPTHS = zip(*[lam(b, l) for b, l in zip(B, L)])
tmin = [t / 60.0 for t in T]

PERIOD = 96.58
WIN = 4 * PERIOD
sel = [i for i, t in enumerate(tmin) if t <= WIN]
tt = np.array([tmin[i] for i in sel])
ll = np.array([LAMS[i] for i in sel])
cum = np.concatenate([[0.0], np.cumsum(0.5 * (ll[:-1] + ll[1:]) * np.diff(tt) * 60.0)])

# SAA 区段
segs = []
in_seg = False
for i in sel:
    if DEPTHS[i] > 0 and not in_seg:
        seg_start, in_seg = tmin[i], True
    elif DEPTHS[i] == 0 and in_seg:
        segs.append((seg_start, tmin[i]))
        in_seg = False
if in_seg:
    segs.append((seg_start, tmin[sel[-1]]))

widest = max(segs, key=lambda ab: ab[1] - ab[0])

fig, (ax1, ax2) = plt.subplots(
    2, 1, sharex=True, figsize=(6.2, 4.15),
    gridspec_kw=dict(height_ratios=[1.35, 1.0], hspace=0.14)
)

C_LINE = C_BLUE
C_SAA = C_BLUE_L

for ax in (ax1, ax2):
    style_axes(ax, grid_axis="y")
    for a, b in segs:
        ax.axvspan(a, b, color=C_SAA, lw=0, zorder=1)

# ---- (a) 故障率 λ(t) ----
ax1.semilogy(tt, ll, color=C_LINE, lw=1.6, zorder=3)
ax1.axhline(LAM_QUIET, color="#6B7280", ls=":", lw=0.9, zorder=2)
ax1.text(WIN - 6, LAM_QUIET * 1.28, "平静期基准", ha="right", va="bottom",
         fontsize=7.2, color="#4B5563")

lam_max = float(ll.max())
ax1.set_ylim(LAM_QUIET * 0.45, lam_max * 4.2)
ax1.set_yticks([1e-4, 1e-3, 1e-2])
ax1.yaxis.set_minor_formatter(mticker.NullFormatter())

# SAA 区段顶部标注（视觉居中于峰值上方留白处，不顶框）
xc = (widest[0] + widest[1]) / 2.0
ax1.annotate("南大西洋异常区", xy=(xc, lam_max * 1.05), xytext=(xc, lam_max * 1.85),
             ha="center", va="bottom", fontsize=7.2, color=C_BLUE, fontweight="bold",
             arrowprops=dict(arrowstyle="-", lw=0.7, color=C_BLUE))

# 峰值 ≈ 200× 平静期 双头箭头
i_pk = int(np.argmax(ll))
x_pk, y_pk = tt[i_pk], ll[i_pk]
x_ar = x_pk + 22.0
ax1.annotate("", xy=(x_ar, y_pk), xytext=(x_ar, LAM_QUIET),
             arrowprops=dict(arrowstyle="<->", color="#374151", lw=0.85))
ax1.text(x_ar + 5, (y_pk * LAM_QUIET) ** 0.5, "约 200×",
         ha="left", va="center", fontsize=7.2, fontweight="bold", color="#1F2937")

ax1.text(0.02, 0.92, "(a) SAMPEX 近地轨道剖面", transform=ax1.transAxes,
         ha="left", va="top", fontsize=8.6, fontweight="bold", color="#111827")

ax1.set_ylabel("故障率 λ(t)（次/秒）", fontsize=FS_AXIS)
ax1.set_xlim(0, WIN)

# ---- (b) 累积期望故障数 N(t) ----
ax2.plot(tt, cum, color=C_LINE, lw=1.6, zorder=3)
ax2.set_ylim(0, cum[-1] * 1.22)
ax2.set_ylabel("累积期望故障数（次）", fontsize=FS_AXIS)
ax2.set_xlabel("在轨时间（分钟）", fontsize=FS_AXIS)
ax2.text(0.02, 0.91, "(b) 累积期望故障数 N(t)", transform=ax2.transAxes,
         ha="left", va="top", fontsize=8.6, fontweight="bold", color="#111827")

# 单次过境净增
i0 = int(np.argmin(np.abs(tt - widest[0])))
i1 = int(np.argmin(np.abs(tt - widest[1])))
v0, v1 = float(cum[i0]), float(cum[i1])
x_ar2 = widest[1] + 9.0
ax2.annotate("", xy=(x_ar2, v1), xytext=(x_ar2, v0),
             arrowprops=dict(arrowstyle="<->", color="#374151", lw=0.85))
ax2.text(x_ar2 + 6, (v0 + v1) / 2.0 - 0.15, f"单次过境 +{v1 - v0:.1f} 次",
         ha="left", va="center", fontsize=7.2, color="#1F2937")

# 终点累计
ax2.annotate(f"4 周期累计 {cum[-1]:.1f} 次", xy=(tt[-1] - 1, cum[-1]),
             xytext=(WIN - 14, cum[-1] * 1.08),
             ha="right", va="center", fontsize=7.2, fontweight="bold", color=C_LINE,
             arrowprops=dict(arrowstyle="->", lw=0.7, color=C_LINE))

# 平静期平台标注
ax2.text(145, v0 * 0.35, "平静期平台", ha="center", va="center", fontsize=7.2, color="#4B5563")

# 严格对齐上下子图纵轴标题
fig.align_ylabels([ax1, ax2])
fig.tight_layout()
save_fig(fig, "fig1_3_leo_lambda_timeseries")
