#!/usr/bin/env python3
"""svg_schematic.py — 手写 SVG 示意图的微场景框架（vector-schematic-workflow 本机实现）。

同源双发：场景图 → 生产级 SVG（live text、1 单位=1pt、Noto Sans CJK SC）
                 → matplotlib 预览（PNG 检查 + PDF 导出，字体经 paper_plot_style 嵌入）。
纪律（vector-schematic-style-rules）：白底；≤2 饱和填充+唯一强调色；深色单墨 #1A1A1A；
正交走线；虚线单义；同类框同宽；容器标题进净空；框尺寸=标签实测宽度+padding。
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

INK = "#1A1A1A"
ACCENT = "#0072B2"        # 唯一强调色（本课题新组件）
ACCENT_FILL = "#E8F1F8"   # 强调淡填充
NEU_FILL = "#FFFFFF"      # 既有环节：白
NEU_EDGE = "#7F7F7F"
EXT_FILL = "#F5F5F5"      # 外部/输入：浅灰
FONT = "Noto Sans CJK SC"
_FDIR = "/home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft/docs/figures/midterm/fonts"
_FP = {False: FontProperties(fname=f"{_FDIR}/NotoSansCJKsc-Regular.otf"),
       True: FontProperties(fname=f"{_FDIR}/NotoSansCJKsc-Bold.otf")}

# 文字实测（72dpi ⇒ 1px = 1pt）
_mfig = plt.figure(figsize=(4, 4), dpi=72)
_mfig.canvas.draw()
_ren = _mfig.canvas.get_renderer()


def text_w(s, size, bold=False):
    t = matplotlib.text.Text(0, 0, s, fontproperties=_FP[bold].copy())
    t.set_size(size)
    t.set_figure(_mfig)
    return t.get_window_extent(_ren).width


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Scene:
    def __init__(self, w_pt, h_pt):
        self.w, self.h = w_pt, h_pt
        self.el = []       # (kind, id, payload)

    # ---- 图元 ----
    def rect(self, i, x, y, w, h, fill=NEU_FILL, edge=NEU_EDGE, lw=0.9, rx=2.5, dash=None):
        self.el.append(("rect", i, dict(x=x, y=y, w=w, h=h, fill=fill, edge=edge,
                                        lw=lw, rx=rx, dash=dash)))

    def poly(self, i, pts, fill=NEU_FILL, edge=NEU_EDGE, lw=0.9):
        self.el.append(("poly", i, dict(pts=pts, fill=fill, edge=edge, lw=lw)))

    def text(self, i, x, y, s, size=8, bold=False, anchor="middle", color=INK, spacing=1.25):
        self.el.append(("text", i, dict(x=x, y=y, s=s, size=size, bold=bold,
                                        anchor=anchor, color=color, spacing=spacing)))

    def edge(self, i, x1, y1, x2, y2, lw=1.0, dash=None, arrow=True, color=INK):
        self.el.append(("edge", i, dict(x1=x1, y1=y1, x2=x2, y2=y2, lw=lw,
                                        dash=dash, arrow=arrow, color=color)))

    # ---- 组合件 ----
    def box(self, i, cx, cy, title, sub=None, pad=8, lh=1.3, tsize=8, ssize=7,
            fill=NEU_FILL, edge=NEU_EDGE, lw=0.9, wmin=0):
        """标题(+可选多行副行，\n 分隔)自动定宽卡片；返回 (x,y,w,h)。同类框调用方自行统一 w。"""
        sub_lines = sub.split("\n") if sub else []
        tw = max([text_w(title, tsize, False)] +
                 [text_w(t, ssize, False) for t in sub_lines] or [0])
        w = max(wmin, tw + 2 * pad)
        block = tsize * 1.15 + len(sub_lines) * ssize * lh
        h = block + 2 * pad - 2
        x, y = cx - w / 2, cy - h / 2
        self.rect(i, x, y, w, h, fill=fill, edge=edge, lw=lw)
        if sub:
            self.text(i, cx, cy - block / 2 + tsize * 0.6, title, size=tsize)
            self.text(i, cx, cy - block / 2 + tsize * 1.15 + len(sub_lines) * ssize * lh / 2,
                      sub, size=ssize)
        else:
            self.text(i, cx, cy, title, size=tsize)
        return x, y, w, h

    def container(self, i, x, y, w, h, title=None, tsize=9):
        """描边容器，标题置于顶缘净空（style rules：标题在容器顶与首框之间）。"""
        self.rect(i, x, y, w, h, fill="none", edge="#9A9A9A", lw=1.1, rx=4)
        if title:
            self.text(i, x + 10, y + 8, title, size=tsize, bold=True, anchor="start")

    # ---- 输出 ----
    def _dash(self, d):
        return {"dot": "0.5,2.5", "dash": "5,3"}.get(d, d)

    def emit_svg(self, path):
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}pt" '
             f'height="{self.h}pt" viewBox="0 0 {self.w} {self.h}">',
             f'<rect x="0" y="0" width="{self.w}" height="{self.h}" fill="#FFFFFF"/>',
             '<defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" '
             'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
             f'<path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker></defs>']
        for kind, i, p in self.el:
            if kind == "rect":
                dash = f' stroke-dasharray="{self._dash(p["dash"])}"' if p["dash"] else ""
                fill = f' fill="{p["fill"]}"' if p["fill"] != "none" else ' fill="none"'
                o.append(f'<g id="{i}"><rect x="{p["x"]:.1f}" y="{p["y"]:.1f}" '
                         f'width="{p["w"]:.1f}" height="{p["h"]:.1f}" rx="{p["rx"]}"'
                         f'{fill} stroke="{p["edge"]}" stroke-width="{p["lw"]}"{dash}/></g>')
            elif kind == "poly":
                pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in p["pts"])
                o.append(f'<g id="{i}"><polygon points="{pts}" fill="{p["fill"]}" '
                         f'stroke="{p["edge"]}" stroke-width="{p["lw"]}"/></g>')
            elif kind == "text":
                anchor = {"start": "start", "middle": "middle", "end": "end"}[p["anchor"]]
                lines = p["s"].split("\n")
                dy0 = -(len(lines) - 1) * p["size"] * p["spacing"] / 2
                tsp = "".join(
                    f'<tspan x="{p["x"]:.1f}" dy="{dy0 if k == 0 else p["size"] * p["spacing"]:.1f}"'
                    f'>{_esc(t)}</tspan>' for k, t in enumerate(lines))
                o.append(f'<g id="{i}"><text x="{p["x"]:.1f}" y="{p["y"] + dy0 * 0:.1f}" '
                         f'font-family="{FONT}" font-size="{p["size"]}" '
                         f'font-weight="{700 if p["bold"] else 400}" fill="{p["color"]}" '
                         f'text-anchor="{anchor}" dominant-baseline="central">{tsp}</text></g>')
            elif kind == "edge":
                dash = f' stroke-dasharray="{self._dash(p["dash"])}"' if p["dash"] else ""
                ah = ' marker-end="url(#ah)"' if p["arrow"] else ""
                o.append(f'<g id="{i}"><line x1="{p["x1"]:.1f}" y1="{p["y1"]:.1f}" '
                         f'x2="{p["x2"]:.1f}" y2="{p["y2"]:.1f}" stroke="{p["color"]}" '
                         f'stroke-width="{p["lw"]}"{dash}{ah}/></g>')
        o.append("</svg>")
        with open(path, "w") as f:
            f.write("\n".join(o))
        print("svg ->", path)

    def emit_preview(self, png_path, pdf_path=None):
        fig = plt.figure(figsize=(self.w / 72, self.h / 72), dpi=300)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, self.w)
        ax.set_ylim(self.h, 0)  # y 向下，与 SVG 一致
        ax.axis("off")
        for kind, i, p in self.el:
            if kind == "rect":
                ls = {"dot": (0, (0.5, 2.5)), "dash": (0, (5, 3))}.get(p["dash"], "solid")
                ax.add_patch(FancyBboxPatch(
                    (p["x"], p["y"]), p["w"], p["h"],
                    boxstyle=f"round,pad=0,rounding_size={p['rx']}",
                    fc="none" if p["fill"] == "none" else p["fill"],
                    ec=p["edge"], lw=p["lw"], linestyle=ls, mutation_aspect=1))
            elif kind == "poly":
                ax.add_patch(mpatches.Polygon(p["pts"], closed=True, fc=p["fill"],
                                              ec=p["edge"], lw=p["lw"]))
            elif kind == "text":
                ax.text(p["x"], p["y"], p["s"], fontproperties=_FP[p["bold"]].copy(),
                        fontsize=p["size"] * 72 / 300 * 300 / 72,  # pt 直译
                        ha={"start": "left", "middle": "center", "end": "right"}[p["anchor"]],
                        va="center", color=p["color"], linespacing=p["spacing"])
            elif kind == "edge":
                ls = {"dot": (0, (0.5, 2.5)), "dash": (0, (5, 3))}.get(p["dash"], "solid")
                if p["arrow"]:
                    ax.add_patch(FancyArrowPatch(
                        (p["x1"], p["y1"]), (p["x2"], p["y2"]),
                        arrowstyle="-|>", mutation_scale=7 + 3 * p["lw"],
                        lw=p["lw"], color=p["color"], linestyle=ls,
                        shrinkA=0, shrinkB=0))
                else:
                    ax.plot([p["x1"], p["x2"]], [p["y1"], p["y2"]],
                            lw=p["lw"], color=p["color"], linestyle=ls)
        fig.savefig(png_path, dpi=300)
        if pdf_path:
            import paper_plot_style  # noqa: F401  # 只借其 rcParams（Type42 字体嵌入）
            fig.savefig(pdf_path)
        plt.close(fig)
        print("preview ->", png_path, pdf_path or "")
