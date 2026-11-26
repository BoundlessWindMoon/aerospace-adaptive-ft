# Deep Research：负载导向容错与"容错合理性"的定义——AI 负载、辐射场景、度量方法论

**Date**: 2026-11-20
**Brief**: 为"按负载定义容错 + 结构×环境双轴"找依据与缝隙。读者：非 AI 容错背景的系统方向研究者。
**方法**: ARIS deep-research 协议，4 个独立视角并行侦察（主流保护方法 / 正确性定义与批判 / 航天辐射场景 / 近似计算与脆弱性度量批判），全部结论基于实际检索，未检索到的明确标注。

## 研究问题

- RQ1：AI/ML 负载的"错误输出"文献里有哪些定义与度量？有没有事实标准？
- RQ2：已有 AI 容错保护按什么标准决定"保护哪里"？保护到什么程度？
- RQ3：辐射/航天场景下 AI 容错做到什么程度？"环境自适应 × AI 专用"的交集是否空白？
- RQ4：度量与脆弱性评估方法论有哪些已知批判（我们做实验必须避开的坑）？

---

## 一、RQ1：AI 负载"错误输出"的定义——没有统一标准，但有准事实标准

**总判断：跨领域无统一标准；CNN/视觉领域存在准事实标准（Santos–Rech 谱系）；LLM 领域完全无标准。**

### 定义的分类（MECE）

| 类 | 代表定义 | 代表文献 | 状态 |
|---|---|---|---|
| 分类翻转族 | SDC-1（top-1 翻转）、SDC-10%/20%（置信度偏移阈值） | Santos, Navaux, Carro, Rech, IEEE TR 2019（被引 282） | **CNN 领域准事实标准**，2024 年新工具（MRFI 等）仍沿用 |
| 任务语义族 | Tolerable SDC（输出变、决策不变）vs Critical SDC（分类翻转/误检漏检/分割类增删） | dos Santos et al., NSREC 2022 / IEEE TNS 2022 | **唯一经束流实验验证的定义族** |
| 用户阈值族 | SDC-Good/Maybe/Bad（用户给质量阈值，凡不越过阈值的错误不需保护） | Approxilyzer, MICRO 2016；Eye of the Beholder, DSN RSDA 2016 | "决策影响"判据的直接先例 |
| 连续谱族 | RA（Resiliency Accuracy）：故障下精度的期望值，把 AVF 从 0/1 推广到 [0,1] | Thales, HPCA 2023 | 证明"出错频率"与"坏到什么程度"不相关 |
| LLM 任务级 | 任务精度/perplexity/F1；生成文本语义质量检查 | FlipGuard EMNLP 2025；Sun et al., SC 2025 | 无标准；SC'25 证明聚合精度会掩盖文本质量退化 |

### 关键批判（设计实验必须吸收）

1. **故障模型**：单 bit-flip 模型的 Critical SDC 率与束流实测差 3.53–8.66 倍（TNS 2022）；注错抽象层不同会使加固技术**排名颠倒**（arXiv:2412.08466, 2024）。
2. **输入分布**：输入选择可使误分类率差 22 倍（Roquet et al., TNS 2026）；程序级 SDC 概率随输入差 1.54–42 倍（vTrident, DSN 2018）；Peppa-X（SC 2022）差一个数量级。
3. **阈值任意性**：精度跌落阈值从 20% 改到 40%，可靠性排名与 FIT 的相关从 −0.90 掉到 −0.53（Thales, HPCA 2023）。
4. **统计功效**：Mahmoud et al.（ISSRE 2021）为得到可靠排序 oracle 做了 8.55 亿次注入；统计 FI 的置信区间方法见 Leveugle et al.（DATE 2009，被引 607）。

**对"容错是否合理"最有依据的定义**（侦察员共识）：**Critical SDC（任务级语义改变）为主定义 + FIT 为报告单位**，理由：经束流验证、不依赖任意数值阈值、可对接 ISO 26262 式预算；打两个补丁——故障模型敏感性声明、输入分布覆盖（含低置信度输入）。

## 二、RQ2：保护"保护哪里"的判据——五类，全部由故障注入驱动

| 判据 | 代表工作 | 开销/效果 |
|---|---|---|
| 逐层/逐组件静态脆弱性画像 | Li et al., SC 2017（源头）；Mahmoud et al., ISSRE 2021 | 90% 错误覆盖仅需 17% 开销（ResNet50 低至 9%） |
| 激活值范围限制（大偏差→小偏差） | Ranger, ASPLOS 2019 / DSN 2021 | 韧性提升 3–50×，开销可忽略，SDC 0–0.27% |
| 校验和偏差幅度（近似 ABFT） | ApproxABFT, arXiv:2302.10469（TVLSI 2025 录用） | 比精确 ABFT 省 43.39%，容忍错误率提高一个数量级 |
| 权重位/参数关键性 | Bit-Flip Attack, ICCV 2019；Terminal Brain Damage, USENIX Sec 2019；RL 位掩码, Sensors 2025 | BFA：13 个位翻转把 ResNet-18 从 69.8% 打到 0.1% |
| 输入依赖的运行时脆弱性（2024 新分支） | Adaptive Soft Error Protection, arXiv:2407.19664 | 比静态选择性保护省 42.12%，容错不降 |

**内在矛盾（可做文章的缝）**：
1. **均值韧性 vs 尾部致命**："DNN 天然容错"（ApproxABFT/Ranger 的前提）与"13 bit 瘫痪"（BFA）并存——按平均脆弱性分配预算的方案都漏尾部，主流很少正面处理。
2. **静态画像被动摇**：脆弱性随输入动态变化（arXiv:2407.19664 自己就是证据），但动态方法的预测器自身成为新故障点，未见文献评估。
3. **模型代际断层**：定量结论几乎全部建立在 AlexNet/ResNet/LeNet 小 CNN 上；LLM/十亿参数级的"保护哪里+开销+残余"完整数字**未检索到**。
4. **度量换则排序换**：mismatch 计数 vs ΔLoss 给出不同保护优先级（Mahmoud ISSRE 2021）——选错度量≈排序失效。

## 三、RQ3：航天/辐射场景——两翼都在，交集空白

### 已有什么

- **辐射对 NN 的影响（地面束流，已成体系）**：FPGA（UltraScale+ DPU：50% SDC 但仅 1.57% 致误分类，Agiakatsikas et al., IEEE TR 2023/24）、嵌入式 GPU（Jetson TX2/Xavier，UFRGS/Rech 组 TNS 2024）、Edge TPU（Coral，DATE 2022；ViT，TVLSI 2024）、VPU（Myriad 2，ESA）。共识：NN 有显著固有掩蔽，但长尾致命错误存在（指令/控制路径、权重存储、CPU 侧 SEU）。
- **在轨 AI 项目**：Φ-Sat-1（首个在轨 DNN，IEEE TGRS 2022）、Φ-Sat-2、HPE Spaceborne-1/2、OPS-SAT。**均未发表系统性在轨 NN 推理错误率统计**——停在"功能跑通+上星前地面表征"。
- **环境自适应容错（非 NN）**：RFT 框架（FPL 2009/TRETS 2012，Pitt/SHREC）——按轨道时变辐射动态切换 TMR/DWC/无冗余，含建模与 FI 验证，面向通用 FPGA 负载。
- **NN 专用自适应（非环境）**：输入/层脆弱性驱动（arXiv:2407.19664）、任务关键性双模式硬件（Safe-NEureka, ISVLSI 2025）、工作负载自适应（WARD, 2026）。
- **问题命名**：2024–2026 正在被明确命名——Safe-NEureka 副题 "On-board Satellite AI Processing"；FPGA-NN-Space survey（arXiv:2504.16173）；On-Orbit Space AI survey（2026，把辐射 SDC 列为 deployment blocker 与开放问题）；DLR ScOSA 混合架构（ASTRA 2025）。

### 交集判断

**"以实测/预报辐射驱动 NN 推理保护档位切换"的同行评审工作：未检索到。** RFT 有环境自适应但无 NN；NN 自适应保护有但触发信号不是辐射；最朴素形态是过 SAA 关载荷（SpIRIT, 2024）。**这个交集是真实空白，且问题本身正在被社区命名（2024–2026），时机窗口与 P4 类似（估计 1–2 年内会有人做）。**

## 四、RQ4：我们实验设计的避坑清单（来自批判文献）

1. 故障模型：报告结论对故障模型的敏感性，不用单一 bit-flip 下结论；
2. 输入分布：覆盖低置信度/困难输入，给跨输入的界而非点估计；
3. 统计功效：报告置信区间（Leveugle 方法），决策类离散指标方差大、需要更多 trials；
4. 内置**随机选择基线**："排序优于随机"必须自证——该领域普遍缺这个对照，做好即是贡献（我们手里恰好有科学计算负载上"random 胜启发式"的独家负结果）；
5. 区分负载结构：脆弱性稀疏时排序收益大（DNN 权重 bit 仅 2.88% 脆弱，BITSHIELD NDSS 2025），均匀时排序无收益——"什么负载结构下排序有超额收益"本身是可研究的问题。

## 五、综合判断（对候选方向 A 的裁决依据）

**"按负载定义容错"是否合理**：合理且是主流——所有保护方法都按负载特征（层/位/输入）决定保护对象；"容错是否合理"的定义有准事实标准（Critical SDC，束流验证），不是没法落地。

**方向 A（在轨 AI 容错 × 环境自适应）的依据链**：
1. 问题真实且正在被命名（2024–2026 三篇综述/议程）；
2. 交集空白确认（环境自适应 × NN 专用，未检索到同行评审工作）；
3. 定义有锚（Critical SDC 谱系 + Approxilyzer 阈值分级）；
4. 我们的框架同构可搬：结构轴 → 层/算子类型（GEMM 族=我们的 I 类、归一化/激活=无结构、决策层=最强保护）；环境轴 → λ(t) 直接驱动；判据 → 决策影响（有 Approxilyzer 先例背书）；
5. 独家资产：λ(t) 自适应控制器（全网唯一环境驱动件）+ "random 胜启发式"的负结果方法论 + 存活条件形式化（DNN 保护同样要过编译器这关）。

**主要风险**：
1. **实验链**：需 DNN 推理负载接入 FI harness（小 CNN 的 C 实现最省事；KissFFT 级别的工作量，比 PolyBench 重）；
2. **方法论负担重**：RQ4 的五条避坑全部适用于我们，统计功效要求比科学计算负载更高（决策指标方差大）；
3. **束流是金牌标准我们做不了**：但 FI-only 工作在该领域大量存在，可接受；需在 Threats to Validity 声明；
4. **代际选择**：做小 CNN（证据可比、 harness 轻）还是 LLM 级（空白更大但实验链重得多）——建议小 CNN 起步，LLM 写进 future work。

## 参考文献（核心，全部经侦察员实际检索确认存在）

Santos et al., IEEE TR 2019 · dos Santos et al., NSREC 2022 / IEEE TNS 2022 / IEEE TC 2023 (DieHardNet) · Approxilyzer, MICRO 2016 · Eye of the Beholder, DSN RSDA 2016 · Thales, HPCA 2023 · Li et al., SC 2017 · Mahmoud et al., ISSRE 2021 · Ranger, ASPLOS 2019/DSN 2021 · ApproxABFT, arXiv:2302.10469 · BFA, ICCV 2019 · Terminal Brain Damage, USENIX Sec 2019 · Adaptive Soft Error Protection, arXiv:2407.19664 · Sun et al., SC 2025 · FlipGuard, EMNLP 2025 · Agiakatsikas et al., IEEE TR 2023/24 · RFT, FPL 2009/TRETS 2012 · Safe-NEureka, ISVLSI 2025/arXiv:2602.04803 · Φ-Sat-1, IEEE TGRS 2022 · FPGA-NN-Space survey, arXiv:2504.16173 · On-Orbit Space AI survey, MDPI Algorithms 2026 · vTrident, DSN 2018 · Peppa-X, SC 2022 · Roquet et al., TNS 2026 · Leveugle et al., DATE 2009 · Rely, OOPSLA 2013 · Chisel, OOPSLA 2014 · ACCEPT, 2015 · Ruospo et al. 综述, arXiv:2305.05750 · Ahmadilivani et al., ACM CSUR 2024
