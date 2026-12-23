"""Plot the recorded cost tradeoff and the schedule generated from that menu."""
import csv
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
import numpy as np

from region_shadow import CAP, KERNELS, OUT, ROOT, atft_core, report


def main():
    src = ROOT / "results/region_shadow"
    report(src)
    with (src / "times.csv").open() as f:
        times = list(csv.DictReader(f))
    with (src / "plans.csv").open() as f:
        plan, = [r for r in csv.DictReader(f)
                 if r["kernel"] == "syr2k" and r["scope"] == "both_inputs"]
    sizes = [(16,4), (128,4), (128,32), (128,128)]

    def saving(kernel, n, k):
        a, b = ({int(r["round"]): float(r["us"]) for r in times
                 if (r["kernel"], int(r["n"]), int(r["k"]), r["mode"]) == (kernel, n, k, m)}
                for m in ("reload", "snapshot"))
        return median(100*(1-b[i]/a[i]) for i in a)

    values = np.array([[saving(op, n, k) for n, k in sizes] for op in KERNELS])
    series, _ = atft_core.load_continuous_lambda("sampex")
    h, rate = np.array(series).T
    h /= 3600
    risk = rate*float(plan["q_reload"])/CAP
    assert (risk > 1).sum() == int(plan["snapshot"]) and not int(plan["infeasible"])
    ink, teal, rust = "#18354a", "#006e66", "#a74720"
    plt.rcParams.update({"font.family": ["DejaVu Sans", "WenQuanYi Micro Hei"],
                          "font.size": 10, "text.color": ink, "axes.labelcolor": ink,
                          "xtick.color": ink, "ytick.color": ink, "pdf.fonttype": 42})
    fig, (a,b) = plt.subplots(1, 2, figsize=(12.6,4.35), gridspec_kw={"width_ratios":[1,1.25]})
    fig.subplots_adjust(left=.078, right=.975, bottom=.295, top=.745, wspace=.27)
    fig.text(.075,.9,"复用 ABFT 快照的成本和启用时机", fontsize=18, weight="bold")
    fig.text(.078,.806,"a    快照版相对重读版的配对节时", fontsize=12, weight="bold")
    fig.text(b.get_position().x0,.806,"b    SYR2K 原版的风险与预算之比", fontsize=12, weight="bold")
    cmap = LinearSegmentedColormap.from_list("cost", [rust,"#eff3f4",teal])
    norm = TwoSlopeNorm(0, -13, 35)
    a.imshow(values, cmap=cmap, norm=norm, aspect="auto")
    for (i,j),x in np.ndenumerate(values):
        color = "white" if abs(norm(x)-.5) > .27 else ink
        a.text(j, i, f"{x:+.1f}%", color=color, va="center", ha="center", weight="bold")
    a.set_yticks(range(4), [k.upper() for k in KERNELS])
    a.set_xticks(range(4), [f"{n} × {n}\nK = {k}" for n,k in sizes])
    a.tick_params(length=0, pad=7)
    for spine in a.spines.values():
        spine.set_visible(False)
    b.set_yscale("log")
    b.set_ylim(.05,24)
    b.set_xlim(0,72)
    b.set_xticks(np.arange(0,73,12))
    b.set_yticks([.1,1,10], ["0.1", "1", "10"])
    b.minorticks_off()
    b.spines[["left","top","right"]].set_visible(False)
    b.spines["bottom"].set_color("#bccbd0")
    b.tick_params(length=0,pad=6)
    b.grid(axis="y", color="#daE4e7", linewidth=.7)
    b.plot(h, risk, color="#70899b", lw=1)
    b.plot(h, np.where(risk>1,risk,np.nan), color=teal, lw=1.5)
    b.axhline(1, color=rust, ls=(0,(4,3)), lw=1.1)
    b.set_xlabel("SAMPEX 轨道时间（小时）")
    fig.text(.078,.081,"正值表示节时，负值表示更慢。每格取 21 轮中位数。",fontsize=9.6)
    fig.text(b.get_position().x0,.081,
             f"16 × 16，K = 4。超过虚线的 {plan['snapshot']} 个时段改用快照，其余 {plan['reload']} 个时段重读。",fontsize=9.6)
    OUT.mkdir(parents=True,exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(OUT / ("selection."+ext),dpi=170,facecolor="white")


if __name__ == "__main__":
    main()
