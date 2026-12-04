# 3 核链误差传播与检查放置首轮结果

**日期**：2026-12-03  
**实验**：`experiments/roadmap/chain3_propagation.c`  
**数据**：`results/opt/roadmap/chain3_propagation_N128.csv`  
**链**：jacobi-2d（N=128，T=20）→ LU solve（$M=A_1+NI$，$b=\mathbf{1}$）→ gemm（$C=A_1\cdot \mathrm{broadcast}(x)$）  
**注入**：单比特，阶码/尾数分开，300 trials/配置；SDC 阈值 = 相对 L2 > 1%；DUE = 非有限值，单列。

---

## 1. 结论

1. **逐核 SDC 不可加，下游可以强掩没。** 阶码故障：A1（jacobi 输出）逐核 SDC 22/279（7.9%）→ 端到端 0/279；b（LU 右端）逐核 280/280（100%）→ 端到端 1/280；x（LU 输出）逐核 272/272 → 端到端 32/272。掩没因子约 10–16×（按平均相对误差）。意味着“每核都按自己的 SDC 保护”会显著过保护上游。
2. **输出侧残差检查漏输入故障。** LU 后的残差检查：A1/b 故障 `res_det=0`（LU 解的是被污染的系统，残差仍小）；x 故障 `res_det=272/272`（阶码）、164/300（尾数）。检查器放在 LU 输出端只能抓 LU 自己的输出错，抓不到进入 LU 之前的输入错。**检查位置必须匹配故障进入点。**
3. **C-B 的“组合/放置”有数据支撑。** 即使每核供给曲线是 2 点，逐核独立分配也不成立：上游故障的端到端权重取决于下游的掩没/放大。菜单设计要加一维“上游故障是否值得保护”。

---

## 2. 数据（N=128，T=20，300 trials/配置）

| 故障点 | bit | 逐核 SDC | 端到端 SDC | 被掩没 | 残差检出 | DUE | 平均逐核误差 | 平均端到端误差 |
|---|---|---|---|---|---|---|---|---|
| A1（jacobi 输出） | exp | 22/279 | 0/279 | 22 | 0 | 21 | 8.60e-3 | 7.67e-4 |
| A1 | mant | 0/300 | 0/300 | 0 | 0 | 0 | 1.01e-4 | 8.96e-6 |
| b（LU 右端） | exp | 280/280 | 1/280 | 279 | 0 | 20 | 1.19e-1 | 7.24e-3 |
| b | mant | 9/300 | 0/300 | 9 | 0 | 0 | 1.15e-3 | 7.03e-5 |
| x（LU 输出） | exp | 272/272 | 32/272 | 240 | 272 | 28 | 2.72 | 2.43e-1 |
| x | mant | 11/300 | 0/300 | 11 | 164 | 0 | 1.05e-3 | 9.57e-5 |
| C（最终输出） | exp | 31/277 | 31/277 | 0 | 0 | 23 | 9.15e-3 | 9.15e-3 |
| C | mant | 0/300 | 0/300 | 0 | 0 | 0 | 9.83e-5 | 9.83e-5 |

“被掩没”= 逐核 SDC 但端到端非 SDC；“残差检出”= LU 后 $\|Mx-b\|$ 超过 clean 残差的 10×（clean 残差 6.4e-17，阈值 1e-12）。

---

## 3. 解释

- **A1 故障**：jacobi 输出的单比特错误进入 LU 的矩阵。逐核误差不大（均值 0.86%），端到端被 LU+gemm 压到 0.08%，全部落在 1% 阈值下。原因：$M=A_1+NI$ 对角占优，扰动被 $M^{-1}$ 和后续 $A_1 x$ 的线性组合掩没。
- **b 故障**：b 的单比特阶码翻转使 $x$ 的逐核误差达到 12%，但 $C=A_1x$ 的误差只有 0.7%；LU 残差检查完全看不到（解的是被污染的 b）。这是“输入故障 + 输出侧检查”的最坏组合：上游错、下游掩没、检查器盲。
- **x 故障**：LU 输出的错被残差检查抓住（272/272），但仍有 240/272 在端到端被 gemm 掩没到 1% 以下。检查触发后可以修复，但“是否值得修”取决于端到端权重。
- **C 故障**：最终输出，逐核=端到端，作为对照。

---

## 4. 对 C-B 的影响

- 供给曲线是 2 点（前一轮结论）并不等于“逐核独立分配成立”。本实验证明：同样的逐核 SDC，端到端权重差 10–16×；输入故障甚至完全不被下游检查器看见。
- 因此 C-B 的“组合/放置”应作为主证据，而不是“非凸连续分配”。菜单设计 = 每核供给曲线（2 点或 3 点）× 故障传播权重 × 检查位置。
- 本链的掩没是特定结构（对角占优 LU + broadcast gemm）造成的；换一个会放大的下游核（softmax/归一化/非线性），结论可能反转。这正好是“组合”要研究的：**哪些下游结构掩没、哪些放大**。

---

## 5. 下一步

1. **换下游核**：把 gemm 换成 softmax/归一化/非线性，测放大情形，给出“掩没 vs 放大”的结构判据。
2. **接谱型 checker**：把 stencil 的谱型检查放进链的第一级，测它能否在 A1 故障进入 LU 前拦住（预期能，因为 A1 故障在 stencil 输出上可见）。
3. **composition-aware 分配**：用传播权重修正每核的 $e_i$，比较“逐核独立”与“端到端加权”的菜单开销。

---

## 6. 复现

```bash
cd /home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft
gcc -O3 -march=native -w -Iinclude -Ibenchmarks/obpmark_shim \
  -Ithird_party/polybench-c/utilities -Ithird_party/kissfft \
  -Ithird_party/obpmark/src/common -Ithird_party/obpmark/src/1.1-image/src/ports/cpu \
  -Ibenchmarks experiments/roadmap/chain3_propagation.c benchmarks/benchmarks.c \
  -o build/chain3_propagation -lm
./build/chain3_propagation 128 20 300 > results/opt/roadmap/chain3_propagation_N128.csv
```
