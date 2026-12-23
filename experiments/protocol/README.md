# 统一实验与复现指南

[研究问题与边界](../../docs/THESIS_EXPERIMENTS.md) · [正式报告](../../results/thesis/report.md) · [复测报告](../../results/thesis-rq4-replica/report.md) · [配置](../configs/thesis.yaml)

所有命令在项目根目录执行。推荐 Linux x86-64 和 Python 3.10。运行器依赖 Linux CPU 亲和性。请使用常规解释器运行，部分旧模块用断言检查实验前提。

## 从冻结记录复核

在干净的 Python 环境安装以下依赖。此路径不编译源码，不加载归档中的动态库，无需下载遥感场景或第三方仓库。

~~~bash
python3 -m pip install -r requirements-review.txt
python3 -B -m unittest discover -s tests
python3 -B experiments/test_atft_core.py
python3 -B tools/thesis_evidence.py verify
python3 -B tools/thesis_evidence.py verify --out results/thesis-rq4-replica
python3 -B tools/compare_thesis.py --check results/thesis_comparison.csv
~~~

归档保留完整运行的文件清单、输入 YAML、解析配置、环境指纹、阶段状态、生成的校验源码、数据表和压缩记录。原始清单中的编译日志、阶段日志和共享库只保留指纹。核验会逐个检查归档对象、核对任务覆盖、复算指令和区域计数、从校准表重新选档并重建报告与比较表。结构、生成器和训练模型保留了分组计数，重新执行才会重新完成符号推导和逐位枚举。清单能检查记录是否一致，无法替代可信签名或第三方独立复现。

原仓库的自动接入版本已修改部分源码。核验改动前的五份记录与源码时，在仓库根目录运行 `python3 -B tools/measured_workspace.py`，需安装 GNU patch。它只在临时目录恢复被测源码并逐文件比对摘要。解压独立的原版复现包时可以直接给上述 verify 命令加上 `--strict-source`。

`--strict-source` 比对当前实验源码和被测版本。只想从旧表复算时可省略，仍会校验轨迹和归档内记录。源文件清单包括 CMakeLists.txt、实验、基准、Pass、运行时、头文件和驱动中指定后缀的源码，详见 [sources](../run.py)。它不包含文档、CI、测试、导出工具和未使用的历史结果。

## 从源码执行

参考机使用 LLVM 与 Clang 15.0.7、CMake 3.22、GNU Make 4.3、Git、C/C++ 工具链及 LLVM 15 开发头文件。可在 Linux 上以虚拟环境安装 [Python 依赖](../../requirements-thesis.txt)。工具默认只核对既有文件。加入 `--fetch` 时会按固定提交下载缺少的五个第三方仓库，并按当前套件需要下载 Indian Pines 数据，校验摘要后使用。已有不同版本会直接报错。光谱训练权重和轨道 CSV 使用工作树中的冻结输入。

~~~bash
python3 -m pip install -r requirements-thesis.txt
python3 -B tools/prepare_thesis.py --suite smoke --fetch
python3 -B experiments/run.py plan --suite smoke
python3 -B experiments/run.py run --suite smoke --strict-source
python3 -B tools/prepare_thesis.py --suite thesis --fetch
python3 -B experiments/run.py run --suite integration --strict-source
python3 -B experiments/run.py run --suite thesis --strict-source
python3 -B experiments/run.py verify --suite thesis --strict-source
python3 -B experiments/run.py report --suite thesis
~~~

本次复测在同一机器上用 `taskset --cpu-list 52-55 python3 -B experiments/run.py run --suite rq4 --strict-source` 限定亲和集合，计时核自动解析为 52。其他机器应按实际拓扑选择可用核。两份记录的比较要求相同源码、故障事件、输入配置和逐事件结局，允许独立校准时间和动作选择不同。

| 套件 | 运行范围 | 用途 |
|---|---|---|
| smoke | 结构、数值、矩阵、轨道 | 无需场景，检查构建和选档 |
| integration | 七个阶段 | 小样本、全链路检查 |
| rq1 | structure | 结构提取与拒绝原因 |
| rq2 | numeric、instruction、matrix | 生成、代价和指令级对照 |
| rq3 | instruction、cnn、spectral | 应用基线、固定权重分类链和训练模型 |
| rq4 | matrix、cnn、orbit | 独立校准、留出注错和日程回放 |
| thesis | 全部七个阶段各运行一次 | 论文主表 |

个别 RQ 套件只校正本次选择所需的上界，因此同一策略在不同套件中的置信上界可能不同。论文用一次 `thesis` 的结果。禁止把两档短测混入正式数据。

## 修改配置和导出新结果

~~~bash
python3 -B experiments/run.py schema > /tmp/thesis.schema.json
cp experiments/configs/thesis.yaml /tmp/my-study.yaml
python3 -B experiments/run.py plan --suite rq4 --config /tmp/my-study.yaml
python3 -B experiments/run.py run --suite rq4 --config /tmp/my-study.yaml --out build/my-study
python3 -B experiments/run.py verify --out build/my-study --strict-source
python3 -B tools/thesis_evidence.py export --source build/my-study --out build/my-evidence
python3 -B tools/thesis_evidence.py verify --out build/my-evidence
~~~

每次运行需要全新目录。省略 `--out` 会创建 `build/thesis/<套件>-<UTC时间>/`。只有通过核验后才更新该套件的 `.latest` 文本指针。报告从对应目录的冻结配置重建。复核时用 `--out` 指定以前的运行。失败时查看 `status.json` 和 `logs/<阶段>.txt`。保留失败目录和出错原始记录，重跑时使用新目录。

| 配置段 | 可以调整的实验变量 |
|---|---|
| seed、runtime | 种子、逻辑核、并发数、阶段超时、预热、轮数、区域批长。auto 取亲和集合中第一个核 |
| statistics | 区域风险的联合置信度、零失效样本量目标。目标只作精度诊断 |
| workloads | 故障源和交付数组、形状、输入分布、容差、计时尺寸、翻转位集合 |
| instruction | 已注册程序、指令类别、版本、抽样量、判错阈值、看门狗和步数限制 |
| region | 校准与留出区间、事件数、2MM 系数、候选、注错点、案例规模、容差和 ReLU 实现 |
| spectral | 模型文件、每个划分使用多少样本、预激活、隐藏值和末端分数中的注错范围 |
| orbit | 轨迹、环境速率参数、约束、强度倍率、候选集合、风险聚合、是否预留裕量、实测预算 |
| suites、quick | 阶段组合及两档短测的覆盖值。覆盖时按配置段内字段替换，列表整体替换 |

校验方向由 LLVM IR 与任务声明推导。YAML 不接受手填校验方向、注错后的成功结局或每个时隙的选档答案。添加新的 ABI、类别判据、故障注入器或不同模型结构仍需代码。固定的 81 个区域输入、CNN 的 16×16 接口、模型训练划分、底层编译参数、计时器和 C 驱动内部循环也没有暴露为任意配置。计时批长在光谱模型上换算为整批遍历次数，轨道回放用完整轨迹长度，数值核计时使用原驱动的动态重复次数。

## 查看原始记录

* `data/structure/coverage.csv` 保留全部静态扫描对象。两组 `plans.csv` 分别记录推导和实际生成，分母不同。
* `data/numeric/validation.csv` 的 pooled 标志区分组合源与单源。同一事件在不同容差下重复判断。`cost_raw.csv` 保存每一轮三种实现的时间。
* `data/instruction/*.csv.gz` 按版本与类别存储动态步号、原始翻转抽签值和结局。归档核验从种子和程序注册序号重建每次抽样。窄数据的实际翻转位置由插桩按位宽映射。`summary.csv` 包含无可注入指令的组合。
* `data/{matrix,cnn}/<案例>/{cal,held}.npz` 保存事件、动作名、字段名和逐事件结果。事件四列依次为样本、位置、字下标和位下标。仅比较同一故障定义下、相同输入上的事件。
* `data/spectral/` 保存样本下标、干净类别、穷举计数和计时。`sample_index` 相对于各自划分编号。
* `frozen.csv` 和 `frozen.npz` 从校准数据产生。轨道表中空计划表示不可行，`measured_as` 指向实际计时的等价日程。其他预算和倍率只做风险与代价推演。
* [comparisons.csv](../../results/thesis/comparisons.csv) 按轮计算联合候选相对各对照的节时百分比，列出四分位数、不可行时隙、留出越限和相同日程。空白节时表示无有效配对，负值表示变慢。
