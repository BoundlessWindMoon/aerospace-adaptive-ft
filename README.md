# 面向空天计算的自适应容错编译

**在给定可靠性要求下，哪些计算可以用校验降低保护开销，哪些时刻需要完整复算？**

项目用 LLVM 识别能够建立校验关系的计算，生成候选实现，再用任务输出和实测耗时判断候选是否值得启用。轨道日程只在已测量的候选中选档。下面按这三个环节给出可复核的结果。

## 1　结构判定与分派

相同的循环和下标可以对应乘积、加法或带偏置的更新。若只匹配访存关系，错误的校验式甚至会把正确结果改坏。[六个归约用例](experiments/structural_audit/semantics.csv)中，旧版在三个反例上各误改 64 个正常输出。[当前 Pass](passes/AdaptiveFTPass.cpp)检查归约表达式和访问关系，拒绝在这三例上套用矩阵乘校验。启用组合保护时，通用双模冗余接手。

判定结果只说明当前模板能否证明校验关系。对无预处理摘要、精确算术、候选输出至多一处错误的矩阵乘验证，[最坏逻辑读取量](docs/IR_VERIFICATION_DECISION.md)为 $MK+KN+MN$。相同读取量的三个矩形实例中，[校验和复制的耗时排序](experiments/structural_audit/dispatch.csv)随形状改变。选档因此需要实际成本。

## 2　保护生成与任务验证

分类评测器显式采用矩阵乘实现卷积。三条路径共享输入、权重和最终输出定义。故障导致的类别翻转以无故障直接卷积为参照。

| 候选 | 实际执行路径 | 校准耗时 μs/块 | 条件翻转率上界 |
|---|---|---:|---:|
| N 单执行 | 普通版本执行一次 | 22.651 | 3.5111% |
| G 区域保护 | Pass 插入代数校验和剩余写回保护，评测器按告警和分差复核 | 41.239 | 2.6692% |
| R 双执行 | 普通版本执行两遍，类别不同时再执行一遍 | 41.649 | 0.0584% |

[分派代码](experiments/structural_audit/region_dispatch.c)与[复算逻辑](experiments/eval_suite.c)明确了编译器和评测器的分工。[校准](results/classification/region_class_faults.csv)用 27 个图块，两个注错位置等概率。日程冻结后再评估 54 个留出图块。

[逐位穷举](results/classification/region_class_grid.csv)中，区域保护把卷积校验前注错引起的错类从 98,988 次降到 0 次，最终分数写回后仍有 1,474 次错类。局部保护的价值受未覆盖位置限制。[四位置消融](docs/CLASS_GUARD_VALUE.md)另行区分区域保护整条路径和卷积冗余告警各自的贡献。

## 3　轨道自适应选档

[轨迹模型](experiments/atft_core.py)从 SAMPEX 轨道几何构造故障率代理量 λₜ。[日程生成](experiments/structural_audit/class_contract.py)先保留满足 λₜ qₐ ≤ 10⁻⁴/s 的候选，再选校准耗时最低的一档。固定策略以全程峰值做同样选择。上限按活跃计算秒定义，取值用于让这条轨迹跨过切换阈值。

| [冻结日程](results/classification/region_class_plans.csv) | N | G | R | 切换次数 | 留出中位耗时 μs/块 |
|---|---:|---:|---:|---:|---:|
| 最便宜的可行固定档 | 0 | 0 | 4,320 | 0 | 42.34 |
| 两档自适应 | 4,215 | 0 | 105 | 28 | 23.77 |
| 三档自适应 | 4,215 | 35 | 70 | 51 | 23.96 |

**调度收益。** 固定双执行改为两档自适应，逐轮配对节时中位数为 **43.89%**。仅 2.43% 的时段使用双执行，覆盖 45.90% 的代理故障暴露。此对照只使用 N 和 R。

**区域保护的增量。** 加入 G 后，35 个采样点替代了双执行，预测全程节时 0.0144%，配对实测耗时增加 0.38%。留出统计上界有 5 个越限点，[指定有限集合的穷举](results/classification/region_class_audit.csv)中为 0。现有证据未显示 G 带来稳定的额外加速。

**适用范围。** 计时来自固定权重 CNN、Indian Pines 图块和离线日程的无故障回放。类别翻转衡量相对无故障输出的变化。代理速率和实验上限不能确定真实在轨达标情况。若按墙钟秒约束同等吞吐量的任务，执行占空比会改变最少复算次数。详见[预算与暴露条件](docs/THESIS_EVIDENCE_GAP.md#六轨道时机和预算口径)。

## 复现

从项目根目录运行。第一条使用已有数据，后两条分别复测归约判定和分类链。

~~~bash
python3 experiments/mainline.py replay
python3 experiments/structural_audit/audit.py
python3 experiments/mainline.py run
~~~

主结果在 `build/mainline/<模式>/summary.md`，敏感性分析在同目录的 `sensitivity.md`。归约复测独立写入 `build/structural_audit/`。环境、完整注错选项和测试命令见[实验说明](experiments/README.md)。[研究记录索引](docs/README.md)列出各项结论、实现、原始记录和适用边界。
