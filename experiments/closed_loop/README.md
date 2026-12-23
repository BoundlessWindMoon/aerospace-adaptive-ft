# 生成校验、剩余冗余与原选档器的联合实验

[结果和研究结论](../../docs/CLOSED_LOOP.md) · [逐事件记录](../../results/closed_loop/)

## 复现

在项目根目录运行。只读核验需要 Python 3、NumPy、SciPy、原轨道文件和[本地 Indian Pines 场景](../README.md)。脚本校验场景 SHA-256。以下命令核对注错抽样、逐位置计数、错误恢复、分类反例、校准选档、留出审计与配对时间。

~~~bash
bash experiments/closed_loop/verify.sh
~~~

重新生成需要 LLVM/Clang 15、CMake、[islpy 环境](../coimpact/STATIC.md)和能绑定的 CPU。现有记录使用 Xeon Platinum 8563C 的逻辑核 44 和 20。主实验可以用 --cpu 指定其他核。双核对照和故障比例敏感性回放采用上述核号。以下命令会更新 results/closed_loop 对应结果，按顺序运行。构建在 build/closed_loop，原有主线默认配置保持不变。

~~~bash
python3 -B experiments/closed_loop/experiment.py --pilot
python3 -B experiments/closed_loop/experiment.py
python3 -B experiments/closed_loop/experiment.py --predicated --trials 21
python3 -B experiments/closed_loop/test_transform.py
for dir in results/closed_loop/pilot results/closed_loop results/closed_loop/predicated
do
    python3 -B experiments/closed_loop/audit.py --out "$dir" --export
done
python3 -B experiments/closed_loop/compare.py
python3 -B experiments/closed_loop/mixture.py --export
bash experiments/closed_loop/verify.sh
~~~

先导实验保留早期编译流程，主要用于记录风险上界越界和反例。正式实验给普通和生成路径增加与区域 Pass 对应的主机 O3 阶段，矩阵生成路径和无保护路径调用同一主计算。条件选择版只对 CNN 重新编译并重放相同事件，审计要求与正式版逐项一致。新测的计时会改变选档，冻结记录保留运行时哈希和实际日程。不要在多个进程同时重建。

## 任务与注错模型

- 两条矩阵链用 81 组独立的 24 阶方阵，入口均匀分布于 [−1,1]，2MM 的缩放为 1.37 和 0.91。完整结果和 NumPy 参考交叉校验。2MM 在 T 或 Y，3MM 在 E、F 或 Y 完成时翻一位。局部生产者检查之后注入中间错误，末端检查之前注入输出错误。
- CNN 复用 [region_class.data](../structural_audit/region_class.py) 的 81 个 16×16 图块及固定权重，1 输入通道，8 个 3×3 卷积核，10 类。用直接卷积核对 im2col 版本。位置类型为重排矩阵、ReLU 前卷积结果、最终分数或 ReLU 主判断，分别有 2,304、2,048、10、2,048 个位置。重排矩阵包括补零位置。
- 每次事件独立地等概率抽位置类型，再均匀抽图块或矩阵组、该类型内的字和 64 个位之一。谓词直接取反。一次调用的第一次执行注入恰好一次。所有动作使用相同事件，逐位核对恢复前输出。校准为编号 0 至 26，留出为 27 至 80。先导实验和正式实验抽样种子不同，重复使用相同输入集合。
- 可信部分包括原始输入、模型、早于故障保存的版本、独立检查、投票、恢复执行和类别读取。先计算无故障参考，仅用于离线评价和计时核对。恢复调用原生内核，不读取参考。整链双算对矩阵逐位比较，对分类比较类别并拒绝非有限分数，分歧时第三次。旧分类对照沿用原来的半径接口、分类判断和末端投影，统一到实验重跑驱动，未逐条复刻旧运行时的重试优化。
- 生成器从原矩阵 IR 和卷积 GEMM 的二维表示推导方向。旧 Y 快照占 4,608 字节，卷积重排快照占 18,432 字节，3MM 无需保存两份中间矩阵。分类投影预先准备 512 个列和及权重绝对值峰值。以上为指定数据的大小，不含检查器工作区、备用输出和运行时开销。
- [build.py](build.py) 校验 LLVM 15 插入点，找不到预期位置即停止。条件选择版仅对显式声明为私有可写的输出应用 [Predicate.cpp](Predicate.cpp)，要求同地址普通读写、对齐满足、分支只有一次写、无干扰写和汇合 PHI。该优化保留原来的两次比较及告警。不能推广到共享、只读、原子或易失缓冲区。

## 日程与统计

动作名依次为 native 原生、repeat 双算、dmr 通用 DMR、local 局部 ABFT 加剩余 DMR、gen 生成校验、hybrid 生成校验加原区域的剩余保护。3MM 无额外剩余 DMR，hybrid 仅保留区域编译路径。CNN 还含 legacy 旧分类保护、projected 固定 1% 加剩余 DMR 和末端投影、task 用卷积半径决定分类是否稳定。

原候选 original 包含前四种和适用时的 legacy。numeric 增加 gen 与 hybrid。projection 再增加 projected。joint 使用所有候选。binary 只有原生和双算。fixed 在轨道峰值选一个全程可行档。各菜单独立构造代价与风险曲线，不可行时由原选档器报错。实际报告包含固定原生和固定双算，供比较时核对是否可行。

在一个校准或留出集合中，令 $k$ 为交付失败次数，$n$ 为注错次数。使用单侧 Clopper–Pearson 上界 $U(k,n)$，每批按 $m=2(6+6+9)=42$ 项进行 Bonferroni 分配，显著水平为 $0.05/m$。0/32,768 的上界约为 0.0002055。此上界针对声明的抽样分布。

普通日程用 $U(k,n)$ 估计条件风险。reserve 前缀给相同样本量的下一轮审计预留抽样波动，先取二项分布 $\mathrm{Binom}(n,U(k,n))$ 的 $1-0.05/m$ 分位数 $k'$，再以 $U(k',n)$ 选档。该外推假设概率稳定，分位数与区间各自使用校正，不能把两步或跨输入切分的结果解释成总体 95% 在轨保证。位置混合敏感性分析改用每个位置类型各自的校准样本量、$m=132$ 和各类型上界的最大值。它允许类型权重变化，类型内部的抽样规律仍然固定。

[driver.c](driver.c) 分开编译含注错和无注错的共享库。校准计时每轮 768 次，实际回放按每轮 4,320 个动作执行，预热后轮换顺序，完全相同的日程共享计时。计时含分派、输入准备、内核、保护和结果核对，不含离线编译、模型预处理、求日程和注错钩子。报告无故障调用时间，故障时另列重算和第三次执行次数，未折算在轨平均恢复成本。compare.py 在两个逻辑核依次对照，每核 24 轮，每项每轮 1,024 次或一轮完整轨道。

## 文件索引

| 文件 | 内容 |
|---|---|
| 2mm.npz、3mm.npz、cnn.npz | cal 与 held 的四列依次是样本、位置类型编号、字下标和位号。train 与 test 为动作 × 事件 × 统计字段，字段名见 fields |
| faults.csv、paired.csv、witnesses.csv | 按位置统计，配对分歧，独立重建的分类反例 |
| actions.csv、slots.csv、plans.csv | 每档代价、风险、重试，每时隙动作以及汇总 |
| timing.csv、comparisons.csv、budgets.csv | 原始时间、配对节时及分位数、其他预算的校准预测 |
| predicated/paired_time.csv、predicated/paired_summary.csv | 两核交替测量，含只替换 projected 的反事实日程 |
| mixture.csv、mixture_time.csv、mixture_replay.csv | 不同位置比例下的风险与预测，保守日程的实际回放和汇总 |
| run.json | 机器、种子、样本量、编译产物等运行记录 |

