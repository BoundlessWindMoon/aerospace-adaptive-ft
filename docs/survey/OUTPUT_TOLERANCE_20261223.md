# 所有检查都通过后，最终结果还可能错多少

2026-12-23 · 讨论稿 · [前一轮 2MM 的在用版本核验](PROTECTION_PLACEMENT_20261223.md) · [已有的分组分析](../FMA_FRONTIER.md)

**建议从最终允许的误差反推每个中间值必须检出多小的变化。** 前一轮给出了若干保护动作。这一轮追问同一个量能否同时决定校验权重、分组和必须单独复核的部分。以下为一个限定模型下的推导和独立小算例。项目的编译器和运行时均未修改。

## 从文献中借什么

- [RAIM and Failure Mode Slope，2023](https://pmc.ncbi.nlm.nih.gov/articles/PMC10221399/)同时分析同一测量故障对位置估计和监测残差的影响，寻找位置偏差大、残差小的方向。[Walter 等，2016](https://web.stanford.edu/group/scpnt/gpslab/pubs/papers/Walter_IONGNSS_2016_SatSelection.pdf)评估不同卫星子集对保护水平的影响。这里借用的是同时追踪任务偏差和检查反应的思想。下文的确定性误差界没有航空导航保护水平的概率含义。
- [FastFlip，CGO 2025，§4.3–4.6](https://mir.cs.illinois.edu/~marinov/publications/JoshiETAL25FastFlip.pdf#page=5)在程序各段注错，组合误差放大关系，按最终输出容差估计保护指令的价值，再选指令集合。[POP，§2–3](https://perso.univ-perp.fr/mmartel/ftscs19.pdf)结合正向和反向误差分析，从输出精度要求求中间计算所需精度。我们可以借鉴正反两个方向，进一步生成实际的校验表达式。
- [Chen 等，SC 2018，§VI–VII](https://tonoi.co.jp/legacy/sc18/includes/files/pap244s4-file1.pdf#page=7)用矩阵分解中错误扩散的维度决定哪些块何时校验。[Turmon 等的空间计算 ABFT，§2–4](https://www.turmon.org/Papers/abft-aero-final.pdf)讨论校验向量和舍入容差的选择。[ApproxABFT](https://arxiv.org/html/2302.10469v5)按层联合优化阈值和分块。[V-ABFT 预印本](https://arxiv.org/html/2602.08043v1)通过校验差值的方差设阈值。加权、调阈值和分块均已有先例。
- [Diedrich 等，DX 2024，§6–7](https://drops.dagstuhl.de/storage/01oasics/oasics-vol125-dx2024/OASIcs.DX.2024.9/OASIcs.DX.2024.9.pdf#page=10)从观测相同、应作不同诊断的执行出发，推导还需要测什么。这给出一条检验思路。若有人提出一个更便宜的候选，先找一个它会放过的有害故障，再看需要增加哪种独立信息。

**值得验证的差异**是将输出容差翻译为局部检出要求，让它同时约束 ABFT 的分组和剩余冗余。特别要检验某项交给独立重算后，能否将它从共享校验中移除，从而让剩余部分更容易验证。文献对照支持研究这一问题，不能据此断言首创。

## 从一个量推导出保护动作

对固定输入、规定的故障集合和候选方案 $P$，令 $L$ 衡量与无故障执行的交付差异。在正常执行应当获准交付的前提下，先研究

$$
U(P)=\sup_{f\,\text{使所有检查通过}} L(y_f,y_0).
$$

保留导致大误差的故障位置、方向和时刻，才知道下一步应该改哪项保护。若只保留一个最大值，无法区分关键位置相反的两个程序。这个量回答直接放行的问题。被拒绝后能否恢复、恢复是否超时和给定轨道下的失败概率仍需另外评估。

考虑两段线性计算 $T=AB$ 和 $D=TC$。只交付 $D$，最大元素绝对差严格超过 $\epsilon$ 记为失败。记 $T^*$ 为实数参考，$T$ 为正常浮点值，$T'$ 为受扰动的值。先固定一行，仅允许其中一个元素 $k$ 变化 $\delta$。独立参考来自可信的 $A,B$。被校验的 $T'$ 必须与下游实际使用的版本一致。这里先令后段计算精确，另需保护的后段计算故障不在本算例中。

设 $g_k=\max_j |C_{kj}|$。最终误差恰是 $|\delta|g_k$。因此，$g_k>0$ 时中间变化严格超过 $c_k=\epsilon/g_k$ 就必须检出。$g_k=0$ 时该故障对本次交付没有影响。若 $T$ 也要交付，必须同时满足它的要求。

这正好补上[项目原有分组定理 §3](../FMA_FRONTIER.md)中原先由外部给出的 $c_k$。原文处理变化量大于等于门限，分组容量严格小于 1。这里任务仅拒绝严格超过门限的误差，所以允许容量取等。以下直接推导一个充分条件。

假设正常计算满足 $|T_k-T_k^*|\le s_k$。对一组 $S$ 取权重 $w_k=g_k$，组外为零。做一次独立投影比较

$$
r_S=T'w-A(Bw),\qquad |r_S|\le\tau_S=\sum_{k\in S}s_k g_k.
$$

无故障时残差的绝对值至多为 $\tau_S$。若变化落在本组并通过，变化前后的两次残差都在同一区间内，两者之差的绝对值即为任务误差。因此

$$
|\delta|g_k\le 2\tau_S=\sum_{k\in S} 2s_k g_k.
$$

**这里给每个位置算出的 $2s_k g_k$，是它在这一组的漏检误差上界里占了多少。** 单位和最终输出误差相同。只需让每组总和不超过 $\epsilon$。若一项独自就超过限额，先把它移出，再用同序独立复算或更早的可信记录验证它。这是保守构造，一般情况下上界超限仅表示尚未证明。若有可信度更高的局部界，也可先缩紧它。

该构造没有假定只要放大某个权重就能改善检错。对任意单组权重 $v$，各有影响的位置都须有非零权重。相同分析给出的上界为

$$
2\left(\sum_j s_j|v_j|\right)\max_{k:g_k>0}\frac{g_k}{|v_k|}
\ \ge\ 2\sum_j s_j g_j .
$$

取 $v=g$ 达到该上界表达式的最小值。此为特定误差界下的结论，实际投影计算的舍入、非对称判决或已知离散故障集合都可能改变选择。

## 只重排三个系数的检验

采用[原有 binary32 构造](../FMA_FRONTIER.md#2舍入上界可同时达到)的一行三列缩放版。$u=2^{-24}$，$a=1+2^{-12}$，$A=(a,u,\ldots,u)$ 长度 8，$B$ 的首行为 $a(1,1/2,1/16)$，其余七行均为 $(1,1/2,1/16)$。主算用顺序 binary32 FMA。此输入上三项的正常误差恰为 $-(8,4,1/2)u$。取其绝对值作 $s$，适用范围限于这一构造。第二段 $C$ 是对角矩阵，将同一组正数按六种顺序排列。取 $\epsilon=12u$，仅为了让不同决策在一个很小的算例中同时出现。

按原顺序组装。放不下就另开一组，单项超过限额就移出并以相同浮点顺序独立双算。下表各数以 $u$ 为单位，位置从 1 起算。

| $C$ 的对角线 | $2s_k g_k/u$ | 推导出的保护 | 固定一组加权的严重漏检 | 按推导选择的严重漏检 |
|---|---|---|---:|---:|
| 1/16，1/2，1 | 1，4，1 | 一组 | 0 | 0 |
| 1/16，1，1/2 | 1，8，0.5 | 一组 | 0 | 0 |
| 1/2，1/16，1 | 8，0.5，1 | 一组 | 0 | 0 |
| 1/2，1，1/16 | 8，8，0.0625 | 第 1 项一组，第 2、3 项一组 | 3 | 0 |
| 1，1/16，1/2 | 16，0.5，0.5 | 第 1 项双算，其余合验 | 3 | 0 |
| 1，1/2，1/16 | 16，4，0.0625 | 第 1 项双算，其余合验 | 3 | 0 |

每种排列对三个中间结果各自的 32 位逐位翻转一次。每次只翻一位。六种排列共 576 次，462 次会使输出超限或非有限。拒绝非有限数。主算和复算均调用系统 `fmaf`，校验与参考用精确有理数。这里比较的是是否报警，未执行故障恢复。

| 对照 | 462 次有害故障中未报警 | 114 次未超限故障中报警 | 六种排列中启用额外同序双算的排列数 |
|---|---:|---:|---:|
| 一组等权 | 6 | 18 | 0 |
| 一组按 $g$ 加权 | 9 | 3 | 0 |
| 各位置分别与实数参考作对称容差比较 | 2 | 44 | 0 |
| 一组加权，单项超限时只加双算，保留原组 | 7 | 9 | 2 |
| 固定第 1 项双算，其余等权合验 | 0 | 48 | 6 |
| 按推导分组，双算项移出原组 | 0 | 17 | 2 |

所有方案均通过六次无故障对照。第三列是注错后没有造成任务失败却触发报警的次数。固定混合方案是很强的对照，仅在这个算例中就能消除严重漏检。方案需要的投影条数、读取范围、重算量和告警次数不同，不能用双算次数换算加速比。

将脚本中的 $\epsilon/u$ 改为 9.5、10、11、13、14、15、15.999，六个方案的汇总计数都与 12 时相同。这组检查仅改变任务容差，仍使用同一组构造输入。

**最后一行排列为什么值得看。** 第 1 项干净时比实数参考小 $8u$。翻一位使它增加 $16u$，偏差从 $-8u$ 变为 $+8u$，绝对残差不变，但最终输出相对正常浮点结果错了 $16u$。对这次构造，其他项原误差也为负，因此任何非负权重组合的绝对残差都不会增大。继续增加同类投影也抓不到它。双算比较的是同序浮点结果，能发现这个变化。

再单独翻第 2 项使它增加 $32u$，最终偏差同样为 $16u$。此时第 1 项双算通过。若仍将它放在原校验中，容差为 $10.03125u$，出错后残差为 $5.96875u$，仍会通过。把第 1 项移出后，余下容差缩小至 $2.03125u$，残差变为 $13.96875u$，错误才被发现。**保护一个位置还会改变其他位置需要的检查。**

## 实际应用还要过哪几关

先比较固定混合、已有逐段 ABFT、独立的跨段投影和这条推导。对纯存储故障还要比较在生产端保留位级摘要、消费前复核。若校验与主算一起使用了同一份损坏输入，先补独立来源。对多点相消、写后再错、分支、别名及不可回滚副作用，单点推导不够。一般浮点后段要加入传播和舍入误差，参考路径也要有可靠误差界。

下一步最有区分力的实验是在现有 2MM、3MM 与卷积接激活的路径上，冻结同一套生成规则，用未参与设计的尺寸与数据检查是否仍能减少独立复算。完整计时包括取得 $s,g$、生成投影、选择、访存和告警恢复。如果扫描与调度成本抵消了收益，保留更便宜的固定保护。硬性正确性要求先验收，轨道层再使用同口径实测的剩余风险与成本。

<details>
<summary>独立复核脚本，Python 3 和 Linux libm</summary>

每行依次打印对角线、分组数、双算位置的零基下标和六个方案的三元组。三元组记录有害故障数、漏检数和未超限故障的报警数。最后一行是汇总。

```python
import ctypes as ct
import math
import struct
from fractions import Fraction as F
from itertools import permutations

fma = ct.CDLL("libm.so.6").fmaf
fma.argtypes = [ct.c_float] * 3
fma.restype = ct.c_float

def mul(row, matrix):
    out = []
    for col in zip(*matrix):
        acc = 0.0
        for x, y in zip(row, col):
            acc = fma(x, y, acc)
        out.append(acc)
    return out

def dot(a, b):
    return sum(F(x) * F(y) for x, y in zip(a, b))

def flip(x, bit):
    word = struct.unpack("=I", struct.pack("=f", x))[0]
    return struct.unpack("=f", struct.pack("=I", word ^ (1 << bit)))[0]

u = 2.0 ** -24
eps = 12 * u
scale = [1, 1/2, 1/16]
A = [1 + 2.0 ** -12] + [u] * 7
B = [[A[0] * v for v in scale]] + [scale] * 7
T = mul(A, B)
s = [8 * u * v for v in scale]
idx = range(3)
assert all(dot(A, col) - F(t) == F(e)
           for col, t, e in zip(zip(*B), T, s))

def design(g):
    copies, groups = [], []
    used = 0.0
    for k in idx:
        size = 2 * s[k] * g[k]
        if size > eps:
            copies.append(k)
            continue
        if not groups or used + size > eps:
            groups.append([0] * 3)
            used = 0.0
        groups[-1][k] = g[k]
        used += size
    return groups, copies

def evaluate(C, weights, copies):
    checks = [(w, dot(A, [dot(row, w) for row in B]), dot(s, w))
              for w in weights]
    def alarm(t):
        if not all(math.isfinite(x) for x in t):
            return True
        return (any(abs(dot(t, w) - ref) > tau for w, ref, tau in checks)
                or any(t[k] != mul(A, [[row[k]] for row in B])[0]
                       for k in copies))

    assert not alarm(T)
    baseline = mul(T, C)
    bad = miss = extra = 0
    for k in idx:
        for bit in range(32):
            t = T.copy()
            t[k] = flip(t[k], bit)
            y = mul(t, C)
            harmful = any(not math.isfinite(x) or abs(x - x0) > eps
                          for x, x0 in zip(y, baseline))
            flagged = alarm(t)
            bad += harmful
            miss += harmful and not flagged
            extra += flagged and not harmful
    return bad, miss, extra

sums = {}
for diag in permutations(sorted(scale)):
    C = [[v if i == j else 0 for j in idx] for i, v in enumerate(diag)]
    g = [max(map(abs, row)) for row in C]
    groups, copies = design(g)
    plans = {
        "unit": ([[1, 1, 1]], []),
        "weighted": ([g], []),
        "separate": ([[int(i == j) for j in idx] for i in idx], []),
        "add_only": ([g], copies),
        "fixed_mixed": ([[0, 1, 1]], [0]),
        "derived": (groups, copies)
    }
    row = []
    for name, plan in plans.items():
        metrics = evaluate(C, *plan)
        sums[name] = [a + b for a, b in zip(sums.get(name, [0]*3), metrics)]
        row.append(metrics)
    print(diag, len(groups), copies, row)
print(sums)
```

</details>
