# 3 核链 softmax 放大首轮结果

**日期**：2026-12-03  
**实验**：`experiments/roadmap/chain3_softmax.c`  
**数据**：`results/opt/roadmap/chain3_softmax_N128.csv`（10 个随机初始场 × 100 trials/配置）  
**链**：jacobi-2d（N=128，T=20）→ LU solve（$M=A_1+NI$，$b=\mathbf{1}$）→ $z=A_1x$ → softmax → argmax  
**对照**：上一版 `chain3_propagation` 的下游是 gemm（线性，掩没）。

---

## 1. 结论

1. **同一批上游故障，下游算子决定掩没还是放大。** A1（jacobi 输出）阶码故障：gemm 下游端到端 SDC **0/279**；softmax/argmax 下游决策翻转 **7/1000**，其中 **5 例逐核相对误差 <1%**（`flip_small`）。也就是说，一个对 jacobi 输出不到 1% 的扰动，可以在决策边界附近翻转最终 argmax。
2. **softmax 概率本身不放大，放大的是 argmax。** A1 故障的 `prob_sdc`（softmax 概率相对误差 >1%）为 **0/1000**，但决策翻转 7/1000。临界 SDC 是“决策改变”，不是“数值误差变大”——这与 Santos-Rech 的 Critical SDC 定义一致。
3. **检查放置结论不变。** LU 后残差对 A1/b 故障仍是 **0 检出**；对 x 故障 920/1000 检出。上游输入错必须在上游或入口检查，输出侧残差看不见。

---

## 2. 数据（10 inits × 100 trials = 1000/配置）

| 故障点 | bit | 逐核 SDC | softmax 概率 SDC | 决策翻转 | 其中逐核<1% | 残差检出 | DUE |
|---|---|---|---|---|---|---|---|
| A1 | exp | 49/1000 | 0 | **7** | **5** | 0 | 97 |
| A1 | mant | 0/1000 | 0 | 1 | 1 | 0 | 0 |
| b | exp | 910/1000 | 0 | 50 | 0 | 0 | 90 |
| b | mant | 44/1000 | 0 | 0 | 0 | 0 | 0 |
| x | exp | 920/1000 | 73 | 101 | 0 | 920 | 80 |
| x | mant | 42/1000 | 0 | 0 | 0 | 625 | 0 |

clean top-2 margin 分布：2.19e-4 ~ 2.42e-2；小 margin 的 init 更容易出现 A1 决策翻转（单点样本，需更多 init 拟合）。

---

## 3. 解释

- **A1 故障**：改变矩阵 $A_1$，$z=A_1x$ 移动约 $10^{-3}$。clean 的 top-2 margin 在 $2\times10^{-4}$ 到 $2\times10^{-2}$ 之间；只有少数故障的移动方向正好跨过 top-2 gap，才会翻转 argmax。翻转时 softmax 概率几乎不变（`prob_sdc=0`），所以**数值检查看不到，决策已经错了**。
- **b/x exp 故障**：$x$ 的误差很大（均值 12%–187%），翻决策是传播，不是“小误差放大”；`flip_small=0`。
- **残差检查**：A1/b 故障下 LU 解的是被污染的系统，残差仍小；x 故障才让残差变大。这与 `CHAIN3_PROPAGATION_RESULT.md` 一致。

---

## 4. 对 C-B 的影响

- **逐核 SDC 不能预测端到端临界性。** 同一批 A1 故障：gemm 下游完全掩没（0），softmax 下游翻转（7/1000，5 例小误差）。下游算子是线性还是决策，决定上游保护的端到端价值。
- **composition-aware 分配**要用下游的 criticality（决策翻转/概率偏移），不是逐核 SDC；否则会在 gemm 链上过保护、在 softmax 链上欠保护。
- **谱型 checker 的位置价值**：A1 故障在 jacobi 输出上可见；把谱型检查放在第一级，可以在进入 LU 前拦住它，避免下游决策翻转。这正是“检查放在故障进入点”的正例。

---

## 5. 边界与下一步

- 本链是合成的；A1 翻转是“小误差放大”的证明，但绝对率低（5/1000），因为 clean margin 多数不小。下一步做 **margin–flip 曲线**：更多 init / 构造 near-tie，量化“margin 小于多少时，1% 的逐核误差会翻决策”。
- 把谱型 checker 接进第一级，测它能否在 A1 故障进入 LU 前拦住（预期能）。
- 用传播权重/决策敏感度修正每核 $e_i$，比较逐核独立分配与 composition-aware 分配。

---

## 6. 复现

```bash
cd /home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft
gcc -O3 -march=native -w -Iinclude -Ibenchmarks/obpmark_shim \
  -Ithird_party/polybench-c/utilities -Ithird_party/kissfft \
  -Ithird_party/obpmark/src/common -Ithird_party/obpmark/src/1.1-image/src/ports/cpu \
  -Ibenchmarks experiments/roadmap/chain3_softmax.c benchmarks/benchmarks.c \
  -o build/chain3_softmax -lm
./build/chain3_softmax 128 20 10 100 > results/opt/roadmap/chain3_softmax_N128.csv
```
