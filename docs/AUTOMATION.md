# 从程序读写关系生成交付校验

在保留原有 AdaptiveFT 的条件下，进一步判断交付校验能否替代部分局部检查，见[裁剪规则、抵消反例与配对实测](ABFT_PRUNING.md)。

[接入工具](../experiments/closed_loop/protect.py) · [LLVM 分析](../experiments/closed_loop/Regions.cpp) · [实验合同](../tools/automation/study.yaml) · [实际计划与拒绝原因](../results/automation/adaptive/plans.csv)

同一中间字出错，哪些输出可能一起变？原来的 [同源影响分析](../experiments/coimpact/GENERATED.md)回答这个问题，并据此选择投影、独立参考和恢复需要的入口值。此前整链实验还需要人指定哪些参数代表中间结果、什么时候可以保存或校验它们。这次把这一步接入了 LLVM，也给普通函数提供了可调用的入口。

## 接入一个新程序

建议从[统一编译入口](../tools/transparent/auto.py)开始。对递推、三角循环或分块代码，即使无法推导交付投影，也可继续分析整数下标与内存范围。只有能独立重执行的程序才进入后续保护。完整示例、逐组成本和预算选档见[自动接管说明](../tools/transparent/FALLBACK.md)。

如果任务要求核对全部末端数值数组，可直接使用[保留原函数接口的自动入口](../tools/transparent/README.md)。它从同一套 LLVM 分析中确定缓冲区和校验位置，以统一策略给出容差与故障范围。以下显式接口适用于需要选定某一交付结果或自行声明故障源的任务。

[冻结实现后的验证](../tools/validation/README.md)分别考察新算式的六种等价写法、未经改写的 R8LIB 函数及原扫描中其余的内核。[逐入口结果](../results/validation/cohorts.csv)将拒绝原因、方向、局部检查去留、仅生成交付校验和完整接入分开记录。

在仓库根目录运行。需要 Linux、Clang 与 LLVM 15 开发工具和 [Python 依赖](../requirements-thesis.txt)。示例只用仓库中的[串行矩阵链](../tests/fixtures/serial.c)，不需要下载第三方基准或遥感场景。输出目录需为空或尚未创建。

~~~bash
python3 -B experiments/closed_loop/protect.py tests/fixtures/serial.c \
  --entry serial --output Y --out build/serial
cat build/serial/protected.h
cat build/serial/region_plan.json
~~~

得到 `protected.so` 和 `protected.h`。调用 `protected_serial` 时按原顺序传参，末尾增加一个 double 类型的相对容差。返回 0 表示直接交付，1 表示报警后已重算，2 表示数值证据不足、已重算，负数表示参数无效或备份失败，调用者不得交付。接口检查尺寸、已识别缓冲区的地址重叠和容差。缓冲区长度、有效性与精度条件由调用方保证。

该程序计算 P = AB、Q = PC、Y = QD。工具找到 P、Q 两个已经完整生成且将被继续读取的矩阵。二者中任意一个字出错都只会影响 Y 的一行，按列分组后，每组最多含一个受影响项。因此生成器从 A、B、C、D 计算列和参考，不使用可能受损的 P 和 Q。对照原来的 3MM，两个中间矩阵分别进入最后一次乘法的左右两侧，单字错误可能影响一行或一列，生成器选择双向校验。方向都由影响关系确定。

**接上原有 AdaptiveFT。** 新的 `-atft-entry` 可重复指定，用指定函数作为调用图根。省略时保留原有的 `bench_*` 入口。以下命令在主计算上启用已有区域 ABFT 和剩余计算的通用冗余。交付检查仍然独立生成。局部报警、冗余分歧或交付校验失败都会触发同一条恢复路径。查看 `adaptive.log` 可核对哪些保护实际生效。该选项组合保留局部检查，与原整链实验里用生成校验替换部分局部检查的 hybrid 档有区别。

~~~bash
cmake -S . -B build/pass -DLLVM_DIR="$(llvm-config-15 --cmakedir)" \
  -DCMAKE_C_COMPILER=clang-15 -DCMAKE_CXX_COMPILER=clang++-15
cmake --build build/pass --target AdaptiveFTPass atft_rt -j2
python3 -B experiments/closed_loop/protect.py tests/fixtures/serial.c \
  --entry serial --adaptive-build build/pass --out build/serial-adaptive
ATFT_TEST_BUILD="$PWD/build/pass" python3 -B -m unittest discover -s tests
~~~

## 自动判定的范围

- 工具从完整写入和后续读取识别中间缓冲区，按生产完成顺序安排注入点。多个候选输出需要用 `--output` 选择一个。只有一个候选时仍建议对照任务声明核对。无完整中间结果时，需要用 `--input` 声明可受扰的只读入口，可以重复传入。只有带参数名的 IR 能按名称选择。C 入口自动保留参数名。
- 只接受规范化、顺序执行的循环区域和生成器支持的 FP64 稠密表达式。支持受限的二维数组与扁平行主序访问。存在递推、非矩形域、不一致的步长、无法解释的副作用、消费后覆写或无法证明的投影时，停止生成并报告原因。调用方应保留原保护。工具不会静默返回一个未保护的库。
- [原整链实验](CLOSED_LOOP.md)的三个入口通过 [YAML](../experiments/closed_loop/contracts.yaml) 绑定驱动所需的函数、检查器名称和故障事件编号。分析使用循环出口、缓冲区读写和已有 ABFT 调用定位保护边界。卷积的乘加区域直接分析扁平下标，检查清零、乘加和逐点 ReLU 的结构，将实际尺寸传给独立校验。分类后处理、池化收缩条件、分差判据和故障语义仍需任务知识。独立工具不把带激活的函数当成可以直接交付的线性输出。
- 每次调用至多一次声明位置的单字瞬态错误。入口快照、生成的校验、重算及交付边界受信任。只保证声明的交付结果。采用最近舍入、保留次正规数、关闭快速数学变换和乘加融合。尺寸为 1 至 1024，容差在 (0,1]，其他前提见[数值约束](../experiments/coimpact/GENERATED.md)。启用原有运行时时使用串行调用。测试钩子会写入被注入的数组，包括被声明为只读的输入，测试时必须提供可写副本。常规构建不导出注入接口。

## 自动接入的验证

原有 12 个程序各取一份[明确的任务合同](../tools/automation/study.yaml)，另加一个未在保护实现中登记的串行乘法链。每个合同只交付一个结果。这一组和原论文 20 份故障源到输出的合同口径不同。

| 接入情况 | 程序 | 外部声明 |
|---|---|---|
| 能直接推导中间量与唯一输出 | 2MM、3MM、GEMVER、新串行链 | 入口函数 |
| 需要说明哪些入口可能受扰 | GEMM | A 和 B |
| 需要指定交付对象和可受扰输入 | BiCG、ATAX、MVT、GESUMMV | 一份命名合同 |
| 未生成 | Jacobi2D、TRMM、SYRK、SYR2K | 分别遇到递推或非矩形域 |

两个尺寸组合、三种输入分布、相对容差 0.001。对每个声明的入口、中间区和交付区，遍历所有字和 64 个比特。每次重置输入，分别执行无保护注入和带保护注入，并与独立编译的无故障程序比较。以下三行共用 **122,880 个事件**，其中新串行链占 25,344 个。

| 实现 | 超容差交付 | 直接通过 | 报警后重算 | 复核后重算 |
|---|---:|---:|---:|---:|
| 无保护 | 34,113 | — | — | — |
| 生成交付校验 | 0 | 88,767 | 32,815 | 1,298 |
| 生成交付校验并启用 AdaptiveFT | 0 | 88,767 | 32,874 | 1,239 |

这组边界注入中，组合版有 59 次从复核转为报警。两种保护的重算集合相同，无故障执行均直接通过。数据支持自动接入和恢复行为的验证。这里没有测量新入口的性能、校验器自身的脆弱性或多故障覆盖率。对照[原整链动态指令实验](../tools/chain_fi/README.md)时须区分注入范围。

## 复核与复跑

[生成校验记录](../results/automation/projection/events.csv)和[组合记录](../results/automation/adaptive/events.csv)按程序、形状、分布和缓冲区汇总。每个 `traces.gz` 按对应 CSV 的行顺序拼接，每行占 trials 个字节，先按字偏移、再按位号递增。每个字节的低两位为返回值，第 2 位和第 3 位分别表示保护后与无保护时是否超容差。摘要复核覆盖这些结果和计划所用的源码。重新构建还需按[统一指南](../experiments/protocol/README.md)准备第三方仓库。

~~~bash
python3 -B tools/automation/verify.py
python3 -B tools/automation/study.py --out build/paired/projection
python3 -B tools/automation/study.py --adaptive-build build/pass --out build/paired/adaptive
python3 -B tools/automation/verify.py --results build/paired
~~~

[新版统一实验报告](../results/automation/rq4/report.md)和[生成的区域计划](../results/automation/rq4/data/cnn/protocol_standard_region_plan.json)单独归档。8 个原有配置的校准集和留出集合计 524,288 条事件记录，对应 4,063,232 次策略执行。逐条比较事件、保护档、字段和八项结果，均与原论文主实验相同。多个配置会复用相同的事件，合计数不代表独立样本数。该比较不包含计时及据此选出的运行策略。

论文原始归档未覆盖。用 `python3 -B tools/measured_workspace.py` 在临时目录恢复 8 份改动前的源码并按原记录核验全部 257 个文件的摘要，再严格检查五个归档。这个步骤需要 GNU patch。下列命令前两条复核新版归档，后两条从源码重新执行并比较。

~~~bash
python3 -B tools/thesis_evidence.py verify --out results/automation/rq4 --strict-source
python3 -B tools/automation/verify.py --rq4 results/automation/rq4
python3 -B experiments/run.py run --suite rq4 --strict-source
python3 -B tools/automation/verify.py --rq4 "$(cat build/thesis/rq4.latest)"
~~~
