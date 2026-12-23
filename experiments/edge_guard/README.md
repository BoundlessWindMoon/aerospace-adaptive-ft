# 从交付要求生成校验和局部恢复

[研究问题、推导、相关工作及反例](../../docs/EDGE_GUARD.md) · [这次的原始结果](../../results/edge_guard/)

## 复现

在仓库根目录运行。读取现成数据只需 Python 3.10 以上版本，不要启用 `python -O`。重新构建依赖本仓库的 third_party、LLVM/Clang 15、CMake 和原有 Python 实验依赖。所有构建文件在 `build/edge`。重跑实验会覆盖 `results/edge_guard` 的对应 CSV。两组实验共用构建目录，按顺序执行。

```bash
# 只读检查配对事件、容差、回放、BiCG 最优性与原始计时
python3 experiments/edge_guard/audit.py

# 重新构建两组实验并核验
python3 experiments/edge_guard/footprint.py
python3 experiments/edge_guard/run.py --cpu 25
python3 experiments/edge_guard/audit.py
```

CPU 25 是这次实际绑定的逻辑核。复现时可以改为当前进程允许使用的核，也可以省略 `--cpu`。仅重做注错可加 `--skip-time`。只在确信构建产物未过期时用 `--skip-build`。重跑计时会有浮动，审核脚本从本次逐轮结果重新计算比值。原有 AdaptiveFT 插件与运行时按原配置编译，不需要在主项目中启用新选项。

## 两条路径各自能做什么

- [TracePass.cpp](TracePass.cpp)、[trace.c](trace.c)、[footprint.py](footprint.py) 从实际标量 LLVM 写回的有序表达式和地址生成依赖关系。程序的接口、受扰缓冲区、交付集合由实验指定。收集干净轨迹后，保留运算、地址、常量和动态版本，按前后依赖生成每个源的分组和重算集合。每次被注错的原生执行独立取得记录，Python 在捕获的交付缓冲区副本上按需解释恢复表达式。入口值是可信检查点，干净的最终结果只用于对照。只支持当前测试中地址与控制流和数据无关的 FP64 加乘。此路径不用于报告性能。
- [EdgePass.cpp](EdgePass.cpp) 对 AdaptiveFT 原有 `region-compose` 与 `region-shadow=snapshot` 的输出执行第二个可选 Pass。它从合约识别直接矩阵依赖并插入记录、复核和拒绝逻辑。以 `edge-fi` 模式额外插入逐读取事件，`edge-guard` 模式没有这个开销。名称变更和未知写调用分别用作正、负对照。该实验只覆盖规范的串行、正维度、独立缓冲区、递增归约下标、无融合的乘法。只对已验证的调用结构做指定顺序的重算。未对任意 IR 证明浮点等价。
- [edge.c](edge.c) 实现各策略，不读注错参数或正确结果。每次调用前用 `edge_begin` 声明策略、激活和容差。只在确认单次持久故障且中间值不再交付时允许容差版提前放行。其余候选都走精确恢复。拒绝时置原 DMR 故障标志，外层必须处理。运行时是串行实验版，缓冲区复用，不支持嵌套或并发。
- [probe.c](probe.c) 是独立注错和判分驱动。审核无故障结果、每个受扰地址的准确读取次数、仅一次注错、恢复范围、精确恢复的逐位相等，以及容差放行的实际误差和上界。还检验地址重叠、快照缺失、无效或缺失记录的拒绝，以及校验前自动恢复原值造成的漏检。计时版没有逐加载回调。
- [audit.py](audit.py) 对 BiCG 用矩形覆盖独立验证最坏重算节点数，其他程序只核对回放结果。审计不需要重新编译，也不会重跑计时。

## 记录说明

| 文件 | 读法 |
|---|---|
| [footprint.csv](../../results/edge_guard/footprint.csv) | 精确影响范围。shape 是驱动的 m、n、k，实际接口见 layout。信号 0 表示无需动作。labels 是按源缓冲区线性地址递增的组号。classes 统计非空影响集合，worst_stores 是最坏恢复需要的动态写回节点数 |
| [frontier.csv](../../results/edge_guard/frontier.csv) | 小实例按给定位数最小化最坏重算量。groups 为实际使用的非零组数，signal_bits 为允许位数。重复使用相同注错事件，不要与上表相加估计故障概率 |
| [edges.csv](../../results/edge_guard/edges.csv) | 从整个已有基准模块匹配出的依赖。opaque 表示无法直接从已识别的生产者重算 |
| [events.csv](../../results/edge_guard/events.csv) | q 是已正确使用次数，width 是该地址总使用次数。data 为 0、1、2 时分别表示二进制分数、常规非整数输入和相消构造。persistent 是主实验，restored 是端点复核前恢复的负对照 |
| [tolerance.csv](../../results/edge_guard/tolerance.csv) | q 为 0 的独立容差扫描。六个阈值用同一批事件。harmful_before 是按该行阈值重新评分的原始故障结果 |
| [trials.csv](../../results/edge_guard/trials.csv) · [timing.csv](../../results/edge_guard/timing.csv) | 11 轮随机顺序的批均值及其汇总。ns 是单次调用的纳秒数，包含 2MM 需要的输出初始化。bit 为 -1 表示无故障，63 与 10 是每次调用都翻转的位。ratio 和四分位相对原版。matched 对正常版本使用同一二进制的 bypass，对注错版使用 cold_bypass。3MM 两组无故障结果是同一算法的两次测量 |

在 events.csv 中，base 行的 severe、alarm、missed 来自关闭局部修复的执行。legacy_repair、still_bad、made_bad 来自同一事件开启局部修复的另一次执行，分别表示发生局部修复、修复后超限、由合格变成超限。新增策略行的 detected、replays、certified、cert_changed、bad 分别表示签名发现变化、精确恢复、按容差放行、放行且交付位模式变化、处理后超限。未使用的列填零。words 是每次执行的新增摘要字数。regen、redone 为该行事件合计的生产者及消费者重算元素数。

策略 global 每条依赖存一个逐字异或量，出错时重算对应生产者和整个消费阶段。stripe 按恢复行或列分别存一个异或量。coded 给每行或列编码，用一个字记录动作。product 同时记录两个方向，可改回受损字。copy 保存所有中间数据。bounded 默认使用 stripe，先尝试用翻转位与输出尺度证明任务仍然合格。不能再生成生产者时，除 copy 外均用 product 保存足够信息，故卷积各策略不能按名称解释为不同的记录方法。

### 附加检查

本次还用 AddressSanitizer 和 UndefinedBehaviorSanitizer 重编译了驱动、实验运行时及原运行时，并链接已生成的 FI 模块。两个输出都与优化版一致。逐加载回调之前的原始内核 IR 没有单独做地址消毒插桩。

```bash
cd build/edge
export TMPDIR="$PWD"
clang-15 -O1 -g -march=native -ffp-contract=off -fsanitize=address,undefined \
  -fno-sanitize-recover=all -fno-omit-frame-pointer -no-pie \
  -I../../include -I../../benchmarks -DFI_BUILD fi.ll \
  ../../experiments/edge_guard/{edge,probe}.c ../../runtime/atft_runtime.c -lm -o fi-san
./fi-san > sanity.csv
cmp sanity.csv ../../results/edge_guard/events.csv
./fi-san --tolerance > saneps.csv
cmp saneps.csv ../../results/edge_guard/tolerance.csv
```
