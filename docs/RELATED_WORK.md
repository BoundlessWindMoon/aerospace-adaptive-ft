# 相关工作与参考文献（中期报告用）

**用途**：第 2 章各节的引用落点 + 文末参考文献列表。每条给：引用条目（GB/T 7714 格式）、对我们工作的启发、它的不足（=我们的空间）。
**合规**：共 38 条，其中 2021–2026 年文献 13 条（34%，满足"近 5 年 ≥1/3"）。
**纪律**（来自 LITERATURE_SURVEY 与 citation-audit）：标【待核实】的条目提交前逐条核对；其余条目均来自项目调研档案或本次检索确认，但**全部条目提交前过一遍 DOI/页码**。

---

## A. 指令级软件冗余（→ 2.1 节）

[1] Oh N, Shirvani P, McCluskey E J. Error detection by duplicated instructions in super-scalar processors[J]. IEEE Transactions on Reliability, 2002, 51(1): 63-75.
启发：复制+校验的开山，我们 DMR 族的直系源头。不足：全量复制 2×+，不区分计算结构。

[2] Reis G, Chang J, Vachharajani N, Rangan R, August D I. SWIFT: software implemented fault tolerance[C]//Proceedings of CGO. 2005: 243-254.
启发：最常被引的软件容错 baseline，我们的对比基线之一。不足：指令数 +200%，静态全量保护。

[3] Chang J, Reis G, August D I. Automatic instruction-level software-only recovery[C]//Proceedings of DSN. 2006: 83-92.
启发：SWIFT-R/TRUMP——"1 精确+1 非同构副本（AN 码）"的先例，答辩若被问"非同构副本"用它回应。不足：AN 码不支持浮点（其作者自认），我们的 FP 场景正好在其覆盖外。

[4] Reis G, Chang J, Vachharajani N, Rangan R, August D I, Mukherjee S S. Software-controlled fault tolerance[J]. ACM TACO, 2005, 2(4): 366-396.
启发：PROFiT——"多版本代码+按区域选保护等级"的历史源头，我们的多档位菜单相对它的增量=环境驱动选档+验算档。不足：档位选择是静态/离线的。

[5] Didehban A, Shrivastava A. nZDC: a technique to enable duplication with comparison[J]. ACM TACO, 2016.
启发：进程级冗余在不需要细粒度时更省——支撑我们"粗粒度整核复制"档的定位。不足：只给 DMR 检错，无纠错与分层。

[6] Bohman M, James B, Wirthlin M J, Quinn H, Goeders J. Microcontroller compiler-assisted software fault tolerance[J]. IEEE Transactions on Nuclear Science, 2019.
启发：COAST——空天领域编译器容错权威对标，五指标口径（体积/RAM/时间/MWTF/覆盖）借作我们的 B1 指标集；已 clone 作自举规则交叉验证对象。不足：保护 pass 排在优化之后（顺序规避），无存活判定。

[7] Wang J, (et al.). Elzar: triple modular redundancy using Intel AVX[C]//Proceedings of DSN. 2016.【待核实完整作者列表】
启发：向量 lane 内做 TMR 的先驱，"要 AVX-512 广播/掩码才到 2×"的结论与我们实测一致。不足：依赖特定 ISA 能力；in-lane 布局的组装税未解。

[8] CONDA[C]//Proceedings of SC, 2024.【待核实完整题名与作者】
启发：ISA 扩展到 1.58× 的当前 SOTA，我们对标的参照点。不足：要改指令集硬件；无开源。

[9] Baroffio D, Brandolese C, Fornaciari W, et al. Enhanced compiler technology for software-based hardware fault tolerance[J]. ACM TACO, 2024.
启发：ASPIS——最新 LLVM 容错 pass 集合，PoliMi 组的核心资产。不足：见 [28]，其自身后续被证明受优化器侵蚀。

[10] Corigliano E, Baroffio D, Lopez T A, Reghenzani F, Fornaciari W. Hardening on-board software: a low-overhead compiler-based approach[C]//Proceedings of EDHPC. 2025.
启发：REDDI——选择性 SIHFT 首次上真实星载软件，证明"空天+编译期保护"是当前热点。不足：递归保护标注靠开发者，无自动判定。

[10a] Rahman M H, Li G. Deploying lightweight input-aware selective instruction duplication in HPC applications[C]//Proceedings of SC. 2025: 1099-1112.
启发：PROTEGO——选择性保护的当前 SOTA，按运行时输入调保护，且不需要昂贵的预注入画像。不足：自适应信号来自输入，不考虑环境（辐射）维度。

## B. 算法级容错与结果验算（→ 2.2 节）

[11] Huang K H, Abraham J A. Algorithm-based fault tolerance for matrix operations[J]. IEEE Transactions on Computers, 1984, 33(6): 518-528.
启发：ABFT 开山，"用算法性质做便宜验算"的源头。不足：逐算法手工设计。

[12] Freivalds R. Probabilistic machines can use less running time[C]//Proceedings of IFIP Congress. 1977: 839-842.
启发：随机抽查验算法（Freivalds）的原始出处，我们统一验算原语的理论根。

[13] Blum M, Kannan S. Designing programs that check their work[J]. Journal of the ACM, 1995, 42(1): 269-291.
启发："验算可以严格地比计算便宜"的理论源头——我们三分类判据的理论侧支柱。

[14] McConnell R M, Mehlhorn K, Näher S, Schweitzer P. Certifying algorithms[J]. Computer Science Review, 2011, 5(2): 119-161.
启发：认证算法系统化，明确记载"有些问题的认证代价是计算的 2–10 倍"——直接支撑我们"迭代类无便宜验算"的负结果。不足：纯理论，不涉及编译器自动判定。

[15] Chen Z. Online-ABFT: an online algorithm based fault tolerance scheme for soft error detection in iterative methods[C]//Proceedings of PPoPP. 2013: 167-176.
启发：迭代求解器的在线验算代表，是我们"迭代类"边界讨论的对标。不足：依赖特定求解器的残差性质，仍是逐算法。

[16] Wu P, Ding C, Chen L, et al. Towards practical algorithm based fault tolerance in dense linear algebra[C]//Proceedings of HPDC. 2016: 31-42.
启发：ABFT 在稠密线代的工程化标杆（FT-BLAS 一脉）。不足：限定矩阵分解族。

[17] Xue X, Liu C, Min F, et al. ApproxABFT: approximate algorithm-based fault tolerance for neural network processing[J]. IEEE Transactions on VLSI Systems, 2025.
启发：把 ABFT 阈值从零容忍放宽为近似检测——与我们 δ 容忍区间标定同思路。不足：面向神经网络，逐 GEMM 调参。

## C. 环境自适应与空间辐射模型（→ 2.3 节）

[18] Young J W. A first order approximation to the optimum checkpoint interval[J]. Communications of the ACM, 1974, 17(9): 530-531.
启发：韧性参数化的源头（检查点间隔的一阶解）。不足：管检查点，不管保护档位。

[19] Daly J T. A higher order estimate of the optimum checkpoint interval for restart dumps[J]. Future Generation Computer Systems, 2006, 22(3): 303-312.
启发：Young/Daly 范式——我们把同一参数化思想从"检查点间隔"推广到"防护档位"。

[20] Jacobs A, Cieslewski G, George A D, Gordon-Ross A, Lam H. Reconfigurable fault tolerance: a framework for environmentally adaptive fault mitigation in space[J]. ACM Transactions on Reconfigurable Technology and Systems, 2012（会议版 FPL 2009）.
启发：环境自适应容错先驱——按轨道辐射在 FPGA 上动态切 TMR 档位，ISS 轨道 performability 提升 2.3×。不足：硬件重配置层；无最优性分析；不针对软件/编译层。

[21] Reghenzani F, Guo Z. Software fault tolerance in real-time systems: identifying the future research questions[J]. ACM Computing Surveys, 2023.
启发：把"实时性×故障联合分析"列为开放问题——我们自适应支的立论锚点。

[22] Barth J L, Dyer C S, Stassinopoulos E G. Space, atmospheric, and terrestrial radiation environments[J]. IEEE Transactions on Nuclear Science, 2003.
启发：空间辐射环境模型的权威综述，λ(t) 建模的背景依据。

[23] Bentoutou Y. A real time EDAC system for applications onboard earth observation small satellites[J]. IEEE Transactions on Nuclear Science, 2012.【待核实年份/卷期】
启发：Alsat-1 实测 upset 率——我们 SSO 轨迹的锚定数据。

## D. 保护机制可信与编译×可靠性（→ 2.4 节）

[24] Reinhardt S K, Mukherjee S S. Transient fault detection via simultaneous multithreading[C]//Proceedings of ISCA. 2000.
启发：Sphere of Replication（复制范围）标准术语的原始出处——自举章的词汇锚点。

[25] Hoffmann M, (et al.). CoRed【待核实完整条目】.
启发：可信计算基极小化——把表决器/复制器排除出可信基，我们自检投票器的理论位。

[26] Mukherjee S S, Weaver C, Emer J, Reinhardt S K, Austin T. A systematic methodology to compute the architectural vulnerability factors for a high-performance microprocessor[C]//Proceedings of MICRO. 2003.
启发：AVF 方法论——"哪些位出错会导致输出错"的分析范式，我们故障分类的理论背景。

[27] Reghenzani F, (et al.). -O3 优化级别与 MEBF 关系实测[C]//Proceedings of RADECS, 2022.【待核实完整题名】
启发：优化级别本身改变可靠性——2.4 节"编译×可靠性"的实验先驱。

[28] Baroffio D, Geier J, Reghenzani F, Schlichtmann U, Fornaciari W. Quantifying compiler-induced reliability loss in software-implemented hardware fault tolerance[C]//Proceedings of ASP-DAC. 2026: 575-582.
启发：枚举 101 个编译 pass 归因出 3 个有害 pass，SDC 最多升 48×——"假保护"被领域实锤。不足：防御=直接删掉 3 个 pass（牺牲优化），无结构性防御与存活判定。

[29] Wang T, Thunig R, Schirmeier H. The compiler stole my fault tolerance[C]//Proceedings of EDCC. 2026: 4-5.
启发：明确立题"没有 idiomatic 方法标注故意的冗余"——我们自举支要回答的问题。不足：2 页立题文，只有示例没有解法。

[29a] Baroffio D, Lopez T A, Reghenzani F, Fornaciari W. Laser and radiation testing of compiler-based protection for multi-bit upsets[C]//Proceedings of ICCD. 2025: 499-506.
启发：编译期保护开始接受真实束流验证——该领域"验证保真度"趋势的标志，我们 Threats to Validity 章的参照。不足：物理验证路线，与我们的判定/防御问题正交。

## E. 评测方法学与平台（→ 4.1 节）

[30] Leveugle R, Calvez A, Maistri P, Vanhauwaert P. Statistical fault injection: quantified error and confidence[C]//Proceedings of DATE. 2009.
启发：统计故障注入的样本量-置信区间方法（被引 600+），我们注入量预算的依据。

[31] Sangchoolie B, Pattabiraman K, Karlsson J. One bit is (not) enough: an empirical study of the impact of single and multiple bit-flip errors[C]//Proceedings of DSN. 2017.
启发：单比特模型的效度边界——我们做多比特/连片注入的依据。

[32] Hari S K S, Tsai T, Stephenson M, Keckler S W, Emer J. SASSIFI: an architecture-level fault injection tool for GPU application resilience evaluation[C]//Proceedings of ISPASS. 2017.
启发：架构级注入工具口径，我们裁判层注入语义的参照。

[33] Palazzi L, Li G, Fang B, Pattabiraman K. Improving the accuracy of IR-level fault injection[J]. IEEE Transactions on Dependable and Secure Computing, 2022.【待核实年份/卷期】
启发：IR 级注入的效度边界（SDC 与汇编级一致、crash 类有偏）——我们效度声明的引用位。

[34] ESA/Barcelona Supercomputing Center. OBPMark: on-board processing benchmarks[EB/OL].（持续更新）
启发：唯一现成的空天领域基准集，我们负载库的真实星载算法核来源。

[35] RISC-V International. RAS error-record register interface (RERI) v1.0[S]. 2024.
启发：ECC 事件的标准读取接口——下一步 RISC-V 平台监控的口径依据。

[36] Sun T, (et al.). Demystifying the resilience of large language model inference: an end-to-end perspective[C]//Proceedings of SC. 2025.【待核实完整作者列表】
启发：LLM 推理韧性的端到端实测——证明聚合精度会掩盖生成质量退化，reasoning 任务更脆弱；6.2 展望（在轨大模型容错）的直接先例。

---

## 各节引用落点速查

- 2.1：引用 [1]-[10]；缺口句落在 [1][2][7][8] 的高开销/要硬件 + [6][9] 默认优化器不捣乱
- 2.2：引用 [11]-[17]；缺口句落在 [11][15][16] 的逐算法手工 vs [12][13][14] 的理论已备
- 2.3：引用 [18]-[23]；缺口句落在 [18][19] 管检查点不管档位、[20] 在 FPGA 层
- 2.4：引用 [24]-[29]；缺口句落在 [28] 只删 pass、[29] 只立题
- 4.1 平台：引用 [30]-[35]
- 6.2 展望（在轨大模型容错）：引用 [36]
- 国内工作（"国内外"章名）：[10]（之江实验室星载智能计算机/三体星座背景，另在 1.1 引）；国内星载容错以硬件加固工程为主、公开论文较少，可在 2.1 补一句并引用 [10]
