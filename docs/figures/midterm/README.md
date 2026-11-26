# 中期报告图（docs/figures/midterm/）

每张图：`gen_<名>.py` → `fig<编号>_<名>.pdf`（矢量）+ `.png`（预览）。重跑全部：
`cd docs/figures/midterm && for s in gen_*.py; do python3 $s; done`
风格统一在 `paper_plot_style.py`（**Noto Sans CJK SC** Regular+Bold，存于 `fonts/`，2026-11-23 起替代文泉驿；
9pt、无图内标题、矢量 PDF Type42 子集嵌入）。
示意图（3.1/3.2/4.1）为手写 SVG（`svg_schematic.py` 场景框架，同源双发 SVG+PNG/PDF 预览），
审计：`python3 <nature-figure>/scripts/audit_svg_schematic.py <svg> --min-pt 6 --max-pt 10 --max-width-mm 160`。

**图内文字纪律（2026-11-23 定）**：图内只留正文术语、系列名与读数；口径/协议/拟合参数/实验规格/
文件名一律进 caption（下表"caption 首句"列已按此配好）。**画布定档**：通栏 5.9in（15cm，
fig1.4/4.4/4.5 与全部手写 SVG 示意图）；中小数据图 4.2–5.2in 按现状（插入时只放大不缩小，
不触字号下限）。

## 图清单（编号对齐 MIDTERM_FIGURE_PLAN.md）

| 图 | 脚本 | 数据源 | caption 首句（建议） |
|---|---|---|---|
| 图1.2 | gen_fig1_2_overhead_vs_vectorization.py | kernel_overhead_vs_vec_a4_t200_matrix_solid.csv（exact-tmr 子集） | 同一保护策略在不同计算内核上的实测开销相差超过 10 倍，且与可向量化程度正相关（Spearman 0.72，n=9）。开销比 = 指令级三模周期 / 无防护周期 |
| 图1.3 | gen_fig1_3_leo_lambda_timeseries.py | results/rq9_orbit_timeseries.csv（λ 按 atft_core 连续剖面重算；下图 N(t)=∫λdt 同数据梯形积分） | 近地轨道故障率呈平静期与南大西洋异常区过境期的陡峭周期切换（约 200 倍），累积暴露集中于过境窗口（单次过境净增约 1.9 次） |
| 图1.4 | gen_fig1_4_fake_vs_true_protection.py | **build/fpd_{native,fake_folded,true_laundered}.s 实物汇编摘录**（脚本缺文件时自动调 clang-15 编译 fake_protection_demo.c；计数同 fake_protection_counts.csv） | 源码-汇编三栏对照：无防折叠构造的影链与无保护二进制的机器码几乎相同（73≈72），空内联汇编屏障使双链存活（145=72+73）。口径：clang-15 -O3 -fno-vectorize，24 次 a*x[i]+b 迭代完全展开，各列摘录前 9/9/13 条 |
| 图2.1 | gen_fig2_1_positioning.py | 自制（第2章正文口径） | 四条研究线在"开销×外部依赖"平面上留出软件层、低开销、自动判定交汇的空位 |
| 图3.1 | gen_fig3_1_overview.py（**手写 SVG**，svg_schematic.py） | 手绘（模块名对齐 3.1/3.2/3.3；①–④ 为主路径步骤码） | 本课题以"先判定结构、再按类分派保护、最后按辐射日程选档"的框架回答开销与可靠的权衡；虚线表示支撑关系 |
| 图3.2 | gen_fig3_2_judgement_flow.py（**手写 SVG**） | 手绘（流程对齐 3.1 正文） | 可校验性判定以"校验阶数严格低于计算阶数"为裁决量，判定失败时给出可归类的拒绝原因 |
| 图4.1 | gen_fig4_1_framework.py（**手写 SVG**） | 手绘（模块名对齐 4.1 正文；实线=数据流/虚线=调用/点线=被测二进制） | 保护生成与效果评测由两套互不引用的系统承担，从结构上避免自证偏差；校验例程的调用方与 SPRT 的出线为简化未画出 |
| 图4.2 | gen_fig4_2_verify_overhead_vs_n.py | freivalds_overhead_vs_n.csv（gemm=插桩管线周期口径；Cholesky/LU=独立程序墙钟口径，空心标记区分）；线=逐系列最小二乘拟合 1+c/N，不外推 | 校验开销随问题规模增大而下降且符合 1+c/N 缩放（gemm/LU R²≥0.99；Cholesky 大 N 偏平 R²=0.82，为墙钟口径噪声底） |
| 图4.3 | gen_fig4_3_descent_ladder.py | 冻结实测值（4.4 节正文） | jacobi-1d 的保护开销经签名批量化与宽向量布局两级改造从 6.54 倍降至 1.65 倍；通用化后 29 个函数几何平均 1.13 倍（不同口径） |
| 图4.4 | gen_fig4_4_instr_mix_attribution.py | **instr_mix_exact_tmr_bybench.csv**（measure_instr_mix.py 逐函数粒度，未截断差值，合计恰等于聚合口径 11,353） | 指令级冗余新增的机器码指令中表决与比较仅占 1.4%：逐内核分解显示开销集中在冗余计算及其数据搬运，且该结构逐内核成立（占比中位 1.5%，最大 11.8% 出现在新增仅 17 条的 gemm）；2 个新增不足 10 条的微小内核不计入分布 |
| 图4.5 | gen_fig4_5_geo_dual_axis.py | capstone_trace_geo_flare_serial.csv；右侧放大面板=降档窗口（同数据，非新实验） | 保护档位随 GEO 辐射日程自动切换：静默期低档（1.0 倍），耀斑平台期升至高档（1.64 倍），降档为分级下调（见放大面板） |
| 图4.6 | gen_fig4_6_pareto.py | capstone_pareto.csv + capstone_continuous.csv（工作点）；x 轴域收紧至 2.05，TMR 3.17× 以"轴域外"标注指示 | 在实验覆盖的可靠性预算区间上，自适应选档相对两个静态基线均为 Pareto 占优 |
| 图4.7 | gen_fig4_7_voter_escape.py | coarse_rmt.c mc_voter 实测 | 向表决逻辑注入单元素翻转故障时（N=128，2000 trials），普通多数决 100% 静默放行错误结果，自检表决将逃逸率降至 0%，注入故障全部转为失效停止 |

## 口径备忘（画图/引用前必读）

- 图1.2 的 3.0×/32.5× 端点是**周期比**，14.69× 是**指令比**几何平均（pmu_a4_t200_matrix_solid.csv）；
  冻结 JSON 的 inst_ratio=12.83× 为另一聚合口径，正文引用时三者不可混用。
- 图1.2 报告正文原写"相关系数 0.82"在 canonical 数据上复算为 0.66–0.72（9 核，exact-tmr）；
  0.82 的原始出处待查（疑为探索期归档数据），**正文数字需修订或给出来源**。
- 图1.4 的计数为复现实验值（72/73/145），与早期微核记录的 24=24 同机理不同常数；正文若引 24=24 需注明出处为早期记录，或改用本次复现值。
- 图4.2 的 gemm（管线周期 1.08×@256）与 freivalds_check.c 独立程序（墙钟 1.04×@256）是两种口径，图例已区分；Cholesky/LU 数据未过注入主管线，不与插桩结果并列比较（4.3 节正文同口径）。
- 图4.3 的 6.54/4.4/1.65 是 jacobi-1d 单核链，1.13× 是 29 函数几何平均，已在图上以旁注区分。
- 图4.5 中 1.64× 是耀斑时段档位开销，与正文"全程高档 1.64× 全程平均"同值不同含义，caption 需写清。
- 图1.2 曾评估叠加其他策略系列：simd_tmr 与向量化程度**不相关**（Spearman 0.20，exact-tmr 0.72、
  opt_base 0.68），叠加会稀释"开销随向量化程度上升"的主张，决定不加（2026-11-23）。
- 图4.3 的 29 函数逐函数开销未落盘（measure_dmr_generic.py 只打印未存 CSV）；如需分布面板须重跑该脚本。
- 图4.7 的 mc_voter 只有单配置聚合（N=128，2000 trials）；分层（注入点类别/N 扫描）需补实验。
- 图4.4 逐函数差值**不截断**（允许负值，编译器布局噪声），保证逐函数之和恰等于聚合 11,353；
  展示层只画 top15（均正）+ 全量合计行，分布层剔新增 <10 条的微小内核（2 个，已声明）。
- 图4.6 的 x 轴域为 [0.95, 2.05]：TMR 3.17× 不在轴域内，图内以"轴域外 →"文字指示（不画假线）；正文/caption 引用时注意。
- 工具坑（2026-11-23 实锤）：matplotlib `annotate` 的 `xy` 在轴域外时默认 `annotation_clip=None` 会把**文本一并裁掉**——轴域外标注须显式 `annotation_clip=False` 或改用 `ax.text`。
