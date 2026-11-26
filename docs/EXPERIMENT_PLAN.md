# Experiment Plan（claim 驱动，ARIS experiment-plan 格式）

**Problem**: 星载 COTS 处理器软件容错开销过高（传统 TMR ~3×），"什么强度保护哪个核"靠手工规则。
**Method Thesis**: 冗余开销由程序结构（可廉价校验性）× 资源闲置度（roofline 位置）决定且可编译期判定；λ(t) 控制器在该代价场上选档。
**Date**: 2026-11-20
**上游立论**: `docs/ACADEMIC_REVIEW.md`（路线 A：主张一分类学为主，主张二载体/roofline 次之，λ 自适应当应用层）

## Claim Map

| Claim | Why It Matters | Minimum Convincing Evidence | Linked Blocks |
|-------|-----------------|-----------------------------|---------------|
| C1（主导）循环嵌套按校验/计算代价比可分三类且编译期可判定：I 双线性/结合律捷径（Freivalds，代价比→0）、II 迭代线性无捷径（校验=重算→1）、III 一般非线性（界校验，覆盖受值域紧致性上界约束） | 把"实测 X×"升格为"分类+判定条件+负结果"，是唯一带理论贡献的主张 | 三类各 ≥2 核的渐近代价比曲线 + 全集分类覆盖率 + III 类紧致性→检出率定量关系 | B2, B3, B5 |
| C2（支撑）同 ISA 下复制式检错地板 ≈2×，但实际 FT 税由 roofline 位置决定：访存受限区可压到 1.1–1.7×，冗余应调度进闲置维度 | 解释 1.13–1.65× 为什么不是碰巧；对上 Elzar 2×/CONDA 1.58× 的对标故事 | ≥8 核的边际成本曲线（算术强度 vs FT 税）单调可预测 | B1 |
| AC1（反主张，须排除）"开销/覆盖数字是优化级别与 ISA 对齐的产物，不是机制的功劳" | ASP-DAC'26（compiler-induced reliability loss）是当期热点，评审必问 | -O0..-O3 × 配置矩阵下结论排序不变，或有变化但可归因 | B4 |
| AC2（反主张，须排除）"1.13–1.65× 是挑出来的核碰巧" | C2 的生死问题 | 同 B1，全覆盖不挑核 | B1 |
| AC3（反主张，须排除）"三分类是事后归纳，没有预测力" | C1 的生死问题 | 判定条件先冻结成文，再盲分类全集 | B2 |

应用层（λ 自适应 capstone、Pareto、协态、在线负结果）数据已齐，本计划不新增实验；λ̂ 方差解析式是理论作业不是实验。

## Paper Storyline

- **Main paper must prove**: C1 的分类+判定条件+渐近代价比（B2/B3）；C2 的边际成本曲线（B1）；AC1 防御（B4）
- **Appendix can support**: III 类紧致性→检出率曲线（B5）；footprint/检测延迟等标准指标补齐（`docs/EXPERIMENTS_TO_ADD.md` B1/B3）
- **Experiments intentionally cut**: gem5/RISC-V 跨层 FI 验证（EXPERIMENTS_TO_ADD B5）——环境搭建成本高，写进 Threats to Validity + future work；in-lane 路径继续压榨——已归因到机器码地板；噪声 metric 校准——已实测否证

## Experiment Blocks

### Block 1: roofline 边际成本曲线（C2 判据实验，可能否证主张）
- Claim tested: C2 / AC2
- Why: C2 目前是 3 个点（jacobi1d 1.65×、heat3d 1.94×、generic 1.13×）的归纳；没有"算术强度→FT 税"的函数关系，主张二只是现象
- Dataset / task: 自适应菜单全部 9 个 PolyBench FP 核（gemm/2mm/3mm/cholesky/lu/covariance/heat3d/jacobi2d/seidel2d）+ jacobi1d/deriche，不挑核
- Compared systems: native / `-atft-dmr-generic`（同 ISA x86-64-v4 AVX-512 对齐）/ in-lane simd（地板参照）
- Metrics: 决定性 = FT 时间税 vs 算术强度（FLOP/byte，静态估算与 PMU 实测 DRAM 流量两种口径都报，实测为准）；次要 = 指令税
- Setup: taskset pin 单核、≥9 次中位、rel_l2=0 数值校验、复用 `measure_widedmr_ab.py` 的 ISA 对齐流程
- Success criterion: FT 税随算术强度单调上升，memory-bound 端 <2×、compute-bound 端 →2×，Spearman 显著（p<0.05）
- Failure interpretation: 曲线平坦或非单调 → C2 降级为"个别核现象 + 机器码归因"，headline 变弱；退守方案：主张二只写"同 ISA ≈2× 下界 + lane-build 归因"，不写 roofline 规律
- Table / figure target: 主张二主图（scatter + roofline 背景线）
- Priority: MUST-RUN，且排第一（先验证可否证，再投入后续）

### Block 2: PolyBench 全集 I/II/III 分类覆盖率（C1 广度，排除 AC3）
- Claim tested: C1 / AC3
- Why: 分类学要有预测力，必须"判定条件先行、盲分类在后"，不能事后归纳
- Procedure: ① 把三类的判定条件冻结成文（I=输出对输入双线性或存在结合律重排使校验可用随机投影；II=迭代线性算子无结合律捷径；III=其余）；② 对 PolyBench-C 全部 30 核盲分类；③ 对判为 I 类的核实际合成 Freivalds 校验验证
- Metrics: 各类核数与占比、"判不了"比例、I 类判定-合成验证成功率
- Success criterion: ≥60% 核可判定归类；判为 I 类的核合成校验后实测代价比 <0.3
- Failure interpretation: "判不了" >40% → 分类表达力不足；缓解：增设"未知档"走 coarse 兜底（机制现成），把"判不了"本身写成边界结果
- Table / figure target: 主张一主表（核 × 类 × 判定依据 × 实测代价比）
- Priority: MUST-RUN

### Block 3: 三类渐近代价比曲线（C1 深度）
- Claim tested: C1
- Why: 现在只有单点（Cholesky N256 1.17×/N512 1.08×），"代价比→0"是渐近论断，需要曲线
- Dataset: I 类 gemm/cholesky/lu（N=128..1024，Freivalds 校验，工具 `freivalds_check.c` 已有）；II 类 heat3d/jacobi2d/seidel2d（校验=重算，预期平线 ≈1）；III 类 covariance/deriche（界校验，预期 ≈0.02）
- Metrics: 校验/计算时间比 vs N；III 类另报检出率
- Success criterion: I 类比价随 N 单调下降；II 类 ≈1 平线；III 类 ≈0.02 平线
- Failure interpretation: I 类不下降 → 常数项主导，论断从"→0"修正为"→常数 c(N 无关)"；这也是可写的诚实结果
- Table / figure target: 主张一主图（三条渐近线）
- Priority: MUST-RUN

### Block 4: 编译优化级别 × 保护强度矩阵（AC1 防御，对标 ASP-DAC'26）
- Claim tested: AC1
- Why: 评审会问"你的数字是不是 -O3 的产物"；且我们踩过"两段式只到 xmm"和"clang -O1 钉死 SSE2"两个坑，正好把坑写成实验
- Setup: -O0/-O1/-O2/-O3 × {native, dmr-generic, in-lane, exact-tmr} × 主矩阵子集（gemm/heat3d/jacobi2d/seidel2d/cholesky），同 ISA 对齐，SDC 走 FI 主路径 200 trials
- Metrics: 时间税、SDC 率，按 -O 级别分层
- Success criterion: 开销排序与 SDC=0 结论跨 -O 级别不变；若有变化，变化可归因到向量化宽度（接既有 B1 向量化实验）
- Failure interpretation: 排序翻转 → 主结论限定 -O3 并写进 Scope
- Table / figure target: 防御性附录表 + 正文一句话
- Priority: MUST-RUN（与 EXPERIMENTS_TO_ADD B2 合并执行）

### Block 5: III 类界紧致性 → 检出率曲线
- Claim tested: C1（III 类覆盖上界）
- Why: 17.8% 现在是孤立数字；变成"紧致性参数→检出率"曲线才支持"覆盖受值域紧致性约束"的论断
- Setup: stencil 族 + 合成算子，扫扩散系数/时间步控制值域紧致度，注入阶码翻转测检出率
- Success criterion: 单调关系
- Failure interpretation: 无单调关系 → III 类论断弱化为"覆盖依赖值域先验质量"
- Table / figure target: 附录
- Priority: NICE-TO-HAVE

## Run Order and Milestones

| Milestone | Goal | Runs | Decision Gate | Cost | Risk |
|-----------|------|------|---------------|------|------|
| M0 sanity | B1 算术强度口径核验 + 2 核试点（jacobi1d memory-bound / gemm compute-bound） | R001-R002 | 两点落在预测序上（jacobi1d < gemm 的 FT 税）→ 继续；否则先修口径 | 半天 | 算术强度静态口径失真 → 以 PMU 实测 DRAM bytes 为准 |
| M1 | B1 全量 11 核 | R003-R013 | 曲线单调可预测 → C2 成立；非单调 → C2 降级，停线评估 | 1 天 | 个别核 baseline ISA 未对齐（已知坑）→ 逐核核数 zmm 确认 |
| M2 | B2 判定条件冻结 + 盲分类 30 核 | R014 | 判不了 ≤40% → 继续；>40% → 加未知档表述 | 1 天 | 判定条件写不严谨 → 先内部过一遍再冻结 |
| M3 | B3 三类渐近曲线 | R015-R017 | I 类下降即成立；不降则改"→常数 c"表述 | 1-2 天 | Freivalds 常数项在小 N 主导 → N 起点取 128 |
| M4 | B4 -O 矩阵 | R018-R021 | 排序不变 → 防御成立 | 1 天 | 与冻结基线口径冲突 → 新结果独立文件，不动 results/opt 冻结数据 |
| M5 | B5（appendix） | R022 | — | 1 天 | 合成算子的紧致性参数物理解释性弱 → 配合 stencil 实测 |

总 turnaround 约 1 周，全 CPU 本地，无 GPU 依赖。

## Compute and Data Budget
- 算力：208 核开发机单核 pin 测量，每次 FI 实验分钟级；无 GPU
- 数据：无外部数据；轨道剖面已有（rq9_orbit_*）
- 最大瓶颈：M3 的 N 扫描 × 多核组合（可用多核并行跑不同配置）

## Risks and Mitigations
- 风险：B1 否证 C2（曲线无规律）→ 缓解：退守方案已写（只保留下界+归因），且 B1 排第一，否证成本低
- 风险：混合核（deriche 含递归滤波串行成分）硬归类 → 单独标注"混合"，不勉强
- 风险：B4 触碰冻结基线 → 新文件、新目录，冻结数据只读
- 风险：判定条件（B2）被评审挑战主观性 → 每条判定给出 IR 层可检查的结构特征（归约模式/迭代依赖环/值域先验来源）

## Final Checklist
- [x] Main paper tables are covered（B1 图、B2 表、B3 图、B4 表）
- [x] Novelty is isolated（AC2/AC3 各有专门 block）
- [x] Simplicity is defended（分类+路由 vs 噪声 metric/Optuna 的否证已有数据，写入正文）
- [x] Frontier contribution is justified or explicitly not claimed（非 ML 论文，N/A；外部 SOTA 只文字对标 CONDA/Elzar/PROTEGO，不复现）
- [x] Nice-to-have runs are separated from must-run runs（B5 及 EXPERIMENTS_TO_ADD 防御项进 appendix）
