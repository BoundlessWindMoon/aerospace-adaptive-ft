# 复现结构判定、分类保护和轨道选档

**论文统一入口**　[实验指南](protocol/README.md) · [YAML](configs/thesis.yaml) · [研究问题与结论](../docs/THESIS_EXPERIMENTS.md)。用 `python3 -B experiments/run.py plan --suite thesis` 查看解析后的计划。下文各入口用于历史对照和单项开发。

[生成校验、剩余冗余与原选档器的联合实验](closed_loop/README.md)覆盖 2MM、3MM 与 FP64 分类链。使用 `bash experiments/closed_loop/verify.sh` 可只读核对三组记录、两核计时及位置分布敏感性。

矩阵实验与分类链共用原有 Pass 和选档器。加上 `--region-shadow` 可在主报告中核对 ABFT 快照复用实验。训练光谱分类器的[末端按需校验](decision_guard/README.md)作为独立案例保留。

[从交付要求推导校验信号和恢复范围](edge_guard/README.md)单独构建在 `build/edge`。用 `python3 experiments/edge_guard/audit.py` 可只读复核已有的故障、分组和耗时记录。

[从一次故障的影响范围推导校验分组](coimpact/README.md)复用上述轨迹，单独构建在 `build/coimpact`。用 `python3 -B experiments/coimpact/probe.py --audit` 核对分组、不同方向的漏报与正常调用计时。

[多轮实验汇总与取舍](../docs/EDGE_ROUNDS.md)包含[存活版本](edge_rounds/recovery/README.md)、[区间取样](edge_rounds/interval/README.md)、[数值容差](edge_rounds/tolerance/README.md)和[定位、读取检查及组合消融](edge_rounds/locator/README.md)。用 `python3 -B experiments/edge_rounds/audit.py` 只读核对计数、跨实验对照和配对计时。

旧分类实验的入口是 [mainline.py](mainline.py)。从项目根目录运行。每次运行在 `build/mainline/<模式>/` 更新结果与分阶段日志，保留 [results/classification](../results/classification/) 的原始记录。相同工作区的编译共享 `build/region`，请顺序执行。

| 命令 | 会复算的部分 | 输出 |
|---|---|---|
| `python3 experiments/mainline.py replay --region-shadow` | 同时核对分类结果与矩阵实验的反例、注错汇总、预算、选档和配对时间 | `build/mainline/replay/summary.md` |
| `python3 experiments/structural_audit/region_shadow.py` | 单独重建四个编译版本，逐位注错，复测耗时与轨道日程。加 `--replay` 只读冻结记录 | `build/region/shadow/` |
| `python3 experiments/mainline.py replay` | 由冻结校准表重建日程，核对原记录，重算有限集合中的风险和增量价值 | `build/mainline/replay/summary.md` |
| `python3 experiments/structural_audit/audit.py` | 独立重编译归约用例，核对正常输出、校验、回退、下界构造和形状计时 | `build/structural_audit/` |
| `python3 experiments/mainline.py run` | 重建 Pass、区域回归、配对注错、选档和计时、分差下界与分数逐位核验。使用冻结的全量表事后核对 | `build/mainline/run/summary.md` |
| `GRID_JOBS=8 python3 experiments/mainline.py run --exhaustive` | 在前项基础上重建两个选档位置的穷举表，并在留出集上补齐输入重排和 ReLU。合计 18,092,160 个不同事件，均执行三个候选 | 同一复测目录 |

### 如何核对三个环节

1. **结构判定。** `summary.md` 第一节始终核对仓库中的[六个归约用例](structural_audit/semantics.csv)和[既有插桩记录](structural_audit/regression.csv)。这两份历史对照与分类计时分开。独立复测用 [audit.py](structural_audit/audit.py)，需要 Linux、Python 3、LLVM/Clang 15、CMake 和可读取的 Git 基线 `e27f0d0`。仅当已有 `build/benchmarks_ssa.ll` 时复测既有插桩。对照两处的 `semantics.csv`、`witnesses.csv` 和可选的 `regression.csv`。形状计时受机器和系统负载影响。
2. **保护生成。** 第二节在留出图块上按故障位置比较最终类别。N 为单执行，G 为 Pass 生成的区域保护配合任务复核，R 为普通实现的双执行。屏蔽告警只用来区分告警本身和其余保护的作用。
3. **轨道选档。** 第三节先比较固定档与两档日程，再比较两档与三档日程。配对节时来自同一轮的耗时比。连续时段按相邻采样点合并，切换次数只计相邻动作变化。重复测量可能改变成本排序，若 G 被淘汰，两份相同日程共用计时。

`sensitivity.md` 与主结果同目录，列出轨迹偏移、累计预算、吞吐量和故障位置权重的分析。主报告通过核对后先写入磁盘。附页成功生成后才在主报告中加入链接。若附页阶段出错，命令以非零状态退出并保留本次主报告，分析日志见 `sensitivity.log`。上述两种主入口模式均不改写冻结记录。

从干净目录运行 `replay` 会得到 **22 张 CSV**，其中包含复制到回放目录的冻结输入。`results/classification/region_class_vote.csv` 是早期抽样记录，回放不生成也不读取它。旧目录中的额外文件不能计作本次结果。

### 运行条件

回放依赖 Python 3、NumPy、SciPy、Matplotlib 和仓库中的 `results/rq9_orbit_timeseries.csv`。中文图使用文泉驿微米黑。分类链复测还需要 Linux、LLVM/Clang 15、CMake、仓库本地的 `third_party/` 上游源码（见 [benchmark_harness.py](benchmark_harness.py) 的 `BENCH_INCLUDE_DIRS`）和 Indian Pines 场景文件。历史机器上的 CPU 20 仅是绑核选择。计时可用 `taskset -c 20 python3 experiments/mainline.py run` 在该核复测。

#### 在新机器上准备分类链复测

保留完整 Git 历史以读取旧 Pass。仅回放时无需下载第三方源码、图块数据或编译工具。本次回放使用 Python 3.10、NumPy 2.2.6、SciPy 1.15.3 和 Matplotlib 3.10.8。

[基准源码](../benchmarks/benchmarks.c)会直接包含五个上游项目的文件。`BENCH_INCLUDE_DIRS` 仅列出需要额外头文件搜索路径的目录。以下命令在新克隆的项目根目录执行，版本来自复测机器的五个本地 Git 提交。已有目录请先核对版本，避免覆盖本地修改。

~~~bash
set -e
mkdir -p third_party
checkout_atft_dependency() {
    git clone --no-checkout "https://github.com/$2.git" "third_party/$1"
    git -C "third_party/$1" checkout --detach "$3"
}
checkout_atft_dependency polybench-c MatthiasJReisinger/PolyBenchC-4.2.1 3e872547cef7e5c9909422ef1e6af03cf4e56072
checkout_atft_dependency kissfft mborgerding/kissfft f3fd3a58f1b98972d0f06a1db775a984198cb788
checkout_atft_dependency llvm-loop-perforation avanhatt/llvm-loop-perforation 5182f366ea4df2fa5dbf5f0863809f2d17f495a4
checkout_atft_dependency coast byuccl/coast 397a26ecdb01e7c329884d12c9f6bb2a05c3abc9
checkout_atft_dependency obpmark OBPMark/OBPMark d9533e1444bd3b157966bdbe65b252ed5c8dc46e
~~~

场景的[来源文件](https://raw.githubusercontent.com/ZhangQuan-hub/HyperspectralDatasets/main/Indian_pines_corrected.mat)放在 `build/domain_data/Indian_pines_corrected.mat`。脚本先核对下列 SHA-256，再读取第一波段。

~~~text
ec2f8808710919d566f70f0d4aa885aae1ddfd42b734aba71c5e12ca65450939
~~~

需要重新检查 17 条既有插桩记录时，先在准备好五份源码的仓库根目录执行以下命令生成基准 IR，再运行归约测试。主入口始终把已存的结构回归和新测分类计时分开报告。

~~~bash
PYTHONPATH=experiments python3 -c 'from benchmark_harness import build_infrastructure; build_infrastructure()'
python3 experiments/structural_audit/audit.py
~~~

### 一次决策的数据从哪里来

[分类任务定义](structural_audit/class_contract.py)固定图块划分、事件位置、预算和动作。定义贯穿生成、测量与复核，`local_only` 和原始直接卷积仅作对照。

- [编译与区域回归](structural_audit/region.py)验证卷积矩阵乘的代数校验与其余区域的双模检查。定向注错分别检查输入重排、矩阵乘、ReLU 和共享输入。分类评测器显式选择矩阵乘卷积，Pass 负责其后的保护插入。
- [统一执行入口](eval_suite.c)中的 `invoke_with_policy` 负责分类与复算。[注错和计时](structural_audit/region_class.py)先核对 81 块无故障分数，再在 27 个校准块上测三个候选。[选档内核](atft_core.py)用校准中位耗时与单侧风险上界构造离散的成本与风险曲线，等成本时选风险较低者，两者相同则按输入顺序保留第一个。固定档按峰值选择，日程逐点选择。在读取留出注错结果之前保存 `region_class_decisions.csv`。不得以最小风险档替代无可行动作。
- 在余下 54 块上让各档使用同一批新的事件评估，按同一帧序列配对计时。两种策略若逐点相同则复用计时。对照的直接卷积、单独测量的恢复时间和主日程的无故障时间分别报告。
- [逐位穷举](structural_audit/region_class_grid.py)给出已定义故障分布上的条件频率。[筛选](structural_audit/region_class_screen.py)只使用无保护分数、无保护注错数据与两端计时，再用区域保护路径验证预测。[收益核对](structural_audit/region_class_value.py)逐点核对选择，检查中间档是否真的替代双执行。穷举结果和筛选报告不会反向修改上述日程。

### 复核选档与区域保护的独立作用

[曲线测试](test_atft_core.py)可用 `python3 experiments/test_atft_core.py` 运行，检查预算取等、无解、非法输入和支配关系。回放和复测还会在每个采样点对照未经筛选的完整菜单，确认筛选前后最低可行成本一致。预测节时用两份日程逐点累加校准中位成本，实测节时取留出集逐轮配对节时的中位数。

[位置与告警消融](structural_audit/region_class_grid.py)复用校准和留出划分。原有两个位置覆盖 81 个图块，另两个位置只在 54 个留出图块上核验。每块有 2,116 次有效输入读取、2,048 个 ReLU 主路判断、2,048 个校验前卷积值、10 个写回分数。数值每次翻转一个 FP64 位，判断只有一位。按动态序号注错前，逐块核对无保护与保护代码在无故障时的全部读取值和判断结果。穷举表中的每个事件只在首次执行注入一次，复算不再注入。第二遍注错另有配对记录。

四个位置均运行单执行、区域保护和双执行。另在同一份区域保护代码中仅屏蔽卷积冗余告警对恢复的触发，保留校验、读出和分差检查。该对照不参与计时或选档。脚本逐事件核验注入次数、操作访问次数和卷积冗余告警，复算任务按执行超过一次计。

默认 `replay` 和 `run` 读取冻结的全量表，`run --exhaustive` 才会重新逐位注错。原日程仍只用两个位置各占一半的校准风险。四位置分析对所有固定混合权重求上限，不从留出结果重新选档。[上限测试](structural_audit/test_coverage.py)可用 `python3 experiments/structural_audit/test_coverage.py` 运行，逐点枚举一个小例子核对两种上限。

### 轨道时机与累计预算

[离线核对](structural_audit/class_budget.py)复用原轨迹、校准档位和留出穷举表。`region_class_budget.csv` 中 `cal_expected` 和 `held_expected` 按每个样本持续暴露 60 秒累加，`cal_us` 是模型预测。标记 `integrated_cap` 的行仅限制全程累计量，`one` 表示累计期望 1 次的示例。各行的 `held_over` 都按原逐点上限回查。原校准和计时流程不读取这些结果。

`region_class_alignment.csv` 每行对应原两档日程的一种循环位移。正值表示延迟，最后一行等于提前一个采样点。摘要图 `region_class_alignment.png` 展示暴露份额和附近 11 个偏移的越限点数。回放和复测都会重算该对照。

`region_class_budget_frontier.csv` 逐行列出每种双执行次数同时能达到的最小峰值和累计量。`saving_vs_repeat` 固定以全程双执行为分母，图 `region_class_budget_frontier.png` 则在单执行达标后改用固定单执行作基线。`run` 用校准值预先选出四个日程，另做 15 轮随机顺序配对计时，保存为 `region_class_budget_times.csv`。`replay` 读取这批独立补测，核对各组复算次数，保留原主实验计时。运行 `python3 experiments/structural_audit/test_budget.py` 可穷举短日程，并在轨迹的所有峰值边界核对逐点选档。

### 按相同图块吞吐量核对暴露

`run` 把同一个事件从第一遍移到第二遍，核对最终类别和执行遍数，保存 `region_class_second_pass.csv`。`replay` 读取该配对记录，核对原双执行的样本数、翻转数和第三遍执行次数。补测不增加校准样本量。

两种模式均按各档校准耗时换算执行期间的故障暴露。`region_class_load_frontier.csv` 给出各双执行窗口数对应的逐点和累计负载上限，比较时还需取与 `capacity_hz` 的较小值。`region_class_load.csv` 与 `region_class_load.png` 汇总同一图块吞吐量下的双执行需求。`region_class_load_rounds.csv` 逐轮代入配对耗时检查敏感性。个别轮次若不满足单执行耗时较短、双执行暴露风险较低的前提，保留该轮耗时，负载推算列留空并在附页报告数量。主结果仍取所有轮次的中位成本。筛选中若存在单执行不快于双执行的轮次，逐轮最坏上界留空，不能声称所有轮次均可排除候选。所有负载表以每秒图块数为单位，沿用原逐点数值和累计示例，未改动历史日程。见[模型与适用条件](../docs/THESIS_EVIDENCE_GAP.md#八相同吞吐量下的暴露与收益)。

### 如何查原始记录

所有表以 `region_class_` 开头。`faults` 和 `times` 是选档及计时输入，`plans` 是汇总。`tradeoff` 保存各档的校准值、是否保留、选用区间及比两档严格节省的采样点数。`coverage` 记录四个位置的逐块穷举，`coverage_bound` 分别给出整档和告警的替代上限及使其成立的分布。`vote` 是早期抽样记录。新测量另存 `decisions`，冻结记录没有逐点文件，回放写入 `reconstructed` 并核对动作数、切换次数和越限点数。`grid` 与 `audit` 回查已选日程。`screen` 和 `witness` 分别保存预估上界与逐事件验证。`cells`、`value`、`frontier` 是事后敏感性分析。

### 研究对照的输出位置

归约测试写入 `build/structural_audit/`。行校验测试写入 `build/line_audit/`，区域测试写入 `build/region/`。`verification_bounds`、`resource_bound`、`sharing_bound` 和 `common_contract` 的复测表和图写入 `build/` 下各自的同名目录。原始记录留在源码旁。下游作图和统计优先读取相应复测表。要从原始表开始，请在干净克隆中执行。

## 通用基准与早期对照

下面的评测器用于既有跨负载回归，命令和报告口径独立于上面的分类任务。

对任意一种"用 LLVM Pass 改写 IR 的容错方法"做盲测：测真实 PMU 开销、注入单粒子故障、输出五分类结局与置信区间。

## 快速开始

```bash
python3 experiments/benchmark_harness.py            # smoke，约 10 秒，不写 CSV
python3 experiments/benchmark_harness.py --full --rq all --trials 1000   # 全量，约 6 分钟
python3 experiments/generate_html_report.py         # 生成 results/eval_dashboard.html
```

常用参数：

| 参数 | 说明 |
| :-- | :-- |
| `--full` | 全量模式，写入 `results/*.csv`（默认是 smoke） |
| `--rq rq1,rq5` | 选择实验，`all` 为全部 RQ1–RQ8 |
| `--policy native,swift,approx_simd` | 选择参与对比的策略 |
| `--trials 1000` | 每个负载的注入次数 |
| `--fi-type balanced` | 注错类别：`balanced`（默认，七类等额）或逗号分隔的类别名 |
| `--trials-per-category N` | 每个注错类别的注入次数（默认取配置） |
| `--smoke-policies` / `--smoke-trials` | smoke 模式的策略与注入次数 |
| `--config path.yaml` | 指定配置文件（默认 `experiments/config/default.yaml`） |
| `--save-snapshot NAME` / `--diff-snapshot NAME` | 存档与对比 `results/snapshots/NAME` |

工具链位置由环境变量覆盖：`ATFT_ROOT`、`ATFT_CLANG`、`ATFT_CLANGXX`、`ATFT_OPT`、`ATFT_QEMU_RISCV`、`ATFT_RISCV_TRIPLE`、`ATFT_RISCV_SYSROOT`。

## 配置

实验参数在 `experiments/config/default.yaml`，加载顺序：内置默认值 ← YAML ← 命令行。

```yaml
trials: 1000
thresholds:                  # 通过环境变量传给 eval_suite
  sdc_rel_err: 0.01          # 浮点负载判为 SDC 的相对误差（整数负载恒为按位精确）
  masked_rel_err: 1.0e-12
  trial_watchdog_ms: 100     # 单次试验子进程的挂死上限
  step_budget_factor: 50     # 动态指令预算 = 无故障剖析步数 x 本系数
smoke: {trials: 60, policies: [native, exact_tmr, approx_simd]}
policies:                    # RQ1 参与对比的策略
  - {tag: native,      mode: native,      golden: true, fi: true}
  - {tag: approx_simd, mode: approx-simd, fi: true, delta: 5.0e-5}
grids:
  rq2: {budgets: [0.25, 0.5, 0.75, 1.0], rank_methods: [semantic, sdctune, shoestring, hotpath, random], trials: 300}
  rq3: {deltas: [1.0e-7, 1.0e-5, 5.0e-5, 1.0e-3, 5.0e-2, 5.0e-1], trials: 300}
  rq6: {fi_category: fp64, burst_counts: [1, 2, 3, 4, 6, 8], trials_per_benchmark: 4000}
  rq8: {policies: [native, swift, exact_tmr, approx_simd], trials: 120}   # categories 省略 -> 顶层七类
defaults: {budget: 1.0, delta: 5.0e-5, weights: {w1: 2.5, w2: 1.8, w3: 0.8}}
```

换一组对比实验（加策略、改 δ 网格、调判据阈值）只改 YAML：

```bash
python3 experiments/benchmark_harness.py --full --rq rq3 --config my.yaml
```

负载清单与保护方法不在 YAML 里：加负载要写 C（见下），加方法要写 Pass。

## 三层结构

| 层 | 位置 | 作用 |
| :-- | :-- | :-- |
| 负载 | `benchmarks/` | 编译 `third_party/` 的上游内核，提供 `bench_*` 转接函数 |
| 策略 | `passes/` | 产生受保护的 IR，由 `-atft-mode=<名字>` 选择 |
| 裁判 | `harness/` + `experiments/` | PMU 计数、故障注入、结局分类、统计 |

策略层与裁判层之间只有一个约定：Pass 接受 `-atft-mode=<名字>`，裁判层用 `--policy <名字>` 调它。

## 加一个负载

1. `benchmarks/benchmarks.c`：`#include` 上游源文件 + 写一个参数转接的 `bench_*`；
2. `benchmarks/benchmarks.h`：加声明；
3. `experiments/eval_suite.c`：
   - `BENCHES[]` 加一行：名字、套件、`BK_FP`/`BK_INT`、标签（`BTAG_REPR` 进代表性子集，`BTAG_AEROSPACE` 标记空天负载）；
   - `alloc_and_init_workspace`：分配缓冲，填 `out_ptrs / out_sizes / peak_vals / perf_iters`；
   - `reset_mutable_buffers` / `invoke_benchmark` / `export_outputs`：各加一个 case；
4. 新头文件路径加到 `benchmark_harness.py` 的 `BENCH_INCLUDE_DIRS`。

负载数量、浮点/整数判据、实验子集都从 `BENCHES[]` 推导。漏改会在启动时直接 abort（`invoke_benchmark` 的 default 分支与 `workspace_selfcheck()`）。

## 加一种策略

在 `AdaptiveFTPass.cpp` 的 `run()` 里加一个 `AtftMode == "<名字>"` 分支，再在 `benchmark_harness.py` 的 `core_configs` 里加一行。裁判层不动。

## 故障点分类与预算分配

七个**互斥**类别，分类只看指令自身的种类与结果类型，不看使用者——这样容错变换
给指令挂上内联表决之后，它仍属于同一类别，不会出现"保护越多、可注入点越少"。

| 类别 | LLVM IR 层 | RV64GCV 落点 |
| :-- | :-- | :-- |
| `fp64` | double 算术/一元运算 | `fadd.d` `fmul.d` |
| `fp32` | float 与 `<2 x float>` 算术 | `fadd.s` `vfadd.vv` |
| `int_arith` | i16/i32/i64 整数算术与逻辑 | `add` `mul` `sll` `and` |
| `cast` | trunc/zext/sext/fptrunc/fptosi/sitofp… | `fcvt.*` `sext.w` `slli+srai` |
| `load` | load 指令的结果值 | `lw` `ld` `flw` `fld` 的目的寄存器 |
| `addr` | GEP 的可变下标（扰动限制在 ±3 个元素） | `sw` `lw` 的地址寄存器 |
| `cmp_branch` | 驱动 br/select/switch 的 icmp/fcmp | `slt` `feq.d` + `beq/bne` |

对应 LLFI/PINFI (DSN'14) 的 arithmetic/cast/cmp/load 与 SASSIFI (ISPASS'17) 的
IOV/IOA 两套分类。

**预算按类别等额分配**，不按动态频率比例——与 SASSIFI (`NUM_INJECTIONS` per
IGID per BFM)、NVBitFI、LLFI/PINFI（每类别 1000 次）一致。自然频率在聚合阶段
作为第二口径出现（SASSIFI 的 analysis-time weighting）。

## 聚合口径

`experiments/aggregate.py` 是唯一实现，smoke 与正式报告共用。

| 量 | 聚合方式 | 依据 |
| :-- | :-- | :-- |
| 指令倍率等比值 | **几何平均** | SWIFT/SWIFT-R 图题 "GeoMean is across all benchmarks" |
| SDC / DUE 等率值 | **算术平均 + 95% CI** | SWIFT/SWIFT-R 的 "Average"；CI 为本工作增量 |
| 负载权重 | 套件内等权 → **套件间等权** | Relyzer (ASPLOS'12) 每 suite 等量取样的精神 |
| 类别权重 | 七类等权（主口径）+ 频率加权（副口径） | SASSIFI |

主口径只覆盖**基线程序本身存在的**故障类别：保护方案引入的新故障点（例如近似
副本带来的 fp32 运算）单列在 `extra_categories`，不混进主口径，否则不同策略的
类别集合不一致、失去可比性。

```bash
python3 experiments/aggregate.py --policy-detail approx_simd
python3 experiments/aggregate.py --json results/rq1_aggregate.json
```

## 结局分类

每次注入一个故障，比对输出与黄金参考后分为五类：

- **Masked** 相对误差 ≤ 1e-12
- **Detected & Recovered** 表决器检出且输出可接受
- **Benign** 未检出但误差在应用容限内
- **SDC** 浮点负载误差 > 1%，整数负载任何非零偏差，或出现 NaN/Inf
- **DUE** 检出不可恢复，或进程被信号杀死 / 挂死

综合指标 MWTF = 1 / (归一化指令开销 × 失效概率)，SDC 率附 95% Wilson 置信区间。

每次注入在 `fork` 的子进程里执行，父进程通过共享内存取结论：子进程崩溃或挂死（100 ms 看护 + 指令预算兜底）记为 DUE，不影响后续试验。

负载在某个注错类别下没有插桩点时记录 `dyn_target_insts=0` 且 0 次试验。

## 时序层：从条件概率到绝对速率（RQ9）

上面所有率值都是**条件概率** `P(结局 | 一个故障落在可注入点上)`。要报 MTTF 或
"每任务失效多少次"，必须乘上一个绝对到达率。这一步由 `experiments/temporal.py`
做，纯后处理，读 RQ1 的 PMU 与 RQ6 的 `P(F|n)`，不跑新 campaign：

$$a=\lambda t_{exec},\quad P_F=\sum_{n\ge1}P(F|n)\frac{a^ne^{-a}}{n!},\quad \text{MTTF}=\frac{t_{exec}}{P_F}$$

```bash
/tmp/orbenv/bin/python experiments/orbit_rates.py     # 离线一次，生成轨道剖面
python3 experiments/benchmark_harness.py --rq rq9      # 读 rq1/rq6 的 CSV 出表
```

口径与出处：

| 环节 | 用的方案 |
| :-- | :-- |
| 求和链 `P_F = Σ P(F\|n)P(n)` 与复合 MTTF 的占时加权 | Ostler et al., IEEE TNS 56(6):3519-3526, 2009 |
| 实际生效的单故障归一化 `λ = g·Δt·Δm` | Schirmeier, Borchert, Spinczyk, DSN 2015 |
| MWTF 定义（单位有用工作的失效数之倒数） | Bohman et al., IEEE TNS 66(1), 2019 |
| 同绝对速率下的公平对比（fixed-rate campaign） | Sotiropoulos et al., IEEE SOCC 2026 |
| 轨道 → 地磁场 → 分段速率 | Jacobs et al., ACM TRETS 5(4):21, 2012 |

必须和论文一起声明的三件事：

- 实际生效的是 **Schirmeier 的单故障形式**。所有环境下 $a\le4\times10^{-6}$，
  $n\ge2$ 的 Poisson 质量 $\le10^{-50}$，Ostler 的求和在数值上是惰性的，
  只作为 $a$ 增大时的推广保留。
- Ostler 的 $t_{scrub}$ 是平台常数，我们用的是**一次执行**，所以分母随策略变化。
  这让运行时开销进入可靠性指标（= SOCC'26 的 MTTF 定义），不是 Ostler 的口径。
- 故障空间 $\Delta m$ 全策略取同一常数（即 fixed-rate campaign），没有
  proportional-rate 伴侣。SOCC'26 实证两者给出相同的加固优先级排序。

轨道剖面 `experiments/orbit_rates.py` 把周期、SAA 占时、过境驻留**从同一次
SGP4 传播**算出，再与同一颗卫星实测的 $\sigma_{avg}$ 配对，避免跨轨道混用参数。
SAA 判据是 IGRF 总场强低于阈值且 L 壳在内带范围内；阈值经扫描后取
20000 nT，因为该档的过境驻留 8.3–9.6 min 落在 Underwood (ESA SP-439, 2000)
独立实测的 5–10 min 内，且 97–99.9% 的判定样本落在 SAA 的常规地理范围内。
该脚本需要 `sgp4` 与 `ppigrf`，只在重新生成剖面时运行；产物入库。

## 输出

| 文件 | 内容 |
| :-- | :-- |
| `results/rq1_pmu_performance_qor.csv` | PMU 指令数、周期、执行时间、QoR |
| `results/rq1_fault_injection_outcomes.csv` | 五分类结局、置信区间、MWTF |
| `results/rq1_*_int.csv` / `_all.csv` | 整数类别 / 全类别注错口径 |
| `results/rq2..rq8_*.csv` | 选择性保护、δ 敏感性、自适应轨迹、位域敏感性、MBU 冲击、规模扫描、指令类别与 RISC-V |
| `results/rq9_temporal_mttf.csv` | 各环境下的 MTTF（带 95% CI）、MWTF、每任务失效数、复合 MTTF |
| `results/rq9_detection_budget.csv` | SAA 过境窗口 vs 攒到第 k 个事件的延迟，反应式控制器的延迟下界 |
| `results/rq9_orbit_profile.csv` | 每条轨道的周期、SAA 占时、过境驻留、与 SAA 地理范围的一致率 |
| `results/rq9_orbit_timeseries.csv` | 沿轨的 \|B\|、L 壳与 SAA 标记 |
| `results/eval_dashboard.html` | 汇总看板 |
