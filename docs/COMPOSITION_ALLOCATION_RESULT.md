# Composition-aware 分配结果

**日期**：2026-12-03  
**脚本**：`experiments/roadmap/composition_aware_allocation.py`  
**数据**：`results/opt/roadmap/composition_allocation.csv`  
**输入**：每核选项 $(o,e)$：jacobi native 1.0/0.045、spectral1 1.045/0.020、spectral3 1.056/0.018；LU native 1.0/0.135 或 Freivalds 1.07/0；gemm native 1.0/0.055 或 ABFT 1.819/0。链传播权重 $w$：gemm 链 A1 0、LU 0.118、gemm 1；softmax 链 jacobi 0.143、LU 0.110；归一化链 jacobi 1.69、LU 0.257。阶段时间占比：jacobi 0.21、LU 0.45、gemm 0.34（N=128/T=20）。

---

## 1. 结论

1. **掩没方向（$w<1$）：独立分配过保护、浪费开销。** gemm 链 jacobi 的 $w=0$；紧预算 B=0.018 时独立分配选 `jacobi:spectral3 + LU:freivalds + gemm:abft`（O=1.321），composition 选 `jacobi:native + LU:native + gemm:abft`（O=1.278），省 0.043。
2. **放大方向（$w>1$）：独立分配欠保护、违反真实预算。** 归一化链 A1 的 $w=1.69$；B=0.045 时独立分配选 `jacobi:native + LU:freivalds`（它以为 $E=0.045$），真实端到端 $E=0.0758$，超预算 **1.68×**；composition 选 `jacobi:spectral1 + LU:freivalds`，真实 $E=0.0337$，满足预算。composition 的 O 只高 0.014（1.062 vs 1.048），把“违约”变成“满足”。
3. **1/3 模态菜单：composition 选便宜点。** softmax 链 B=0.018 时 independent 选 `jacobi:spectral3 + LU:freivalds`（O=1.065，真实 E=0.00257），composition 选 `jacobi:spectral1 + LU:native`（O=1.014，真实 E=0.01771）；后者满足预算且更便宜。independent 因为过保护 jacobi 而选了 3 模态。
4. **规则**：保护排序用 $e_i w_i$。$w<1$ 时独立分配过保护、浪费开销；$w>1$ 时独立分配欠保护、违反预算。两个方向都由下游算子决定。

---

## 2. gemm 链（$w_{\text{jacobi}}=0$）

| 预算 B | 独立分配 | 独立 O | composition | comp O | comp 真实 E |
|---|---|---|---|---|---|
| 0.018 | jacobi:spectral3 + LU:freivalds + gemm:abft | 1.321 | jacobi:native + LU:native + gemm:abft | **1.278** | 0.0159 |
| 0.045 | jacobi:native + LU:freivalds + gemm:abft | 1.309 | jacobi:native + LU:native + gemm:abft | **1.278** | 0.0159 |
| 0.055 | jacobi:native + LU:freivalds + gemm:abft | 1.309 | jacobi:native + LU:freivalds + gemm:native | **1.032** | 0.055 |

独立分配在紧预算下保护 $w=0$ 的 jacobi；composition 跳过它。

## 3. softmax 链（$w_{\text{jacobi}}=0.143$）

| 预算 B | 独立分配 | 独立 O | composition | comp O | comp 真实 E |
|---|---|---|---|---|---|
| 0.018 | jacobi:spectral3 + LU:freivalds | 1.065 | jacobi:spectral1 + LU:native | **1.014** | 0.01771 |
| 0.045 | jacobi:native + LU:freivalds | 1.048 | jacobi:native + LU:native | **1.000** | 0.02128 |

独立分配为了压 jacobi 的逐核 $e$ 而保护它；composition 知道它的权重只有 0.143。

---

## 3b. 归一化链（$w_{\text{jacobi}}=1.69$）：独立分配会违约

| 预算 B | 独立分配 | 独立 O / 真实 E | composition | comp O / 真实 E |
|---|---|---|---|---|
| 0.0337 | jacobi:spectral3 + LU:freivalds | 1.065 / 0.0303 | jacobi:spectral3 + LU:freivalds | 1.065 / 0.0303 |
| 0.045 | jacobi:native + LU:freivalds | 1.048 / **0.0758（超预算 1.68×）** | jacobi:spectral1 + LU:freivalds | **1.062 / 0.0337（满足）** |

这是比“省开销”更强的结果：在放大下游，独立分配会**违反真实可靠性预算**，因为它把 A1 的逐核 $e=0.045$ 当成了端到端权重；composition 用 $w=1.69$ 修正后，多花 0.014 平均开销就避免了违约。

**三种下游的同一 A1 故障**：gemm $w=0$（不保护）、softmax $w=0.14$（可保护可不保护）、归一化 $w=1.69$（优先保护）。同一个核的保护优先级完全由下游算子决定。

## 4. 解释

- **掩没**：下游线性组合把上游扰动平均掉，$w<1$；独立分配按 $e_i$ 排序，会把被掩没的核排进保护名单，白付检查开销。
- **放大**：下游除以小 $\sigma$（归一化）或跨决策边界（softmax/argmax），$w>1$；独立分配低估上游核的端到端权重，会违反预算。
- **分配规则的价值不在绝对数字，而在方向**：$w<1$ 时省开销，$w>1$ 时保可靠性。这个方向由下游算子决定，不能从逐核 SDC 看出来。

---

## 5. 边界

- $w_i$ 来自合成链的实测（gemm/softmax/归一化）；换成别的下游算子要重测或用 margin–flip 闭式估（决策链）或按 $\sigma$ 估（归一化链）。
- jacobi 已加入 1/3 模态两个保护点；LU/gemm 仍是 2 点菜单。
- 阶段时间占比是 N=128/T=20 的墙钟；换 N/T 要重测。
- softmax/归一化链的 decision/norm 阶段没有保护选项，只有上游 jacobi/LU 可分配。

---

## 6. 下一步

1. 用 **margin–flip 闭式**算决策链的 $w_i$，用 **$\sigma$ 比例**算归一化链的 $w_i$，让分配对下游参数连续可调。
2. 在真实多核链（多算子、混合下游）上复算；验证 $w$ 的方向性结论。
3. 把“$w>1$ 违约”作为 C-B 的主结果之一写进论文：逐核独立分配不仅在掩没时浪费，在放大时会坏可靠性。

---

## 7. 复现

```bash
cd /home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft
python3 experiments/roadmap/composition_aware_allocation.py
```
