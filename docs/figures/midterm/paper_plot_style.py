# paper_plot_style.py — 中期报告全部 11 张图的统一出版级视觉规范 v3
# 字体：Noto Sans CJK SC（思源黑体 Regular + Bold，中西文同源无衬线，无混排基线跳变）
# 数学公式：mathtext.fontset = dejavusans（无衬线数学，与正文思源黑体视觉一致）
# 配色：IEEE/ACM 顶会高对比低饱和打印色板（钢蓝 #1F4E79 + 砖红 #C0392B + 森林绿 #2E7D32）
# 边框：数据图统一四边细黑框 0.75pt (#222222) + 浅灰虚线网格 (#D8DCE2)
# 宽度：单列/紧凑图 5.8in，双子图/宽表图 7.4in，架构/原理图 8.2in（等比缩放进正文后字号完全一致）
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

FIG_DIR = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/docs/figures/midterm"

for _f in ("NotoSansCJKsc-Regular.otf", "NotoSansCJKsc-Bold.otf"):
    font_manager.fontManager.addfont(os.path.join(FIG_DIR, "fonts", _f))

# ---- 统一字号阶梯 ----
FS_PANEL = 8.6   # 子图标题 (a)/(b)
FS_AXIS  = 8.8   # 坐标轴标题
FS_TICK  = 7.8   # 坐标轴刻度
FS_LEG   = 7.5   # 图例
FS_ANNO  = 7.4   # 图内标注
FS_SMALL = 7.2   # 次级/角注
FS       = FS_AXIS  # 兼容旧引用

# ---- 统一顶会低饱和高对比色板 ----
C_BLUE   = "#1F4E79"   # 主色：本文方法 / 主曲线 / 核心高亮
C_BLUE_L = "#EBF3FA"   # 极浅钢蓝底（示意图高亮块）
C_BLUE_M = "#7FA4C4"   # 中浅钢蓝（辅助柱/访存类）
C_RED    = "#C0392B"   # 强调/警示：基线 / 故障 / 退化 / 删除
C_RED_L  = "#FDF2F0"   # 极浅红底（示意图失败/边界）
C_GREEN  = "#2E7D32"   # 第三系列 / 正向变体
C_SAND   = "#C9943E"   # 第四系列（数据组装，低饱和暖沙）

C_INK    = "#111827"   # 主文字（近黑）
C_TEXT   = "#1F2937"   # 次主文字
C_SUB    = "#4B5563"   # 说明灰
C_MUTED  = "#6B7280"   # 弱灰
C_SPINE  = "#222222"   # 坐标轴边框
C_GRID   = "#D8DCE2"   # 浅灰虚线网格
C_BORDER = "#9CA3AF"   # 示意图普通灰框
C_BG_N   = "#F7F8FA"   # 示意图极浅灰底
C_BG_S   = "#ECEFF3"   # 示意图阴影/事件底

# 兼容旧变量名
C_OURS   = C_BLUE
C_BASE   = C_RED
C_POS    = C_GREEN
C_PURPLE = "#7B4F8B"
C_BLACK  = "#000000"
C_GREY_D = C_SUB
C_GREY_M = C_MUTED
C_GREY_L = "#D1D5DB"
SERIES   = [C_BLUE, C_RED, C_GREEN, C_SAND, C_GREY_L, C_INK]

matplotlib.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Noto Sans CJK SC", "DejaVu Sans", "sans-serif"],
    "svg.fonttype": "none",
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.size": FS_AXIS,
    "axes.labelsize": FS_AXIS,
    "axes.titlesize": FS_PANEL,
    "axes.titlecolor": C_INK,
    "axes.labelcolor": C_INK,
    "axes.edgecolor": C_SPINE,
    "axes.linewidth": 0.75,
    "axes.spines.top": True,
    "axes.spines.right": True,
    "axes.spines.bottom": True,
    "axes.spines.left": True,
    "xtick.labelsize": FS_TICK,
    "ytick.labelsize": FS_TICK,
    "xtick.color": C_INK,
    "ytick.color": C_INK,
    "xtick.direction": "out",
    "ytick.direction": "out",
    "xtick.major.size": 3.0,
    "ytick.major.size": 3.0,
    "xtick.major.width": 0.75,
    "ytick.major.width": 0.75,
    "legend.fontsize": FS_LEG,
    "legend.frameon": True,
    "legend.facecolor": "white",
    "legend.edgecolor": "#D1D5DB",
    "legend.framealpha": 0.96,
    "lines.linewidth": 1.65,
    "lines.markersize": 5.0,
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "axes.unicode_minus": False,
    "mathtext.fontset": "dejavusans",
})


def style_axes(ax, grid_axis="both"):
    """数据图统一四边细黑框 + 浅灰虚线网格 + 统一刻度样式。"""
    for sp in ("top", "right", "bottom", "left"):
        ax.spines[sp].set_visible(True)
        ax.spines[sp].set_linewidth(0.75)
        ax.spines[sp].set_color(C_SPINE)
    ax.tick_params(axis="both", labelsize=FS_TICK, colors=C_INK, width=0.75, length=3.0)
    if grid_axis in ("both", "x", "y"):
        ax.grid(True, axis=grid_axis, which="major", color=C_GRID, ls="--", lw=0.55, zorder=0)
        ax.set_axisbelow(True)


def save_fig(fig, name, pad=0.06):
    """出版级三格式导出：PDF（Type42）、SVG（可编辑文本）、PNG（300dpi）。"""
    fig.savefig(f"{FIG_DIR}/{name}.pdf", bbox_inches="tight", pad_inches=pad)
    fig.savefig(f"{FIG_DIR}/{name}.svg", bbox_inches="tight", pad_inches=pad)
    fig.savefig(f"{FIG_DIR}/{name}.png", bbox_inches="tight", pad_inches=pad)
    plt.close(fig)
    print(f"saved: {FIG_DIR}/{name}.pdf/.svg/.png")


def style_bar(bar, fill):
    bar.set_facecolor(fill)
    bar.set_edgecolor(C_SPINE)
    bar.set_linewidth(0.70)
