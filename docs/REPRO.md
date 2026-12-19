# 复现与溯源清单（REPRO）

> **历史记录**　本文保留早期实验的假设和数值。当前任务、预算与复现口径见[研究记录索引](README.md)。

论文每条结论/图表 → 产它的脚本 → 输入 → 输出 CSV。canonical 结果在
`results/opt/`；探索期一次性产物已归档到 `results/opt/archive/`（留盘、不入库）。
冻结基线 `results/rq1_*.csv` 不被任何此处脚本触碰。

运行约定：脚本从仓库根目录执行，例如 `python3 experiments/adaptive_capstone.py`。

## 1. 保护菜单与覆盖率（SDC/DUE 实测）

- **8策略×6类别×200trials FI+PMU 矩阵**
  - 脚本：`experiments/run_opt_ablation.py`（消融驱动）→ `experiments/aggregate.py`（聚合）
  - 输出：`pmu_a4_t200_matrix_solid.csv`、`fi_outcomes_a4_t200_matrix_solid.csv`
- **每核属性表（meanW/可约/各策略 cyc 比/fp64 SDC）**
  - 脚本：`experiments/build_property_table.py`
  - 输入：上面两个 matrix_solid CSV + `kernel_vectorization.csv`
  - 输出：`kernel_properties_a4_t200_matrix_solid.csv`
- **x86 静态向量化度量**
  - 脚本：`experiments/measure_vectorization.py`（objdump 真 SUT 二进制）
  - 输出：`kernel_vectorization.csv`
- **B1 开销 vs 向量化相关 + B2 λ 交叉**
  - 脚本：`experiments/analyze_cost_model.py`
  - 输入：kernel_properties + matrix_solid CSV

## 2. 粗粒度 / fork 隔离 / 范围检测 / 自检投票器

- **coarse DMR+重执行、fork 隔离 TMR**（SDC→0 / DUE→0）
  - 脚本：`experiments/eval_suite.c`（harness，`ATFT_COARSE` / `ATFT_COARSE_FORK` 环境变量）→ `aggregate.py`
  - 输出：`delta_table_a4_k4_coarse_fi.csv`、`delta_table_a4_k4_coarse_fork.csv`
- **范围/症状检测（M2）**
  - 脚本：`eval_suite.c`（`ATFT_RANGECHECK`）
  - 输出：`delta_table_a4_k4_rangecheck_k{2,4,8}.csv`
- **自检投票器 vs 普通投票器（信任基）**
  - 脚本：`experiments/measure_voter_inline.py`、`experiments/coarse_rmt.c`（`mc_voter`/`voter_self_check`）
  - 输出：`voter_inline_fi.csv`、`voter_inline_pmu.csv`

## 3. 廉价结果校验与其边界（verify/compute = Blum gap）

- **通用 Freivalds 结果校验**（Cholesky/LU ~1×、检出 ~100%）
  - 脚本：`experiments/freivalds_check.c`（`freivalds_probe` 原语）
- **stencil 极值原理界校验（负结果，界定廉价校验适用域）**
  - 脚本：`experiments/stencil_check.c`
- **粗粒度多核 scaling（gemm）**
  - 脚本：`experiments/measure_coarse_scaling.py`（编译 `coarse_scaling.c`，warmup + 中位/21 次，核数经 taskset 作真参数）
  - 输出：`core_saturation_sweep.csv`
  - 另：`experiments/coarse_rmt.c` 是共模/投票器蒙特卡洛的演示器（非墙钟口径）

## 4. 真实工作点（少核）下包络

- **核占用扫描（并行 ~1× 只在空闲核≥副本数时成立）**
  - 脚本：`experiments/measure_coarse_scaling.py`（实测，含 fork 墙钟）
  - 输出：`core_saturation_sweep.csv`
  - 注：`few_core_envelope.py` 内含硬编码常量，仅作下包络绘图，不作测量来源
- **自适应下包络（每核选最便宜 SDC=0 策略）**
  - 脚本：`experiments/lower_envelope.py`
  - 输入：matrix_solid CSV + `coarse_overhead_subset.csv`
  - 输出：`lower_envelope_a4_t200_matrix_solid.csv`

## 5. 自适应 capstone（λ(t) 驱动 + 控制论）

- **轨道 λ 剖面（离线一次性，产物入库）**
  - 脚本：`experiments/orbit_rates.py`（SGP4+IGRF，须 sgp4/ppigrf）
  - 输出：`results/rq9_orbit_profile.csv`、`results/rq9_orbit_timeseries.csv`
- **一套控制器跑三轨道 + 五组实验**
  - 脚本：`experiments/adaptive_capstone.py`
  - 输入：`kernel_properties_*_matrix_solid.csv`、`coarse_overhead_subset.csv`、`rq9_orbit_timeseries.csv`
  - 输出：
    - 菜单+切换门限 → `capstone_menu.csv`
    - 三轨道 payoff（串行/并行）→ `capstone_payoff.csv`、`capstone_trace_{leo,sso,geo_flare}_{serial,parallel}.csv`
    - 协态 vs 速率上限 → `capstone_costate.csv`
    - 真实连续 λ（省 TMR 48–68%）→ `capstone_continuous.csv`
    - 可靠性-开销 Pareto 前沿 → `capstone_pareto.csv`
    - 在线 ECC 流 λ̂ SNR 负结果 → `capstone_online.csv`

## 6. 中期报告图表测量（2026-11-23 新增）

- **真假保护指令计数（图1.4）**
  - 脚本：`experiments/measure_fake_protection.py`（编译 `experiments/fake_protection_demo.c` 三变体：
    单链 / 影链无构造 / 影链带副作用空内联汇编，标量全展开口径）
  - 输出：`fake_protection_counts.csv`（72 / 73 / 145：无构造影链被 -O3 GVN 折叠，带屏障存活 ≈2×）
- **指令分类归因（图4.4）**
  - 脚本：`experiments/measure_instr_mix.py`（exact-tmr 与 native 的 bench_* 机器码指令差分，
    按助记符分五类：冗余浮点算术 / 向量组装 / 标量搬运 / 表决比较 / 其他）
  - 输出：`instr_mix_exact_tmr.csv`（聚合）；`instr_mix_exact_tmr_bybench.csv`（逐函数粒度，
    added 为**未截断**差值，允许负值——逐函数之和恰等于聚合口径 11,353，图4.4 分解面板用）
- **ABFT 校验开销-N 曲线（图4.2）**
  - gemm 插桩管线口径：METHOD.md「渐近性」表（--scale 插桩 gemm，周期倍率，N=32/64/128/256）
  - Cholesky/LU 独立程序口径：`experiments/freivalds_check.c`（链接 `build/benchmarks_ssa.ll`），
    N=128…1024 扫描，开销=（分解+校验）/分解 墙钟
  - 合并输出：`freivalds_overhead_vs_n.csv`（source 列区分两种口径）
- **自检表决逃逸率与共模边界（图4.7）**
  - 脚本：`experiments/coarse_rmt.c`（须链接 `build/benchmarks_ssa.ll`；
    注意 build/ 下旧二进制无 mc_voter 段，需重编）
  - 实测：普通投票器逃逸 100% / 自检表决 0%（检出 100%）；共模输入 100% 击穿（N=128，2000 trials）
- **图脚本与产物**：`docs/figures/midterm/gen_*.py` → `fig*.pdf/.png`，
  统一风格 `paper_plot_style.py`（WQY 微米黑，矢量 PDF+PNG 双出）。

## 7. 学位论文封板核心实验与新版主图（2026-12-03 新增）

全部新结果位于 `results/opt/roadmap/`，冻结基线 `results/rq1_*.csv` 与 `results/opt/*_matrix_solid*` 未作任何修改。

- **一键现场核验演示（编译判定 + 机器码存活审计 + 实时注错，约 5 秒）**
  - 命令：`python3 experiments/roadmap/run_thesis_demo.py`
- **地基 P4：SSA 冗余存活三谓词消融、COAST 后端折叠复现与通道加权判据（第 4 章，图 3）**
  - 脚本：`python3 experiments/roadmap/verify_survival_predicates.py`
  - 输出：`results/opt/roadmap/p4_predicate_matrix.csv`、`p4_pass_lane_oracle.csv`、`docs/P4_SURVIVAL_VERIFICATION_RESULT.md`
- **结构轴 C-A：6 类不变量（14 负载）编译期自动合成注错与绑核规模收敛（第 3 章，图 2）**
  - 二进制注错：`python3 experiments/roadmap/evaluate_abft_ext_pass.py` → `results/opt/roadmap/abft_ext_pass_evaluation.csv`
  - 绑核配对计时规模收敛：`experiments/roadmap/pass_abft_scaling.c`（`taskset -c 2`）→ `results/opt/roadmap/abft_ext_scaling.csv`
  - Stencil 谱模态与尾数条件数专项：`experiments/roadmap/stencil_checksum.c`、`stencil_checksum_3d.c` → `docs/STENCIL_SPECTRAL_RESULT.md`
- **泛化与复合辐射边界：冻结 Pass 未见算子盲测（Held-out）与多比特翻转/突发（MBU & Burst）**
  - 冻结编译器 12 未见外部算子盲测：`python3 experiments/roadmap/evaluate_heldout_generalization.py` → `results/opt/roadmap/heldout_generalization.csv`、`docs/HELDOUT_GENERALIZATION_RESULT.md`
  - 空间 MBU（1/2/4/8-bit）与多粒子突发（2x/4x Burst）：`python3 experiments/roadmap/evaluate_mbu_burst_robustness.py` → `results/opt/roadmap/mbu_burst_robustness.csv`、`docs/MBU_AND_BURST_ROBUSTNESS_RESULT.md`
- **载体轴 C-C：同二进制跨存储层次 Roofline 扫描与 RISC-V 跨平台验证（第 4 章，图 4）**
  - L1→L3→DRAM 扫描与多核轨道能量账本：`python3 experiments/roadmap/evaluate_energy_and_cost_model.py`（含 `roofline_cache_dram_sweep.c`）→ `results/opt/roadmap/roofline_cache_dram_sweep.csv`、`orbital_energy_pricing.csv`、`docs/ENERGY_AND_ROOFLINE_MODEL_RESULT.md`
  - RISC-V `qemu-riscv64` 二进制注错与 `rv64gcv` `VLEN=128/256/512` 审计：`python3 experiments/roadmap/evaluate_riscv_cross_platform.py` → `results/opt/roadmap/riscv_qemu_fi_evaluation.csv`、`riscv_rvv_vlen_sweep.csv`、`docs/RISCV_CROSS_PLATFORM_RESULT.md`
- **环境与组合轴 C-B：真实星载应用、ESA OBPMark 优先级反转与下游传播（第 5 章，图 5/6）**
  - 8 个星载负载双档注错：`python3 experiments/roadmap/evaluate_aerospace_pipelines.py` → `results/opt/roadmap/aerospace_workloads_e2e.csv`
  - ESA `OBPMark v0.3` 串联误差掩没与 `13.6×` 优先级反转：`experiments/roadmap/obpmark_chain_prop.c` → `results/opt/roadmap/obpmark_chain_prop.csv`、`docs/AEROSPACE_PIPELINES_E2E_RESULT.md`
  - 下凸包极点、归一化放大与决策边界 `erfc` 定律：`experiments/roadmap/analyze_supply_curve.py`、`margin_flip.c`、`composition_aware_allocation.py` → `supply_curve_analysis.csv`、`margin_flip_N128.csv`、`composition_allocation.csv`
- **全套新版学位论文主图一键重绘（PDF / SVG / PNG 300dpi）**
  - 命令：`python3 docs/figures/thesis/generate_all_thesis_figures.py`
  - 输出：`docs/figures/thesis/fig1..fig6.[pdf|svg|png]`

## 8. 权威多维指标诊断与两个自适应门控闭环（2026-12-04 新增）

- **SDC 之外的四维权威指标诊断（结局分类/多容差谱、校验器盲注暴露、κ(A) 相变、尾延迟）**
  - 命令：`python3 experiments/roadmap/run_diagnostic_metrics.py`
  - 输出：`results/opt/roadmap/diag_{bitfield_qor_spectrum,checker_exposure,condition_number_sweep,tail_latency_deadline}.csv`、`docs/DIAGNOSTIC_METRICS_AND_PHENOMENA.md`
- **点 A：Higham 紧界 + 条件数 κ(A) 双门控（`-atft-cond-gate`）**
  - 命令：`python3 experiments/roadmap/evaluate_cond_gate.py`
  - 输出：`results/opt/roadmap/cond_gate_{fi_sweep,perf}.csv`、`docs/CONDITION_GATED_ABFT_RESULT.md`
- **点 B：截止期感知保护档在线选择（`-atft-deadline-gate`，GNC 硬实时 vs 批处理反转）**
  - 命令：`python3 experiments/roadmap/evaluate_deadline_gate.py`
  - 输出：`results/opt/roadmap/deadline_gate_{law,scenarios,closed_loop,perf}.csv`、`docs/DEADLINE_GATE_RESULT.md`

## 归档说明

`results/opt/archive/`：2026-11 的 pgsp / path-frontier / delta-profile / boundary /
c1–c4 / 标定（cal/hpc_cal）/ 验证（ftcheck/frontier_validation）/ approxcheck 等
探索一次性产物，均已被上面 canonical 结果取代，留盘备查、不入 VCS。

## 如何补一个实验

固定契约，照这五步做，新实验即可被复现也能进本清单：

1. **复用核心**，别复制粘贴菜单/求解/轨迹逻辑。从 `experiments/atft_core.py` import：
   ```python
   from atft_core import (build_menu, load_continuous_lambda,
                          integrate, choose_ratecap, choose_costate,
                          solve_to_budget, trace_leo, trace_sso, trace_geo_flare)
   ```
2. **读** `results/opt/` 下的 canonical CSV（见上面各节），不要读 `archive/`，
   不要改已冻结的输入（`kernel_properties_*_matrix_solid.csv`、`coarse_overhead_subset.csv`、
   `rq9_orbit_timeseries.csv`、`results/rq1_*`）。
3. **写** 输出到 `results/opt/<实验名>.csv`，一个实验一个文件，列名自解释。
4. **可复现**：任何随机必须带固定种子（如 `np.random.default_rng(12345)`），
   不得用系统时间/无种子随机。新脚本放 `experiments/`，从仓库根目录运行。
5. **登记**：在本文件对应小节补一行「结论 → 脚本 → 输入 → 输出」。

需要新的 FI 覆盖率/开销数据（新核或新策略）才动 `experiments/eval_suite.c`——那是
重编译路径，改完要重跑 `run_opt_ablation.py` + `aggregate.py` 重生成 matrix_solid。

## 负载无关评测器（tools/）

`tools/workload_eval.py` 把"负载"和"测试"解耦：测试逻辑固定，任何负载只要给一张
符合契约的剖面表就能无感跑通并产出 md 报告。

- **契约**：CSV 列 `benchmark,policy,overhead_x,e_sdc`，每个 benchmark 至少含一行
  `policy=native`。`results/opt/capstone_menu.csv` 即一份合法剖面（当前 PolyBench 负载）。
- **用法**：`python3 tools/workload_eval.py [--menu <profile.csv>] [--name <负载名>]`
  → 产出 `tools/reports/<负载名>_report.md`（连续 λ payoff / 达标性 / Pareto / 要点）。
- **例子**：`tools/example_workload.csv` 是一份与 PolyBench 无关的合成负载，
  `--menu tools/example_workload.csv` 跑出独立报告，评测器代码一行不改。

### 统一报告

`tools/build_report.py` 把所有层面汇成**一个 md**（`tools/reports/full_report.md`）：
①保护菜单(o,e) ②策略级覆盖与开销(solid FI 矩阵) ③少核下包络 ④自适应 payoff(现跑)
⑤在线 λ̂。数据**生成**仍分散各源（各节标题标了 CSV），本工具只统一**汇总消费**；
换负载/补实验后重跑即可刷新整份报告。
    python3 tools/build_report.py

