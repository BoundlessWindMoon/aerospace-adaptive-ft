# 自适应容错联合实验 · rq4

配置指纹 \`2fcf9fbeec268f8c1e517b026bcd6743fb1ba47973464598016461a9d0d1f78d\`。逻辑核 52，预热 2 轮，实测 15 轮。

[冻结配置](resolved.json) · [运行环境与输入来源](provenance.json) · [阶段状态](status.json) · [文件清单](manifest.json)

## 共同事件下的区域保护

每个案例每档使用 32,768 次校准和相同数量的留出注错。统计校正覆盖 494 个上界，置信水平 95.0%。要在零失效时支持条件风险上界 0.001，单项至少需要 9,194 次。风险仅对对应输入和单故障模型成立。时间为无注错版本的实际整链调用，未叠加故障时的恢复成本。分类链为固定权重 FP64 一致性任务。

| 案例 | 策略 | 直接交付错误 | 最终错误 | 复算 | 条件风险上界 | 中位 μs |
|---|---|---|---|---|---|---|
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | native | 5426 | 5426 | 0 | 0.173 | 16.022 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | repeat | 5426 | 0 | 32768 | 0.000281 | 32.138 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | dmr | 5426 | 5426 | 0 | 0.173 | 28.983 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | abft | 5426 | 2547 | 13077 | 0.0834 | 15.412 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | local | 5426 | 2547 | 13077 | 0.0834 | 18.338 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | gen | 5426 | 0 | 5438 | 0.000281 | 16.950 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | hybrid | 5426 | 0 | 5438 | 0.000281 | 15.015 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | native | 5588 | 5588 | 0 | 0.178 | 17.971 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | repeat | 5588 | 0 | 32768 | 0.000281 | 38.170 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | dmr | 5588 | 5588 | 0 | 0.178 | 39.039 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | abft | 5588 | 3468 | 8654 | 0.112 | 24.437 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | local | 5588 | 3468 | 8654 | 0.112 | 21.493 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | gen | 5588 | 0 | 5588 | 0.000281 | 24.066 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | hybrid | 5588 | 0 | 5588 | 0.000281 | 26.170 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | native | 8134 | 8134 | 0 | 0.257 | 5.032 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | repeat | 8134 | 0 | 32768 | 0.000281 | 9.687 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | dmr | 8134 | 8134 | 0 | 0.257 | 8.720 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | abft | 8134 | 3783 | 12786 | 0.122 | 5.078 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | local | 8134 | 3783 | 12786 | 0.122 | 6.014 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | gen | 8134 | 0 | 8134 | 0.000281 | 5.730 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | hybrid | 8134 | 0 | 8134 | 0.000281 | 5.256 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | native | 7988 | 7988 | 0 | 0.253 | 5.774 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | repeat | 7988 | 0 | 32768 | 0.000281 | 12.514 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | dmr | 7988 | 7988 | 0 | 0.253 | 12.028 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | abft | 7988 | 5150 | 8480 | 0.165 | 8.507 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | local | 7988 | 5150 | 8480 | 0.165 | 7.333 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | gen | 7988 | 0 | 7988 | 0.000281 | 8.907 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | hybrid | 7988 | 0 | 7988 | 0.000281 | 9.951 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | native | 5662 | 5662 | 0 | 0.181 | 5.068 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | repeat | 5662 | 0 | 32768 | 0.000281 | 10.195 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | dmr | 5662 | 5662 | 0 | 0.181 | 8.703 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | abft | 5662 | 539 | 13213 | 0.0192 | 5.128 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | local | 5662 | 539 | 13213 | 0.0192 | 6.063 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | gen | 5662 | 0 | 5662 | 0.000281 | 5.680 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | hybrid | 5662 | 0 | 5662 | 0.000281 | 5.259 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | native | 9934 | 9934 | 0 | 0.313 | 5.760 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | repeat | 9934 | 0 | 32768 | 0.000281 | 12.171 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | dmr | 9934 | 9934 | 0 | 0.313 | 11.994 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | abft | 9934 | 6645 | 6655 | 0.211 | 8.560 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | local | 9934 | 6645 | 6655 | 0.211 | 7.217 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | gen | 9934 | 0 | 19260 | 0.000281 | 10.596 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | hybrid | 9934 | 0 | 19260 | 0.000281 | 12.067 |
| [original_cnn](data/cnn/original_cnn/held.csv) | native | 756 | 756 | 0 | 0.0263 | 14.700 |
| [original_cnn](data/cnn/original_cnn/held.csv) | repeat | 756 | 0 | 32768 | 0.000281 | 29.341 |
| [original_cnn](data/cnn/original_cnn/held.csv) | dmr | 756 | 756 | 0 | 0.0263 | 26.002 |
| [original_cnn](data/cnn/original_cnn/held.csv) | abft | 756 | 610 | 6313 | 0.0215 | 28.912 |
| [original_cnn](data/cnn/original_cnn/held.csv) | local | 756 | 513 | 14458 | 0.0184 | 34.710 |
| [original_cnn](data/cnn/original_cnn/held.csv) | gen | 756 | 458 | 2199 | 0.0165 | 19.688 |
| [original_cnn](data/cnn/original_cnn/held.csv) | hybrid | 756 | 361 | 10344 | 0.0133 | 31.791 |
| [original_cnn](data/cnn/original_cnn/held.csv) | legacy | 756 | 99 | 15281 | 0.00432 | 35.188 |
| [original_cnn](data/cnn/original_cnn/held.csv) | projected | 756 | 5 | 11532 | 0.000597 | 32.056 |
| [original_cnn](data/cnn/original_cnn/held.csv) | task | 756 | 0 | 11496 | 0.000281 | 31.137 |
| [select_cnn](data/cnn/select_cnn/held.csv) | native | 756 | 756 | 0 | 0.0263 | 14.752 |
| [select_cnn](data/cnn/select_cnn/held.csv) | repeat | 756 | 0 | 32768 | 0.000281 | 29.557 |
| [select_cnn](data/cnn/select_cnn/held.csv) | dmr | 756 | 756 | 0 | 0.0263 | 25.605 |
| [select_cnn](data/cnn/select_cnn/held.csv) | abft | 756 | 610 | 6313 | 0.0215 | 28.955 |
| [select_cnn](data/cnn/select_cnn/held.csv) | local | 756 | 513 | 14458 | 0.0184 | 26.900 |
| [select_cnn](data/cnn/select_cnn/held.csv) | gen | 756 | 458 | 2199 | 0.0165 | 19.585 |
| [select_cnn](data/cnn/select_cnn/held.csv) | hybrid | 756 | 361 | 10344 | 0.0133 | 23.948 |
| [select_cnn](data/cnn/select_cnn/held.csv) | legacy | 756 | 99 | 15281 | 0.00432 | 27.308 |
| [select_cnn](data/cnn/select_cnn/held.csv) | projected | 756 | 5 | 11532 | 0.000597 | 24.729 |
| [select_cnn](data/cnn/select_cnn/held.csv) | task | 756 | 0 | 11496 | 0.000281 | 25.402 |

## RQ4　冻结轨道日程

用校准代价和风险选择候选，在留出输入回放每时隙一次。选档依据为代理速率，不能当作实测在轨失效率。节时为相同轮次相对原候选自适应的配对中位数。共享日程只测一次。负数表示变慢。其余预算和强度仅计算预测及留出风险。

| 案例 | 轨迹 | 风险依据 | 动作分配 | 无可行档 | 留出上界越限 | 节时 |
|---|---|---|---|---|---|---|
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | sampex | pooled | hybrid=4320 | 0 | 0 | 13.43% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | sampex | worst_site | hybrid=4320 | 0 | 0 | 14.10% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | alsat1 | pooled | hybrid=4320 | 0 | 0 | 12.74% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | alsat1 | worst_site | hybrid=4320 | 0 | 0 | 14.56% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | sampex | pooled | native=3953 local=59 gen=308 | 0 | 0 | -2.45% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | sampex | worst_site | native=3940 local=10 gen=370 | 0 | 0 | 6.92% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | alsat1 | pooled | native=3895 local=69 gen=356 | 0 | 0 | 4.54% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | alsat1 | worst_site | native=3880 local=10 gen=430 | 0 | 0 | 9.31% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | sampex | pooled | native=3903 hybrid=322 abft=95 | 0 | 0 | 9.55% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | sampex | worst_site | native=3888 hybrid=412 abft=20 | 0 | 0 | 11.14% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | alsat1 | pooled | native=3830 hybrid=368 abft=122 | 0 | 0 | 10.75% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | alsat1 | worst_site | native=3810 hybrid=482 abft=28 | 0 | 0 | 11.50% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | sampex | pooled | native=3909 local=57 gen=354 | 0 | 0 | 6.56% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | sampex | worst_site | native=3888 local=12 gen=420 | 0 | 0 | 6.53% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | alsat1 | pooled | native=3838 local=72 gen=410 | 0 | 0 | 7.47% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | alsat1 | worst_site | native=3810 local=14 gen=496 | 0 | 0 | 7.23% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | sampex | pooled | hybrid=64 abft=4256 | 0 | 0 | -1.33% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | sampex | worst_site | hybrid=160 abft=4160 | 0 | 0 | -0.03% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | alsat1 | pooled | hybrid=89 abft=4231 | 0 | 0 | -1.45% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | alsat1 | worst_site | hybrid=199 abft=4121 | 0 | 0 | 1.94% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | sampex | pooled | native=3876 local=57 gen=387 | 0 | 0 | 4.98% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | sampex | worst_site | native=3866 local=3 gen=451 | 0 | 0 | 6.62% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | alsat1 | pooled | native=3796 local=75 gen=449 | 0 | 0 | 3.15% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | alsat1 | worst_site | native=3784 local=1 gen=535 | 0 | 0 | 5.23% |
| [original_cnn](data/orbit/original_cnn.csv) | sampex | pooled | native=4222 repeat=40 gen=58 | 0 | 0 | 0.76% |
| [original_cnn](data/orbit/original_cnn.csv) | sampex | worst_site | native=4093 repeat=227 | 0 | 0 | 0.00% |
| [original_cnn](data/orbit/original_cnn.csv) | alsat1 | pooled | native=4195 repeat=65 gen=60 | 0 | 0 | 0.72% |
| [original_cnn](data/orbit/original_cnn.csv) | alsat1 | worst_site | native=4055 repeat=265 | 0 | 0 | 0.00% |
| [select_cnn](data/orbit/select_cnn.csv) | sampex | pooled | native=4222 gen=58 task=40 | 0 | 0 | 0.69% |
| [select_cnn](data/orbit/select_cnn.csv) | sampex | worst_site | native=4093 task=227 | 0 | 0 | 2.22% |
| [select_cnn](data/orbit/select_cnn.csv) | alsat1 | pooled | native=4195 gen=60 task=65 | 0 | 0 | 0.82% |
| [select_cnn](data/orbit/select_cnn.csv) | alsat1 | worst_site | native=4055 task=265 | 0 | 0 | 2.54% |

