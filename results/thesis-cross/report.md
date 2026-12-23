# 自适应容错联合实验 · cross

配置指纹 \`fac1e5affe7190bb7a66b50ef8532c7a3466752e8696a3adabcc34165889e682\`。逻辑核 0，预热 2 轮，实测 15 轮。

[冻结配置](resolved.json) · [运行环境与输入来源](provenance.json) · [阶段状态](status.json) · [文件清单](manifest.json)

## 共同事件下的区域保护

每个案例每档使用 32,768 次校准和相同数量的留出注错。统计校正覆盖 288 个上界，置信水平 95.0%。要在零失效时支持条件风险上界 0.001，单项至少需要 8,655 次。风险仅对对应输入和单故障模型成立。时间为无注错版本的实际整链调用，未叠加故障时的恢复成本。分类链为固定权重 FP64 一致性任务。

| 案例 | 策略 | 直接交付错误 | 最终错误 | 复算 | 条件风险上界 | 中位 μs |
|---|---|---|---|---|---|---|
| [uniform_e2_3mm](data/matrix/uniform_e2_3mm/held.csv) | native | 5926 | 5926 | 0 | 0.189 | 6.413 |
| [uniform_e2_3mm](data/matrix/uniform_e2_3mm/held.csv) | repeat | 5926 | 0 | 32768 | 0.000264 | 11.736 |
| [uniform_e2_3mm](data/matrix/uniform_e2_3mm/held.csv) | gen | 5926 | 0 | 5926 | 0.000264 | 6.865 |
| [uniform_e2_3mm](data/matrix/uniform_e2_3mm/held.csv) | hybrid | 5926 | 0 | 5926 | 0.000264 | 8.462 |
| [uniform_e3_3mm](data/matrix/uniform_e3_3mm/held.csv) | native | 8224 | 8224 | 0 | 0.26 | 5.831 |
| [uniform_e3_3mm](data/matrix/uniform_e3_3mm/held.csv) | repeat | 8224 | 0 | 32768 | 0.000264 | 11.869 |
| [uniform_e3_3mm](data/matrix/uniform_e3_3mm/held.csv) | gen | 8224 | 0 | 8224 | 0.000264 | 6.877 |
| [uniform_e3_3mm](data/matrix/uniform_e3_3mm/held.csv) | hybrid | 8224 | 0 | 8224 | 0.000264 | 8.350 |
| [uniform_e4_3mm](data/matrix/uniform_e4_3mm/held.csv) | native | 9922 | 9922 | 0 | 0.312 | 5.801 |
| [uniform_e4_3mm](data/matrix/uniform_e4_3mm/held.csv) | repeat | 9922 | 0 | 32768 | 0.000264 | 12.330 |
| [uniform_e4_3mm](data/matrix/uniform_e4_3mm/held.csv) | gen | 9922 | 0 | 9922 | 0.000264 | 6.901 |
| [uniform_e4_3mm](data/matrix/uniform_e4_3mm/held.csv) | hybrid | 9922 | 0 | 9922 | 0.000264 | 8.440 |
| [positive_e2_3mm](data/matrix/positive_e2_3mm/held.csv) | native | 6217 | 6217 | 0 | 0.198 | 5.793 |
| [positive_e2_3mm](data/matrix/positive_e2_3mm/held.csv) | repeat | 6217 | 0 | 32768 | 0.000264 | 12.070 |
| [positive_e2_3mm](data/matrix/positive_e2_3mm/held.csv) | gen | 6217 | 0 | 6217 | 0.000264 | 6.819 |
| [positive_e2_3mm](data/matrix/positive_e2_3mm/held.csv) | hybrid | 6217 | 0 | 6217 | 0.000264 | 8.343 |
| [positive_e3_3mm](data/matrix/positive_e3_3mm/held.csv) | native | 7988 | 7988 | 0 | 0.252 | 5.785 |
| [positive_e3_3mm](data/matrix/positive_e3_3mm/held.csv) | repeat | 7988 | 0 | 32768 | 0.000264 | 11.822 |
| [positive_e3_3mm](data/matrix/positive_e3_3mm/held.csv) | gen | 7988 | 0 | 7988 | 0.000264 | 6.869 |
| [positive_e3_3mm](data/matrix/positive_e3_3mm/held.csv) | hybrid | 7988 | 0 | 7988 | 0.000264 | 8.577 |
| [positive_e4_3mm](data/matrix/positive_e4_3mm/held.csv) | native | 9796 | 9796 | 0 | 0.308 | 6.060 |
| [positive_e4_3mm](data/matrix/positive_e4_3mm/held.csv) | repeat | 9796 | 0 | 32768 | 0.000264 | 12.166 |
| [positive_e4_3mm](data/matrix/positive_e4_3mm/held.csv) | gen | 9796 | 0 | 9796 | 0.000264 | 7.117 |
| [positive_e4_3mm](data/matrix/positive_e4_3mm/held.csv) | hybrid | 9796 | 0 | 9796 | 0.000264 | 8.371 |
| [alternating_e2_3mm](data/matrix/alternating_e2_3mm/held.csv) | native | 6001 | 6001 | 0 | 0.191 | 5.784 |
| [alternating_e2_3mm](data/matrix/alternating_e2_3mm/held.csv) | repeat | 6001 | 0 | 32768 | 0.000264 | 11.639 |
| [alternating_e2_3mm](data/matrix/alternating_e2_3mm/held.csv) | gen | 6001 | 0 | 6011 | 0.000264 | 7.084 |
| [alternating_e2_3mm](data/matrix/alternating_e2_3mm/held.csv) | hybrid | 6001 | 0 | 6011 | 0.000264 | 8.383 |
| [alternating_e3_3mm](data/matrix/alternating_e3_3mm/held.csv) | native | 8163 | 8163 | 0 | 0.258 | 5.815 |
| [alternating_e3_3mm](data/matrix/alternating_e3_3mm/held.csv) | repeat | 8163 | 0 | 32768 | 0.000264 | 12.277 |
| [alternating_e3_3mm](data/matrix/alternating_e3_3mm/held.csv) | gen | 8163 | 0 | 8236 | 0.000264 | 7.186 |
| [alternating_e3_3mm](data/matrix/alternating_e3_3mm/held.csv) | hybrid | 8163 | 0 | 8236 | 0.000264 | 8.611 |
| [alternating_e4_3mm](data/matrix/alternating_e4_3mm/held.csv) | native | 9934 | 9934 | 0 | 0.312 | 5.894 |
| [alternating_e4_3mm](data/matrix/alternating_e4_3mm/held.csv) | repeat | 9934 | 0 | 32768 | 0.000264 | 11.831 |
| [alternating_e4_3mm](data/matrix/alternating_e4_3mm/held.csv) | gen | 9934 | 0 | 19260 | 0.000264 | 9.584 |
| [alternating_e4_3mm](data/matrix/alternating_e4_3mm/held.csv) | hybrid | 9934 | 0 | 19260 | 0.000264 | 10.993 |

