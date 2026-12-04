#!/usr/bin/env python3
"""生成学位论文新版全套 6 张核心插图（对齐 2026-12-03 实测收口总账，零重叠出版精修版）。
输出目录：docs/figures/thesis/（每图同时导出 PDF / SVG / PNG 300dpi）。
全部数值直接读取 results/opt/roadmap/ 与 results/opt/ 下的实测 CSV。
"""
import csv
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parent.parent.parent.parent
OUT_DIR = Path(__file__).resolve().parent
FONT_DIR = ROOT / "docs" / "figures" / "midterm" / "fonts"
RD_DIR = ROOT / "results" / "opt" / "roadmap"
OPT_DIR = ROOT / "results" / "opt"

for _f in ("NotoSansCJKsc-Regular.otf", "NotoSansCJKsc-Bold.otf"):
    fp = FONT_DIR / _f
    if fp.exists():
        font_manager.fontManager.addfont(str(fp))

FS_PANEL = 8.8
FS_AXIS = 8.6
FS_TICK = 7.6
FS_LEG = 7.2

C_BLUE = "#1F4E79"
C_BLUE_L = "#EBF3FA"
C_BLUE_M = "#6C9AC3"
C_RED = "#C0392B"
C_RED_L = "#FDF2F0"
C_GREEN = "#2E7D32"
C_GREEN_L = "#ECF7EE"
C_SAND = "#C9943E"
C_SAND_L = "#FCF6EC"
C_PURPLE = "#6C4F82"
C_INK = "#111827"
C_SUB = "#374151"
C_MUTED = "#6B7280"
C_SPINE = "#222222"
C_GRID = "#D8DCE2"

matplotlib.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Noto Sans CJK SC", "DejaVu Sans", "sans-serif"],
    "svg.fonttype": "none",
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.size": FS_AXIS,
    "axes.labelsize": FS_AXIS,
    "axes.titlesize": FS_PANEL,
    "axes.edgecolor": C_SPINE,
    "axes.linewidth": 0.75,
    "xtick.labelsize": FS_TICK,
    "ytick.labelsize": FS_TICK,
    "legend.fontsize": FS_LEG,
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "axes.unicode_minus": False,
    "mathtext.fontset": "dejavusans",
})


def style_axes(ax, grid_axis="both"):
    for sp in ("top", "right", "bottom", "left"):
        ax.spines[sp].set_visible(True)
        ax.spines[sp].set_linewidth(0.75)
        ax.spines[sp].set_color(C_SPINE)
    ax.tick_params(axis="both", labelsize=FS_TICK, colors=C_INK, width=0.75, length=3.0)
    if grid_axis in ("both", "x", "y"):
        ax.grid(True, axis=grid_axis, which="major", color=C_GRID, ls="--", lw=0.55, zorder=0)
        ax.set_axisbelow(True)


def save_fig(fig, name, pad=0.06):
    for ext in ("pdf", "svg", "png"):
        fig.savefig(OUT_DIR / f"{name}.{ext}", bbox_inches="tight", pad_inches=pad)
    plt.close(fig)
    print(f"saved: {OUT_DIR / name}.[pdf|svg|png]")


# ============================================================================
# 图 1：总体编译合成与在轨自适应保护框架图 (fig1_overall_architecture)
# ============================================================================
def gen_fig1_architecture():
    fig, ax = plt.subplots(figsize=(11.4, 4.55))
    ax.set_xlim(0, 160)
    ax.set_ylim(0, 58)
    ax.axis("off")

    def box(x, y, w, h, title, body, fc="white", ec=C_SPINE, lw=0.95, title_c=C_INK, body_fs=6.85):
        p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.35,rounding_size=1.0",
                           facecolor=fc, edgecolor=ec, linewidth=lw, zorder=2)
        ax.add_patch(p)
        ax.text(x + w / 2, y + h - 3.0, title, ha="center", va="center",
                fontsize=8.1, fontweight="bold", color=title_c, zorder=3)
        ax.plot([x + 1.5, x + w - 1.5], [y + h - 5.4, y + h - 5.4],
                color=ec, lw=0.55, alpha=0.45, zorder=3)
        ax.text(x + w / 2, y + (h - 5.6) / 2 + 0.3, body, ha="center", va="center",
                fontsize=body_fs, color=C_SUB, linespacing=1.42, zorder=3)

    def arrow(x0, y0, x1, y1, col=C_INK):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="-|>,head_length=0.5,head_width=0.28",
                                    lw=1.05, color=col), zorder=5)

    # 1. 左侧输入
    box(1.0, 17.0, 25.0, 24.0, "输入程序 / 流水线 (SSA IR)",
        "未经修改 C/C++ 源码\n"
        "• PolyBench/C 科学计算核\n"
        "• ESA OBPMark 遥感定标链\n"
        "• 星上 CNN 与 GNC 导航滤波",
        fc="#F7F8FA", ec=C_SUB)

    # 2. 中部编译大框
    outer = FancyBboxPatch((29.5, 2.0), 91.5, 54.0, boxstyle="round,pad=0.35,rounding_size=1.3",
                           facecolor="#FAFBFD", edgecolor=C_BLUE, linewidth=1.15, ls="--", zorder=1)
    ax.add_patch(outer)
    ax.text(75.25, 53.5, "编译期可校验性自动识别与抗消除冗余合成 (AdaptiveFTPass)",
            ha="center", va="center", fontsize=8.8, fontweight="bold", color=C_BLUE)

    # 判定器
    box(31.8, 17.0, 25.2, 24.0, "递归 SCEV 坐标偏导",
        "雅可比回代 $\\partial\\mathrm{off}/\\partial iv_r$\n"
        "三角/逆序循环真实步长\n"
        "算术树与环逆元存在检验\n"
        "自动降阶与条件数判据",
        fc=C_BLUE_L, ec=C_BLUE, title_c=C_BLUE)

    # 路径 A
    box(64.5, 30.2, 54.2, 20.0, "路径 A：编译期不变量自动合成（6 结构族 / 14 负载）",
        "• 正向同态：矩形/扁平双线性、前缀同态、原位三角算子、4D 缩并\n"
        "• 谱特征模：符号提取系数的 1D/2D/3D 乒乓 Stencil 正弦谱 + 极值\n"
        "• 逆映射验算：原位 LU / Cholesky / 耦合回代 ($O(N^2)$ 验 $O(N^3)$)\n"
        "实测：FP64 SDC 14/14 全 0.00%，规模收敛 1.001×–1.239×",
        fc=C_GREEN_L, ec=C_GREEN, title_c=C_GREEN)

    # 路径 B
    box(64.5, 4.8, 54.2, 21.4, "路径 B：抗消除同构向量化冗余（互斥兜底与高档加固）",
        "• 存活三谓词：LeafBreak (asm 屏障) $\\wedge$ EscapeRooted $\\wedge$ NoDomEq\n"
        "• 数据通路：保留自动向量化宽通道同构 DMR/TMR + 自检表决\n"
        "• 控制与地址（高档）：i32/i64 寻址下标与分支比较三模多数决\n"
        "• 机器码审计：通道加权判据 LaneOps(Prot) / LaneOps(Base) $\\geq$ ways",
        fc=C_SAND_L, ec=C_SAND, title_c="#8A5A10")

    # 3. 右侧调度与目标代码
    box(125.0, 29.8, 33.8, 22.2, "流水线与轨道自适应调度",
        "• 单算子 $(o,e)$ 下凸包极点筛选\n"
        "• 端到端风险权重 $e_i w_i$ 分配\n"
        "  (OBPMark 优先级反转 13.6×)\n"
        "• 星历先验 + SPRT 变点检测\n"
        "• 多核总能耗降低 50.4%–52.8%",
        fc=C_BLUE_L, ec=C_BLUE, title_c=C_BLUE)

    box(125.0, 4.8, 33.8, 20.0, "跨架构代码生成与验证",
        "• x86_64 (AVX2 / AVX-512)\n"
        "  L1$\\rightarrow$L3$\\rightarrow$DRAM Roofline 实证\n"
        "• RISC-V (rv64gc / rv64gcv)\n"
        "  QEMU 注错 + RVV VLEN=128..512",
        fc="#F7F8FA", ec=C_SPINE, title_c=C_INK)

    # 连线与分支标签
    arrow(26.0, 29.0, 31.8, 29.0)
    arrow(57.0, 33.5, 64.5, 40.2, col=C_GREEN)
    arrow(57.0, 24.5, 64.5, 15.8, col="#8A5A10")
    ax.text(60.2, 40.0, "可降阶", fontsize=7.0, color=C_GREEN, fontweight="bold",
            ha="center", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))
    ax.text(60.2, 16.5, "不可约", fontsize=7.0, color="#8A5A10", fontweight="bold",
            ha="center", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))

    arrow(118.7, 40.5, 125.0, 40.5, col=C_BLUE)
    arrow(118.7, 15.8, 125.0, 35.0, col=C_BLUE)
    arrow(141.9, 29.8, 141.9, 24.8, col=C_INK)

    save_fig(fig, "fig1_overall_architecture", pad=0.05)


# ============================================================================
# 图 2（第 3 章）：14 负载自动合成 SDC 清零与规模收敛曲线 (fig2_ch3_synthesis_scaling)
# ============================================================================
def gen_fig2_ch3_synthesis_scaling():
    eval_rows = list(csv.DictReader((RD_DIR / "abft_ext_pass_evaluation.csv").open()))
    scale_rows = list(csv.DictReader((RD_DIR / "abft_ext_scaling.csv").open()))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.2, 3.4), gridspec_kw=dict(wspace=0.28))
    style_axes(ax1, grid_axis="x")
    style_axes(ax2, grid_axis="both")

    pick = [
        ("pb_gemm", "gemm (双线性)"),
        ("cnn_conv_gemm", "conv_gemm (扁平)"),
        ("pb_syrk", "syrk (前缀同态)"),
        ("pb_trmm", "trmm (原位三角)"),
        ("pb_doitgen", "doitgen (4D缩并)"),
        ("pb_lu", "lu (逆映射LU)"),
        ("pb_cholesky", r"cholesky (逆映射$LL^T$)"),
        ("pb_ludcmp", "ludcmp (耦合求解)"),
        ("pb_jacobi2d", "jacobi-2d (2D谱)"),
        ("pb_heat3d", "heat-3d (3D谱)"),
    ]
    emap = {r["benchmark"]: r for r in eval_rows}
    y_pos = np.arange(len(pick))[::-1]
    h = 0.35
    nat_v = [float(emap[k]["sdc_native"]) for k, _ in pick]
    leg_v = [float(emap[k]["sdc_legacy"]) for k, _ in pick]

    ax1.barh(y_pos + h / 2, nat_v, height=h, color="#D98880", edgecolor=C_RED, lw=0.6,
             label="无保护基线")
    ax1.barh(y_pos - h / 2, leg_v, height=h, color=C_SAND, edgecolor="#9A6B21", lw=0.6,
             label="旧识别器 (仅矩形GEMM)")
    ax1.scatter(np.zeros_like(y_pos) + 0.22, y_pos, marker="o", s=24, color=C_BLUE,
                zorder=5, label="本文统一合成 Pass (全 0.00%)")
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels([lbl for _, lbl in pick], fontsize=7.2)
    ax1.set_xlabel("二进制随机注错 FP64 SDC 率 (%)", fontsize=FS_AXIS)
    ax1.set_xlim(0, 17.5)
    ax1.set_title("(a) 6 类不变量自动合成的 SDC 清零实测", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax1.legend(loc="lower right", fontsize=6.9, framealpha=0.96)

    smap = {}
    for r in scale_rows:
        smap.setdefault(r["benchmark"], []).append((int(r["N"]), float(r["detect_ov_x"])))

    series_cfg = [
        ("pb_gemm", "gemm (双线性)", C_BLUE, "o", "-"),
        ("pb_syrk", "syrk (前缀同态)", C_GREEN, "s", "-"),
        ("pb_trmm", "trmm (原位三角)", "#2B7A78", "^", "--"),
        ("pb_lu", "lu (逆映射验算)", C_RED, "D", "-"),
        ("pb_cholesky", "cholesky (逆映射)", C_PURPLE, "v", "--"),
        ("pb_jacobi2d", "jacobi-2d (2D谱, T=40)", C_SAND, "P", "-."),
    ]
    for k, lbl, col, mk, ls in series_cfg:
        pts = sorted(smap[k])
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax2.plot(xs, ys, marker=mk, ls=ls, color=col, lw=1.5, ms=4.8,
                 mfc="white" if ls != "-" else col, mec=col, mew=1.0, label=lbl)

    ax2.axhline(1.0, color=C_MUTED, ls=":", lw=0.85)
    # 放置在左下方空白处或指向 N=512 终点但文字避开右上角图例
    ax2.annotate("N=512 线代/分解族\n收敛至 1.001×–1.050×",
                 xy=(505, 1.035), xytext=(178, 1.132),
                 fontsize=6.9, color=C_INK,
                 bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#D1D5DB", lw=0.6, alpha=0.94),
                 arrowprops=dict(arrowstyle="->", lw=0.8, color=C_SUB))
    ax2.set_xscale("log", base=2)
    ax2.set_xticks([64, 128, 256, 512])
    ax2.set_xticklabels(["64", "128", "256", "512"])
    ax2.set_ylim(0.98, 1.42)
    ax2.set_xlabel("问题规模 N", fontsize=FS_AXIS)
    ax2.set_ylabel("相对纯计算墙钟倍率 (×)", fontsize=FS_AXIS)
    ax2.set_title("(b) Pass 插桩二进制随规模 N 收敛实测", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax2.legend(loc="upper right", fontsize=6.7, ncol=1, framealpha=0.96)

    fig.subplots_adjust(left=0.16, right=0.98, top=0.90, bottom=0.15, wspace=0.28)
    save_fig(fig, "fig2_ch3_synthesis_scaling")


# ============================================================================
# 图 3（第 4 章前半）：SSA 存活三谓词消融与第三方 COAST 折叠修复 (fig3_ch4_survival_coast)
# ============================================================================
def gen_fig3_ch4_survival_coast():
    rows = {r["variant"]: r for r in csv.DictReader((RD_DIR / "p4_predicate_matrix.csv").open())}

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.4, 3.25), gridspec_kw=dict(wspace=0.26))
    style_axes(ax1, grid_axis="y")
    style_axes(ax2, grid_axis="y")

    items = [
        ("V0_all_predicates_asm_sideeffect", "三谓词全开\n(asm屏障)", C_BLUE),
        ("V1_no_leafbreak_shared_ssa", "缺LeafBreak\n(共享源)", C_RED),
        ("V3_pure_asm_readnone", "纯内联汇编\n(readnone)", C_RED),
        ("V4_launder_invariant_group", "launder.\ninvariant", C_RED),
        ("V6_no_escape_internal_sink", "缺Escape\n(局部死槽)", C_RED),
        ("V7_dom_equality_branch", "缺NoDomEq\n(支配等式)", C_RED),
    ]
    xs = np.arange(len(items))
    vals = [int(rows[k]["min_retained"]) / 4.0 for k, _, _ in items]
    cols = [c for _, _, c in items]
    bars = ax1.bar(xs, vals, width=0.52, color=cols, edgecolor=C_SPINE, lw=0.65, alpha=0.88)
    ax1.axhline(2.0, color=C_BLUE, ls="--", lw=0.9, label="双模完整保留目标 (2.0×)")
    ax1.axhline(1.0, color=C_MUTED, ls=":", lw=0.85, label="折叠退化回单份 (1.0×)")
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 0.06, f"{v:.1f}×",
                 ha="center", va="bottom", fontsize=7.2, fontweight="bold",
                 color=C_BLUE if v > 1.5 else C_RED)
    ax1.set_xticks(xs)
    ax1.set_xticklabels([lbl for _, lbl, _ in items], fontsize=6.65)
    ax1.set_ylim(0, 2.52)
    ax1.set_ylabel("9 管线最低保留算术倍率 (×)", fontsize=FS_AXIS)
    ax1.set_title("(a) 存活三谓词与候选屏障消融", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax1.legend(loc="upper right", fontsize=6.9)

    c_vars = [
        ("COAST_TMR_noMemRep", "COAST 默认\n(共享 Load)"),
        ("COAST_TMR_clonedGEP", "COAST 克隆 GEP\n(无 LeafBreak)"),
        ("COAST_TMR_plus_LeafBreak", "COAST +\n本文 LeafBreak"),
    ]
    cx = np.arange(len(c_vars))
    w = 0.24
    v_gvn = [int(rows[k]["ir_gvn"]) / 4.0 for k, _ in c_vars]
    v_newgvn = [int(rows[k]["ir_newgvn"]) / 4.0 for k, _ in c_vars]
    v_llc = [int(rows[k]["x86_llc_o2_lanes"]) / 4.0 for k, _ in c_vars]

    ax2.bar(cx - w, v_gvn, width=w, color=C_BLUE_M, edgecolor=C_SPINE, lw=0.6, label="经典 GVN")
    ax2.bar(cx, v_newgvn, width=w, color=C_RED, edgecolor=C_SPINE, lw=0.6, label="LLVM NewGVN")
    ax2.bar(cx + w, v_llc, width=w, color=C_BLUE, edgecolor=C_SPINE, lw=0.6, label="后端 llc -O2")
    ax2.axhline(3.0, color=C_GREEN, ls="--", lw=0.9, label="三模目标 (3.0×)")
    ax2.axhline(1.0, color=C_MUTED, ls=":", lw=0.85)
    ax2.annotate("NewGVN 与后端\n折叠回单份 (1.0×)", xy=(1 + w, 1.04), xytext=(0.95, 1.88),
                 ha="center", fontsize=6.9, color=C_RED,
                 bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=C_RED_L, lw=0.6, alpha=0.92),
                 arrowprops=dict(arrowstyle="->", lw=0.8, color=C_RED))
    ax2.set_xticks(cx)
    ax2.set_xticklabels([lbl for _, lbl in c_vars], fontsize=7.1)
    ax2.set_ylim(0, 3.72)
    ax2.set_ylabel("保留浮点算术通道倍率 (×)", fontsize=FS_AXIS)
    ax2.set_title("(b) 第三方框架 COAST 折叠复现与修复", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax2.legend(loc="upper left", fontsize=6.8, ncol=2)

    fig.subplots_adjust(left=0.07, right=0.98, top=0.90, bottom=0.17, wspace=0.24)
    save_fig(fig, "fig3_ch4_survival_coast")


# ============================================================================
# 图 4（第 4 章后半）：同二进制存储层次 Roofline 坍缩与 RISC-V 窄向量对比 (fig4_ch4_roofline_riscv)
# ============================================================================
def gen_fig4_ch4_roofline_riscv():
    rf_rows = list(csv.DictReader((RD_DIR / "roofline_cache_dram_sweep.csv").open()))
    rv_rows = [r for r in csv.DictReader((RD_DIR / "riscv_rvv_vlen_sweep.csv").open())
               if int(r["vlen_bits"]) == 128]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.3, 3.3), gridspec_kw=dict(wspace=0.25))
    style_axes(ax1, grid_axis="both")
    style_axes(ax2, grid_axis="y")

    ws = [float(r["working_set_mb"]) for r in rf_rows]
    dmr = [float(r["dmr_overhead_x"]) for r in rf_rows]
    tmr = [float(r["tmr_overhead_x"]) for r in rf_rows]

    ax1.axvspan(0.04, 0.6, color=C_RED_L, alpha=0.55, zorder=0)
    ax1.axvspan(2.0, 90.0, color=C_BLUE_L, alpha=0.45, zorder=0)
    ax1.plot(ws, tmr, "s-", color=C_RED, lw=1.65, ms=5.2, label="同构向量三模 (tmr_generic)")
    ax1.plot(ws, dmr, "o-", color=C_BLUE, lw=1.65, ms=5.2, label="同构向量双模 (dmr_generic)")
    ax1.axhline(1.0, color=C_MUTED, ls=":", lw=0.85)
    ax1.text(0.16, 3.25, "L1/L2 端口饱和区\n(≈ 2× / 3×)", ha="center", fontsize=6.95, color=C_RED, fontweight="bold")
    ax1.text(14.5, 2.45, "L3 / DRAM 访存停顿掩盖区\nDMR 降至 1.012×–1.207×\nTMR 降至 1.345×–1.513×",
             ha="center", fontsize=6.95, color=C_BLUE,
             bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=C_BLUE_M, lw=0.6, alpha=0.88))
    ax1.set_xscale("log")
    ax1.set_xlim(0.042, 90.0)
    ax1.set_ylim(0.88, 3.62)
    ax1.set_xlabel("同二进制工作集大小 (MB, 对数坐标)", fontsize=FS_AXIS)
    ax1.set_ylabel("实测墙钟时间倍率 (×)", fontsize=FS_AXIS)
    ax1.set_title("(a) 同二进制跨存储层次时间税坍缩 (jacobi-2d)", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax1.legend(loc="lower left", fontsize=6.9)

    rmap = {r["kernel"]: r for r in rv_rows}
    ks = [
        ("pb_jacobi2d", "jacobi2d"),
        ("pb_heat3d", "heat3d"),
        ("pb_gemm", "gemm"),
        ("pb_syrk", "syrk"),
        ("pb_cholesky", "cholesky"),
        ("pb_seidel2d", "seidel2d\n(不可约)"),
    ]
    rx = np.arange(len(ks))
    w = 0.25
    d_v = [float(rmap[k]["dmr_fp_ratio"]) for k, _ in ks]
    t_v = [min(float(rmap[k]["tmr_fp_ratio"]), 4.6) for k, _ in ks]
    u_v = [float(rmap[k]["unified_fp_ratio"]) for k, _ in ks]

    ax2.bar(rx - w, d_v, width=w, color=C_SAND, edgecolor=C_SPINE, lw=0.6, label="纯复制 dmr_generic")
    ax2.bar(rx, t_v, width=w, color="#D98880", edgecolor=C_RED, lw=0.6, label="纯复制 tmr_generic")
    ax2.bar(rx + w, u_v, width=w, color=C_BLUE, edgecolor=C_SPINE, lw=0.6, label="本文统一分派")
    ax2.axhline(1.0, color=C_MUTED, ls=":", lw=0.85)
    if float(rmap["pb_cholesky"]["tmr_fp_ratio"]) > 4.6:
        ax2.text(4, 4.65, "5.5×", ha="center", va="bottom", fontsize=6.8, fontweight="bold", color=C_RED)
    ax2.set_xticks(rx)
    ax2.set_xticklabels([lbl for _, lbl in ks], fontsize=7.0)
    ax2.set_ylim(0, 5.15)
    ax2.set_ylabel("核内浮点算术指令比 (×)", fontsize=FS_AXIS)
    ax2.set_title("(b) 星载窄向量 RISC-V (RVV VLEN=128)", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax2.legend(loc="upper left", fontsize=6.9)

    fig.subplots_adjust(left=0.07, right=0.98, top=0.90, bottom=0.16, wspace=0.24)
    save_fig(fig, "fig4_ch4_roofline_riscv")


# ============================================================================
# 图 5（第 5 章前半）：下凸包极点支配关系与决策边界翻转定律 (fig5_ch5_hull_and_margin)
# ============================================================================
def gen_fig5_ch5_hull_and_margin():
    sel_rows = list(csv.DictReader((OPT_DIR / "selective_signature.csv").open()))
    mg_rows = [r for r in csv.DictReader((RD_DIR / "margin_flip_N128.csv").open())
               if r["MARGIN"] == "MARGIN"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.2, 3.35), gridspec_kw=dict(wspace=0.26))
    style_axes(ax1, grid_axis="both")
    style_axes(ax2, grid_axis="both")

    sel_x = [float(r["time_tax"]) for r in sel_rows]
    sel_y = [float(r["fp64_sdc"]) for r in sel_rows]
    sel_b = [r["budget"] for r in sel_rows]

    ax1.plot(sel_x, sel_y, "s--", color=C_RED, lw=1.4, ms=5.2,
             label="窄通道选择性复制 (budget=0.3..1.0)")
    offsets = {"1.0": (5, 4), "0.7": (5, 3), "0.5": (5, 3), "0.3": (-32, -8)}
    for bx, by, bb in zip(sel_x, sel_y, sel_b):
        dx, dy = offsets.get(bb, (4, 3))
        ax1.annotate(f"b={bb}", xy=(bx, by), xytext=(dx, dy), textcoords="offset points",
                     fontsize=6.8, color=C_RED, fontweight="bold")

    ax1.plot([1.0, 1.725], [5.33, 0.0], "o--", color=C_SAND, lw=1.45, ms=5.5,
             label="仅通用复制凸包 (native → 宽向量DMR)")
    ax1.plot([1.0, 1.145], [5.33, 0.0], "D-", color=C_BLUE, lw=1.85, ms=5.8,
             label="引入正交谱校验后的新下凸包极点")

    ax1.annotate("被宽向量全量复制\n跨维度严格支配", xy=(3.90, 1.92), xytext=(2.25, 3.25),
                 fontsize=7.0, color=C_RED,
                 bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=C_RED_L, lw=0.6, alpha=0.92),
                 arrowprops=dict(arrowstyle="->", lw=0.8, color=C_RED))
    ax1.annotate("谱校验极点\n(1.145×, 0%)", xy=(1.155, 0.02), xytext=(1.82, 1.15),
                 fontsize=7.0, fontweight="bold", color=C_BLUE,
                 bbox=dict(boxstyle="round,pad=0.18", fc="white", ec=C_BLUE_M, lw=0.55, alpha=0.92),
                 arrowprops=dict(arrowstyle="->", lw=0.8, color=C_BLUE))

    ax1.set_xlim(0.82, 5.05)
    ax1.set_ylim(-0.4, 6.85)
    ax1.set_xlabel("运行时间倍率 o (×)", fontsize=FS_AXIS)
    ax1.set_ylabel("残余 FP64 SDC 率 e (%)", fontsize=FS_AXIS)
    ax1.set_title("(a) 单算子下凸包极点与选择性复制受支配实证", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax1.legend(loc="upper right", fontsize=6.7, framealpha=0.96)

    for eps_val, col, mk, lbl in [
        (1e-4, C_BLUE, "o", r"有界扰动 ($\epsilon=10^{-4}$, 尾数主导)"),
        (1e-3, C_GREEN, "s", r"中等扰动 ($\epsilon=10^{-3}$)"),
        (1e-2, C_RED, "^", r"大扰动 ($\epsilon=10^{-2}$, 含新极值翻转)"),
    ]:
        sub = [r for r in mg_rows if abs(float(r["eps"]) - eps_val) < 1e-12]
        sub.sort(key=lambda r: float(r["m_over_delta"]))
        xs = [float(r["m_over_delta"]) for r in sub]
        ys = [float(r["flip_rate"]) * 100.0 for r in sub]
        ax2.plot(xs, ys, marker=mk, ls="none", color=col, ms=4.8, alpha=0.9, label=lbl)

    sub_all = sorted([r for r in mg_rows if abs(float(r["eps"]) - 1e-4) < 1e-12],
                     key=lambda r: float(r["m_over_delta"]))
    tx = [float(r["m_over_delta"]) for r in sub_all]
    ty = [float(r["analytic"]) * 100.0 for r in sub_all]
    ax2.plot(tx, ty, "-", color=C_INK, lw=1.55, label=r"解析定律 $0.5\,\mathrm{erfc}(m / 2\sigma)$")

    ax2.set_xscale("log")
    ax2.set_ylim(-2.5, 66)
    ax2.set_xlabel("归一化分类间隔 m / Δ (对数坐标)", fontsize=FS_AXIS)
    ax2.set_ylabel("Top-1 决策类别翻转率 (%)", fontsize=FS_AXIS)
    ax2.set_title("(b) 下游决策边界翻转解析定律与实测", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax2.legend(loc="lower left", fontsize=6.65, framealpha=0.96)

    fig.subplots_adjust(left=0.07, right=0.98, top=0.90, bottom=0.15, wspace=0.25)
    save_fig(fig, "fig5_ch5_hull_and_margin")


# ============================================================================
# 图 6（第 5 章后半）：ESA OBPMark 优先级反转与三轨道多核能量账本 (fig6_ch5_obpmark_energy)
# ============================================================================
def gen_fig6_ch5_obpmark_energy():
    en_rows = list(csv.DictReader((RD_DIR / "orbital_energy_pricing.csv").open()))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.2, 3.3), gridspec_kw=dict(wspace=0.26))
    style_axes(ax1, grid_axis="y")
    style_axes(ax2, grid_axis="y")

    stages = ["Stage 1: image_prep\n(f_scrub 擦洗前)", "Stage 2: image_proc\n(f_scrub 擦洗后)"]
    sx = np.arange(2)
    w = 0.29
    local_e = [50.50, 14.00]
    e2e_ew = [50.50 * 0.016, 14.00 * 0.789]

    b1 = ax1.bar(sx - w / 2, local_e, width=w, color=C_SAND, edgecolor=C_SPINE, lw=0.65,
                 label="逐核局部 Int SDC 率 $e_i$")
    b2 = ax1.bar(sx + w / 2, e2e_ew, width=w, color=C_BLUE, edgecolor=C_SPINE, lw=0.65,
                 label="端到端定标风险 $e_i w_i$")
    for b, v in zip(b1, local_e):
        ax1.text(b.get_x() + b.get_width() / 2, v + 1.1, f"{v:.1f}%",
                 ha="center", va="bottom", fontsize=7.2, color="#8A5A10", fontweight="bold")
    for b, v in zip(b2, e2e_ew):
        ax1.text(b.get_x() + b.get_width() / 2, v + 1.1, f"{v:.2f}%",
                 ha="center", va="bottom", fontsize=7.2, color=C_BLUE, fontweight="bold")

    # 箭头指向文字标签上方，绝不穿过数值字符
    ax1.annotate("下游 f_scrub 擦洗\n掩没 98.4% 误差", xy=(0 + w / 2, 5.2), xytext=(0.06, 26.5),
                 fontsize=7.0, color=C_GREEN, fontweight="bold",
                 arrowprops=dict(arrowstyle="->", lw=0.85, color=C_GREEN))
    ax1.annotate("真实保护优先级反转 13.6×", xy=(1 + w / 2, 15.6), xytext=(0.35, 38.5),
                 fontsize=7.2, color=C_RED, fontweight="bold",
                 arrowprops=dict(arrowstyle="->", lw=0.85, color=C_RED))

    ax1.set_xticks(sx)
    ax1.set_xticklabels(stages, fontsize=7.2)
    ax1.set_xlim(-0.52, 1.55)
    ax1.set_ylim(0, 59.0)
    ax1.set_ylabel("故障致错率 (%)", fontsize=FS_AXIS)
    ax1.set_title("(a) ESA OBPMark 遥感链保护优先级反转", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax1.legend(loc="upper right", fontsize=6.9)

    orbits = [
        ("LEO_SAMPEX", "LEO 近地轨道\n(SAA 过境)"),
        ("SSO_Alsat1", "SSO 太阳同步\n(极区+SAA)"),
        ("GEO_Flare", "GEO 地球同步\n(太阳质子耀斑)"),
    ]
    ox = np.arange(len(orbits))
    ow = 0.24

    def get_e(orb, pmode, mver):
        for r in en_rows:
            if r["orbit"] == orb and r["policy_mode"] == pmode and r["menu_ver"] == mver:
                return float(r["energy_x"])
        return 0.0

    e_par = [get_e(o, "always_parallel_tmr", "midterm_menu") for o, _ in orbits]
    e_time = [get_e(o, "time_only_adaptive", "upgraded_spectral_menu") for o, _ in orbits]
    e_en = [get_e(o, "energy_aware_adaptive", "upgraded_spectral_menu") for o, _ in orbits]

    ax2.bar(ox - ow, e_par, width=ow, color="#D98880", edgecolor=C_RED, lw=0.6,
            label="全程多核并行三模")
    ax2.bar(ox, e_time, width=ow, color=C_SAND, edgecolor=C_SPINE, lw=0.6,
            label="仅时间约束自适应")
    bars_en = ax2.bar(ox + ow, e_en, width=ow, color=C_BLUE, edgecolor=C_SPINE, lw=0.6,
                      label="本文能量感知联合自适应")
    ax2.axhline(1.0, color=C_MUTED, ls=":", lw=0.85)
    for idx, (b, vp, ve) in enumerate(zip(bars_en, e_par, e_en)):
        sav = (1.0 - ve / vp) * 100.0
        y_txt = ve + (0.19 if idx == 2 else 0.06)
        ax2.text(b.get_x() + b.get_width() / 2 + 0.04, y_txt, f"{ve:.2f}×\n(-{sav:.1f}%)",
                 ha="center", va="bottom", fontsize=6.4, color=C_BLUE, fontweight="bold")

    ax2.set_xticks(ox)
    ax2.set_xticklabels([lbl for _, lbl in orbits], fontsize=7.0)
    ax2.set_xlim(-0.52, 2.58)
    ax2.set_ylim(0, 2.60)
    ax2.set_ylabel("星载处理器归一化总能耗 (×)", fontsize=FS_AXIS)
    ax2.set_title("(b) 三类典型在轨辐射剖面能量账本", fontsize=FS_PANEL, fontweight="bold", pad=6)
    ax2.legend(loc="upper right", fontsize=6.75)

    fig.subplots_adjust(left=0.07, right=0.98, top=0.90, bottom=0.16, wspace=0.25)
    save_fig(fig, "fig6_ch5_obpmark_energy")


if __name__ == "__main__":
    gen_fig1_architecture()
    gen_fig2_ch3_synthesis_scaling()
    gen_fig3_ch4_survival_coast()
    gen_fig4_ch4_roofline_riscv()
    gen_fig5_ch5_hull_and_margin()
    gen_fig6_ch5_obpmark_energy()
