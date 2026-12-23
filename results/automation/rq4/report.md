# 自适应容错联合实验 · rq4

配置指纹 \`2fcf9fbeec268f8c1e517b026bcd6743fb1ba47973464598016461a9d0d1f78d\`。逻辑核 52，预热 2 轮，实测 15 轮。

[冻结配置](resolved.json) · [运行环境与输入来源](provenance.json) · [阶段状态](status.json) · [文件清单](manifest.json)

## 共同事件下的区域保护

每个案例每档使用 32,768 次校准和相同数量的留出注错。统计校正覆盖 494 个上界，置信水平 95.0%。要在零失效时支持条件风险上界 0.001，单项至少需要 9,194 次。风险仅对对应输入和单故障模型成立。时间为无注错版本的实际整链调用，未叠加故障时的恢复成本。分类链为固定权重 FP64 一致性任务。

| 案例 | 策略 | 直接交付错误 | 最终错误 | 复算 | 条件风险上界 | 中位 μs |
|---|---|---|---|---|---|---|
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | native | 5426 | 5426 | 0 | 0.173 | 16.218 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | repeat | 5426 | 0 | 32768 | 0.000281 | 32.058 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | dmr | 5426 | 5426 | 0 | 0.173 | 27.525 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | abft | 5426 | 2547 | 13077 | 0.0834 | 18.008 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | local | 5426 | 2547 | 13077 | 0.0834 | 16.630 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | gen | 5426 | 0 | 5438 | 0.000281 | 18.028 |
| [matrix24_2mm](data/matrix/matrix24_2mm/held.csv) | hybrid | 5426 | 0 | 5438 | 0.000281 | 15.007 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | native | 5588 | 5588 | 0 | 0.178 | 17.798 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | repeat | 5588 | 0 | 32768 | 0.000281 | 35.763 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | dmr | 5588 | 5588 | 0 | 0.178 | 40.394 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | abft | 5588 | 3468 | 8654 | 0.112 | 20.122 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | local | 5588 | 3468 | 8654 | 0.112 | 19.418 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | gen | 5588 | 0 | 5588 | 0.000281 | 20.710 |
| [matrix24_3mm](data/matrix/matrix24_3mm/held.csv) | hybrid | 5588 | 0 | 5588 | 0.000281 | 22.602 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | native | 8134 | 8134 | 0 | 0.257 | 4.855 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | repeat | 8134 | 0 | 32768 | 0.000281 | 10.086 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | dmr | 8134 | 8134 | 0 | 0.257 | 8.406 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | abft | 8134 | 3783 | 12786 | 0.122 | 6.038 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | local | 8134 | 3783 | 12786 | 0.122 | 6.067 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | gen | 8134 | 0 | 8134 | 0.000281 | 5.749 |
| [positive16_2mm](data/matrix/positive16_2mm/held.csv) | hybrid | 8134 | 0 | 8134 | 0.000281 | 5.305 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | native | 7988 | 7988 | 0 | 0.253 | 5.808 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | repeat | 7988 | 0 | 32768 | 0.000281 | 11.568 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | dmr | 7988 | 7988 | 0 | 0.253 | 12.255 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | abft | 7988 | 5150 | 8480 | 0.165 | 6.756 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | local | 7988 | 5150 | 8480 | 0.165 | 6.695 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | gen | 7988 | 0 | 7988 | 0.000281 | 6.789 |
| [positive16_3mm](data/matrix/positive16_3mm/held.csv) | hybrid | 7988 | 0 | 7988 | 0.000281 | 7.498 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | native | 5662 | 5662 | 0 | 0.181 | 5.094 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | repeat | 5662 | 0 | 32768 | 0.000281 | 10.088 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | dmr | 5662 | 5662 | 0 | 0.181 | 8.403 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | abft | 5662 | 539 | 13213 | 0.0192 | 5.979 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | local | 5662 | 539 | 13213 | 0.0192 | 6.261 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | gen | 5662 | 0 | 5662 | 0.000281 | 5.713 |
| [signs16_2mm](data/matrix/signs16_2mm/held.csv) | hybrid | 5662 | 0 | 5662 | 0.000281 | 5.278 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | native | 9934 | 9934 | 0 | 0.313 | 5.764 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | repeat | 9934 | 0 | 32768 | 0.000281 | 11.867 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | dmr | 9934 | 9934 | 0 | 0.313 | 12.304 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | abft | 9934 | 6645 | 6655 | 0.211 | 6.746 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | local | 9934 | 6645 | 6655 | 0.211 | 6.780 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | gen | 9934 | 0 | 19260 | 0.000281 | 9.362 |
| [signs16_3mm](data/matrix/signs16_3mm/held.csv) | hybrid | 9934 | 0 | 19260 | 0.000281 | 9.484 |
| [original_cnn](data/cnn/original_cnn/held.csv) | native | 756 | 756 | 0 | 0.0263 | 14.801 |
| [original_cnn](data/cnn/original_cnn/held.csv) | repeat | 756 | 0 | 32768 | 0.000281 | 29.544 |
| [original_cnn](data/cnn/original_cnn/held.csv) | dmr | 756 | 756 | 0 | 0.0263 | 25.193 |
| [original_cnn](data/cnn/original_cnn/held.csv) | abft | 756 | 610 | 6313 | 0.0215 | 23.733 |
| [original_cnn](data/cnn/original_cnn/held.csv) | local | 756 | 513 | 14458 | 0.0184 | 34.522 |
| [original_cnn](data/cnn/original_cnn/held.csv) | gen | 756 | 458 | 2199 | 0.0165 | 16.376 |
| [original_cnn](data/cnn/original_cnn/held.csv) | hybrid | 756 | 361 | 10344 | 0.0133 | 27.002 |
| [original_cnn](data/cnn/original_cnn/held.csv) | legacy | 756 | 99 | 15281 | 0.00432 | 35.220 |
| [original_cnn](data/cnn/original_cnn/held.csv) | projected | 756 | 5 | 11532 | 0.000597 | 27.327 |
| [original_cnn](data/cnn/original_cnn/held.csv) | task | 756 | 0 | 11496 | 0.000281 | 27.361 |
| [select_cnn](data/cnn/select_cnn/held.csv) | native | 756 | 756 | 0 | 0.0263 | 14.775 |
| [select_cnn](data/cnn/select_cnn/held.csv) | repeat | 756 | 0 | 32768 | 0.000281 | 29.514 |
| [select_cnn](data/cnn/select_cnn/held.csv) | dmr | 756 | 756 | 0 | 0.0263 | 25.210 |
| [select_cnn](data/cnn/select_cnn/held.csv) | abft | 756 | 610 | 6313 | 0.0215 | 23.764 |
| [select_cnn](data/cnn/select_cnn/held.csv) | local | 756 | 513 | 14458 | 0.0184 | 26.513 |
| [select_cnn](data/cnn/select_cnn/held.csv) | gen | 756 | 458 | 2199 | 0.0165 | 16.386 |
| [select_cnn](data/cnn/select_cnn/held.csv) | hybrid | 756 | 361 | 10344 | 0.0133 | 19.084 |
| [select_cnn](data/cnn/select_cnn/held.csv) | legacy | 756 | 99 | 15281 | 0.00432 | 26.946 |
| [select_cnn](data/cnn/select_cnn/held.csv) | projected | 756 | 5 | 11532 | 0.000597 | 19.475 |
| [select_cnn](data/cnn/select_cnn/held.csv) | task | 756 | 0 | 11496 | 0.000281 | 19.471 |

## RQ4　冻结轨道日程

用校准代价和风险选择候选，在留出输入回放每时隙一次。选档依据为代理速率，不能当作实测在轨失效率。节时为相同轮次相对原候选自适应的配对中位数。共享日程只测一次。负数表示变慢。其余预算和强度仅计算预测及留出风险。

| 案例 | 轨迹 | 风险依据 | 动作分配 | 无可行档 | 留出上界越限 | 节时 |
|---|---|---|---|---|---|---|
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | sampex | pooled | hybrid=4320 | 0 | 0 | 10.35% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | sampex | worst_site | hybrid=4320 | 0 | 0 | 11.00% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | alsat1 | pooled | hybrid=4320 | 0 | 0 | 11.55% |
| [matrix24_2mm](data/orbit/matrix24_2mm.csv) | alsat1 | worst_site | hybrid=4320 | 0 | 0 | 12.97% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | sampex | pooled | native=3953 gen=308 abft=59 | 0 | 0 | 8.83% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | sampex | worst_site | native=3940 gen=370 abft=10 | 0 | 0 | 3.25% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | alsat1 | pooled | native=3895 gen=356 abft=69 | 0 | 0 | 3.90% |
| [matrix24_3mm](data/orbit/matrix24_3mm.csv) | alsat1 | worst_site | native=3880 gen=430 abft=10 | 0 | 0 | 5.85% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | sampex | pooled | native=3903 hybrid=417 | 0 | 0 | 8.33% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | sampex | worst_site | native=3888 hybrid=432 | 0 | 0 | 7.92% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | alsat1 | pooled | native=3830 hybrid=490 | 0 | 0 | 9.08% |
| [positive16_2mm](data/orbit/positive16_2mm.csv) | alsat1 | worst_site | native=3810 hybrid=510 | 0 | 0 | 11.83% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | sampex | pooled | native=3909 local=57 gen=354 | 0 | 0 | 9.78% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | sampex | worst_site | native=3888 local=12 gen=420 | 0 | 0 | 9.40% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | alsat1 | pooled | native=3838 local=72 gen=410 | 0 | 0 | 6.41% |
| [positive16_3mm](data/orbit/positive16_3mm.csv) | alsat1 | worst_site | native=3810 local=14 gen=496 | 0 | 0 | 8.19% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | sampex | pooled | native=3952 hybrid=368 | 0 | 0 | 3.95% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | sampex | worst_site | native=3864 hybrid=456 | 0 | 0 | 5.37% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | alsat1 | pooled | native=3892 hybrid=428 | 0 | 0 | 4.42% |
| [signs16_2mm](data/orbit/signs16_2mm.csv) | alsat1 | worst_site | native=3781 hybrid=539 | 0 | 0 | 6.56% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | sampex | pooled | native=3876 local=57 gen=387 | 0 | 0 | 4.21% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | sampex | worst_site | native=3866 local=3 gen=451 | 0 | 0 | 4.33% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | alsat1 | pooled | native=3796 local=75 gen=449 | 0 | 0 | 2.39% |
| [signs16_3mm](data/orbit/signs16_3mm.csv) | alsat1 | worst_site | native=3784 local=1 gen=535 | 0 | 0 | 5.37% |
| [original_cnn](data/orbit/original_cnn.csv) | sampex | pooled | native=4222 gen=58 hybrid=6 task=34 | 0 | 0 | 1.05% |
| [original_cnn](data/orbit/original_cnn.csv) | sampex | worst_site | native=4093 task=227 | 0 | 0 | 0.74% |
| [original_cnn](data/orbit/original_cnn.csv) | alsat1 | pooled | native=4195 gen=60 hybrid=17 task=48 | 0 | 0 | 1.14% |
| [original_cnn](data/orbit/original_cnn.csv) | alsat1 | worst_site | native=4055 task=265 | 0 | 0 | 0.87% |
| [select_cnn](data/orbit/select_cnn.csv) | sampex | pooled | native=4222 gen=58 hybrid=6 projected=34 | 0 | 0 | 1.27% |
| [select_cnn](data/orbit/select_cnn.csv) | sampex | worst_site | native=4093 projected=227 | 0 | 0 | 2.86% |
| [select_cnn](data/orbit/select_cnn.csv) | alsat1 | pooled | native=4195 gen=60 hybrid=17 projected=48 | 0 | 0 | 1.69% |
| [select_cnn](data/orbit/select_cnn.csv) | alsat1 | worst_site | native=4055 projected=265 | 0 | 0 | 3.45% |

