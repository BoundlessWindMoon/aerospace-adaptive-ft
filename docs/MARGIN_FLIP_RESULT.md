# 决策 margin–flip 曲线与两种翻转机制

**日期**：2026-12-03  
**实验**：`experiments/roadmap/margin_flip.c`  
**数据**：`results/opt/roadmap/margin_flip_N128.csv`（N=128，Gaussian 10000 trials/点，bit-flip 3000 trials/点）  
**问题**：clean top-2 margin 为 $m$、相对扰动为 $\varepsilon$ 时，argmax 翻转概率是多少？

---

## 1. 结论

1. **随机扰动下有闭式，仿真与闭式一致。** 若扰动 $\delta$ 是各向同性、$\|\delta\|_2=\varepsilon\|z\|_2$，则每个元素的 $\sigma=\varepsilon\|z\|_2/\sqrt{N}$，top-2 差值的标准差是 $\sqrt{2}\sigma$，于是
   $$P(\text{flip})=\Phi\!\left(-\frac{m}{\sqrt{2}\sigma}\right)=\frac12\operatorname{erfc}\!\left(\frac{m}{2\sigma}\right).$$
   实测在 $m/\delta$ 上坍缩：$m/\delta=1.49\times10^{-3}$ 时 flip 0.493（闭式 0.495）；$m/\delta=0.149$ 时 flip 0.121（闭式 0.116）；$m/\delta=1.49$ 时 flip 0。
2. **规则口决**：10% 翻转发生在 $m/\delta\approx0.16$；1% 翻转发生在 $m/\delta\approx0.29$。对 $\varepsilon=1\%$、$\|z\|_2\approx6.5$（N=128、z∈[0,1]），阈值 margin 约 **0.010（10%）/ 0.019（1%）**。
3. **真实 bit-flip 有第二种机制：新最大值。** 直接翻一个 logit 的 exponent 位，flip 率约 **16–18%，且几乎与 margin 无关**（$m=10^{-6}$ 到 $10^{-1}$ 都在 0.161–0.179）；其中 **15–17% 是新最大值**，top-2 互换只有 0.5–1.3%。mantissa 位 flip 率 0–0.5%。
4. **含义**：margin–flip 闭式适用于“扰动分散到所有 logit”的上游故障（如矩阵/权重扰动经 matvec 扩散）；直接打 logit 的集中故障由“新最大值”机制主导，margin 保护不够。

---

## 2. 关键数据（Gaussian，N=128）

| m | ε | m/δ | flip 实测 | 闭式 | 新最大值 |
|---|---|---|---|---|---|
| 1e-6 | 1e-4 | 1.49e-3 | 0.4927 | 0.4952 | 0 |
| 1e-4 | 1e-4 | 0.1494 | 0.1214 | 0.1161 | 0 |
| 1e-3 | 1e-3 | 0.1494 | 0.1161 | 0.1161 | 0 |
| 1e-2 | 1e-2 | 0.1493 | 0.1471 | 0.1161 | 0.0400 |
| 3e-4 | 1e-4 | 0.4480 | 0.0000 | 0.00017 | 0 |
| 1e-1 | 1e-2 | 1.490 | 0.0000 | 0.0000 | 0 |

## 3. 真实 bit-flip（直接打 logit）

| m | bit | flip | top-2 互换 | 新最大值 |
|---|---|---|---|---|
| 1e-6 | exp | 0.161 | 0.008 | 0.153 |
| 1e-4 | exp | 0.177 | 0.009 | 0.167 |
| 1e-2 | exp | 0.174 | 0.013 | 0.161 |
| 1e-1 | exp | 0.166 | 0.008 | 0.159 |
| 1e-4 | mant | 0.0013 | 0.0013 | 0 |

exponent flip 的 flip 率对 margin 不敏感：翻一个随机 logit 的指数位，很容易把它抬成新的最大值，和原 top-2 差多少无关。

---

## 4. 解释

- **分散扰动**：所有 logit 同时动，top-2 的相对次序只取决于 $\delta_{top1}-\delta_{top2}$，方差 $2\sigma^2$；于是闭式成立，且只依赖 $m/\delta$。上游矩阵/权重故障经 matvec 扩散后接近这一类。
- **集中扰动**：只动一个 logit。若它被抬高到超过当前最大值，就产生“新最大值”翻转；这个概率由值分布和翻的位决定，不由 top-2 margin 决定。直接打最终 logit/累加器的故障属于这一类。
- 大 $\varepsilon$ 时 Gaussian 的 flip 率高于闭式（如 0.147 vs 0.116），多出来的部分就是新最大值（0.040）；闭式只覆盖 top-2 互换。

---

## 5. 对 composition-aware 分配的影响

- 上游核（矩阵/权重）的故障传播权重可以用 margin–flip 闭式：$w_i=P(\text{flip}\mid m_i,\varepsilon_i)$，其中 $m_i$ 是下游决策的 clean margin，$\varepsilon_i$ 是该核误差经下游传播后的相对扰动。这把 `chain3_softmax` 的 7/1000 从个例变成可算的权重。
- 直接打决策 logit 的故障需要额外的“新最大值”项：$w_i \approx P_{\text{margin}} + P_{\text{newmax}}$，后者与 margin 无关，需按值分布估计。
- 谱型 checker 放在上游（A1 输出）能把 $\varepsilon_i$ 压到 0，从而消掉这两项；这给“检查放在故障进入点”一个定量理由。
- 分配规则：按 $e_i \cdot w_i$ 排序，而不是按 $e_i$；在 gemm 下游 $w\approx0$（掩没），在 softmax 下游 $w$ 由 margin 决定（放大）。

---

## 6. 边界

- z 是 uniform [0,1]，N=128；新最大值率依赖值分布和翻的位，换分布需重测。
- Gaussian 假设各向同性；上游故障经 matvec 的扰动不一定各向同性，但一阶近似可用。
- 本实验是决策层机制，不含链的 LU/gemm；与 `chain3_softmax` 的 7/1000 是互补证据（后者是端到端个例，前者是权重函数）。

---

## 7. 复现

```bash
cd /home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft
gcc -O3 -march=native -w experiments/roadmap/margin_flip.c -o build/margin_flip -lm
./build/margin_flip 128 10000 3000 > results/opt/roadmap/margin_flip_N128.csv
```
