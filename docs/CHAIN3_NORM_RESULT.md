# 归一化下游：A1 被放大，b/x 被掩没

**日期**：2026-12-03  
**实验**：`experiments/roadmap/chain3_norm.c`  
**数据**：`results/opt/roadmap/chain3_norm_N128.csv`（10 inits × 100 trials）  
**链**：jacobi-2d → LU solve → $z=A_1x$ → z-score 归一化 $y=(z-\mu)/\sigma$  
**对照**：gemm 下游（线性掩没）、softmax/argmax 下游（决策放大）。

---

## 1. 结论

1. **归一化会放大 A1 故障。** A1 阶码：逐核 SDC 54/1000，端到端 SDC **91/1000**（端到端 > 逐核），905/1000 的 trial 端到端误差大于逐核误差，平均放大 1.14×。gemm 下游对同一类故障是 **0**；softmax 下游是 7/1000 决策翻转。**同一批上游故障，三种下游算子给出三种端到端权重。**
2. **归一化掩没 b/x 的幅值，但不一定掩没 SDC。** b 阶码：逐核 922/1000，端到端 574/1000，平均幅值 0.11×；x 阶码：逐核 905/1000，端到端 233/1000，平均幅值 0.09×。幅值被压了 ~10×，但逐核误差本来就大，仍有大量端到端 SDC。
3. **z-score 的放大机制**：$\sigma\approx0.032$，归一化把误差除以 $\sigma$；A1 故障改变 $z$ 的均值/方差，归一化后的小扰动被放大。b/x 的误差更多落在均值方向，被 $\mu$ 吸收。

---

## 2. 数据（N=128，10 inits × 100 trials）

| 故障点 | bit | 逐核 SDC | 端到端 SDC | 放大 trial | 掩没 trial | 平均逐核 | 平均端到端 | 平均放大 |
|---|---|---|---|---|---|---|---|---|
| A1 | exp | 54 | **91** | 905 | 12 | 8.05e-3 | 9.15e-3 | 1.14 |
| A1 | mant | 0 | 0 | 859 | 141 | 1.14e-4 | 1.31e-4 | 1.10 |
| b | exp | 922 | 574 | 0 | 922 | 1.19e-1 | 1.27e-2 | 0.11 |
| b | mant | 55 | 0 | 115 | 885 | 2.48e-3 | 2.19e-4 | 0.70 |
| x | exp | 905 | 233 | 0 | 905 | 2.25 | 6.72e-2 | 0.09 |
| x | mant | 35 | 0 | 141 | 859 | 1.16e-3 | 1.11e-4 | 0.97 |

“放大/掩没 trial”= 端到端误差 > / < 逐核误差的 trial 数。

---

## 3. 三种下游算子的对比（同一 A1 阶码故障）

| 下游 | 端到端结果 | 权重 $w$（端到端/逐核） |
|---|---|---|
| gemm（线性） | 端到端 SDC 0 | 0 |
| softmax/argmax（决策） | 决策翻转 7/1000 | 0.14（按 SDC）、小误差翻转 0.10 |
| z-score（归一化） | 端到端 SDC 91/1000 | **1.69**（91/54） |

- gemm 掩没：下游线性组合把 A1 的扰动平均掉。
- softmax 放大决策：概率几乎不动，argmax 翻转。
- 归一化放大数值：除以小 $\sigma$，误差被放大到端到端 SDC 翻倍。

---

## 4. 对 composition-aware 分配的影响

- 归一化下游把 A1 的权重从 0/0.14 提高到 1.69：**上游保护在放大下游更值钱**，不是更不值钱。
- 排序会反转：逐核 $e$ 排序是 LU（0.135）> A1（0.045）；按 $e_i w_i$ 排序，归一化链是 A1（0.045×1.69=0.076）> LU（0.135×0.257=0.035）。独立分配会先保护 LU，composition-aware 会先保护 A1。
- 这把“掩没 vs 放大”从定性变成可算的 $w_i$：同一个 A1 故障，gemm 链 $w=0$、softmax 链 $w=0.14$、归一化链 $w=1.69$。

---

## 5. 边界

- z-score 是逐向量归一化；LayerNorm 有可学习 $\gamma,\beta$，行为类似但多一个缩放。
- $\sigma\approx0.032$ 是该合成链的值；换数据/层，$\sigma$ 和 $w$ 会变。
- 端到端 SDC 阈值仍是 1%；A1 的 91/1000 是“端到端相对误差 >1%”，不是决策错误。

---

## 6. 复现

```bash
cd /home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft
gcc -O3 -march=native -w -Iinclude -Ibenchmarks/obpmark_shim \
  -Ithird_party/polybench-c/utilities -Ithird_party/kissfft \
  -Ithird_party/obpmark/src/common -Ithird_party/obpmark/src/1.1-image/src/ports/cpu \
  -Ibenchmarks experiments/roadmap/chain3_norm.c benchmarks/benchmarks.c \
  -o build/chain3_norm -lm
./build/chain3_norm 128 20 10 100 > results/opt/roadmap/chain3_norm_N128.csv
```
