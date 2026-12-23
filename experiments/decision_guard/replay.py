"""Rebuild the decisions, paired timings, and figure from the frozen tables."""
import csv
import json
from statistics import median

import numpy as np

from engine import SITES, POLICIES
from run import schedule, costs, comparison, load_continuous_lambda, CAP
from train import BUILD, REF


def read(filename):
    with filename.open() as f:
        return list(csv.DictReader(f))


def verify(folder):
    timings = read(folder/"times.csv")
    run = json.loads((folder/"run.json").read_text())
    faults = read(REF/"faults.csv")
    for s in ("cal", "held"):
        pixels = read(REF/f"{s}.csv")
        assert len(pixels) == run[s]["n"]
        assert sum(int(r["skipped"]) for r in pixels) == run[s]["skipped"]
        assert sum(r["true_class"] == r["pred_class"] for r in pixels) == run[s]["correct"]
        rows = [r for r in faults if r["split"] == s]
        assert len(rows) == len(SITES)*len(POLICIES)
        for r in rows:
            assert int(r["events"]) == SITES[r["site"]] * len(pixels)
            if r["policy"] in ("layer","select","adaptive","repeat"):
                assert int(r["wrong"]) == 0
    by_split = {}
    for r in timings:
        r["ns"] = float(r["ns"])
        by_split.setdefault(r["split"],[]).append(r)
    menus, scenarios = schedule(faults, costs(by_split["cal"]))
    frozen = read(folder/"schedules.csv")
    assert len(scenarios) == len(frozen)
    for r, a in zip(scenarios,frozen):
        for k,v in r.items():
            if isinstance(v, str):
                assert a[k] == v
            else:
                assert np.isclose(float(a[k]), v, rtol=1e-12, atol=1e-15)
    for pair in read(folder/"paired.csv"):
        new = comparison(by_split[pair["split"]],pair["method"],pair["baseline"])
        for k in ("paired","p25","p75","wins","rounds"):
            assert np.isclose(new[k], float(pair[k]))
        if pair["split"] in ("held", "guaranteed"):
            print(f'{pair["split"]}  {pair["method"]} vs {pair["baseline"]}  '
                  f'{new["paired"]:.2%}  {new["wins"]}/{new["rounds"]}')
    plan = menus["guaranteed"]["with_adaptive"]
    on = plan == POLICIES.index("adaptive")
    skip = np.array([int(r["skipped"]) for r in pixels])[np.arange(len(plan)) % len(pixels)]
    print(f'CPU {run["cpu"]}   ordinary {sum(~on)}   score only {sum(skip*on)}   '
          f'full checks {sum((1-skip)*on)}')
    return by_split, plan, skip


def plot(held, plan, skip):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator
    plt.rcParams.update({"font.family":"WenQuanYi Micro Hei", "font.size":11,
                         "text.color":"#17324a", "axes.labelcolor":"#334e68",
                         "xtick.color":"#466078","ytick.color":"#334e68",
                         "axes.spines.top":False, "axes.spines.right":False,
                         "axes.spines.left":False,"axes.spines.bottom":False})
    navy, teal, blue, orange = "#153757","#008272","#4a72a4","#bc6226"
    fig = plt.figure(figsize=(12,6.9),facecolor="white")
    fig.text(.055,.93,"一次地物分类，何时可以省去隐藏层校验？",fontsize=21,weight="bold")
    fig.text(.055,.875,"Indian Pines   /   2,351 个留出像素   /   CPU 20   /   单次执行耗时取 21 轮中位数",color="#506a80")
    a = fig.add_axes([.155,.485,.38,.29])
    labels = ["普通执行", "按需校验", "固定逐层校验", "逐个复算可疑值", "完整双执行"]
    keys = ["native","adaptive","layer","select","repeat"]
    times = [median(r["ns"] for r in held if r["policy"]==k)/1000 for k in keys]
    a.set_title("正常执行耗时  /  微秒",loc="left",pad=12)
    a.barh(range(5),times,.60,color=["#a9bbc9",teal,blue,blue,navy])
    a.set_yticks(range(5),labels)
    a.set_xlim(0,8.8)
    a.invert_yaxis()
    a.set_xticks([])
    a.tick_params(length=0)
    for i,t in enumerate(times):
        a.text(t+.11,i,f"{t:.3f}",va="center",fontsize=10)
    b = fig.add_axes([.625,.485,.33,.29])
    b.set_axis_off()
    b.text(0,1.06,"日程回放中的 4,320 次决策",size=13)
    on = plan == POLICIES.index("adaptive")
    for j,(label,n,color) in enumerate([("普通执行",sum(~on),navy),
                                      ("仅验证分类分数",sum(on*skip),teal),
                                      ("追加隐藏层校验",sum(on*(1-skip)),orange)]):
        pos=.79-.29*j
        b.text(0,pos,f"{n:,}",color=color,fontsize=20,va="center",weight="bold")
        b.text(.32,pos,label,va="center",fontsize=12)
    b.text(0,-.04,"按留出像素顺序循环回放，每个时刻取一个输入。",fontsize=9,color="#506a80")
    ax=fig.add_axes([.112,.135,.828,.225])
    trace,dt = load_continuous_lambda("sampex")
    rate = np.array([v for _,v in trace])
    t = np.arange(len(plan))*dt/3600
    ax.set_yscale("log")
    ax.plot(t,rate,color=navy,lw=1.0)
    ax.axhline(CAP,color="#8196a9",ls="--",lw=1)
    for group,color,label in ((on & (skip==1),teal,"只查分数"),(on & (skip==0),orange,"追加校验")):
        ax.scatter(t[group],rate[group],s=7,c=color,label=label,zorder=3,lw=0)
    ax.set_xlim(0,len(t)*dt/3600)
    ax.set_ylim(2.8e-5,.015)
    ax.yaxis.set_major_locator(FixedLocator([1e-4,1e-3,1e-2]))
    ax.minorticks_off()
    ax.set_title("SAMPEX 轨道代理速率  /  每活跃计算秒",loc="left",pad=10)
    ax.legend(frameon=False,ncol=2,loc="lower right",bbox_to_anchor=(1,1),borderaxespad=0)
    ax.set_xlabel("回放时间（小时）")
    fig.text(.055,.022,"虚线为示例上限。采用单故障模型下的保守选档，点的颜色由输入决定。代理速率不代表实测辐射事件。",size=9,color="#506a80")
    BUILD.mkdir(parents=True,exist_ok=True)
    fig.savefig(BUILD/"decision.png",dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    t, plan, skip = verify(REF)
    verify(REF/"replicate")
    plot(t["held"],plan,skip)
