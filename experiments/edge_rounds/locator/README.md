# 一个校验字能支持哪些恢复动作

[研究结论](../../../docs/EDGE_ROUNDS.md) · [原保护链](../../edge_guard/README.md) · [实验记录](../../../results/edge_rounds/locator/)

实验使用原 AdaptiveFT 的区域组合、ABFT、剩余 DMR、快照和已有 EdgePass。只在独立构建目录生成不同的复核函数。编译脚本检查被替换的源码片段，旧策略的注错表逐行对照原始记录。生产 Pass 与默认策略未改动。测试用 LLVM/Clang 15、Xeon Platinum 8563C，单线程，禁用乘加融合。CPU 44 是本机绑核选项。

## 复现

在项目根目录运行。构建依赖与 [edge_guard](../../edge_guard/README.md) 相同。依次执行，复用同一个 build/rounds_locator。若要保留已有计时，给 run.py 和 observe.py 加 `--check-only`，给 joint.py 去掉 `--timing`。若只核对结果，单跑最后一条 audit 命令即可。

```bash
d=experiments/edge_rounds/locator
python3 -B "$d/run.py" --cpu 44 --stage 1
python3 -B "$d/run.py" --cpu 44 --stage 2 --reuse
python3 -B "$d/observe.py" --cpu 44 --reuse
taskset -c 44 python3 -B "$d/joint.py" --reuse --timing
python3 -B experiments/edge_rounds/audit.py
```

## 第一轮 · 直接还原出错元素

[定位函数](location.inc)对每个数据字的第 b 位赋标签 `(pos << 7) | 64 | b`，pos 是忽略行间填充的逻辑序号。把所有置位的标签异或。先按字异或，最后提取低 7 位，再按字内奇偶贡献位置编号，避免逐位遍历。两次记录之差在模型内唯一标识翻转位置。原值可由当前字再翻转同一位得到。每个矩阵最多 2⁵⁷ 个字。采用与 [Borchert 等在 DSN 2023 讨论的扩展 Hamming 校验](https://ess.cs.uni-osnabrueck.de/static/papers/Borchert-2023-DSN.pdf#page=4)相关的位置编码。实验将签名本身视为可信，仅按单个数据位翻转验证。

限制为封存后至复核前，单个已封存的矩阵中一个字的一位持续翻转，无合法写入。两次扫描仍是线性成本。一个 64 位字仅指新增的校验数据，不含形状描述、原有 ABFT 快照、临时量和分配器开销。多位错误可能产生看似有效的信号。存在别名、快照缺失或签名不可用时拒绝恢复。

[fi1](../../../results/edge_rounds/locator/fi1.csv)沿用原 2MM、3MM 的左右角色及卷积展开矩阵共 11 组输入，枚举每个地址、每一位和使用前缀长度 q。q=0 表示第一次读取前翻转，q=w 表示最后一次读取后翻转，w 为该字使用次数。每次受损执行都与独立干净执行比对。279,360 次全部逐位还原中间字和输出。3MM 同时保护两个因子，需两个校验字。原 coded 对不透明的卷积展开过程回退到双向异或，本方案无需重做其生产者。

## 第二轮 · 让已算出的结果帮助确定恢复边界

[逆序恢复](reverse.inc)要求每个受保护的元素在每个相关输出中至多使用一次，使用顺序已知且翻转持续至复核。测试在 IR 注错时检查真实地址顺序。对被污染的一行或一列，从末次使用逆向处理。以下比较均逐位执行，浮点求值顺序与原循环相同。

1. 正确值和错误值产生的乘积位模式相同，跳过当前输出。此时无法判断它读的哪一个值。
2. 否则重算正确输出 g。若观测输出 y 与 g 不同，则写回 g，继续向前。
3. 若 y 等于 g，复用刚才的归约前缀，改用坏乘积算出反事实输出 b。只有 b 与 g 不同，才证明这次读到了正常值，可以停止。若两者相同，错误可能被舍入掩盖。
4. reverse 允许多次反事实求值。once 至多一次，若无法判定，继续安全恢复，额外计算不超过一条点积的项数。EQUAL_STOP 在第三步直接停，只用于负例。

[fi2](../../../results/edge_rounds/locator/fi2.csv)中 locator、reverse、once 的完整输出重算数分别为 2,241,152、960,203、966,365，均逐位正确。该指标不计额外乘积比较、反事实后缀和扫描。[controls](../../../results/edge_rounds/locator/controls.csv)是单独选取的 136,448 次事件。直接停有 1,582 次逐位错误，其中没有一次超过 1%。另有[独立的强反例](focus.inc)，初始值为 (0,1)，乘数 1 变为 −1，另一因子为 (1,2⁻⁶⁰)。第二个输出两条路径都舍入到 1，错误停止会交付 (−1,1)，正确结果为 (1,1)，相对误差约 141%。

[positions](../../../results/edge_rounds/locator/positions.csv)先在实际 IR 的不同 q 注错，保留进入复核前的输出，在相同状态下只计 edge_close。含末次扫描、定位、纠正与输出恢复，不计预先封存、注错、事后 ABFT 和 ReLU。每种事件 15 个位置，各 72 次。64 阶常规 2MM 符号翻转，q 为 0、32、64 时，once 对 locator 的配对中位耗时比分别为 1.013、0.693、0.328。大量零系数时 q=0，reverse 为 1.246，once 为 1.022。

[time2](../../../results/edge_rounds/locator/time2.csv)中的 guard 为不带注错钩子的完整保护调用，cold 为每次受保护调用都在封存后翻转一个符号位。各自分母是同二进制内关闭新增检查的 bypass，仍有原保护，cold 的 bypass 无翻转。每块随机打乱候选，11 轮，每候选至少 3 ms。[逐轮数据](../../../results/edge_rounds/locator/raw2.csv)。第一轮 time1 与 raw1 只测前两个尺寸。

## 第三轮 · 当错误在复核前消失

[Observe.cpp](Observe.cpp)用前一版 Pass 已判定的受保护读取作为标记，检查三层规范循环和独立的归约出口。把参与点积的同一 SSA 加载值按原始位模式异或，经循环 PHI 汇总，在出口与[封存时的行列异或量](observe.inc)比较。3MM 同时使用左行和右列。差异非零时记录输出坐标。若最终源字仍错，先通过独立的单字定位码复原，再用可信输入重算记录中的输出。随后走原 ABFT。此时无需反推受损区间。新增存储为每个行或列一个字、每个因子一个定位字，另有按需增长的坐标表。记录数受受扰字的使用次数限制，计时表的 words 不含该表。

[observe](../../../results/edge_rounds/locator/observe.csv)分别覆盖持续、任意非空连续读取区间、固定读取序号 0 和 3 两次独立脉冲。最后两种在复核前恢复。测试逐次核对重算个数及最终结果。missed 统计原 ABFT 无报警且原始相对误差超过 1% 或非有限的事件。wrong 统计新路径恢复后逐位不一致的事件。独立检查了原保护漏过的 200% 相消反例。[正常完整调用时间](../../../results/edge_rounds/locator/observe_time.csv)对照相同二进制内保留原有保护但关闭新增检查的路径，15 轮，每候选至少 4 ms，计时模块已移除所有注错回调。

若同一受损字在同一归约中参与偶数次、两边别名、多个错误相消或异常发生在取样后，则没有上述保证。此处验证编译器 IR 层的逻辑取值，未证明机器端寄存器、缓存或乱序执行中的实际物理故障行为。逆序恢复同样要求有序使用关系，无法确认时须放弃早停。

## 第四轮 · 把容差判断与恢复动作分开对照

[joint.py](joint.py)把[后缀界](../tolerance/suffix.h)接到单字定位后。假定只交付最终输出，允许 1% 相对 Frobenius 误差，未参与后续运算的临时缓冲允许保留损坏。放行时跳过原末端修复，否则执行精确恢复。持续翻转下两种组合的 [主实验](../../../results/edge_rounds/locator/joint_fi.csv) 和[留出集](../../../results/edge_rounds/locator/joint_holdout.csv)与双向异或方案逐组对照放行、超限、实际输出变化等统计。额外的 redone 一列记录完整重算输出数。suffix 未通过后重算整条，line 未通过后用 once。通过两份数据中相同的统计无法单独归因于恢复动作。

[六种组合的独立消融](joint_time.inc)采用三种判断方式和两种恢复方式的全组合。无判断、允许扫完整输出、只看受损行列分别对应 full、suffix、line。带 once 的方案用逆序恢复。每组 9 轮，每轮走全部 64 位，每个位随机抽取一个字和 q，六种方案共享该事件、打乱执行次序。每次在原生注错后捕获的相同状态下计 7 次 edge_close，范围同 positions。每轮先求 64 次均值，再配对除以 full，取 9 轮中位数及四分位。[原始记录](../../../results/edge_rounds/locator/joint_raw.csv) · [汇总](../../../results/edge_rounds/locator/joint_time.csv)。这些合成的位号和时刻没有物理频率含义，计时也未包含一次完整任务。
