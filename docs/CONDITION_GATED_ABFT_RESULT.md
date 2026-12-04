# Higham 机器精度紧界与“代数结构 × 条件数 $\kappa(A)$”双门控自适应机制实证结果

**日期**：2026-12-04  
**核心改动**：
- `runtime/atft_runtime.c` & `include/atft_runtime.h`：
  1. 将 `atft_fact_post` 的启发式硬编码常数 `1e-8 / 1e-7` 替换为基于 Higham (2002, Theorem 9.3) 导出的 FP64 机器精度后向误差紧界 $\tau_{\text{fact}} = 8(2n+4)u_{\text{fp64}}(1 + n\|A\|_{\max}\|r\|_\infty)$（支持 `ATFT_ABFT_FACT_LEGACY_TOL=1` 切回旧常数消融对照）；
  2. 实现零 $O(N^3)$ 求逆开销的在线 $O(N^2)$ 条件数估计器（Cline-Higham 对抗选符号三角逆范数下界 $\max(\|A\|_\infty \|w\|_\infty, \kappa_{\text{diag}})$），在 `atft_fact_post` 中实时监测前向最坏静默误差界 $\hat{\kappa}(A) \cdot 4\tau_{\text{bwd\_rel}} > \varepsilon_{\text{fwd}}$；越界时自动还原干净输入备份并触发门控升级。
- `passes/AdaptiveFTPass.cpp`：新增正交开关 `-atft-cond-gate`（默认关闭，不改变既有基线行为），对编译期自动识别出的全部矩阵分解/线性求解核（含未见外部核）自动生成“$O(N^2)$ 逆映射验算快路径（`.atft_cond_fast`）+ 指令级精确三模备选通道（`.atft_cond_safe`）”双版本分发器。

**评测驱动与数据**：
- 驱动与脚本：`experiments/roadmap/cond_gate_driver.c`、`experiments/roadmap/evaluate_cond_gate.py`
- 数据文件：`results/opt/roadmap/cond_gate_fi_sweep.csv`、`results/opt/roadmap/cond_gate_perf.csv`

---

## 1. 核心实证结果（`pb_ludcmp`，$\kappa(A) \in [10^1, 10^{13}]$，300 paired binary FI trials/格）

| 真实条件数 $\kappa(A)$ | 在线 $O(N^2)$ 估计 $\hat{\kappa}(A)$ | 门控升级 (`Esc`) | 无保护 `SDC@1e-4` | 旧常数 `1e-8` `SDC@1e-4` | **Higham 紧界 `SDC@1e-4`** | **双门控 `CondGate` `SDC@1e-4`** | 全程常驻 `AlwaysTMR` `SDC@1e-4` |
|---:|---:|:---:|---:|---:|---:|---:|---:|
| $10^1$ | `2.09e+01` | 0 | 19.00% | 0.00% | **0.00%** | **0.00%**（`@1e-8`: 0.00%） | 0.00% |
| $10^3$ | `2.43e+03` | 0 | 30.33% | 0.00% | **0.00%** | **0.00%**（`@1e-8`: 0.00%） | 0.00% |
| $10^5$ | `2.60e+05` | 0 | 35.67% | 5.00% | **0.00%** | **0.00%** | 0.00% |
| $10^7$ | `2.83e+07` | 0 | 41.67% | 14.67% | **0.00%** | **0.00%** | 0.00% |
| **$10^8$** | **`2.56e+08`** | **1（切点）** | 43.00% | 21.33% | **0.00%** | **0.00%** | 0.00% |
| $10^9$ | `2.61e+09` | 1 | 53.33% | 26.00% | 2.67% | **0.00%** | 0.00% |
| $10^{11}$ | `2.68e+11` | 1 | 53.00% | 33.67% | 8.00% | **0.00%** | 0.00% |
| $10^{13}$ | `2.74e+13` | 1 | 64.67% | 43.67% | 18.00% | **1.67%** | 1.67% |

### 关键结论
1. **无求逆在线条件数估计器全跨度精确**：跨越 12 个数量级（$10^1 \to 10^{13}$），仅以 $O(N^2)$ 三角回代代价估计出的 $\hat{\kappa}(A)$ 与真实谱条件数 $\kappa_2(A)$ 始终维持在 `2.1×–2.8×` 的紧上界带内，且全区间无故障误报率 `clean_fa = 0`。
2. **Higham 机器精度紧界消灭拍脑袋常数缺陷**：单靠替换启发式 `1e-8/1e-7` 为理论机器精度紧界，即将良态下 `SDC@1e-8` 由 `9.0%–15.0%` 清零至 **`0.00%`**，并将 `SDC@1e-4 = 0.00%` 的安全条件数边界从 $\kappa \le 10^3$ 推远 **5 个数量级**至 $\kappa \le 10^8$。
3. **双门控在物理相变悬崖前精确切换**：在单纯后向验算撞上 $\kappa(A) \cdot u_{\text{fp64}} > \varepsilon_{\text{fwd}}$ 物理天花板（$\kappa = 10^9$ 时 `Higham` 漏检 `2.67%`）之前，门控在 $\kappa = 10^8$ 精准自动触发 `Esc = 1`，使 $\kappa \in [10^8, 10^{11}]$ 极端病态区的 `SDC@1e-4` 保持 **`0.00%`**，并在 $\kappa = 10^{13}$ 追平全程常驻三模（`1.67%` vs `1.67%`）。
4. **开销与未见泛化**：
   - 绑核纯 `-O3` AVX-512 实测（$N=256$）：良态（$\kappa=10^2$）时 `pb_ludcmp` 仅付出 **`1.052×`** 开销（vs 全程向量三模 `1.270×`），极端病态（$\kappa=10^{11}$）时按需升档至 `1.337×`（`pb_cholesky` `2.480×`）。
   - 对未见外部星载轨道定轨求解核 `bench_ho_od_normal_eq`，`-atft-cond-gate` 零硬编码自动发射 `ATFT_COND_GATE_EMITTED,bench_ho_od_normal_eq,bench_ho_od_normal_eq.atft_cond_safe`；全套 `run_thesis_demo.py` 与 `evaluate_heldout_generalization.py`（12 算子 300 trials/核）回归全部通过，零退化。
