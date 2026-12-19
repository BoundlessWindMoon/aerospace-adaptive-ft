# 研究结论与证据索引

[项目首页](../README.md)按结构判定、保护生成、轨道选档说明结果。[实验说明](../experiments/README.md)给出复现命令。以下索引区分严格结论、有限集合验证和模型推算。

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
