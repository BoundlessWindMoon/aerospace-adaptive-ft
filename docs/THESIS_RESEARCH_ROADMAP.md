# 面向空天计算的自适应容错：论文研究路线

**日期**：2026-12-03  
**状态**：中期后、答辩前的研究路线定稿（讨论稿）  
**用途**：确定硕士论文《面向空天计算的自适应容错框架研究》剩余四个月做什么、不做什么、每条主张靠什么证据站住。  
**答辩**：预计 2027-04。

---

## 0. 摘要

- 论文主张收敛为三个可计算量：**结构**（一个计算能被多便宜地校验）、**载体**（冗余要花多少）、**环境**（当前需要多少可靠）。三者统一在同一个量上：多获得一单位可靠性所需的边际开销 $\mu$。
- 三条主张：**C-A 结构**（不变量分类学 + 抽象解释）、**C-B 环境**（检查器组合/放置 + 非凸供给曲线上的分配）、**C-C 载体**（冗余边际成本模型）。C-A 主、C-B 副主、C-C 支撑。
- 一个必须修正的认知：**stencil 属于可廉价校验的一类**。Cavelan & Ciorba 2019 在 HotSpot3D 上给出 <8% 开销的 ABFT；AABFT PACT'23 已做编译器自动生成。当前把它归为 II-b 是一个待解决的矛盾，也是 C-A 最好的入口。
- 一个必须区分的已有工作：算术强度引导的 ABFT 已在 NN 推理上做过（Kosaian & Rashmi, SC'21）；attention ABFT 已有 FT-Transformer 2025、EEC-ABFT 2024。C-C 与在轨 LLM 方向必须正面引用并说清差异。
- 第一批决定性实验：stencil 矛盾验证、供给曲线凸性/分离定理、held-out 覆盖、谱不变量注入。四件事都能在 4 周内给出“继续/放弃”的判据。

---

## 1. 论文主张：把容错写成三个可计算量

软件容错的代价由三个量决定，三者分别对应一个可判定的问题：

| 轴 | 回答的问题 | 可计算量 | 论文位置 |
|---|---|---|---|
| 结构 | 这个计算能被多便宜地校验？ | 最强可构造校验的代价比 + 不变量类型 | C-A，主贡献 |
| 载体 | 冗余在这个微架构上要花多少？ | 瓶颈资源的边际成本 | C-C，支撑 |
| 环境 | 当前需要多少可靠？ | 可靠性预算下的连续分配与阈值 | C-B，副主 |

统一量：**$\mu$ = 多获得一单位可靠性所需的边际开销**（可靠性预算的影子价格）。结构决定供给曲线的形状，载体决定曲线的价格，环境决定在曲线上取哪一点。控制器把 $\mu$ 拉到所有受保护区域的边际成本相等。

这个框架的价值在于把“我们做了一个包含 26 个开关的框架”换成“我们给出了保护供给的生成、定价与分配”。前者是工程报告，后者是可证伪的研究。

---

## 2. 当前工作在文献中的位置

### 2.1 已被覆盖的机制（不能当贡献）

| 子领域 | 代表工作 | 说明 |
|---|---|---|
| 稠密线代 ABFT | Huang & Abraham 1984；FT-BLAS 2023；V-ABFT 2026 | 行列/加权校验和、随机投影、阈值标定，成熟 |
| stencil ABFT | Cavelan & Ciorba 2019（<8% overhead，HotSpot3D）；AABFT PACT'23；Narmour 博士论文 2024 | 编译器自动生成已有；当前分类与文献冲突 |
| 稀疏 SpMV | DSN 2016《Efficient ABFT for Sparse Matrix Operations》 | 分块校验和 |
| Krylov 迭代 | UAH 论文：按行 2-范数选择性保护 SpMV | 选择性保护 |
| Attention/Transformer | EEC-ABFT 2024；FT-Transformer 2025（Strided ABFT，10.5% overhead） | 已活跃 |
| NN 推理 | Kosaian & Rashmi, SC'21：arithmetic-intensity-guided ABFT，1.09–5.3× 开销下降 | roofline 引导的 ABFT 已做过 |
| 混合精度 | V-ABFT 2026（方差自适应阈值） | 阈值线正热 |
| 分布式 | FT-AllReduce；fail-stop ABFT（Chen & Dongarra） | 已有 |

### 2.2 三个必须修正的认知

**（1）stencil 的分类与文献冲突。**  
当前 `CLASSIFICATION_CRITERIA.md` 把 stencil（jacobi/heat/fdtd/seidel 等）归为 II-b，理由是对 $u_T=M^Tu_0$ 做 Freivalds 必须重跑，$V=C$。Cavelan & Ciorba 2019 对任意 stencil 给出域上不变量的在线/离线 ABFT，在 HotSpot3D 上开销 <8%，能检能纠；AABFT PACT'23 进一步把它做成编译器自动生成。差别在于：当前实验只测了“最终结果用 Freivalds 验”和“值域界校验”，没测“随迭代维持的域不变量”。

行动：实现 Cavelan 域 checksum 或 AABFT 的一个简化版，在 jacobi-2d / heat-3d 上测。若成立，重分类并把覆盖率 headline 上调；若不成立，写出排除它的隐含假设（并行域分解、单错、浮点校验和条件数）。这是 C-A 最优先的 1–2 周实验。

**2026-12-03 首轮结果**：见 `docs/STENCIL_SPECTRAL_RESULT.md`。Dirichlet 模态不变量在 jacobi-2d 上 N=512/K=32 开销 1.056×，阶码翻转 100% 检出，尾数约 50% 检出 / 40% 静默；同批故障下极值原理只检出 8% 阶码、0% 尾数。heat-3d N=64/K=8 开销 1.126×，谱型阶码 96–98%、谱+范围并集 100%，尾数约 50%/静默 44–47%。结论：stencil 从 II-b 移出，进入“谱型/部分覆盖”；尾数静默是求和条件数地板，不是结构不可约。推荐组合 checker = 谱型 + 范围。

**（2）roofline 引导的 ABFT 在 NN 上已有工作。**  
Kosaian & Rashmi（SC'21）按 arithmetic intensity 区分 compute-bound 与 memory-bound 层，选择不同 ABFT scheme，开销降 1.09–5.3×。C-C 若只讲“按 roofline 选 ABFT”，会被判重复。差异必须落在：通用软件冗余（不只 NN）、编译器侧成本模型、跨 ISA 验证、以及 2× 地板作为“瓶颈饱和特例”的定理化。

**（3）attention ABFT 已活跃。**  
FT-Transformer 2025 用 Strided ABFT + tensor checksum 做端到端 attention，10.5% overhead；EEC-ABFT 2024 处理 LLM 训练中的极端错误。在轨 LLM 方向若要做，差异应落在 KV cache、量化 metadata、轨道驱动。

### 2.3 真正的空白

| 空白 | 现状 | 本论文可做 |
|---|---|---|
| 统一的可校验性分析 | FT-BLAS 只 GEMM、AABFT 只 stencil、FT-Transformer 只 attention；没有“给定 IR 选最强不变量”的分析 | C-A 的核心 |
| 检查器的组合与放置 | 文献都是 per-kernel 检查；没有 dataflow 上的放置、共享、省略、跨核误差传播 | C-B 的核心 |
| 不规则/数据相关负载 | sparse 只有 SpMV；graph、MoE routing、dynamic sparse attention 基本空白 | 高风险扩展 |
| 故障模型与理论 | 多错/连片/浮点条件数/对抗故障下，距离与检测界没有统一处理 | 支撑/边界 |
| 分布式/星座 | FT-AllReduce 有；在轨多星、张量并行下的 checksum 语义没人做 | future work |
| 随机/统计算法 | Monte Carlo、SGD、随机 sketching 的 checker 需要统计保证 | future work |
| 受验证的 checker | 没有机器检查的“checker 正确性”证明 | future work |

---

## 3. 三条主张

### C-A 结构：不变量分类学 + 抽象解释（主贡献）

**主张**：可校验性是一个结构性质，可以在一个明确定义的 IR 片段上判定；判定过程对不变量分类学 sound 且相对完备；在未见负载上的覆盖率为 X%，失败样本全部落在预测的边界类。

**为什么新**：理论侧有 program checking / certifying algorithms（Blum & Kannan；Mehlhorn 等），工程侧有逐算法手工 ABFT（FT-BLAS）和逐域自动化（AABFT 只 stencil）。两边没有在编译器里接上：没人做“给定 IR，自动选择最便宜的不变量并生成 checker，同时给出检测界和边界”。AABFT 是 stencil-only；本工作是把线代、stencil、reduction、attention 收进同一个分析。

**证据**：
- 现有 14/30 I 类、48.7% 动态工作量的盲分类，与识别器 48.7% 动态占比互证。
- Cholesky 1.08–1.17×、LU 1.03–1.07×、检出 100%/99.8%。
- stencil 的 Freivalds 否证与 17.8% 界校验，作为“最终结果校验”的边界；Cavelan 的域不变量作为“过程校验”的正例。
- held-out 覆盖：冻结模板，在 OBPMark / ML 核 / 未参与设计的核上测覆盖率与失败归类。

**否证条件**：
- held-out 覆盖率崩塌；
- 失败样本不能用分类学的边界解释；
- 模板被证明是 ad hoc（换一套负载就失效）；
- stencil 矛盾无法用“排除假设”解释。

**产物**：不变量分类学表、LLVM 抽象解释原型（至少覆盖线代 + stencil + reduction）、held-out 覆盖表、边界三类否证。

### C-B 环境：菜单设计与组合/放置（副主）

**主张**：保护的可达集是逐核、由编译器生成的。在当前机制下，多数核的可达集是 2 点（native + 一个全保护点），所以两档就是最优；stencil 类因谱型 checker 出现廉价的中间点（~1.05×，部分覆盖），三档菜单才有价值。菜单设计问题因此变成“哪些核值得为中间点付代价”，不是“连续一定优于离散”。逐核独立分配在链式应用上是否成立，由 3 核链的端到端 SDC 判定；核间独立时最优策略是嵌套阈值，排序与轨道无关（分离定理）。

**为什么新**：可靠性分配/RAP 是成熟运筹学（Govil 1983；Kuo 1987），动态可靠性管理把频率/电压/冗余放进连续优化（Zhu RTAS'06；Pop CODES'07），partial TMR 是覆盖换开销的离散版（Keller & Wirthlin TNS'21）。这些工作都假设**菜单给定且通常凸**。本工作的新对象是菜单的生成与形状：多数机制下是 2 点，少数结构（stencil/谱型）才有中间点；这把“连续 vs 离散”换成“菜单设计 + 组合”。

**证据**：
- 现有 capstone 数据：三轨道 adaptive 1.12/1.00/1.12× vs always-high 1.64×；Pareto 省 48.3–68.5%；自适应净贡献 0–39%；协态 vs 阈值只省 0–0.8%。
- 在线 $\lambda$ 估计违约 3.94–7.18%，解析偏差 ≤0.57pp；$\kappa=3/10$ 不改善。
- **同机制细粒度预算扫描 vs 宽向量全量复制（统一口径）**：在窄通道签名路径下（`selective_signature.csv`），保护比例 `1.0 → 0.7 → 0.5 → 0.3` 时间税仅 `4.48× → 4.37× → 3.92× → 3.44×`（通道组装固定税主导），而 FP64 SDC 漏至 `1.28%–4.56%`；保留自动向量化的全量同构复制（`dmr_generic`）全保护仅需 `1.13×–1.87×`（`jacobi-2d` 同 ISA 实测 `1.725×`），对细粒度部分复制形成跨维度 Pareto 支配。
- **跨层凸包第 3 极点（stencil 谱型）**：编译期自动合成的 Stencil 谱+极值校验在 $N=512$ 下仅 `1.145×`（含可重算快照 `1.168×`，二进制注错 FP64 SDC 降至 `0.00%`），相对同 ISA 全量向量复制 `1.725×` 在 $(o,e)$ 下凸包上生成真实的低开销极点；多出一档需权衡一份函数代码体积预算。
- **2026-12-03 3 核链（jacobi → LU → gemm）**：逐核 SDC 与端到端 SDC 不可加：A1 22/279→0、b 280/280→1、x 272/272→32（掩没因子 10–16×）；LU 后残差检查对 A1/b 故障 0 检出、对 x 故障 272/272。逐核独立分配不成立；检查位置必须匹配故障进入点。详见 `docs/CHAIN3_PROPAGATION_RESULT.md`。
- **2026-12-03 softmax 下游**：同一批 A1 故障，gemm 端到端 SDC 0；softmax/argmax 决策翻转 7/1000（5 例逐核误差 <1%）。下游算子是线性（掩没）还是决策（放大），决定上游保护的端到端价值；逐核 SDC 不能预测临界 SDC。详见 `docs/CHAIN3_SOFTMAX_RESULT.md`。
- **2026-12-03 margin–flip 曲线**：随机扰动下 flip $=\frac12\operatorname{erfc}(m/(2\sigma))$，$\sigma=\varepsilon\|z\|/\sqrt{N}$；10% 翻转在 $m/\delta\approx0.16$，1% 在 $\approx0.29$。直接打 logit 的 exponent flip 约 16–18%，与 margin 无关，主要由“新最大值”机制（15–17%）贡献。上游分散故障用 margin 权重，集中 logit 故障需加 newmax 项。详见 `docs/MARGIN_FLIP_RESULT.md`。
- **2026-12-03 第一级检查**：A1 故障 15 次翻转，谱型+范围命中 13 次，剩余 2 次（大误差）；7 次逐核<1% 的翻转全部拦住；谱型+范围并集 96.5%，开销 8.4%（3 模态）/2.8%（1 模态）。b/x 需各自的入口/输出检查。详见 `docs/CHAIN3_CHECKED_RESULT.md`。
- **2026-12-03 composition-aware 分配**：按 $e_i\cdot w_i$ 排序，gemm 链跳过 $w=0$ 的 jacobi（紧预算省 0.009–0.041 平均开销）；softmax 链省 0.014–0.048。数值差距取决于被掩没核的保护成本；全保护时差距更大。详见 `docs/COMPOSITION_ALLOCATION_RESULT.md`。
- **2026-12-03 归一化下游**：同一 A1 故障，gemm $w=0$、softmax $w=0.14$、归一化 $w=1.69$；归一化把 A1 逐核 54/1000 放大到端到端 91/1000，b/x 压到 0.09–0.11。composition-aware 在归一化链上把 A1 排到 LU 前面：B=0.045 时 O 1.014/真实 E 0.0375 vs 独立 1.048/0.0758。详见 `docs/CHAIN3_NORM_RESULT.md`。
- **2026-12-03 真实星载流水线（ESA OBPMark 与星上 CNN）**：`obpmark_image_prep -> image_proc` 两阶段串联实测显示 Stage 1 局部整数 SDC `50.5%` 经下游 `f_scrub` 宇宙线擦洗与 `2x2` 合并后 `98.4%` 被掩没（$e_1 w_1 = 0.81\%$），Stage 2 局部 `14.0%` 端到端实为 `11.05%`（优先级反转 `13.6×`）；`cnn_conv_gemm` 编译自动合成校验以 `1.055×` 同时清零 `fp64/int/branch` 三类 SDC。详见 `docs/AEROSPACE_PIPELINES_E2E_RESULT.md`。
- **2026-12-03 多核能量账本**：多核并行冗余墙钟 `1.000×` 但能量 `2.162×`；能量感知轨道自适应 + 升级菜单在 LEO/SSO/GEO 三轨道省电 `50.4%–52.8%`。详见 `docs/ENERGY_AND_ROOFLINE_MODEL_RESULT.md`。

**否证条件**：
- 多数核实测存在廉价中间点（则连续化有普遍价值，C-B 回到“非凸分配”）；
- 两档菜单在 3 核链上被证明显著次优；
- 端到端 SDC 与逐核相加差异可忽略（组合/放置不重要）；
- 切换点排序随轨道/预算翻转（分离定理不成立）。

**产物**：每核供给曲线表（点数、中间点来源）、菜单设计规则、3 核链端到端实验、分离定理（或其反例）。

### C-C 载体：冗余边际成本模型（支撑）

**主张**：复制式容错的边际时间成本是瓶颈资源利用率的函数，$\text{tax} \approx \max_r \Delta u_r/(1-u_r)$；同 ISA 的 2× 地板是瓶颈饱和的特例，sub-2× 只出现在访存受限、算术单元空闲的区间；模型可跨核、跨 ISA 预测。

**为什么新（有限）**：roofline 是成熟模型（Williams et al. CACM 2009），把它用于复制式容错的边际成本、并给出“2× 是饱和特例”的表述，目前未见直接工作（需继续查新）。Kosaian SC'21 已在 NN 推理上做算术强度引导的 ABFT，因此 C-C 的差异必须是“通用软件冗余 + 编译器成本模型 + 跨 ISA”，不能是“按 roofline 选 ABFT”。

**证据**：
- **2026-12-03 受控跨存储层次实证（`roofline_cache_dram_sweep.csv`）**：同一 `pb_jacobi2d` 编译二进制（固定 DMR `2.00×` / TMR `3.00×` 向量通道算术），在 L1 驻留（`0.06 MB`，端口饱和）实测 DMR `1.975×` / TMR `3.115×`；扩至 L3/DRAM 受限区（`4–64 MB`）因影子访存命中 L1 热行且算术填空转周期，回落至 DMR `1.012×–1.207×` / TMR `1.345×–1.513×`。
- **2026-12-03 RISC-V（`qemu-riscv64` + `rv64gcv` RVV 1.0）跨平台实证**：10/10 函数编译识别与 x86 逐字一致；QEMU 注错下统一高档清零 FP64/Branch SDC；`VLEN=128` 窄向量下复制膨胀 `1.88×–2.00×`，分层分派压回 `1.00×–1.30×`。详见 `docs/RISCV_CROSS_PLATFORM_RESULT.md`。

**否证条件**：
- 利用率向量解释不了方差（$R^2$ 低、预测误差大于噪声）；
- 跨 ISA 趋势与模型相反；
- “2× 地板”无法在模型内表述为饱和特例。

**产物**：边际成本曲线、模型拟合、2× 地板的定理化表述、x86/RISC-V 两点验证。

---

## 4. 不变量分类学（C-A 的核心）

### 4.1 六类不变量

分类的唯一裁决量是“最强可构造校验的代价与检测保证”，不是“看起来像不像线代”。

| 类 | 不变量 | checker 形式 | 代价 | 检测保证 | 边界 | 代表工作 | 现有数据/缺口 |
|---|---|---|---|---|---|---|---|
| 代数型 | 线性/多线性泛函 | 行列和、加权和、随机投影（Freivalds） | $O(1/N)$ | 错误不在 $\ker h$；随机投影 $\le 1/\|F\|$ | 半环无加法逆元；非线性 | Huang–Abraham；FT-BLAS；V-ABFT | 14/30 分类；gemm/2mm 自动插桩；cholesky/LU 原语 |
| 谱型 | 迭代矩阵的左特征向量/矩 | 标量递推 $s_{t+1}=c s_t$；多个矩 | $O(1)$/步（+边界） | 投影非零且高于求和条件数 | 特征向量不存在/边界源项/条件数 | Cavelan 2019；AABFT 2023 | 未接入当前 pass；stencil 矛盾待解 |
| 守恒型 | 物理守恒量/通量 | 全局和、边界通量、能量 | $O(1)$/步 | 只抓违反守恒的模式 | 非守恒格式；近似误差 | Cavelan 2019；PDE 社区 | 未系统化 |
| 组合型 | 见证/证书 | 路径、树、匹配、前驱 | 概率多项式 | 见证存在性 | 无见证结构；近似 | Williams & Williams STOC'10；Verifying Shortest Paths 2024 | 未做；semiring 边界 |
| 统计型 | 分布/置信区间 | 重采样、置信界、假设检验 | 采样 | 统计功效 | 输出随机；样本量 | Monte Carlo/SGD 文献 | 未做 |
| 结构型 | 运行时稀疏模式/路由 | 模式校验和、top-k 边界、路由指纹 | 模式相关 | 模式错误可分离 | 模式本身出错；动态 | SpMV DSN'16；MoE 文献 | 未做；与 K3 MoE 经验接得上 |

这张表把当前的 I/II/III 作为粗粒度投影：I ≈ 代数型；II-a ≈ 代数型但 $V/C\to1$；II-b 里有一部分是谱型/守恒型（可校验），一部分是半环/非线性（不可廉价校验）；III ≈ 守恒型弱校验。升级成六类，分类从经验规则变成不变量代数，也修正了 stencil 的错分。

### 4.2 编译器分析

抽象解释的四要素：

- **格**：每个值/区域的可用不变量集合，偏序按“检测能力 × 代价”排序；$\bot$ 表示无廉价不变量。
- **transfer function**：线性运算保持代数型；归约产生代数型；stencil 保持谱型/守恒型；非线性降级到守恒型（弱）；半环只能走组合型；不规则只能走结构型（运行时）。
- **组合**：沿 dataflow 复合；代价相加；检测概率取最弱环节（或按独立性相乘）。
- **回退**：分析返回 $\bot$ 时走复制式保护；回退对应分类学的补集。

判定过程对“分类学 × IR 片段”sound 且相对完备：存在该类的 checker 就找得到；不存在就返回 $\bot$。一般程序上“是否存在廉价 checker”是 undecidable（非平凡语义性质，Rice 定理），所以论文的目标是**可判定片段 + 分类学内完备 + 覆盖率实测**，不是“任意 IR 全自动”。

实现路径：在当前 LLVM pass 的 `LoopInfo`/SCEV 识别器上，增加“不变量类型”的标注与 transfer function；用 MLIR Linalg 作为可选抽象层（MLT/MlirSynth/Polly 已做 loop → Linalg lifting），把 checker 挂在 named op 上，减少手写循环模板。

### 4.3 边界（负结果）

负结果从“stencil 不可约”改为以下四条，每条都有代数理由：

- **半环/DP**：$(\min,+)$、$(\max,+)$ 无加法逆元，线性投影不成立；精确验证与 APSP 同难（Williams & Williams STOC'10）。只能走概率见证（抽样三角不等式、前驱见证）。
- **一般非线性**：只有值域/守恒界，检测率受值域紧致性上界约束（现有 17.8% 是单点，需补曲线）。
- **不规则/数据相关**：不变量依赖运行时稀疏模式/路由，静态分析无法合成；需要运行时构造的不变量。
- **对抗/多错**：校验和有距离 $d$，超过 $\lfloor d/2\rfloor$ 的错不可纠；随机故障模型不覆盖对抗故障。

**stencil 从负结果移到正例（谱型/守恒型）。** 这是本次路线最重要的修正。

### 4.4 谱不变量：一个具体的候选新类

对线性迭代 $u_{t+1}=M u_t$，取左特征向量 $\phi$（$M^\top\phi=c\phi$），令 $s_t=\phi^\top u_t$，则

$$s_{t+1}=\phi^\top M u_t=(M^\top\phi)^\top u_t=c\,s_t.$$

每步检查标量递推，代价 $O(1)$（边界项 $O(N)$），而 stencil 本身是 $O(N^2)$（2D）或 $O(N^3)$（3D）。对常系数 stencil，$\phi=\mathbf{1}$ 即左特征向量，$c$ 为模板权重之和。

盲区与量化：

- $\ker\phi$：和为零的故障模式不可见（随机单比特不会落入，多比特/共模会）。
- 求和条件数：全局和的浮点舍入可能吞掉单个尾数位翻转；检测概率是故障分布与条件数的函数。
- 边界：非周期边界的源项需单独处理，否则误报。

实验：2D stencil + 标量递推 + 单比特/多比特注入 + 条件数扫描，画“检测率 vs 额外开销 vs 条件数”曲线。结果无论正负都可用：正，扩展 I 类覆盖；负，得到“全局不变量的检测地板由求和条件决定”的更强负结果。

---

## 5. 检查器的组合与放置（C-B 的核心）

### 5.1 端到端 SDC

逐核 SDC 相加不等于端到端 SDC。链式应用 $f_1\to f_2\to\cdots$ 中，前一个核的错误可能被后一个核掩没或放大。一阶模型：

$$m_{i+1}=a_i m_i+b_i,$$

其中 $m_i$ 是“误差质量”（如输出相对误差期望），$a_i$ 是掩没/放大系数，$b_i$ 是本核注入。端到端 SDC 是 $m_T$ 超过阈值的概率。分配问题从线性背包变成链式非线性分配。

### 5.2 放置、省略、共享

ABFT 文献把 checker 放在 kernel 末尾；真正的问题是 dataflow 上的放置：

- **producer vs consumer**：早检 vs 晚检；晚检可能被下游重新计算掩盖，也可能放大。
- **共享**：上游 checksum 能否被下游复用（$A$ 的行和既验 $AB$ 又验 $ABC$）。
- **省略**：输出未被消费、下游会重算、下游 checker 已覆盖时，可以省略。
- **融合**：checksum 与下一个 kernel 的归约融合，避免额外读写。

这是一个 dataflow 优化问题。DRIFT/ESoftCheck 做的是复制式检查的延迟/删除，不是 ABFT 放置；这条线是空的。

### 5.3 分离定理及其失效条件

在核间独立、线性预算下，每个核的切换点 $\lambda_i^*=\Delta o_i/(\mu\Delta e_i)$，$\mu$ 是全局影子价格。$\mu$ 是公因子，所以**切换点的排序与轨道、预算无关；轨道只决定截断位置**。若成立，编译期可出一张全局优先级表，运行期只调截断。

失效条件：核间共享资源（co-runner）、链式掩没/放大（$a_i$ 依赖上游）、非凸菜单导致随机化、切换成本/迟滞。这些失效本身是 C-B 的研究内容：分离定理成立时给架构依据，不成立时给反例和修正。

### 5.4 实验设计

- 用现成 `capstone_trace_*.csv` 算三套轨道下每核切换点排序，验分离定理（1–2 天，无需新实验）。
- 3 核链（stencil → cholesky → gemm）：逐核独立放 vs 组合放置，测端到端 SDC 与开销（2–3 周）。
- 扫描保护预算得每条 $(o,e)$ 曲线，算凸包与间隙；分时闭合（2 周）。

---

## 6. 供给曲线与分配

### 6.1 定义与区分

**保护供给曲线**：编译期为每个核生成的可达集 $\{(o_i(s),e_i(s))\}$，$s$ 是保护配置（ABFT 强度、复制份数、保护的指令类、校验周期）。它的形状由结构（C-A）和微架构（C-C）决定。

与现有 Pareto 前沿的区别：现有 Pareto 是运行时在固定菜单上扫出来的；供给曲线是编译期生成的可达集。**若论文说不清“菜单从哪来”，这个区分不成立，会被判重命名。**

### 6.2 非凸性与整数间隙

保护的可达集通常非凸：覆盖按指令类跳变，无法买“某一类 37% 的覆盖”。可行集是离散点集，LP 松弛给出凸包下界，离散解与下界的差是整数间隙。

### 6.3 分时闭合

高档跑 $\theta$、低档跑 $1-\theta$，平均 $(o,e)$ 落在两点连线上。故障是泊松、保护按迭代生效，期望残差是时间平均，所以分时合法。实现只需已有的双版本 + duty-cycle 调度器。分时把凸包变成可达集，间隙可闭合。

### 6.4 菜单设计（K 档量化）

档位数 $K$ 是决策变量：每多一档付代码体积、V&V、切换成本。给定每条供给曲线，选 $K$ 个断点使“量化误差 + 档位成本”最小，是一维量化/DP 问题。**“为什么是两档”从此有答案：两档对应 $K=2$ 的量化解，档位数由间隙与档位成本共同决定。**

### 6.5 分离定理

见 5.3。它是把“编译期定序、运行期调截断”从工程约定升级为可证性质的关键。

### 6.6 实验设计

- 凸性检验：固定核，扫保护预算/指令类子集，测 $(o,e)$，检验凸性（1 周）。
- 间隙与分时：算凸包、间隙，分时闭合后的点（1 周）。
- 菜单设计：给定 $K$，DP 求最优断点，画“$K$ vs 间隙 + 成本”（1 周）。
- 分离定理：capstone 三轨道排序（1–2 天）。

**2026-12-03 capstone sanity**：`capstone_menu.csv` 每核只有 2–3 点（native + 一个廉价保护 + 粗粒度），切换点排序由 $e_{\text{native}}$ 决定（lu < covariance < seidel < cholesky < 2mm < gemm/heat < 3mm/jacobi），与轨道无关；这个菜单上的凸性 trivially 成立。结论：capstone 数据只能当 sanity check，C-B 的生死判据必须用多类保护预算扫描 + 3 核链，不能用这个菜单。

**2026-12-03 同机制预算扫描 vs 宽向量全量复制（口径复核）**：
- 窄通道签名路径 `selective_signature.csv` 中 `budget = 1.0 → 0.3` 时间税仅 `4.48× → 3.44×`（通道搬运固定税主导），FP64 SDC 漏至 `4.56%`；保留自动向量化的全量同构复制 `dmr_generic` 全保护仅 `1.13×–1.87×`（`jacobi-2d` 同 ISA 实测 `1.725×`），对细粒度部分复制构成跨维度支配。
- 分时复用仅适用于跨轨道弧段/跨多次独立调用的累积期望失效预算，不在单次算子调用内部切分。
- 只有跨层引入低开销机制（如 Stencil 编译自动合成谱+极值校验：$N=512$ 实测 `1.145×` vs 同 ISA `dmr_generic` `1.725×`）才在 $(o,e)$ 下凸包上长出新极点。

---

## 7. 成本模型（C-C）

把复制看成对微架构资源的二次占用。每条指令类有资源需求向量，native 利用率为 $u_r$；副本的边际时间成本

$$\text{tax}\approx\max_r\frac{\Delta u_r}{1-u_r}.$$

- 瓶颈饱和（$u_r\to1$）：副本串行，$\text{tax}\approx1$（总 2×）。
- 访存受限、算术单元空闲：$\Delta u_{\text{alu}}$ 小，$\text{tax}<1$（实测 1.13–1.4×）。
- wide-DMR 与 in-lane 的差别是 placement 改变了 $\Delta u$；跨 ISA 的差别是 $W$、发射宽度、带宽变了。

**2× 地板定理（模型内）**：若副本执行相同的算术操作且算术资源是瓶颈，$\text{tax}\ge1$；等号在算术资源完全利用时成立。若瓶颈是访存且算术资源有闲置，$\text{tax}$ 可小于 1。这是把“2× 地板”从实验常数变成模型特例。

验证：PMU 利用率向量 + tax 拟合；x86 与 RISC-V（gem5/RVV）两点趋势。若 $R^2$ 低或趋势相反，C-C 降级为描述性一节，不当主张。

---

## 8. 完全没吃的方向（按性价比排）

| 方向 | 为什么是空的 | 价值 | 成本 | 建议 |
|---|---|---|---|---|
| 统一的可校验性分析 | 各条线各做各的域；没有“给定 IR 选最强不变量” | 最高：C-A 的学术核心 | 中 | 做，主贡献 |
| 检查器的组合与放置 | 文献都是 per-kernel；没有 dataflow 放置/共享/省略/端到端 | 高：C-B 的 novel 部分 | 中 | 做，副主 |
| 不规则/数据相关负载 | sparse 只有 SpMV；graph/MoE/dynamic sparsity 基本空白 | 高：真正没人做，接 K3 MoE 经验 | 高 | 有余力做 pilot，否则 future work |
| 故障模型与理论 | 多错/连片/浮点条件数/对抗故障没有统一处理 | 中高：把“SDC=0”变成有条件保证 | 中 | 做一节敏感性，不做新章 |
| 分布式/星座 | FT-AllReduce 有；在轨多星/张量并行 checksum 语义没人做 | 中：长期 | 高 | future work |
| 随机/统计算法 | Monte Carlo/SGD/sketching 的 checker 要统计保证 | 中：蓝海 | 高 | future work |
| 受验证的 checker | 没有机器检查的 checker 正确性证明 | 中：理论味重 | 高 | future work 或小 case study |

**只加前两项。** 其余写进 future work，避免四个半月内摊薄主线。

---

## 9. 不该做的

- **通用 ABFT 判定**：undecidable，且没有成本/覆盖陈述。
- **为突破 2× 造新机制**：要改 ISA 或算术编码，超出硕士论文范围。
- **更多 benchmark**：没有主张支撑的核数增长是负资产。
- **逐域单点 ABFT**：stencil、GEMM、attention、SpMV 都已有人做；再做只是重复。
- **在轨 LLM 当主章**：FT-Transformer/EEC-ABFT 已占 attention；新评测栈 + 新故障模型 + 无束流，四个月做不完。最多一个小 pilot。
- **为连续化而连续化**：Pontryagin/KKT 的完整推导在现有数据上只值 0–0.8%；用 LP 对偶 + 整数间隙 + 菜单设计即可。
- **把 RISC-V 移植当贡献**：只做最小证伪（分类不变、资源轴结论变化）。
- **把统计效度当贡献**：CI、配对检验、fault-model sensitivity 是门槛，不是卖点。

---

## 10. 四个月计划

| 周 | C-A | C-B | C-C | 写作/里程碑 |
|---|---|---|---|---|
| 1–2 | 设计 stencil 矛盾验证；写不变量分类学表 | 用 capstone 数据验分离定理；扫凸性 | 拟合 PMU 模型 | 本报告定稿；claim sheet |
| 3–6 | stencil 域 checksum / AABFT 简化版；held-out 覆盖；谱不变量 | 曲线扫描 + 凸包 + 分时闭合 | 跨 ISA 两点验证 | 第 3 章草稿（分类学 + 分析） |
| 7–10 | 边界三类否证；checker TCB 小节 | 3 核链端到端 SDC；组合/放置 | — | 第 4–5 章草稿 |
| 11–14 | 数据定稿 | 分离定理/间隙定理定稿；菜单设计 | 模型定稿 | 全文整合、三张图 |
| 15–16 | — | — | — | 答辩 |

**里程碑判据**：
- 第 2 周末：stencil 矛盾有结论；分离定理有结论；凸性有结论。任何一个死了，立即调整主张。
- 第 6 周末：held-out 覆盖率出来；供给侧曲线出来。
- 第 10 周末：端到端实验出来；三章草稿齐。
- 第 14 周末：图表定稿；不再加实验。

**三张图 + 一张表**：
1. 可校验性覆盖与边界（含谱型新类、held-out、失败归类）。
2. 供给曲线 + 凸包 + 间隙 + 分时闭合。
3. 成本模型预测 vs 实测（横轴算术强度/利用率，纵轴 FT 税）。
4. 主张 → 证据 → 否证条件表。

---

## 11. 证据矩阵

| 主张 | 关键证据 | 否证条件 | 现有材料 |
|---|---|---|---|
| C-A：分类学 + 相对完备 + held-out | 14/30 盲分类；Cholesky/LU 原语；stencil 矛盾；held-out 覆盖 | 覆盖率崩；失败不能归类；模板 ad hoc | CLASSIFICATION_CRITERIA、freivalds_check、stencil_check |
| C-B：非凸/组合/分离 | 三轨道 capstone；曲线凸性；间隙；端到端 3 核链 | 曲线凸；排序翻转；间隙无意义；端到端≈逐核 | capstone_*、results/opt/* |
| C-C：边际成本模型 | PMU 利用率；31 核 tax；x86/RISC-V | $R^2$ 低；趋势相反 | results/opt/*、PMU 数据 |

统计口径（所有主张共用）：每个 SDC 率给 Wilson 区间；同一注入点做配对比较；逐格 200 次不足，±5% 需约 384 次、±1% 需约 9600 次（SASSIFI 用 1000 次把误差压到 <3%）。落在噪声里的比较不进结论。

---

## 12. 文献锚点

**结果校验理论**
- Blum & Kannan, *Designing Programs That Check Their Work*, JACM 1995.
- Blum, Luby & Rubinfeld, *Self-Testing/Correcting with Applications to Numerical Problems*, STOC 1990.
- Mehlhorn, McConnell, Näher, Schweitzer, *Certifying Algorithms*, Computer Science Review 2011.（认证代价 2–10× 的讨论）
- Goldwasser, Gutfreund, Healy, Kaufman, Rothblum, *A (De)constructive Approach to Program Checking*, STOC 2008.（复杂度与可检查性不对齐）
- Freivalds 1977；Huang & Abraham, IEEE TC 1984.

**ABFT 工程线**
- FT-BLAS, TPDS 2023；V-ABFT 2026（mixed-precision threshold）。
- Cavelan & Ciorba, *ABFT for Parallel Stencil Computations*, 2019（<8% overhead）。
- Narmour, Derrien, Rajopadhye, *AABFT of Stencil Computations*, PACT 2023；Narmour 博士论文 2024（polyhedral reductions）。
- Kosaian & Rashmi, *Arithmetic-Intensity-Guided Fault Tolerance for NN Inference on GPUs*, SC 2021.
- FT-Transformer 2025；EEC-ABFT 2024（attention）。
- DSN 2016《Efficient ABFT for Sparse Matrix Operations》.
- Chen & Dongarra, fail-stop ABFT；FT-AllReduce.

**冗余与成本**
- Elzar, DSN 2016；CONDA, SC 2024；Shoestring ASPLOS 2010；SDCTune CASES 2014；PROFiT TACO 2005.
- Williams, Waterman, Patterson, *Roofline*, CACM 2009.
- Keller & Wirthlin, *Partial TMR*, TNS 2021.

**自适应与可靠性分配**
- CHREC RFT, TRETS 2012；Young & Daly 1974；Reghenzani & Guo, ACM CSUR 2023.
- Govil 1983；Kuo 1987（reliability allocation / Lagrange + integerization）.
- Zhu et al., RTAS 2006；Pop et al., CODES 2007（dynamic reliability management）.

**故障注入与统计**
- SASSIFI, SELSE 2015；NVIDIA two-level SDC model 2020；Leveugle 统计故障注入样本量；Schirmeier DSN 2015（时间×位加权）.

**编译与 IR**
- MLIR Linalg；MLT / MlirSynth / Polly（loop → Linalg lifting）；Alive2（translation validation，future work）.

---

## 13. 口径与术语

- **不变量（invariant）**：计算过程中保持的代数/谱/守恒/组合/统计/结构关系。
- **checker**：只依赖输入与输出（不要求核额外产出见证）的低代价校验过程。
- **交换图（commuting diagram）**：存在 $(h,h',g)$ 使 $h\circ f=g\circ h'$，且 $h$ 在故障模型上可分离。ABFT 的行列和、Freivalds、谱递推都是实例。
- **可校验性（checkability）**：存在满足上述条件且 $C_h+C_g+C_{h'}\ll C_f$ 的 checker。
- **保护供给曲线**：编译期为每个核生成的可达集 $\{(o_i(s),e_i(s))\}$；区别于运行时在固定菜单上扫出的 Pareto 前沿。
- **影子价格 $\mu$**：可靠性预算约束的拉格朗日乘子；多获得一单位可靠性所需的边际开销。
- **整数间隙**：离散菜单最优值与 LP 松弛下界之差。
- **分离定理**：核间独立、线性预算下，切换点的排序与轨道/预算无关，轨道只决定截断位置。
- **held-out 覆盖**：模板/阈值在设计集上冻结后，在未见负载上的分类/合成覆盖率。
- **2× 地板**：同 ISA 下复制式检错在瓶颈资源饱和时的税；模型内是瓶颈饱和的特例。

---

## 14. 与现有文档的关系

**保留（docs 根目录）**：
- 理论与立论：`ACADEMIC_REVIEW.md`、`BOUNDS_AND_CONJECTURES.md`、`CLASSIFICATION_CRITERIA.md`、`KILL_ARGUMENT.md`、`LEVEL_A_PLAN.md`、`OBSERVABILITY_BOUND.md`、`SURVIVAL_CONDITIONS.md`、`STRUCTURE_LAYERS.md`、`THESIS_SCOPE.md`。
- 实验与复现：`EXPERIMENT_PLAN.md`、`EXPERIMENTS_TO_ADD.md`、`EXPERIMENT_SUMMARY.md`、`EXPERIMENT_SYSTEM.md`、`REPRO.md`、`METHOD.md`、`DESIGN.md`。
- 文献与写作：`LITERATURE_SURVEY.md`、`RELATED_WORK.md`、`CN_TOP_THESIS_BENCHMARK_GUIDE.md`、`ACADEMIC_WRITING_SKILLS_consolidated.md`、`WRITING_WORKFLOW.md`、`REVIEWER_ASSESSMENT.md`。

**已彻底清理**：原中期过程稿与历史碎片草稿（旧 `docs/_archive/`）已按工作区规范永久移除，仅保留正式立论、实测结果报告与论文插图。

**本报告取代**：旧中期后续计划；`CLASSIFICATION_CRITERIA.md` 降为 C-A 的早期对照证据（其 I/II/III 分类已被不变量分类学与编译期 6 结构族自动合成取代）。

---

## 15. 全量实证里程碑（2026-12-03 全部闭环）

1. **地基 P4（存活三谓词与 COAST 复现）**：见 `docs/P4_SURVIVAL_VERIFICATION_RESULT.md`，9 条优化管线逐谓词消融 + 第三方 COAST 三模折叠复现（`12->4`）与 `LeafBreak` 修复（`12/12`）+ 通道加权判据 `LaneOps >= ways`。
2. **结构轴 C-A（6 结构族 / 14 负载编译期自动合成）**：见 `docs/ABFT_PASS_EXTENSION_RESULT.md` 与 `docs/STENCIL_SPECTRAL_RESULT.md`，基于递归 SCEV 坐标偏导回代（雅可比上三角回代）统一覆盖矩形/扁平双线性、下三角前缀同态、原位三角算子、4D 批量缩并、1D/2D/3D Stencil 谱同态以及原位 LU/Cholesky/LUDCMP 逆映射事后验算；14/14 二进制注错 FP64 SDC 全 `0.00%`，绑核配对计时下线代/分解族收敛至 `1.001×–1.050×`、Stencil 收敛至 `1.118×–1.239×`。
3. **载体轴 C-C（同二进制 Roofline 坍缩与 RISC-V 跨架构）**：见 `docs/ENERGY_AND_ROOFLINE_MODEL_RESULT.md` 与 `docs/RISCV_CROSS_PLATFORM_RESULT.md`，同二进制跨 L1→L3→DRAM 实测 DMR `1.975× -> 1.012×`、TMR `3.115× -> 1.345×`；RISC-V `qemu-riscv64` 14/14 识别一致、注错清零，`rv64gcv` `VLEN=128` 窄向量分派显著压低指令膨胀。
4. **环境与组合轴 C-B（下凸包极点、OBPMark 优先级反转与多核轨道能量）**：见 `docs/AEROSPACE_PIPELINES_E2E_RESULT.md`、`docs/COMPOSITION_ALLOCATION_RESULT.md` 与 `docs/MARGIN_FLIP_RESULT.md`，ESA `OBPMark v0.3` 实证 `13.6×` 端到端优先级反转，三轨道多核能量感知调度省电 `50.4%–52.8%`。
5. **全套新版论文主图**：已生成于 `docs/figures/thesis/fig1..fig6.[pdf|svg|png]`。

## 16. 实验封板收口（2026-12-03）

**全部编译实现、实验评测与论文核心插图均已封板收口。** 最终权威数据总表、口径纪律与 6 章正文映射见 `docs/THESIS_EXPERIMENT_CLOSE.md`。
