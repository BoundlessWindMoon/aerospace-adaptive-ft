"""Generate tables from the one-hit trial log and separated timing binaries."""
def report(cfg,agg,perf):
    tests = { (r["case"], r["policy"],r["mode"]):r for r in agg }
    times = { (r["case"],r["policy"],r["force"]):r for r in perf }
    res=["# 整链保护在动态指令故障下的交付与成本",
         "",
         "[研究协议](../../tools/chain_fi/README.md) · [本次设置](study.yaml) · [父协议](protocol.yaml) · [软硬件与构建指纹](provenance.json) · [逐事件归档](raw.zip)",
         "",
         "按程序和策略分别编译。每次在优化后的 LLVM 结果上翻转一位。覆盖 FP64 算术、数值加载和比较三类。每类等额抽取，合计只表示该实验配比下的次数。跨策略共享事件的比较与各版本自身暴露分开报告。",
         "",
         "| 抽样范围 | 各非空类别每档次数 | 共执行 |",
         "|---|---:|---:|"]
    for mode,name in (("shared","主计算可配对位置"),("version","各版本正常路径"),("recovery","预置恢复后的条件试验")):
        n=sum(r["n"] for r in agg if r["mode"]==mode)
        res.append(f"| {name} | {cfg['trials'][mode]:,} | {n:,} |")
    res.extend(["",
        "表内“错误 / 中断”分别为最终违反交付要求的次数、信号或步数限制导致未完成的次数。已报警仍错误计入错误。无害告警按首次合格且产生告警统计。双算的例行第二遍不算告警。各版本一栏覆盖该版本可达的检查与运行时代码。预置恢复一栏仅在恢复阶段加入一次翻转，原生没有该路径。",
        "",
        f"时间单位为 μs，固定逻辑核 {cfg['timing']['cpu']}。正常和恢复均在无注错二进制上测量。恢复时间含首次计算和定向追加计算。空间单位为 KiB。代码是特化目标文件的代码段，额外工作区是正常路径相对同案例原生的估算差值。详情见[分项开销](cost.csv)。"])
    for case in cfg["cases"]:
        res.extend(["",f"## {case}","",
            "| 策略 | 共同位置错误 / 中断 | 共同位置无害告警 | 各版本错误 / 中断 | 预置恢复错误 / 中断 | 正常 | 恢复中位 / P95 | 代码 | 额外工作区 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for t in perf:
            if t["case"]!=case or t["force"]:
                continue
            a=t["policy"]
            def pair(mode):
                r=tests.get((case,a,mode))
                return f"{r['bad']} / {r['due']}" if r else "—"
            r=tests.get((case,a,"shared"))
            benign=r["benign_alarm"] if r else "—"
            f=times.get((case,a,1))
            rt=f"{f['median_ns']/1000:.2f} / {f['p95_ns']/1000:.2f}" if f else "—"
            res.append(f"| {a} | {pair('shared')} | {benign} | {pair('version')} | {pair('recovery')} | "
                       f"{t['median_ns']/1000:.2f} | {rt} | {t['text']/1024:.2f} | {t['extra_vs_native']/1024:.2f} |")
    res.extend(["","## 复核入口","",
      "各统计量的分母以[样本框和映射数量](coverage.csv)为准，无法唯一对应的位置只参加版本内抽样。逐策略总数见[交付、告警与恢复](summary.csv)。同一事件的两种结果见[成对比较](paired.csv)。",
      "",
      "[分层区间](strata.csv)分别报告各类别的最终错误、未完成、两者之和及各自的双侧 Clopper–Pearson 区间。区间没有跨组校正。合计未附单一二项区间。查看[按模块计数](location.csv)、[出错位置](failures.csv)和[退出原因](status.csv)可区分校验逻辑、核函数与调用层。",""])
    return "\n".join(res)

