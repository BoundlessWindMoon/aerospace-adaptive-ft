# 逐图 subagent 任务分配（PER_FIGURE_ASSIGNMENTS）

每张图一个专属 subagent。统一输入：`FIGURE_PLAYBOOK.md`（方法论+审美+内容）、
`paper_plot_style.py`（风格系统）、本表的参考图位置、数据路径、QA 闭环。
subagent 必须先用 Read 打开参考 PDF 对应页、研究其布局与标注，再按我们的数据重绘到同等水准。
参考 PDF 均在 `docs/figure_refs/`。

| 图 | 参考图（PDF · 页 · 图号） | 学什么 | 数据（不得改动） |
|---|---|---|---|
| fig1_2 开销-向量化散点 | ir_selective_dup_sc19.pdf · p.6 · Fig.5（保护权衡曲线的小倍数与轴处理） | 直接标注端点、对数轴刻度选择、参考线用法 | kernel_overhead_vs_vec_*.csv（exact-tmr 子集，Spearman 0.72） |
| fig1_3 λ(t) 时序 | chrec_rft_fpl09.pdf · p.5 · Fig.3 | ISS 单周期 λ(t)：对数纵轴、SAA 峰与极区峰的直接指认标注、口径声明写法 | rq9_orbit_timeseries.csv（λ 按 atft_core 公式） |
| fig1_4 真假保护三柱 | ithica_2605.15638.pdf · p.8 · Fig.3 | 分组/堆叠柱的柱顶分解标注（"49 (45+1+3)"式）、对照组配色 | fake_protection_counts.csv（72/73/145） |
| fig2_1 定位散点 | 无直接参考（按 PLAYBOOK 散点规则 + design-theory §3） | 目标区椭圆、点直接标名、稀疏刻度 | 自制点位（第2章口径） |
| fig3_1 方法总览 | chrec_rft_trets12.pdf · ~A:7 · Fig.1 + ~A:9 · Fig.3 | 顶层"静态区+控制面+N 槽位"的分层画法；数据流箭头只标产物名 | 手绘（模块名对齐 3.1/3.2/3.3） |
| fig3_2 判定流程 | chrec_rft_trets12.pdf · ~A:9 · Fig.3 | 管线流程的正交走线与输入从下方汇入 | 手绘（流程对齐 3.1 正文） |
| fig4_1 框架四层 | chrec_rft_trets12.pdf · ~A:7–8 · Fig.1+Fig.2 | 总览→放大贡献模块的两级画法；独立盒子标边界 | 手绘（模块名对齐 4.1 正文） |
| fig4_2 校验开销-N | abft_hpc_overhead_0806.3121.pdf · p.5–6 · Fig.6 | 下降曲线：相对基线 % 口径、模型线+实测点双编码、caption 交叉引用 | freivalds_overhead_vs_n.csv（两口径区分） |
| fig4_3 下降阶梯 | ithica_2605.15638.pdf · p.10 · Fig.5（参数扫描多面板+最右平均面板） | 阶段式降序的呈现与同族色递进 | 冻结值 6.54/4.4/1.65（1.13× 旁注） |
| fig4_4 归因堆叠 | flash_abft_2507.16676.pdf · p.4 · Fig.4 | **堆叠柱内单独高亮保护逻辑分段**；caption 内嵌工艺/配置口径 | instr_mix_exact_tmr.csv |
| fig4_5 双轴档位 | chrec_rft_fpl09.pdf · p.5 Fig.4 + p.6 Fig.6；chrec_rft_trets12.pdf · ~A:16 · Fig.9 | 静态 vs 自适应的时序张口；双 y 轴不同量纲各标单位；切换时刻竖虚线（TRETS Fig.4） | capstone_trace_geo_flare_serial.csv |
| fig4_6 Pareto | ir_selective_dup_sc19.pdf · p.6 · Fig.5 | x=保护比 y=覆盖的权衡曲线形态；双口径同图叠加；读数直接标在曲线上 | capstone_pareto.csv + capstone_continuous.csv |
| fig4_7 逃逸率两柱 | ithica_2605.15638.pdf · p.8 · Fig.3 | "双方/仅我方/仅对方"三分对照的呈现；柱顶分解标注 | coarse_rmt mc_voter（100%/0%） |

## 每个 subagent 的固定任务单

1. 读 FIGURE_PLAYBOOK.md 与 paper_plot_style.py；
2. Read 参考 PDF 指定页，写下参考图的 3 个可迁移特征（布局/标注/口径声明）；
3. 重写 gen_*.py（数据、数字、口径一律不改）；
4. 渲染 → Read PNG 按 PLAYBOOK 的 QA 清单自检 → 迭代至全过；
5. 返回：参考图迁移了哪几点 + 自检结论 + 未解决问题。
