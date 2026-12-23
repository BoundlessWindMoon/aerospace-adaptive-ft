# 研究结论与证据索引

[研究读本 · 从中期方案到任务交付保护](guide/README.md)　七篇短文讲清设计依据、实验结果和适用边界，阅读无需源码。

**当前自动入口**　[投影与共享复算的选择、尺寸切换及局限](../tools/transparent/REFINE.md) · [新旧版配对](../results/transparent-refine/comparison.csv)

**中期到当前系统**　[统一实验与停止条件](../tools/transparent/SYSTEM.md) · [中期编译器记录](../results/transparent-system/midterm.json) · [自动决策](../results/transparent-system/plans.json) · [逐组对照](../results/transparent-system/comparison.csv)

**交付投影无法生成时**　[通用保护与自适应选档](../tools/transparent/FALLBACK.md) · [什么程序能安全重执行](../tools/transparent/EFFECTS.md) · [接管与拒绝清单](../results/transparent-effects/cases.csv) · [选档记录](../results/transparent-fallback/schedule.csv)

**实验补测**　[3MM 输入与容差交叉补测](../results/thesis-cross/report.md)

**局部检查与自动接入**　[三方案与冻结后新程序验证](../tools/validation/README.md) · [原始清单](../results/validation/cohorts.csv) · [两次计时对照](../results/validation_comparison.csv)

**保留原函数调用**　[自动识别末端数组与入口故障来源](../tools/transparent/README.md) · [逐函数支持范围与拒绝原因](../results/transparent/cases.csv) · [扩大入口保护范围的开销](../results/transparent/timing.csv)

**整链指令补测**　[实验协议与复算](../tools/chain_fi/README.md) · [主表](../results/thesis-chain/report.md) · [同机复测](../results/thesis-chain-replica/report.md) · [逐版本核对](../results/thesis_chain_comparison.csv)

**论文实验评估**　[十篇容错硕士论文的实验设计、现有证据与补测建议](THESIS_EXPERIMENT_REVIEW.md) · [只读复算](../tools/assess_thesis.py)

**论文主实验**　[统一设计、结果与适用范围](THESIS_EXPERIMENTS.md) · [重建与核验](../experiments/protocol/README.md) · [正式表](../results/thesis/report.md) · [复测表](../results/thesis-rq4-replica/report.md)。以下专题保留原始问题和历史测量。

[项目首页](../README.md)按结构判定、保护生成、轨道选档说明结果。[实验说明](../experiments/README.md)给出复现命令。以下索引区分严格结论、有限集合验证和模型推算。

**统一描述**　[什么信息指导什么保护](PROTECTION_DECISIONS.md)用同一个矩阵核对照任务要求、故障位置与保护选择，串起中期的结构判定、低开销冗余和自适应选档。

**联合验证**　[从任务要求到保护生成和轨道选档](CLOSED_LOOP.md)在 2MM、3MM 和 FP64 分类链上复用生成器、区域保护和选档器，核对错误交付、恢复次数、两个逻辑核的调用耗时和位置分布变化。

**从交付要求生成保护**　[校验信号与恢复范围](EDGE_GUARD.md)从交付集合推导需区分的故障及最坏重算代价。在 6 个程序上回放推导结果，并在 2MM、3MM 和卷积的原有区域保护上实测。附[复现说明](../experiments/edge_guard/README.md)和短暂故障反例。

**后续实验与取舍**　[故障后，程序已经算出的哪些值还能信](EDGE_ROUNDS.md)补上可信版本、实际读取和数值误差三个条件，对比校验、恢复及其组合的收益与反例。附[只读核验](../experiments/edge_rounds/audit.py)。

**用同一份依赖分析指导正常路径**　[哪些输出可以共用一个校验和](../experiments/coimpact/README.md)从单故障可能同时影响的输出推导分组，验证六个程序的分组和两条矩阵链的独立末端校验。

**专题调研**　[多段计算之间，什么信息决定在哪里校验](survey/PROTECTION_PLACEMENT_20261223.md)对照消费前复核、传递上游校验值和区域复制，用现有 2MM 的定向注错区分故障时刻、校验方向和交付要求。

**补充案例**　[从分类结果反推一次推理所需的保护](DECISION_GUARD.md)在同一个训练模型上给出单值变化的分差界、两种复核算法、逐位故障回放、双核分别计时与轨道选档。[代码与复现](../experiments/decision_guard/README.md) · [原始表](../results/decision_guard/) · [先行工作对照](survey/PRIOR_ART_20261222.md)。其结果与通用区域保护实验分开统计。

**通用框架新增实验**　[区域保护如何复用故障前的信息](REGION_SHADOW.md)从同一行和的反例推导快照复用条件。在四个矩阵核中核对编译、注错、成本和自适应日程。[冻结记录](../results/region_shadow/)

## 1　结构判定与分派

| 结论 | 实现与原始记录 | 适用边界 |
|---|---|---|
| 只识别相同的循环和下标会误用校验等式。验证乘法树可排除三个已知反例 | [LLVM Pass](../passes/AdaptiveFTPass.cpp) · [归约测试](../experiments/structural_audit/reduction.c) · [执行结果](../experiments/structural_audit/semantics.csv) · [17 条插桩对照](../experiments/structural_audit/regression.csv) | 拒绝表示模板未证明。17 条是插桩记录数，包含同一函数的多个更新 |
| 矩阵乘单点输出错误的确定性检查有精确最坏读取下界 | [证明与前提](IR_VERIFICATION_DECISION.md) · [构造核验](../experiments/structural_audit/witnesses.csv) | 精确实数、独立输入和候选输出，无预处理摘要。FP64 小整数测试核验构造 |
| 相同最低读取量可以对应相反的耗时排序 | [形状对照](../experiments/structural_audit/dispatch.csv) · [逐轮时间](../experiments/structural_audit/rounds.csv) | 固定平台、实现与输入。静态读取量不能直接给出耗时 |

## 2　保护生成与任务验证

| 结论 | 实现与原始记录 | 适用边界 |
|---|---|---|
| 编译器能对已匹配更新插入校验，并对部分剩余写回和分支生成冗余 | [区域回归](../experiments/structural_audit/region.py) · [运行时](../runtime/atft_runtime.c) · [评测器](../experiments/eval_suite.c) | 分类评测器显式选择矩阵乘卷积。共享输入、控制路径和检查器仍有覆盖边界 |
| 局部保护能避免部分最终错类，分数写回后的翻转限制其独立价值 | [任务定义](THESIS_EVIDENCE_GAP.md#五分类链留出验证) · [逐位表](../results/classification/region_class_grid.csv) · [告警消融](../results/classification/region_class_coverage.csv) | 单次注错，固定权重和图块。四位置消融仅作事后分析 |
| 分差可提前识别一部分必漏事件，并限制候选的最大节时 | [判据](CLASS_GUARD_VALUE.md) · [逐块核验](../results/classification/region_class_witness.csv) · [筛选表](../results/classification/region_class_screen.csv) | 依赖指定的信息接口和正常输入复算假设。筛选只生成分析报告 |

## 3　轨道自适应选档

| 结论 | 实现与原始记录 | 适用边界 |
|---|---|---|
| 固定双执行到两档日程的配对节时中位数为 43.89% | [选档内核](../experiments/atft_core.py) · [校准上界](../results/classification/region_class_faults.csv) · [日程](../results/classification/region_class_plans.csv) · [计时](../results/classification/region_class_times.csv) | 冻结实验按活跃计算秒限速。单执行与双执行都走普通实现 |
| 三档相对两档的配对耗时增加 0.38%，区域保护未显示稳定增益 | [增量分析](CLASS_GUARD_VALUE.md) · [越限复核](../results/classification/region_class_audit.csv) | 留出统计上界与有限集合穷举回答不同问题。复测中候选可能因成本被淘汰 |
| 逐点和累计约束会改变最优日程，同吞吐量比较还需计入执行时间 | [交换证明](THESIS_EVIDENCE_GAP.md#六轨道时机和预算口径) · [预算来源](THESIS_EVIDENCE_GAP.md#七预算从哪里来) · [负载换算](THESIS_EVIDENCE_GAP.md#八相同吞吐量下的暴露与收益) | 轨道几何提供代理速率，实验预算未获得星上任务分配。负载表是模型推算 |

## 补充与历史记录

[校验代价](VERIFICATION_COST.md)、[资源代价](REDUNDANCY_RESOURCE_BOUND.md)、[共享故障边界](SHARING_COVERAGE_BOUND.md)与[微核对照](../experiments/common_contract/README.md)说明为什么实现成本与故障覆盖需要独立检验。[跨算子回归](HELDOUT_GENERALIZATION_RESULT.md)、[能耗模型](ENERGY_AND_ROOFLINE_MODEL_RESULT.md)和[跨平台记录](RISCV_CROSS_PLATFORM_RESULT.md)不参与本次分类选档。

[早期方法](METHOD.md)、[原复现清单](REPRO.md)、[中期实验](../MIDTERM_EXPERIMENT_REPORT.md)和[早期总账](THESIS_EXPERIMENT_CLOSE.md)保留原版本假设。旧菜单曾将部分受保护动作的风险直接设为零，不能和当前分类链的注错上界混用。
