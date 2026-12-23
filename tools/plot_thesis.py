#!/usr/bin/env python3
"""Plot the two measured effects from the checked comparison CSV. Requires Matplotlib."""
import csv
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def main():
    with (ROOT / "results/thesis_comparison.csv").open() as f:
        rows = list(csv.DictReader(f))
    jobs = list(dict.fromkeys(r["case"] for r in rows))
    cores = [rows[0][k + "_cpu"] for k in ("first", "second")]
    labels = {
        "matrix24": "均匀 24",
        "positive16": "正值 16",
        "signs16": "交替符号 16",
        "original": "原始分支",
        "select": "select",
    }

    def title(name):
        profile, task = name.split("_")
        return f"{task.upper()}   {labels[profile]}"

    def values(name, candidate, base, trace="", mode=""):
        [row] = [
            r
            for r in rows
            if (r["case"], r["candidate"], r["base"], r["trace"], r["calibration"])
            == (name, candidate, base, trace, mode)
        ]
        return [
            float(row[k + "_saved_pct"]) if row[k + "_saved_pct"] else np.nan
            for k in ("first", "second")
        ]

    left = [values(j, "task" if j.endswith("cnn") else "gen", "repeat") for j in jobs]
    right = [
        [
            v
            for trace in ("sampex", "alsat1")
            for mode in ("pooled", "worst_site")
            for v in values(j, "joint", "original", trace, mode)
        ]
        for j in jobs
    ]
    mpl.rcParams.update(
        {
            "font.family": "WenQuanYi Micro Hei",
            "font.size": 11,
            "text.color": "#192f41",
            "axes.unicode_minus": False,
        }
    )
    fig = plt.figure(figsize=(12.6, 6.1), facecolor="white")
    fig.text(0.022, 0.941, "两次测量中的节时比例（%）", fontsize=19, weight="bold")
    fig.text(
        0.023,
        0.885,
        "每格取 15 轮配对节时的中位数。蓝绿色表示更快，橙色表示更慢。两组对照的基线不同，色阶分别缩放。",
        fontsize=11,
        color="#466171",
    )
    cmap = LinearSegmentedColormap.from_list("savings", ["#c45225", "#f5f6f7", "#00605d"])
    for index, (pos, data, heading, low, high) in enumerate(
        [
            ([0.158, 0.13, 0.132, 0.57], left, "直接执行 vs. 双算", -8, 50),
            ([0.34, 0.13, 0.635, 0.57], right, "轨道选档 vs. 原自适应候选", -3, 16),
        ]
    ):
        ax = fig.add_axes(pos)
        n, m = np.shape(data)
        norm = TwoSlopeNorm(vmin=low, vcenter=0, vmax=high)
        ax.imshow(data, cmap=cmap, norm=norm, aspect="auto")
        ax.axis("off")
        ax.text(0, 1.20, heading, transform=ax.transAxes, fontsize=13, weight="bold")
        for i, name in enumerate(jobs):
            if not index:
                ax.text(-0.62, i, title(name), ha="right", va="center")
            for j, v in enumerate(data[i]):
                color = "white" if norm(v) < 0.15 or norm(v) > 0.82 else "#142d39"
                ax.text(
                    j,
                    i,
                    f"{v:.2f}" if np.isfinite(v) else "—",
                    ha="center",
                    va="center",
                    color=color,
                )
        for j in range(m):
            ax.text(j, -0.77, "核 " + cores[j % 2], ha="center", fontsize=10, color="#466171")
            ax.axvline(j - 0.5, color="white", lw=3 if j % 2 == 0 else 1)
        for i in range(1, n):
            ax.axhline(i - 0.5, color="white", lw=3 if i == 6 else 1)
        if index:
            for j, s in enumerate(
                ["SAMPEX · 混合", "SAMPEX · 最差位置", "ALSAT-1 · 混合", "ALSAT-1 · 最差位置"]
            ):
                ax.text(j * 2 + 0.5, -1.29, s, ha="center", fontsize=10)
    fig.text(
        0.023,
        0.05,
        "左表用生成校验保护矩阵，用任务判定保护 CNN。右表按两条轨迹分别回放，速率倍率为 1，逐时隙预算为 0.0001。",
        fontsize=10,
        color="#466171",
    )
    fig.savefig(ROOT / "docs/thesis_comparison.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
