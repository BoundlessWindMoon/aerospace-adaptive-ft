# 自适应容错联合实验 · thesis

配置指纹 \`2df2712e09d2d6d8aef91860915d6670d550b33822e7da5ec793a8aff2b7e7e2\`。逻辑核 0，预热 2 轮，实测 15 轮。

[冻结配置](resolved.json) · [运行环境与输入来源](provenance.json) · [阶段状态](status.json) · [文件清单](manifest.json)

## RQ1　结构与保护决策

30 个程序中，18 个能提取访问，15 个通过完整符号分析。核对 100 个任务与形状组合，336,256 个按任务计的位翻转。分组范围验证不等价于恢复能力。

[所有扫描对象与拒绝原因](data/structure/coverage.csv) · [符号关系](data/structure/plans.csv)

| 程序 | 允许受损 | 交付 | 推导结果 |
|---|---|---|---|
| gemm | A | C | by_j |
| gemm | B | C | by_i |
| 2mm | T | Y | by_j |
| atax | T | y | per_element |
| bicg | A | q | one |
| bicg | A | s | one |
| bicg | A | qs | by_i |
| jacobi2d | B | A | (i+2j)%5 |
| gemver | A | x | one |
| gemver | A | w | per_element |
| gemver | x | w | per_element |
| gesummv | T | y | one |
| gesummv | x | y | per_element |
| syr2k | A | C | keep |
| syrk | A | C | keep |
| trmm | A | B | by_j |
| 3mm | E | Y | by_j |
| 3mm | F | Y | by_i |
| 3mm | EF | Y | both |
| mvt | A | xy | by_i |

## RQ2　从表达式生成的保护

20 组任务中有 16 组生成保护，涉及 8 个程序。计时使用均匀输入和首档容差 0.01，包含入口备份与核验。比值小于 1 表示生成路径耗时更低。

[所有任务与回退原因](data/numeric/plans.csv) · [交付验证](data/numeric/validation.csv) · [逐轮计时](data/numeric/cost_raw.csv)

| 程序 | 任务 × 尺寸 | 快于双算 | 耗时比范围 |
|---|---|---|---|
| 2mm | 5 | 5 | 0.487–0.611 |
| 3mm | 15 | 15 | 0.479–0.577 |
| atax | 5 | 5 | 0.815–0.956 |
| bicg | 15 | 15 | 0.575–0.802 |
| gemm | 10 | 10 | 0.525–0.709 |
| gemver | 15 | 15 | 0.630–0.920 |
| gesummv | 10 | 10 | 0.629–0.847 |
| mvt | 5 | 5 | 0.674–0.928 |

下表按单源任务计数，组合源单独见交付验证。不同容差重复使用同一批事件。

| 容差 | 事件 | 直接交付超限 | 超限放行 | 合格重算 | 恢复后超限 |
|---|---|---|---|---|---|
| 0.01 | 694080 | 137261 | 0 | 295 | 0 |
| 0.001 | 694080 | 179474 | 0 | 7 | 0 |
| 0.0001 | 694080 | 215957 | 0 | 0 | 0 |

## 动态指令注错与应用基线

按各版本实际可注入的动态指令抽样。保护改变了指令流，不在不同版本间强行配对。无注错位置的组合单列。汇总比例只描述这批分层抽样。[程序、策略、类别明细](data/instruction/summary.csv)

| 策略 | 无位置组合 | 注错数 | 静默错误 | 无法交付 | 检出并恢复 |
|---|---|---|---|---|---|
| native | 12 | 130000 | 19270 | 24615 | 0 |
| dmr | 17 | 120000 | 15662 | 21357 | 36175 |
| abft | 13 | 128000 | 15989 | 23369 | 50516 |
| local | 13 | 128000 | 15940 | 22867 | 50693 |

## RQ3　训练光谱分类器

Indian Pines 空间划分的 2351 个留出像素中，无故障预测与标注一致的有 2068 个。下表的类别变化均相对于无故障预测。每个动作穷举同一组指定位域。[原始计数](data/spectral/faults.csv)

| 策略 | 位翻转 | 类别变化 | 整链重跑 | 中位 ns |
|---|---|---|---|---|
| adaptive | 25277952 | 0 | 11831859 | 3682.8 |
| head | 25277952 | 206182 | 0 | 3607.4 |
| layer | 25277952 | 0 | 24074240 | 3762.8 |
| native | 25277952 | 288987 | 0 | 3533.5 |
| repeat | 25277952 | 0 | 0 | 7063.7 |
| select | 25277952 | 0 | 0 | 4102.7 |

## 共同事件下的区域保护

每个案例每档使用 32,768 次校准和相同数量的留出注错。统计校正覆盖 494 个上界，置信水平 95.0%。要在零失效时支持条件风险上界 0.001，单项至少需要 9,194 次。风险仅对对应输入和单故障模型成立。时间为无注错版本的实际整链调用，未叠加故障时的恢复成本。分类链为固定权重 FP64 一致性任务。

| 案例 | 策略 | 直接交付错误 | 最终错误 | 复算 | 条件风险上界 | 中位 μs |
|---|---|---|---|---|---|---|
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | native | 5426 | 5426 | 0 | 0.173 | 15.464 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | repeat | 5426 | 0 | 32768 | 0.000281 | 30.990 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | dmr | 5426 | 5426 | 0 | 0.173 | 28.739 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | abft | 5426 | 2547 | 13077 | 0.0834 | 15.922 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | local | 5426 | 2547 | 13077 | 0.0834 | 18.456 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | gen | 5426 | 0 | 5438 | 0.000281 | 17.540 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | hybrid | 5426 | 0 | 5438 | 0.000281 | 15.069 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | native | 5588 | 5588 | 0 | 0.178 | 18.047 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | repeat | 5588 | 0 | 32768 | 0.000281 | 37.916 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | dmr | 5588 | 5588 | 0 | 0.178 | 39.201 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | abft | 5588 | 3468 | 8654 | 0.112 | 25.559 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | local | 5588 | 3468 | 8654 | 0.112 | 21.749 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | gen | 5588 | 0 | 5588 | 0.000281 | 20.498 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | hybrid | 5588 | 0 | 5588 | 0.000281 | 24.589 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | native | 8134 | 8134 | 0 | 0.257 | 5.246 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | repeat | 8134 | 0 | 32768 | 0.000281 | 9.808 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | dmr | 8134 | 8134 | 0 | 0.257 | 8.734 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | abft | 8134 | 3783 | 12786 | 0.122 | 5.443 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | local | 8134 | 3783 | 12786 | 0.122 | 6.093 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | gen | 8134 | 0 | 8134 | 0.000281 | 5.771 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | hybrid | 8134 | 0 | 8134 | 0.000281 | 5.192 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | native | 7988 | 7988 | 0 | 0.253 | 5.821 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | repeat | 7988 | 0 | 32768 | 0.000281 | 12.238 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | dmr | 7988 | 7988 | 0 | 0.253 | 12.087 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | abft | 7988 | 5150 | 8480 | 0.165 | 8.577 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | local | 7988 | 5150 | 8480 | 0.165 | 7.319 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | gen | 7988 | 0 | 7988 | 0.000281 | 6.900 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | hybrid | 7988 | 0 | 7988 | 0.000281 | 8.525 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | native | 5662 | 5662 | 0 | 0.181 | 5.077 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | repeat | 5662 | 0 | 32768 | 0.000281 | 10.141 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | dmr | 5662 | 5662 | 0 | 0.181 | 8.733 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | abft | 5662 | 539 | 13213 | 0.0192 | 5.255 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | local | 5662 | 539 | 13213 | 0.0192 | 6.057 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | gen | 5662 | 0 | 5662 | 0.000281 | 5.767 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | hybrid | 5662 | 0 | 5662 | 0.000281 | 5.192 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | native | 9934 | 9934 | 0 | 0.313 | 5.786 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | repeat | 9934 | 0 | 32768 | 0.000281 | 11.741 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | dmr | 9934 | 9934 | 0 | 0.313 | 12.100 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | abft | 9934 | 6645 | 6655 | 0.211 | 8.657 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | local | 9934 | 6645 | 6655 | 0.211 | 7.201 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | gen | 9934 | 0 | 19260 | 0.000281 | 9.397 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | hybrid | 9934 | 0 | 19260 | 0.000281 | 10.719 |
| [original_cnn](data/cnn/original_cnn/held.csv) | native | 756 | 756 | 0 | 0.0263 | 14.860 |
| [original_cnn](data/cnn/original_cnn/held.csv) | repeat | 756 | 0 | 32768 | 0.000281 | 29.710 |
| [original_cnn](data/cnn/original_cnn/held.csv) | dmr | 756 | 756 | 0 | 0.0263 | 26.060 |
| [original_cnn](data/cnn/original_cnn/held.csv) | abft | 756 | 610 | 6313 | 0.0215 | 29.130 |
| [original_cnn](data/cnn/original_cnn/held.csv) | local | 756 | 513 | 14458 | 0.0184 | 34.948 |
| [original_cnn](data/cnn/original_cnn/held.csv) | gen | 756 | 458 | 2199 | 0.0165 | 20.347 |
| [original_cnn](data/cnn/original_cnn/held.csv) | hybrid | 756 | 361 | 10344 | 0.0133 | 32.392 |
| [original_cnn](data/cnn/original_cnn/held.csv) | legacy | 756 | 99 | 15281 | 0.00432 | 35.424 |
| [original_cnn](data/cnn/original_cnn/held.csv) | projected | 756 | 5 | 11532 | 0.000597 | 32.316 |
| [original_cnn](data/cnn/original_cnn/held.csv) | task | 756 | 0 | 11496 | 0.000281 | 31.610 |
| [select_cnn](data/cnn/select_cnn/held.csv) | native | 756 | 756 | 0 | 0.0263 | 14.765 |
| [select_cnn](data/cnn/select_cnn/held.csv) | repeat | 756 | 0 | 32768 | 0.000281 | 29.512 |
| [select_cnn](data/cnn/select_cnn/held.csv) | dmr | 756 | 756 | 0 | 0.0263 | 25.748 |
| [select_cnn](data/cnn/select_cnn/held.csv) | abft | 756 | 610 | 6313 | 0.0215 | 29.087 |
| [select_cnn](data/cnn/select_cnn/held.csv) | local | 756 | 513 | 14458 | 0.0184 | 26.981 |
| [select_cnn](data/cnn/select_cnn/held.csv) | gen | 756 | 458 | 2199 | 0.0165 | 19.501 |
| [select_cnn](data/cnn/select_cnn/held.csv) | hybrid | 756 | 361 | 10344 | 0.0133 | 24.528 |
| [select_cnn](data/cnn/select_cnn/held.csv) | legacy | 756 | 99 | 15281 | 0.00432 | 27.361 |
| [select_cnn](data/cnn/select_cnn/held.csv) | projected | 756 | 5 | 11532 | 0.000597 | 24.975 |
| [select_cnn](data/cnn/select_cnn/held.csv) | task | 756 | 0 | 11496 | 0.000281 | 24.838 |

## RQ4　冻结轨道日程

用校准代价和风险选择候选，在留出输入回放每时隙一次。选档依据为代理速率，不能当作实测在轨失效率。节时为相同轮次相对原候选自适应的配对中位数。共享日程只测一次。负数表示变慢。其余预算和强度仅计算预测及留出风险。

| 案例 | 轨迹 | 风险依据 | 动作分配 | 无可行档 | 留出上界越限 | 节时 |
|---|---|---|---|---|---|---|
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | sampex | pooled | hybrid=4320 | 0 | 0 | 13.94% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | sampex | worst_site | hybrid=4320 | 0 | 0 | 15.21% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | alsat1 | pooled | hybrid=4320 | 0 | 0 | 15.19% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | alsat1 | worst_site | hybrid=4320 | 0 | 0 | 15.66% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | sampex | pooled | native=3953 gen=367 | 0 | 0 | 4.52% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | sampex | worst_site | native=3940 gen=380 | 0 | 0 | 7.26% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | alsat1 | pooled | native=3895 gen=425 | 0 | 0 | 0.28% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | alsat1 | worst_site | native=3880 gen=440 | 0 | 0 | 2.30% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | sampex | pooled | native=3903 hybrid=417 | 0 | 0 | -0.31% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | sampex | worst_site | native=3888 hybrid=432 | 0 | 0 | 4.62% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | alsat1 | pooled | native=3830 hybrid=490 | 0 | 0 | 8.61% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | alsat1 | worst_site | native=3810 hybrid=510 | 0 | 0 | 7.35% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | sampex | pooled | native=3909 gen=411 | 0 | 0 | 8.60% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | sampex | worst_site | native=3888 gen=432 | 0 | 0 | 7.53% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | alsat1 | pooled | native=3838 gen=482 | 0 | 0 | 6.29% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | alsat1 | worst_site | native=3810 gen=510 | 0 | 0 | 7.96% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | sampex | pooled | native=3952 hybrid=64 abft=304 | 0 | 0 | 4.46% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | sampex | worst_site | native=3864 hybrid=160 abft=296 | 0 | 0 | 9.96% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | alsat1 | pooled | native=3892 hybrid=89 abft=339 | 0 | 0 | 7.88% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | alsat1 | worst_site | native=3781 hybrid=199 abft=340 | 0 | 0 | 7.55% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | sampex | pooled | native=3876 local=57 gen=387 | 0 | 0 | 5.42% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | sampex | worst_site | native=3866 local=3 gen=451 | 0 | 0 | 6.95% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | alsat1 | pooled | native=3796 local=75 gen=449 | 0 | 0 | 6.00% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | alsat1 | worst_site | native=3784 local=1 gen=535 | 0 | 0 | 7.24% |
| [original_cnn](data/orbit/original_cnn.csv) | sampex | pooled | native=4222 repeat=40 gen=58 | 0 | 0 | 0.78% |
| [original_cnn](data/orbit/original_cnn.csv) | sampex | worst_site | native=4093 repeat=227 | 0 | 0 | 0.00% |
| [original_cnn](data/orbit/original_cnn.csv) | alsat1 | pooled | native=4195 repeat=65 gen=60 | 0 | 0 | 0.73% |
| [original_cnn](data/orbit/original_cnn.csv) | alsat1 | worst_site | native=4055 repeat=265 | 0 | 0 | 0.00% |
| [select_cnn](data/orbit/select_cnn.csv) | sampex | pooled | native=4222 gen=58 task=40 | 0 | 0 | 0.68% |
| [select_cnn](data/orbit/select_cnn.csv) | sampex | worst_site | native=4093 task=227 | 0 | 0 | 1.35% |
| [select_cnn](data/orbit/select_cnn.csv) | alsat1 | pooled | native=4195 gen=60 task=65 | 0 | 0 | 0.84% |
| [select_cnn](data/orbit/select_cnn.csv) | alsat1 | worst_site | native=4055 task=265 | 0 | 0 | 1.25% |

