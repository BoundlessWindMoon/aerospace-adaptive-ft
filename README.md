# 面向空天计算的自适应容错编译

[研究读本 · 从中期方案到任务交付保护](docs/guide/README.md)　七篇短文讲清设计依据、实验结果和适用边界，阅读无需源码。

**当前自动入口**　[选择投影或共享复算的依据与配对结果](tools/transparent/REFINE.md) · [编译器](tools/transparent/auto.py) · [逐次计时](results/transparent-refine/timing.csv) · [按故障阶段统计](results/transparent-refine/events.csv)。以下统一系统对照保留优化前的冻结版本。

**统一系统对照**　[中期版本、已知长度双算与当前系统](tools/transparent/SYSTEM.md) · [配置](tools/transparent/system.yaml) · [逐阶段交付](results/transparent-system/events.csv) · [配对耗时与快照](results/transparent-system/comparison.csv)。39 个入口共用同一套事件生成和交付判定。对 2MM、3MM，编译器利用已有输入比对进一步省去 5 个局部检查，相对保留检查的节时中位数为 10.74%。主实验全部入口相对双算的耗时比中位数为 1.005。用 `python3 -B tools/transparent/verify_system.py` 复核。

**论文实验**　[研究问题、主要发现与局限](docs/THESIS_EXPERIMENTS.md) · [统一配置](experiments/configs/thesis.yaml) · [复现指南](experiments/protocol/README.md) · [主报告](results/thesis/report.md) · [另一逻辑核的复测](results/thesis-rq4-replica/report.md)

**自动接入**　[从 C 或 LLVM IR 生成保护库](docs/AUTOMATION.md) · [自动接入实验](results/automation/adaptive/plans.csv) · [判定可消除的局部 ABFT 检查](docs/ABFT_PRUNING.md)

**保留原调用方式**　[自动接管与预算选档](tools/transparent/FALLBACK.md) · [调用与存储检查](tools/transparent/EFFECTS.md) · [交付投影分析](tools/transparent/README.md) · [统一配置](tools/transparent/fallback.yaml) · [逐入口支持范围](results/transparent-effects/cases.csv)。构建插件后可运行 `python3 -B tools/transparent/auto.py tests/fixtures/serial.c --out build/demo`。单个候选函数无需指定函数名、输入、输出或投影方向。多入口模块可用 `--entry` 选择要导出的函数。

编译器优先生成交付投影。无法生成时，若能确定读写范围并安全重执行，默认采用独立双算。具备局部保护的入口在显式开启预算模式后可切换到原局部 ABFT 或通用 DMR。扩展调用与存储分析后，PolyBench 自动接入从 8/30 经 22/30 增至 30/30，外部函数从 3/10 经 6/10 增至 9/10。最新增加的 11 个入口只提供双算。用 `python3 -B tools/transparent/verify_effects.py` 复核覆盖、交付结果和尺寸切换开销。

**哪些局部校验可以省去**　[三方案对照与冻结后接入实验](tools/validation/README.md) · [实验配置](tools/validation/protocol.yaml) · [两次计时](results/validation_comparison.csv)

保持交付校验与恢复，在两个矩阵程序上比较保留全部局部 ABFT、按证明删减和全部删除。20,832 个定向同列扰动中，三种方案的交付超差次数依次为 0、0、2,344。按证明删减相对全保留的无故障节时中位数为 4.35%，同机复测为 6.13%。当前工具仍有明确的[自动接入边界](results/validation/cohorts.csv)。执行 `python3 -B tools/validation/run.py verify` 可单独复核本轮，添加 `--all` 可连同早期归档及论文图表一起核对。

从项目根目录执行 `python3 -B tools/thesis_evidence.py verify` 可核对冻结记录。完整重建使用 `python3 -B experiments/run.py run --suite thesis --strict-source`。下文保留早期实验及其单独的测量口径。

使用 `python3 -B tools/measured_workspace.py --package build/reproduction.zip` 可在临时目录还原被测源码，严格核验五份旧归档，再生成主实验与复测的复现包。运行需要 GNU patch，请选用新文件名。包内保留原始源码摘要、两个实验目录和对照表，第三方仓库与遥感数据需在重建时另行准备。

**给定任务的可靠性要求，编译器如何利用已有计算减少保护开销，运行时怎样选出够用的一档？**

LLVM 先识别可以用算法级容错（ABFT）校验的区域，再用通用双模冗余（DMR）保护剩余计算。两层保护可以共享故障发生前保存的信息。最后，选档器根据任务输出误差和实测时间，决定什么时候值得启用哪一档。

**[从交付结果反推保护，再接入原选档器](docs/CLOSED_LOOP.md)**　2MM、3MM 和 FP64 分类链用同一份故障影响关系推导校验方向。分类链进一步把卷积误差上界传给类别判断。联合实验在同一批事件上对比原保护、生成校验和双算，并分开核算单次调用与整段轨道的收益。[复现与只读核验](experiments/closed_loop/README.md)

[矩阵区域实验](docs/REGION_SHADOW.md)贯通这三个环节。两次重读可能得到同一个坏值。对已证明使用旧矩阵的缩放操作，Pass 能把 DMR 的第二次读取定向到 ABFT 已保存的快照。GEMM、2MM、SYRK 和 SYR2K 共用这一规则。下文的 CNN 实验还检查了无法借用矩阵校验的输入重排、激活和分类输出。

## 1　结构判定与分派

相同的循环和下标可以对应乘积、加法或带偏置的更新。若只匹配访存关系，错误的校验式甚至会把正确结果改坏。[六个归约用例](experiments/structural_audit/semantics.csv)中，旧版在三个反例上各误改 64 个正常输出。[当前 Pass](passes/AdaptiveFTPass.cpp)检查归约表达式和访问关系，拒绝在这三例上套用矩阵乘校验。启用组合保护时，通用双模冗余接手。

判定结果只说明当前模板能否证明校验关系。对无预处理摘要、精确算术、候选输出至多一处错误的矩阵乘验证，[最坏逻辑读取量](docs/IR_VERIFICATION_DECISION.md)为 $MK+KN+MN$。相同读取量的三个矩形实例中，[校验和复制的耗时排序](experiments/structural_audit/dispatch.csv)随形状改变。选档因此需要实际成本。

## 2　保护生成与任务验证

### 矩阵初始化与乘加

在 4 个原有 PolyBench 内核上，复用快照保留了逐位比较。快照完成后、缩放开始前，标准输入的静默输出变化从 8,259 次降为 0，两版均无超过 1% 的漏检。专门构造的相消输入中，超过 1% 的漏检从 7,762 次降为 0。快照前的输入错误仍可能漏检。[同一行和对应的两个执行](docs/REGION_SHADOW.md#为什么必须保留旧值的信息)解释了这条边界。

### 卷积与分类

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

**矩阵区域的选档。** 同一个选档器也能在原版与快照版之间选择。仅考虑快照后至缩放结果的两处注错，按常规和相消两组输入的最坏分组漏检率制定日程。SYR2K 在 4,320 段中有 361 段使用快照版，常规输入回放比可行固定档节时 7.72%。计入快照前错误后，该核有 645 段两档均不满足预算。[矩阵选档与适用范围](docs/REGION_SHADOW.md)单独报告矩阵误差，不与错类率合并。

## 补充案例

[训练过的光谱分类器与末端按需校验](docs/DECISION_GUARD.md)有独立的模型、故障位置和复现路径。[方法与原始记录](experiments/decision_guard/README.md)只用于这一案例。

## 复现

从项目根目录运行。第一条核对冻结的分类和矩阵结果。后两条分别复测归约判定、分类链及矩阵区域实验。

~~~bash
python3 experiments/mainline.py replay --region-shadow
python3 experiments/structural_audit/audit.py
python3 experiments/mainline.py run --region-shadow
~~~

主结果在 `build/mainline/<模式>/summary.md`，敏感性分析在同目录的 `sensitivity.md`。归约复测独立写入 `build/structural_audit/`。环境、完整注错选项和测试命令见[实验说明](experiments/README.md)。[研究记录索引](docs/README.md)列出各项结论、实现、原始记录和适用边界。
