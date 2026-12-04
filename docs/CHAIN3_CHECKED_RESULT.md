# 第一级谱型+范围检查：拦住上游故障，消掉决策翻转

**日期**：2026-12-03  
**实验**：`experiments/roadmap/chain3_softmax_checked.c`  
**数据**：`results/opt/roadmap/chain3_softmax_checked_N128.csv`（10 inits × 100 trials/配置）  
**链**：jacobi-2d → **谱型+范围检查（A1 输出）** → LU solve → $z=A_1x$ → softmax/argmax  
**对照**：`chain3_softmax`（无检查）A1 故障决策翻转 7/1000，其中 6 例逐核 <1%。

---

## 1. 结论

1. **第一级检查把 A1 的小误差决策翻转全部拦住。** 同一批 trials 内，A1 阶码故障会翻转 15 次；谱型+范围命中 13 次，剩余 **2 次未检出**（都是大误差）；7 次“逐核 <1% 的翻转”**全部被拦住**（`flip_small_undet=0`）。
2. **谱型是主力，范围补节点。** A1 阶码：谱型 881/917（96%）、范围 84/917（9%）、并集 885/917（96.5%）；A1 尾数：谱型 462/1000（46%），范围 0。尾数的高位翻转（bit 51 附近）也能被谱型抓到。
3. **放置决定覆盖。** 检查器放在第一级，只覆盖 A1 故障；b/x 故障仍会翻转（b 阶码 174/1000、x 阶码 177/1000 未检出）。b 需要入口检查，x 由 LU 残差覆盖（`res_det` ~90%）。检查位置必须匹配故障进入点。

---

## 2. 数据（N=128，10 inits × 100 trials）

| 故障点 | bit | 会翻转 | 谱型命中 | 范围命中 | 并集命中 | 未检出翻转 | 其中逐核<1% |
|---|---|---|---|---|---|---|---|
| A1 | exp | 15/917 | 881/917 (96%) | 84/917 (9%) | 885/917 (96.5%) | **2** | **0** |
| A1 | mant | 0/1000 | 462/1000 (46%) | 0 | 462/1000 (46%) | 0 | 0 |
| b | exp | 174/1000 | — | — | — | 174（检查器不在 b） | 0 |
| b | mant | 4/1000 | — | — | — | 4 | 0 |
| x | exp | 177/1000 | — | — | — | 177（残差可检出 ~90%） | 0 |
| x | mant | 2/1000 | — | — | — | 2 | 0 |

检查开销：谱型投影 0.020 ms vs jacobi 0.24 ms → **8.4%**（3 模态）；1 模态约 2.8%。链的总开销还包括 LU/gemm，实际占比更小。

---

## 3. 解释

- A1 阶码故障改变矩阵元素，谱型投影变化 ~O(1)，远超容差（$10^{-9}$ 相对），所以 96% 命中；漏掉的 4% 在模态节点/角点附近，范围校验补了 9%，并集 96.5%。剩下的 2/917 是两者都漏的角点故障，恰好翻决策。
- A1 尾数故障：高位尾数翻转（bit 51 附近）改变值 ~0.5 相对，谱型能抓 ~46%；低位尾数变化 ~$10^{-16}$，全局投影看不见（条件数地板）。本样本里尾数故障没有翻决策，所以不影响结论。
- b/x 故障不在第一级检查的作用域：b 是 LU 输入，x 是 LU 输出。b 需要入口检查（例如对 b 的 checksum），x 由 LU 残差覆盖（`res_det` ~90%）。这正是“检查位置必须匹配故障进入点”的数据。

---

## 4. 对 composition-aware 分配的影响

- 上游核的故障权重 $w_i$ 可以降到 0，只要在它的输出端放一个能覆盖该故障类的检查（A1：谱型+范围）。
- 下游核的输入故障（b）需要自己的入口检查；下游核的输出故障（x）由残差覆盖。逐核分配要按“故障进入点 × 检查位置”配对，而不是按核名。
- 端到端 criticality 的剩余项 = 未被任何入口检查覆盖的故障类（本实验：A1 角点 2/917、b/x 的未覆盖部分）。这就是 composition-aware 分配要优化的残差。

---

## 5. 边界

- 本实验的“会翻转”是同一批 trials 内、检查器不阻止传播时的翻转数；`未检出翻转` 是检查器漏掉的部分。两者在同一 RNG 序列下配对，结论不受不同 seed 的绝对率影响。
- 3 模态的 8.4% 是 jacobi 单级开销；1 模态约 2.8%，但 A1 尾数/角点覆盖会降，需在 C-A 的供给曲线上选点。
- 链是合成的；b/x 的覆盖结论依赖 LU 残差，换下游核需重测。

---

## 6. 复现

```bash
cd /home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft
gcc -O3 -march=native -w -Iinclude -Ibenchmarks/obpmark_shim \
  -Ithird_party/polybench-c/utilities -Ithird_party/kissfft \
  -Ithird_party/obpmark/src/common -Ithird_party/obpmark/src/1.1-image/src/ports/cpu \
  -Ibenchmarks experiments/roadmap/chain3_softmax_checked.c benchmarks/benchmarks.c \
  -o build/chain3_softmax_checked -lm
./build/chain3_softmax_checked 128 20 10 100 > results/opt/roadmap/chain3_softmax_checked_N128.csv
```
