# 学术写作增强 · 可操作内容汇编（自包含版）

> 本文件把两个本地 skill 库（Supervisor-Skills、academic-research-skills，简称 ARS）与自建 concision skill 中"学术写作增强"相关的**可操作内容**，按写作阶段重新组织，去掉工具链/CI/文件路径等脚手架，供直接复制到网页端大模型使用。

## 如何使用本文件

1. 这是一份"随查随用"的操作手册，不是教程：每节都是清单、表格、阈值或模板句式，直接照着做。
2. 写作前先过 §1 证据纪律 与 §2 结构骨架；动笔时用 §3 引言修辞 与 §4 交付纪律；润色时用 §5 语体措辞 与 §6 去AI味+精简；收尾用 §7 摘要 与 §8 审稿自检。
3. 凡遇"两套同功能内容"（引言六段式 vs CARS；Supervisor 审稿 vs ARS 审稿），均并列保留并注明来源与适用，自行按论文类型择一。
4. 中文为主，英文术语与英文 wordlist 保留原文（去 AI 味、精简的词表靠原文匹配才有效）。
5. 核心红线：**模型记忆不是来源**；claim 强度不得超过证据强度；交付文本零占位标记。

## 目录

- [§1 证据纪律 Evidence Discipline](#1-证据纪律-evidence-discipline)
- [§2 结构与逻辑骨架](#2-结构与逻辑骨架)
- [§3 引言修辞（两套并列）](#3-引言修辞两套并列)
- [§4 成稿与交付纪律](#4-成稿与交付纪律)
- [§5 语体与措辞](#5-语体与措辞)
- [§6 去 AI 味 + 精简（统一清单）](#6-去-ai-味--精简统一清单)
- [§7 摘要](#7-摘要)
- [§8 审稿与自检](#8-审稿与自检)

---

# §1 证据纪律 Evidence Discipline

> 来源：Supervisor-Skills `evidence-discipline`（paper-writer / intro-drafter 共用的权威副本）。这是所有起草动作的前置纪律：动笔写任何含引用、实验、事实判断的句子前，先搞清楚你手里到底握有什么证据。

## 1.1 合法来源与证据分级（L0–L4）

生成文本里每个事实性 claim 只有三种合法出处：用户提供的材料、本会话检索并核实过的内容、无争议的领域常识。**模型记忆永远不是来源。**

| Level | 来源 | 可支撑 | 不可支撑 |
|---|---|---|---|
| **L1 全文/数据** | 用户给了完整论文、数据、图、日志 | 任何 claim | 无 |
| **L2 摘要** | 用户给了摘要，或检索返回摘要 | 研究方向、头条发现 | 具体数字、方法步骤、实现细节 |
| **L3 元数据** | 检索返回标题、作者、年份、venue | "X et al. (Year) 处理了 Y" | 方法细节、性能数字、局限分析 |
| **L0 领域常识** | 从业者无需引用即接受的事实，须满足 (a) 删掉该句不削弱论证 且 (b) 不含具体数字、名称、量化比较 | 背景性框架陈述 | 任何含数字、名称、比较的 claim |
| **L4 模型记忆** | 任何你只是"记得知道"的东西 | **什么都不能** | **一切** |

L0 判定法：如果你要犹豫某陈述算不算常识，那它就不是——去检索一个来源。

证据级别封顶 claim 强度：L1 支撑一切；L2 只支撑方向性概述；L3 只支撑 citation-level 陈述；L4 什么都不支撑。

## 1.2 证据地图 Evidence Map

整篇论文任务要产出一张 Evidence Map 并作为工作文件保留；单节/单段则在心里跑同样的盘点，但任何将带引用的段落必须在起草前确认来源。

```markdown
| ID | Source | Level | Supports | Cannot support | Planned use | Risk |
|---|---|---|---|---|---|---|
| E1 | user: results table | L1 | method detail, exact numbers | none | Results, Discussion | none |
| E2 | retrieval: Author (2023), metadata | L3 | "addressed X using Y" | method steps, numbers | Related Work | metadata-only |
| E3 | user: abstract fragment | L2 | direction of findings | specific numbers | Introduction | no numbers |
```

填写规则：每个来源一行、注明 level；**"cannot support" 列必填**（作用是把来源边界摆在眼前）；L3 行带 `metadata-only` 风险标记；L4 永不入表（它不是证据）。

## 1.3 Provenance 思维（写作时规则）

这是核心反捏造机制，**在生成文字之前**运行，而非事后。起草每段前，先在内部定好这段要 claim 什么、每个 claim 由哪个来源（用户输入 / 检索结果 / L0 常识）支撑。没来源的 claim 在规划阶段就被排除，而不是写下来再贴标签。

直接写干净的 prose，不在文中嵌任何 provenance 标记、编辑括注或待确认注释。同上下文自审无法可靠事后抓出捏造；防线是这个写前检查 + 独立的引用核验 pass。

## 1.4 禁占位标记：唯一解决路径

交付的 prose 永不含任何括号占位符：没有 "citation needed"、"to be verified"、"to be specified by authors"、"to be confirmed" 及任何变体。占位符不是安全阀，是没干完的活。

claim 缺来源时，解决路径固定、无廉价出口：
1. 用会话的文献检索能力搜一个真来源。
2. 找到：把真引用织进去。
3. 换 2–3 个关键词变体仍找不到：改写句子使其不再需要该 claim，或删掉该句。

确实需要作者确认的事项，用 prose 之后 2–3 行平白话说明，绝不写进正文。

## 1.5 捏造红旗五大家族（除非用户提供，否则一律禁写）

| 家族 | 例子 | 规则 |
|---|---|---|
| 应用场景 | "光伏电站"、"自动驾驶" | 只用用户点名的场景 |
| 机制与因果故事 | "因为谱混叠所以奏效" | 只用用户描述过的机制 |
| 量级与规模词 | "数百个类别"、"十倍差距"、"少于十个像素" | 只用用户给的量级 |
| 流程与实现细节 | 量表题目数、知情同意流程、软件版本、束斑大小、日期、缺失率 | 只写用户陈述的；否则省略 |
| 标识符 | 判例引用、法条号、标准号、arXiv ID | 只用用户提供或检索确认的标识符 |

通式：**用户没提供的具体细节一律不写。省略永远比貌似合理的编造安全。**

## 1.6 实验证据门（Experimental gates）

当 prose 涉及实验结果、Discussion、贡献 claim 时，逐门检查：

| 门 | 检查 | 不通过时 |
|---|---|---|
| D0 数据边界 | 数据源/样本/划分是否明确？ | 描述实验计划，不写结果 |
| D1 指标定义 | 指标与计算是否定义？ | 解释指标目的，不下有效性结论 |
| D2 对比 | baseline 与 ablation 是否明确？ | 把贡献降格为设计动机 |
| D3 结果出处 | 数字来自用户确认的真实 run？ | Draft 模式：hedge 措辞（"preliminary results suggest"）；Final 模式：不做有效性 claim |
| D4 污染 | 规划数字与真实数字是否分开？ | 规划数据留在标注为 planning data 的表里，绝不作为结果写进 prose |
| D5 结论边界 | 结论是否限定在被测条件内？ | 删除或限定该泛化 |

## 1.7 贡献到证据的追溯

交付整篇论文前，追溯每条贡献 claim：

```markdown
| Contribution | Method section | Experiment / figure | Evidence status |
|---|---|---|---|
| C1: propose framework X | 3.1 | Table 2 ablation | L1 confirmed |
| C2: mechanism Y | 3.2 | none | unsupported: downgrade |
```

无实验追溯的贡献：Draft 模式记为 pending validation（记在 ledger，不在 prose 里标注）；Final 模式降格或移入 Future Work。

## 1.8 真实 vs 计划结果，Draft vs Final 模式

- 用户说结果真实完整：写 "we observe"、"results show"。
- 用户说结果是预期/计划/不确定：写 "the authors report"、"preliminary results suggest"，绝不当作 findings 呈现；不加括注。
- **Draft 模式（默认）**：表格里允许结构性占位（标准表骨架 value 单元格填 `--`），但 prose 中的事实 claim 遵守以上全部规则。
- **Final 模式（用户说 submission-ready / camera-ready）**：不允许任何 pending 项；任何未解决项阻断 "ready" 声明。

## 1.9 起草时的停手信号（Red flags while writing）

> 来源：paper-writer SKILL Phase 4.5。出现下列念头即停。

| 念头 | 正确动作 |
|---|---|
| "我记得这个量表有 10 道题" | 停。不确定。省掉题数 |
| "我记得这篇用了 meta-analysis" | 停。没见全文。只到 citation level："X et al. (Year) studied Y" |
| "我记得这个判例的引用号" | 停。差一位就是错。省掉标识符 |
| "这材料的电导率大概是……" | 停。没有用户给的数字就不做跨材料比较 |
| "背景该提一下该领域的发展" | 停。超出 L0 的背景 claim 需要 L1–L3 来源。搜；搜不到就不写 |
| "读者期待这里有知情同意细节" | 停。没提供就省略 |
| "表格填满看起来更专业" | 停。单元格填 `--` 比编一个值安全 100 倍 |
| "这个 Discussion 应该更充实" | 停。用证据而非编造的机制去充实。短而准胜过长而空 |
| "这方法可用于太阳能电站/自动驾驶……" | 停。用户没点名这种场景 |
| "它因为谱分解/梯度耦合而奏效……" | 停。用户没描述这种机制 |

---

# §2 结构与逻辑骨架

> 来源：Supervisor-Skills `tech-paper-template`（thinking template + 四项一致性检查）、ARS `paper_structure_patterns`（6 种论文结构）。动笔前先把逻辑骨架搭好。

## 2.1 论文类型定位（Technique vs New Problem/Setting）

先判定论文类型，它决定引言重心落在哪。按顺序问，第一个 yes 定类型：
1. 论文是否定义了一个社区尚未研究的问题或设定？是 → **New Problem/Setting**。
2. 主贡献是否为已有 benchmark 上的新方法？是 → **Technique**。
3. 主贡献是否为一个新 benchmark？是 → 走 benchmark 模板（本文不覆盖）。
4. 既是新方法又是问题重构？见混合情形。

- **Technique Paper**：核心贡献是解决已定义问题的新方法/机制。Key Idea 承载叙事主线；Our Goal 只是一句过渡桥。信号：问题已确立（有命名 benchmark、前作众多）；reviewer 会拿同问题上最强方法比；实验聚焦"我方法打败 baseline"。
- **New Problem/Setting Paper**：核心贡献是定义一个社区尚未研究的问题，或已知问题里的新设定。Goal/Problem Formulation 本身就是贡献；Key Idea 退居支撑"为何该定义合理可行"。信号：相邻问题有前作但无此具体 framing；实验目的是刻画新问题而非刷已有榜单；引言含一段 load-bearing 的 "Our Goal / Research Question"。
- **混合情形**：挑论文交付得最好的那个贡献当主线；次贡献放第 6 段但不在第 3 段争叙事空间；不要同时框成两者（引言会失焦）；若两贡献真等强，考虑拆成两篇或写期刊版。混合线索：作者自己拿不准哪个 framing 更强——哪个在预投讨论中更能激起 reviewer 兴奋就选哪个，两者都等强则拆。

误定位是常见引言失败：New Problem 当 Technique 写会低估贡献；Technique 当 New Problem 写会过度宣称。

## 2.2 Thinking Template：逐格内容契约

填七格，每格 1–4 句即可填满；若某格硬要扩张，要么论文野心过大，要么作者对该格尚无清晰认识。

| 格 | 内容契约 | 强填 | 弱填（需修） |
|---|---|---|---|
| Research background | 一段。点名场景、为何现实重要、引 3–5 篇近期代表作 | 具体场景 + 真实利害（某用户/部署系统/会变的决策）+ 2–3 篇点名近作，约 60–100 词 | 泛化动机、"深度学习已革命……"开头、无点名前作 |
| Limitations 1–3 | 至多三条。每条是前作的具体缺口，框成"前作 X 不处理 Y" | 每条点名具体能力、每条对应后面一个 challenge 或设计决策；两条亦可，别凑数 | "现有工作不足"、四条以上、与任何 challenge 无关联 |
| Key Idea / Our Goal | 一句。Technique 填核心机制；New Problem 填目标/问题表述 | reviewer 能引用的一句、具体到可反推方法草图、无营销词 | "我们提出一个新方法"、多句压缩全文、只重述研究问题不给答案 |
| Challenges 1–3 | 至多三条。每条是阻止 naive 扩展前作解决问题的具体障碍 | 每条扎根于实现 Key Idea / 实现 Goal、每条指出机制级难点、每条一对一映射到一个方法模块 | "问题很难"、challenge 预告了自己的解法、三条以上 |
| Methodology topic sentence + modules | 一句点名框架/系统 + 每模块一子格，每模块对应一个 challenge | topic 句 25 词内点名框架并暗示总机制、每模块有名有一句摘要、与 challenge 一一对应 | topic 句是套话"我们提出一个新颖框架"、模块无名、模块数超 challenge 数且无解释 |
| Contributions | 3 或 4 条，每条映射到一个 section | 每条具体可引、每条映射到 section、覆盖主机制+主结果+（问题 framing 或系统设计） | "大量实验"、"全面分析"、四条以上、无 section 映射 |

检测规则示例：limitation 不映射到 challenge → 要么是噪声要么缺 challenge；Key Idea 跨两句 → 作者未committed 单一 framing，强制选择；module 数 ≠ challenge 数 → 必有一方错。

## 2.3 四项自洽性检查（每条失败都是 CRITICAL）

1. **Limitations → Key Idea**：Key Idea/Goal 是否回应了所述 Limitations？否则要么 Limitations 错要么 Key Idea 失准。失败例：Limitation "前作无法 scale 到大 schema"，Key Idea "引入 CoT prompting 做 schema linking"——Key Idea 只管准确率不管 scale。修：给 Key Idea 加 scale 机制，或把 limitation 换成"准确率低"。
2. **Key Idea → Challenges**：各 challenge 是否自然源于实现 Key Idea？否则是从别处抄来或为凑模块而发明。失败例：Key Idea "推理时用 MCTS 搜索生成 SQL"，Challenge "标注数据昂贵"——MCTS 推理搜索无需标注，二者无关。修：丢掉标注 challenge，只留 MCTS 衍生的（reward 设计、搜索深度权衡）。
3. **Challenges → Methodology**：每模块是否对应一个 challenge？每 challenge 是否有模块？孤儿模块（解决未被 motivate 的问题）、孤儿 challenge（抱怨却不解决）、无解释的一对多映射都要修。
4. **Methodology → Contributions**：每模块是否在贡献里被认领？每贡献是否有模块/实验交付？贡献无交付是最危险的链断，reviewer 会在评审里引用。失败例：Contribution 3 "收敛性理论分析"，但论文无理论子节——加理论模块或删 C3。

常见链断：发明的 challenges（Check 2 失败）、孤儿模块（Check 3 失败）、不映射模块的空泛贡献（Check 4 失败）、Key Idea drift（模板里的 Key Idea 与方法实际发展的不同）、Limitation-Contribution 短路（贡献不回应任何 limitation，论文解决的与它 motivate 的是两个问题）。

## 2.4 ARS 六种论文结构模型

> 来源：ARS `paper_structure_patterns`。按论文性质选结构，并给出字数配比参考。

| 若你的论文…… | 用结构 | 典型字数 |
|---|---|---|
| 有原始数据采集 | IMRaD | 5,000–8,000 |
| 综合已有文献 | Thematic Literature Review | 6,000–10,000 |
| 发展/批判一个理论 | Theoretical Analysis | 5,000–8,000 |
| 深入分析具体案例 | Case Study | 4,000–7,000 |
| 给政策建议 | Policy Brief | 2,000–4,000 |
| 会议投稿 | Conference Paper | 2,000–5,000 |

**Pattern 1 IMRaD**（科学/社科/教育/医学）：Title→Abstract+Keywords→Introduction(Context/Problem/Gap/Purpose&RQ/Significance)→Literature Review(Theoretical Framework/Themes/Conceptual Framework)→Methodology(Design/Sample/Data Collection/Instruments/Analysis/Validity/Ethics)→Results(按 RQ 对齐 findings)→Discussion(Summary/Interpretation vs Lit/Theoretical&Practical Implications/Limitations/Future)→Conclusion→References→Appendices。配比(6000词)：Intro 15%/LitRev 25%/Method 15%/Results 20%/Discussion 20%/Conclusion 5%。

**Pattern 2 Literature Review**：Intro(Topic&Rationale/Scope/Review Methodology/Organization)→Theme1–3(各含 sub-themes + summary)→Cross-Cutting Synthesis(Convergent/Divergent/Methodological)→Gaps&Future(Identified Gaps/Proposed Agenda)→Conclusion。配比(8000)：Intro 10%/每 Theme 20%/Synthesis 15%/Gaps 10%/Conclusion 5%。

**Pattern 3 Theoretical Analysis**：Intro(Theoretical Problem/Why Matters/Contribution)→Background(Origins/Key Concepts/Current State)→Critical Analysis(Strengths/Limitations/Competing Perspectives/Empirical Support)→Proposed Extension(New Dimensions/Conceptual Model/Propositions)→Applications&Implications→Conclusion。配比(6000)：Intro 12%/Background 20%/Critical Analysis 28%/Extension 20%/Applications 15%/Conclusion 5%。

**Pattern 4 Case Study**：Intro(Background/Case Selection Justification/RQ)→Literature Context→Case Description(Context/Actors/Timeline/Data Sources)→Analysis(Framework/Themes)→Discussion(Cross-Theme Synthesis/vs Lit/Theoretical Insights/Transferability 而非 generalizability)→Lessons&Recommendations→Conclusion。配比(5000)：Intro 12%/Lit 15%/Case 20%/Analysis 25%/Discussion 18%/Rec 7%/Conclusion 3%。

**Pattern 5 Policy Brief**：Executive Summary(200–300词+3–5条建议 bullet)→Background(Problem/Context/Why Now)→Evidence Base(Key Findings/International Comparisons)→Policy Options Analysis(各 Option 的 Pros/Cons/Cost/Feasibility)→Recommendations(Recommended Option+Implementation Steps+Timeline+Success Metrics)→Conclusion。配比(3000)：ExecSummary 10%/Background 15%/Evidence 30%/Options 25%/Rec 15%/Conclusion 5%。注：Policy Brief 无 Abstract，交付物是 Executive Summary。

**Pattern 6 Conference Paper (Short)**：Intro(Problem&Motivation/RQ)→Related Work(Key Prior/Gap)→Approach(Design/Data/Analysis)→Results(Key Findings/Tables&Figures)→Discussion(Interpretation/Limitations)→Conclusion&Future Work。配比(3000)：Intro 15%/Related 20%/Method 20%/Results 25%/Discussion 12%/Conclusion 8%。

---

# §3 引言修辞（两套并列）

> 两套引言方法并列保留：**A. Supervisor 六段式 flowchart**（偏 STEM/技术论文：实验、benchmark、模型、算法）；**B. ARS CARS 三段 move**（偏实证社科/人文/工程应用，经验研究）。按论文范式择一。标题法见 §3.3。

## 3.A Supervisor 六段式 Introduction Flowchart（STEM）

> 来源：intro-drafter `flowchart`。适用：以实验/benchmark/模型/算法为方法的技术论文。

推理链（每根箭头都必须成立，断一根引言就读成互不相干的 claim 堆）：

```
Background + Running Example
  -> Limitations (≤3)
     -> Problem Essence + Our Goal
        -> Key Challenges (≤3)
           -> Solution Overview (一 challenge 一 module)
              -> Contributions (3–4, 各映射到 section)
```

段落重心随论文类型调整（词数参考）：Technique 论文 P1 150–200 / P2 150–200 / P3 100–150（Goal 是桥，Key Idea 承重）/ P4 150–200 / P5 150–200 / P6 100–150；New Problem 论文 P3 加重到 200–250（Goal/Problem Formulation 是贡献，load-bearing）。

**P1 背景与动机**：目的——引入研究对象、说明为何现实重要、用具体 running example 落地。写作点：开篇写任务不写技术（让读者先关心问题）；含一个自足的 running example（最好配 Figure 1，30 秒读懂问题复杂度）；引 3–5 个近期真实应用/部署作为重要性证据；约 150–200 词。常见失败：以技术开篇("we introduce X for Y")、泛动机("深度学习很重要")、无 running example。**若用户没给 running example，不要编造**——用用户自己的抽象问题描述写背景，并在结尾 note 里请用户补一个真实案例。

**P2 现有工作局限**：至多三条，每条框成"前作 X 不处理 Y"，具体到读者能说出缺的是哪个能力；局限要为 P4 的 challenge 做铺垫（每个 challenge 对应一条局限）；两条可以，别硬凑三条。失败：泛化局限("现有工作不足")、超过三条失焦、与 P4 challenge 无关。

**P3 问题本质与 Our Goal**：刻画问题的内在属性与硬约束（规模、动态性、异构性、端到端时延、正确性/一致性要求），然后陈述目标或 Key Idea。Technique：Goal 是一句桥("Our goal is to handle Y with better accuracy")；New Problem：Goal 是核心贡献("…under constraint Z, a setting not yet studied")，Key Idea 支撑"为何该定义合理"。Research Question 比 Goal 更合适就写成问句。失败：跳过硬约束、把目标写成子目标清单、New Problem 论文此段写得太轻。

**P4 关键挑战**：列出 2–3 个阻止 naive 扩展前作解决问题的障碍，每个一句点明障碍 + 1–2 句解释为何 naive 方法失败；挑战回应 P2 局限或 P3 硬约束。常见挑战类别：搜索空间爆炸、效率/时延天花板、端到端闭环困难、理论/工程冲突。至多三条，四条以上是 scope 问题。失败：空泛("很难")、不映射到 P5 模块、在挑战里预告解法。

**P5 解决方案概览**：高层呈现方法，P4 挑战与此处模块一对一映射。以一句 topic sentence 点名框架开头；逐挑战点名对应模块；显式一对一映射（一模块解两挑战就说明）；方法 section 号前向引用。失败：细节过多（属于 Section 3）、无显式映射、模块数与挑战数不匹配且无解释。

**P6 贡献**：3–4 条编号贡献，各映射到 section。规范结构：C1 问题定义/问题设定贡献（若 New Problem）；C2 系统/框架设计或具体方法创新；C3 一两个关键技术贡献（具体算法/理论结果/数据结构）；C4 全面实验评估带具体亮点（非空泛 claim）。每条引 section："(Section 3.2)"或"(Sections 4-5)"；无单条贡献是空泛短语("extensive experiments" 不算贡献)；一段或编号列表，约 100–150 词。

动笔前静默对齐检查（断链在计划里修，绝不绕过写）：P1 running example 在 P5 或 P6 复现；每 challenge 回应一条 limitation 或硬约束；Goal 对齐 C1；challenges 一对一映射 modules；contributions 3–4 条、各系到 section、无空泛。

### 贡献段措辞（强 vs 弱）

强贡献点名具体机制/结果、引 section、经得起 reviewer 问"论文哪里交付了这个？"：
- "We propose `<framework>`, the first system to do X under constraint Y, described in Section 3."
- "We introduce `<algorithm>`, which reduces Z from O(n^2) to O(n log n), with proofs in Section 4."
- "We evaluate on `<benchmark>` against 12 baselines and show <gain> point gains on <metric> (Section 5)."
- "We release `<dataset>`, the first dataset to contain <property>, available at <url> (Section 6)."

弱贡献（避免）："Extensive experiments demonstrate the effectiveness"（预期之事，不算贡献）、"We provide a comprehensive analysis"（空泛）、"Our approach is state-of-the-art"（claim 非贡献）、"We improve on prior work"（提升多少、在什么上？）、"We propose a new method"（哪个？做什么？）。

贡献反模式：凑数（四条但只有三条贡献，末位空泛→删）、重叠（C2 与 C3 同机制不同角度→合并）、贡献-section 不符（引 Section 5 但 5 不交付）、承诺即忘（承诺"10x speedup"但实验不支撑）、事后 retrofit（实验成功后挑好写的）、营销式吹嘘（"revolutionary"/"paradigm-shifting"/"breakthrough"→删）。

贡献段投前自审清单：[ ] 贡献数 3 或 4；[ ] 每条 1–2 句；[ ] 每条点名具体机制/结果/产物；[ ] 每条引 section；[ ] 无纯空泛短语；[ ] P4 每个 challenge 都被某贡献回应；[ ] 每条 claim 由所引 section 交付；[ ] 无超出实验所示的过度宣称。任一失败是 MAJOR gap；缺 section 映射（哪怕一条）是 CRITICAL。

## 3.B ARS CARS 三段 Move（实证/社科/人文/工程）

> 来源：ARS `intro_title_rhetoric_guide` Part 1（Swales CARS 模型）。适用：经验研究、以文献综述支撑 gap 的论文。引言是说服问题不是摘要问题：读者读完要确信 (a) 这片领域要紧、(b) 有具体缺口未解、(c) 本文供给之。按 move 顺序逐段起草。

**Move 1 — 确立领域（territory）**：显示话题真实、活跃、对本刊读者有后果。步骤（择一或多）：claim centrality（领域为何当下在意：政策压力、经验反常、方法转向）；topic generalizations（已广知/广行之事）；review prior work（本文所建基的具体发现，综合而非罗列）。学科校准：实证社科靠 centrality + prior findings；人文可以文本/案例/张力开篇；工程常以应用约束开篇。**锚定材料**：每条关于领域的 Move 1 claim 必须可追溯到文献检索报告；无引用的 centrality claim 是装饰，会在 integrity gate 被标记。

**Move 2 — 确立缺口（niche）**：显示何处缺失/未解/有争议——整篇引言的转轴。步骤（按证据匹配挑一）：indicate a gap（前作未覆盖的人群/情境/机制/方法）；counter-claim（前作发现冲突且未解）；raise a question（已知事实尚不能解释某观测模式）；continue a tradition（既有工作线授权下一步）。**缺口必须被综述授权**：gap 陈述的可信度只等于其前的 Move 1 综合；若注释书目不支持"X 在 Y 中未被检验"，就软化到它支持的程度（"evidence in Y remains limited to Z designs"）或回去做定向检索，**绝不制造缺口**。**避免全称否定陷阱**："No study has examined X"不可核验且是常见 desk-reject 刺激点；用绑定于检索的 scoped negative（"our search of [named databases], covering [period and design scope], identified no…"）或对当前证据边界的正面表述。

**Move 3 — 占据缺口（niche）**：用镜像刚确立缺口的措辞陈述本文所为。步骤（典型顺序）：announce purpose（一句、主动、具体——"This study estimates…"而非"This study aims to explore…"）；state RQs/hypotheses（与 Paper Configuration Record 逐字一致，非转述）；preview contribution（读者读后会知道而此前不知的）；outline structure（可选，许多 venue 已删）。**Purpose 句纪律**：purpose 句是评审中被引用最多的一句，先于引言其余部分起草，并检查它恰好回应 niche——Move 2 缺口谈"机制"而 Move 3 purpose 谈"patprevalence/描述"就是 reviewer 立刻会抓的结构错配。

比例与长度：引言预算通常占正文 10–15%；Move 1 最宽、Move 2 最短最锐、Move 3 具体且对"做了什么"不 hedge（hedge findings 而非 actions）；一 move 一段是安全默认，Move 1 可占两段。

CARS 常见失败：

| 失败 | 症状 | 修 |
|---|---|---|
| 漏斗太宽 | "Since ancient times"级开篇 | 从仍能显示 stakes 的最窄情境起 |
| 文献堆砌 | Move 1 是"A found X. B found Y."清单 | 按主题/张力综合，引用支撑 claim |
| 未授权缺口 | Move 2 断言综述从未 scope 的缺口 | 重定 scope 或扩展检索 |
| 全称否定 | "No study has ever…" | scope 它：数据库、时段、设计 |
| 埋没 purpose | Move 3 purpose 句藏在段中 | 用它领起该段 |
| niche-purpose 错配 | 缺口说机制，purpose 说描述 | 重写 purpose 回应所述缺口 |
| 结果泄漏 | 引言里完整叙述 results | 预览贡献类型，数字留给 Results |

## 3.3 标题法 Title Crafting

> 来源：ARS `intro_title_rhetoric_guide` Part 2 + Supervisor section-conventions Title 节。

标题做三件事：检索（搜索引擎/数据库）、筛选（读者决定是否打开）、框定（设定 claim 野心级别）。Step 3 起草 3–5 个候选，用清单筛。

标题解剖：多数强实证标题 = **核心概念（前置）+ 具体信息（人群/情境/机制）+ 可选设计信号**（"a longitudinal study"、"evidence from X"）。词预算：≤15 词（除非 venue 惯例更长）。

标题类型：

| 类型 | 形状 | 规范与风险 |
|---|---|---|
| Descriptive | "X and Y in Z context" | 跨学科安全默认；风险是平淡 |
| Declarative | "X increases Y under Z" | 高影响力科学 venue 渐多；标题成 claim，须与摘要同等 hedge 纪律，不宣称设计不支持的 |
| Interrogative | "Does X change Y?" | 社科/评论可接受，工程罕见，部分编辑读作 hedging |
| Compound(冒号) | "Catchy phrase: specific subtitle" | 人文/社科常见，冒号前须有信息量而非仅卖俏 |

标题清单：[ ] 前置最重要概念（前 3–4 词带主题）；[ ] 含本领域搜索者真会键入的词（对齐摘要关键词）；[ ] ≤15 词或有据的 venue 惯例；[ ] 无缩写除非领域通用（DNA 行，HEI 看 venue）；[ ] 无废开头 "A study of"/"An investigation of"/"Toward an understanding of"；[ ] claim 级别匹配设计（横断面数据别用因果动词）；[ ] 具体到能排除它不是的论文（套五十篇的标题筛不出任何一篇）；[ ] 比喻/文字游戏须被副标题解码。Supervisor 可用句式：`[核心对象] in/through/by [机制或设定]`、`[过程] shapes [结果] in [系统]`、`[特征/模式/框架] of [现象]`。

标题弱→强示例：

| 弱 | 强 | 为何 |
|---|---|---|
| "A Study of AI and Higher Education" | "Generative AI in Programme-Level Quality Assurance: Evidence from 42 Taiwanese Universities" | 点名机制、人群、证据基；过五十篇测试 |
| "Exploring the Impact of Feedback on Learning" | "Rubric-Anchored Peer Feedback and Revision Depth in First-Year Writing" | 把 shell 动词换成实际工具与结果 |
| "Toward a Framework for Teacher Wellbeing" | "Workload Rhythm, Not Workload Volume, Predicts Teacher Burnout: A Nine-Month Diary Study" | declarative，由能支撑的设计承载 |

---

# §4 成稿与交付纪律

> 来源：Supervisor-Skills `prose-delivery`（交付什么/禁什么）、paper-writer `section-guidance`（各节内容契约）、paper-polish `section-conventions`（各节约定与常见病）。

## 4.1 交付物：用户应收到什么

- 所请求的 prose，流畅段落，用到来源处带数字引用 `[1]`、`[2]`。
- 只要 prose 含引用标记，紧随其后一个 **References** 列表，编号双向对应。
- 可选：References 之后至多三行平白话 note（需作者确认的项、作者应核的推断、建议的下一步）。无表格、无列表、无标题。没有真正有用的话就整段省略。
- 产物较长（整稿、多节）时写入工作文件并指给用户；ledger 与 map 进单独工作文件，绝不进 prose。

## 4.2 输出中永不出现什么（硬禁）

- 命名段落的 markdown 标题（"Paragraph 1: Background"）。
- 类型定位注（"Type: Technique Paper"）。
- 一致性检查/门结果（"Running-example loop: pass"）。
- 严重度汇总（"3 CRITICAL, 2 MAJOR"）。
- 对内部步骤/框架的引用（"Step 5 produced…"、"Based on the thinking template…"、"Following the CER framework"）。
- 任何语言的 process preamble："Let me first analyze…"、"Here I will structure…"、"首先让我分析一下…"、"根据蓝图…"。直接从 prose 开始。
- 任何括号占位标记："citation needed"、"to be verified"、"to be specified by authors"、"to be confirmed"、"user provided"、"model inference" 及全部变体。
- emoji、装饰性加粗、alert box。

这些都是脚手架：是工作如何被想出来的，不是作者该读的。抓到自己在写就删掉继续 prose。

## 4.3 公式、表格、强调

- 显示公式用 `$$...$$`，行内 `$...$`；绝不裸下标或 HTML 标签。公式后的符号解释须用公式里的同一批符号。
- 结构化数据（结果、ablation、描述统计）进表格而非行文；表带 caption、表头、单位；Draft 模式未确认数字的 value 单元格填 `--` 或显式 PLANNING DATA 标记，绝不填编造值。
- 论文 prose 不用 markdown 粗/斜体做强调；强调靠 topic sentence 承载，或（venue 允许时）子节标题。

## 4.4 分块交付

长度被迫分块时：每块标 "part i of N"，每块自成完整可用；绝不把残缺产物当作完整交付。

## 4.5 各节起草内容契约（paper-writer section-guidance）

**Abstract**：200–250 词。结构：一句陈述问题及其重要性；一句前作局限；一句 Key Idea/贡献；2–3 句高层方法；2 句主结果（无数字则定性）；一句意义。无引用、无未定义缩写；凡引入的名称（框架/数据集/模型）须在正文再现；无最高级；**最后写**。

**Related Work**：按主题组织而非编年罗列，典型 2–4 个主题。每主题：陈述该工作线、点名 2–4 篇代表作并简述其做法、以一句点明本文处理的具体局限收尾（这句把主题系到论文论证）。不写 "for a survey, see…"、不写 "while many works have explored…"。每段读完让读者确知本文位置。

**Methods**：开篇一段概览——点名框架（一句）、陈述 pipeline（1–2 句）、列模块（每模块一句），此段镜像引言的 solution overview。每模块一子节：陈述目的（解决哪个 challenge）、描述技术机制、可选地走一遍 running example、记实现注意事项。公式：只收用户提供的或机制确需正式陈述的；**绝不发明公式**；需要而用户未给，就把机制写成 prose、省略公式、在 note 里请作者补。

**Results**：开篇一小段点名评测设置（数据集/baseline/指标），只用用户真给的值。每个结果走 describe-then-interpret：先陈述观测（数字、比较、趋势），再说其意义（解决哪个 challenge、支持哪个假设、打败哪个 baseline 及为何）。**绝不发明数字**；需要用户未给的值就定性写（"outperforms prior baselines by a substantial margin, with exact values in the results table"）并点名用户材料里的真实表；无此表就在 note 里说明而非编造引用。保持观测与推断分离："we observe X" vs "this suggests Y"，绝不混。

**Discussion**（论文在此挣得 venue 档次）三层：(1) 机制——解释结果为何如此、联到 Key Idea；用户给了机制假设就发展它，没给就提出与观测最相符的机制并明确标为 working hypothesis。(2) 联系前作——把发现关联到前作局限；用户给引用处具体引，否则检索，仍无合适就保持 citation level 或丢弃，绝不用占位补。(3) 局限与未来——点名 2–3 件本文未确立的具体事（"we have not validated X under condition Y"），非泛化局限段。嗓音纪律关键："is consistent with"（与前报一致）/"suggests that"（受支持的假设）/"we hypothesise that"（提出但未测机制）/"would require further validation"（试探性 claim）；除非用户说实验提供该级证明，避免 "proves"/"demonstrates conclusively"/"establishes"。

**Conclusion**：1–2 段。第一段重述问题与贡献（Key Idea / 方法 / 主结果各一句）；第二段 2–3 个具体下一步或开放问题。不逐节总结、不引新材料、不重复 Abstract。

**Future Work（若独立）**：2–3 项，每项陈述本文留下的具体缺口、为何要紧、一个可行的下一步实验/扩展。只列发现最直接指向的扩展，非穷举可能。

## 4.6 各节约定、顺序与常见病（paper-polish section-conventions）

不同节讲不同的话，别一套 register 用到底。

**Introduction**：须答——为何此题要紧？已知什么？缺/争什么？本文具体问什么、怎么问？顺序：确立重要性→概述已知→点名缺口/争议→陈述目标→指向价值/路线。常见病：像教科书背景而非定位动作；缺口只暗示从不陈述；从"已知"到"本文所为"跳过"为何仍需要"；剧透方法/结果。避免：长历史铺垫、详细结果、缺口未定前的夸大新颖性 claim。

**Methods**：须答——另一团队能否仅凭此描述（或加一处显式引用的 protocol）复现？顺序：设计/cohort→材料/数据源→流程→结局测量→分析与统计→（适用时）伦理声明。警惕空话，换成可复现事实："under standard conditions"、"using routine methods"、"data were analysed statistically"、"differences were significant"（无检验无 effect size）、"the method was validated"（未说怎么验）。只有被引报告确含所需细节时才靠引用省略细节。

**Results**：须答——在什么条件下观测到什么、有什么定量支撑？顺序：指向图/表/实验→陈述主观测→加定量细节→记预期/意外模式→仅当澄清结果时才与前作比。用过去时，典型动词：was detected, increased, showed, achieved。常见病：Results 内行内解释（是 Discussion 的活：may reflect/suggests that/is likely due to，除非作有意过渡桥）、本应进正文的结果塞进补充材料、无 effect size/检验的空泛比较（higher than control）。

**Discussion**：须答——主发现何意？与前作何关系？哪些解释合理？哪些局限约束解读？接下来什么、不接下来什么？顺序：重述主发现→给合理解释→与前作比→点名局限→陈述意义→（有用时）指向未来。hedging 属于此处。常见病：换词重写 Results；把相关描述成机制。

**Conclusion**：须答——核心贡献是什么？哪个发现是决定性的？什么意义在什么边界内随之而来？顺序：回到目标→总结决定性发现→陈述贡献/意义→给边界/展望。不是缩写版 Discussion；别在此引入新实验、别以泛泛夸自己收尾。

**Abstract**：须答——什么问题/缺口？做了什么？发现了什么？读者为何在意？顺序：背景→具体缺口→方法→关键结果（有数字就带）→意义。保持选择性：不影响编辑/读者第一判断的细节通常不该进摘要。摘要里的 inflation 与正文同等计。

---

# §5 语体与措辞

> 来源：ARS `academic_writing_style`（register 分学科、hedging 阶梯、transitions、Wordiness/Vague 表）、Supervisor `academic-phrasebank`（按证据强度的动词、gap 措辞、对比、limitations）。两套互补：ARS 给跨学科 register 与 transitions，Supervisor 给证据校准的动词阶梯与模板句。

## 5.1 核心原则（ARS）

- **Precision**：用最具体的术语；首次出现定义技术术语；避免无明确先行词的代词（"this"、"it"）。
- **Conciseness**：删 filler 与冗语；一句一意（或明确相连）；复杂观点优先短句。
- **Objectivity**：claim 基于证据而非意见；不确定 claim 用 hedge；承认局限与替代解释。
- **Formality**：用全形（"do not" 而非 "don't"）；用正式学术词汇；除学科惯例允许第一人称外用第三人称。

## 5.2 分学科 Register 校准（ARS）

| 学科 | Register | Voice | 例 |
|---|---|---|---|
| 自然/应用科学 | 正式、无人称、方法导向 | 被动常见（was measured, were analyzed） | "The sample was heated to 350°C for 2 hours, yielding a conversion rate of 87.3% (SD = 2.1)." |
| 社会科学 | 正式、理论知情、参与者敏感 | 主动为主，研究者决策用第一人称 | "We employed semi-structured interviews to explore how participants understood institutional change (N = 24)." |
| 人文 | 正式、论证驱动、阐释性 | 论证可用第一人称、主动 | "I argue that the text's spatial metaphors reveal an underlying anxiety about institutional permanence." |
| 工程/CS | 正式、问题-解决导向、规格精确 | 方法常被动、贡献用主动 | "The proposed algorithm achieves O(n log n) complexity, outperforming the baseline by 34% on the benchmark dataset." |
| 教育 | 正式、实践导向、利益相关者敏感 | 主动、反思实践用第一人称 | "The intervention improved student metacognitive awareness (t(45) = 3.21, p = .002, d = 0.72)." |
| 医学/健康 | 正式、证据层级意识、临床精确 | 方法被动、发现主动 | "Patients receiving the intervention showed a 40% reduction in readmission rates (RR = 0.60, 95% CI [0.45, 0.80], p = .001)." |

学科嗓音可信度来源（判断启发）：硬科学=测量与方法的精确；社科=对局限的透明；人文=与来源的交锋深度；工程=结果可复现；医学=遵循报告规范。**用错嗓音的信号**：在物理论文写 "We argue that…"，或在人文论文写 "The data indicates…"。

## 5.3 Hedging 阶梯（ARS）

| 强度 | Hedging devices | 例 |
|---|---|---|
| Weak | may, might, could, possibly | "This may suggest a correlation." |
| Moderate | suggests, indicates, appears | "The data suggest a positive trend." |
| Strong | demonstrates, establishes, confirms | "The evidence demonstrates a clear link." |

**该 hedge 时**：需复现的结果、相关数据推因果 claim、小样本泛化、有替代解释的阐释。**不该 hedge 时**：报告事实数据（"The response rate was 78%." 而非 "appeared to be"）、描述方法（"We used thematic analysis." 而非 "we attempted to use"）、公认事实（"Earth orbits the Sun."）。

## 5.4 Supervisor 动词按证据强度阶梯（academic-phrasebank）

把动词匹配到证据强度是最实用的校准习惯。

**Strong（扎实设计与数据）**：EN show, demonstrate, establish, reveal, identify；ZH 表明、证实、确立、揭示。
**Medium（合理但不确定）**：EN suggest, indicate, support the view that, be consistent with, point to；ZH 提示、说明、支持……的看法、与……一致、指向。
**Weak（超出直接观测、推测性）**：EN may reflect, could arise from, appears to, seems likely, might be explained by；ZH 可能反映、或源于、似乎、看来、或可解释为。

描述证据本身：弱 limited/scant/insufficient；累积中 growing/emerging/accumulating；强 robust/reliable/convincing/considerable。

## 5.5 描述缺口（精确不戏剧化，Supervisor）

好的 gap 陈述精确而非耸动。
- 用：remains poorly understood / has not been examined in… / has received limited attention / few studies have addressed… / evidence remains sparse for…；ZH 仍不甚清楚 / 尚未在……情形下被检验 / 受到的关注有限 / 鲜有研究处理…… / 关于……的证据仍很稀少。
- 避免：no one has ever studied / completely unknown / ignored by all previous work（几乎过不了评审）。

## 5.6 与前作对比（公平，不树稻草人，Supervisor）

- 一致（本文与前报一致）：These results are consistent with… / This finding accords with… / Our observations broadly support…；ZH 这些结果与……一致 / 这一发现与……相符 / 我们的观察大体支持……
- 标差异（公允不贬低）：In contrast to earlier reports… / This finding differs from… / One possible reason for this discrepancy is…；ZH 与早先的报道不同…… / 这一发现不同于…… / 造成这一差异的一个可能原因是……
- 公允陈述 gap 而非树稻草人：Although previous studies showed…, their performance in… remains unclear. / Earlier work established…, but did not address…；ZH 尽管已有研究展示了……，但它们在……方面的表现仍不清楚。/ 早先的工作确立了……，但没有处理……。

## 5.7 Limitations 措辞（Supervisor）

- These findings should be interpreted with caution because… / A limitation of this study is that… / The generalisability of these results is limited by… / We cannot exclude the possibility that…；ZH 这些发现应谨慎解读，因为…… / 本研究的一个局限是…… / 这些结果的可推广性受限于…… / 我们无法排除……的可能。
- 把每条局限系到真实的不确定性来源，绝不写成空洞客套。

## 5.8 意义与未来工作（不越证据，Supervisor）

- 意义：An implication of this is that… / These findings may help to explain… / This work has implications for…；ZH 由此引出的一个含义是…… / 这些发现或有助于解释…… / 这项工作对……有启示。
- 未来工作（须从真实局限/机会长出）：Further work is needed to determine whether… / Future studies should examine… / A useful next step would be to…；ZH 还需进一步工作来确定是否…… / 未来研究应考察…… / 一个有用的下一步是……

## 5.9 Transitions（ARS + Supervisor，用能成立的最小那个）

- 增补 Addition：moreover, furthermore, in addition, additionally, similarly, likewise。
- 对比 Contrast：however, by contrast, nevertheless, in contrast, on the other hand, conversely, whereas, despite this。
- 因果 Cause/Effect：therefore, consequently, as a result, thus, hence, accordingly, thereby。
- 举例 Example：for example, for instance, specifically, in particular, such as, namely。
- 序列 Sequence：first, second, third, subsequently, finally, meanwhile。
- 总结 Summary：in summary, to conclude, overall, taken together, in short。
- 让步 Concession：although, despite, while, granted that, notwithstanding。
- 限定 Qualification：notably, importantly, approximately, in part, at least in this cohort。

**不要连续两段都以 "This suggests…" 开头**。替代：重复名词（Such heterogeneity…）、用定指名词短语（The resulting gradient…）、用分词小结（Taken together, …）、逻辑已清则不连接。每段一个指示代词开头足矣。

## 5.10 Wordiness 表（ARS academic_writing_style）

| Wordy | Concise |
|---|---|
| in order to | to |
| due to the fact that | because |
| a large number of | many |
| at the present time | currently / now |
| it is important to note that | notably |
| in the event that | if |
| has the ability to | can |
| with regard to | regarding / about |
| in spite of the fact that | despite / although |
| conduct an investigation of | investigate |

## 5.11 Vague 语言表（ARS）

| Vague | Precise |
|---|---|
| "many studies" | "several studies (e.g., Chen, 2023; Smith, 2024)" |
| "a significant impact" | "a 23% increase in retention rates" |
| "in recent years" | "since 2020" or "over the past five years" |
| "some researchers" | 点名并给引用 |
| "it is well known that" | 引来源或删除 |

## 5.12 时态用法（ARS + Supervisor grammar 对照）

| Section | 时态 | 例 |
|---|---|---|
| Literature review（报告发现） | 过去 | "Smith (2024) found that…" |
| Literature review（持续状态） | 现在 | "The theory posits that…" |
| Methodology | 过去 | "Data were collected through…" |
| Results | 过去 | "The analysis revealed…" |
| Discussion（阐释） | 现在 | "These findings suggest…" |
| Conclusion（含义） | 现在/现在完成 | "This has implications for… / We have shown…" |

段落形状（TEEL，可选）：**T**opic（主点）→ **E**vidence（数据/引用/例）→ **E**xplanation（阐释证据、连到论证）→ **L**ink（连到下段或回到 thesis）。

## 5.13 中译英要点（paper-polish）

源文是中文或含重中式残留时，**不逐行译**：
- **先提取意思再写句**：先平白重述每句核心命题，再写地道学术英语，不跟中文语序。
- **还原省略的逻辑**：中文常把对比、因果、递进、让步隐含在语序里，英文须明说。
- **术语稳定**：技术术语、基因/蛋白名、模型名、数据集名、统计术语——选一种译法用到底，绝不含糊化。
- **修常见中式残留**：删冗余范畴词（carry out research on → study）、把主题突出开头转成主谓句、修冠词/复数/时态、把堆叠名词化拆回动词（the realization of the improvement of → to improve）。
- **译时不膨胀**：谨慎的中文稿不授权更强的英文稿，校准仍随证据。

---

# §6 去 AI 味 + 精简（统一清单）

> 合并去重自：Supervisor `ai-tone-guardrails`（全清单 + inflated-claim wordlist）、ARS `writing_quality_check`（high-frequency term 诊断 + 标点/结构/开头模式）、自建 `concision`（6 步清单 + wordlist）。三处高度重叠，此处合为一份统一清单。
>
> **总则**：命中某词不等于必删，而是停下来问"这个词承载信息还是仅在表演深度/重要性？"。去 AI 味与去膨胀是同一件事的两面：让文字诚实——不留零信息的腔调，不留证据扛不住的 claim。**只改表达不改事实**：绝不为撑强结论而编造数据、实验、引用。精简只删字不删意：保留每个数字、claim、引用、专名，以及承载真实不确定性的 hedge。

## 6.1 AI 腔信号清单（逐项扫，命中即改）

- **宏大 framing**：stands as a testament, is a testament to, pivotal moment, evolving landscape, reflects a broader, setting the stage, marking a shift。→ 删，换具体事实。
- **浅层 -ing 尾巴**：highlighting / underscoring / emphasizing / ensuring / reflecting / showcasing 挂在句尾伪装深度。→ 展开成真从句或删。
- **营销形容词**：boasts, vibrant, rich（比喻义）, profound, nestled, in the heart of, groundbreaking, breathtaking。→ 删。
- **空泛归因**：industry reports suggest, observers have cited, experts argue（无来源）。→ 点名真来源或删。
- **高频 AI 词**：delve, intricate, tapestry, underscore, testament, garner, pivotal, vibrant, leverage, empower（营销动词）, encompass, stems from, pave the way for, notably, yielding, at its essence, impede。→ 换平白词。
- **系动词回避**：serves as / stands as / represents / boasts。→ 用 is / are / has。
- **负向平行、强凑三元、假区间**：not only… but also…, it is not just… it is…, 硬凑三项, from X to Y（两端不在一个尺度）。→ 直陈。
- **同义循环 synonym cycling**：同一对象在一段里换三个名。→ 选一个名用到底。
- **连字符对堆叠**：third-party, data-driven, end-to-end, real-time, cutting-edge 当装饰堆。→ 留必要术语，删装饰。
- **碎片化标题**：标题后跟一行重述标题。→ 删或并入 prose。
- **格式噪声**：过多破折号、机械加粗、Title Case 标题、emoji、花引号。
- **聊天礼貌语**：Great question, I hope this helps, as of my last update, You are absolutely right。→ 删。
- **Filler 与过度 hedge**：in order to（用 to）、due to the fact that（用 because）、could potentially possibly（用 may）、空洞的乐观收尾。

收尾自检：问"这段还有哪里读着像机器写的？"，列出残留信号，再改到没有为止。

**反面提醒**：删光所有信号后，prose 可能变得干净却无生气（句长均一、不承认复杂性）。补救（仍不编造事实/不膨胀 claim）：变化句长、用精确事实而非堆形容词承重、平实陈述真实权衡与局限。声音来自精确与诚实，不是噪声。

## 6.2 ARS 高频词警告表（不是禁用，而是问"这是最精确的词吗？"）

| 词 | 为何被标 | 更佳替代（看语境） |
|---|---|---|
| delve | 被滥用为 "explore" | examine, investigate, analyze, explore |
| tapestry | 复杂性的陈词比喻 | network, interplay, system, landscape |
| landscape | 非字面时含糊 | field, domain, context, state of |
| pivotal | 重要性膨胀 | important, significant, central, key |
| crucial | 同上 | essential, necessary, critical, vital |
| foster | 空泛动词 | promote, develop, cultivate, encourage |
| showcase | 非学术 register | demonstrate, illustrate, present, reveal |
| testament | 陈词 | evidence, indicator, demonstration |
| navigate | 非字面时含糊 | manage, address, handle, negotiate |
| leverage | 商业 jargon | use, employ, utilize, apply |
| realm | 古雅/诗化 | domain, field, area, sphere |
| embark | "begin" 的夸张 | begin, initiate, undertake, start |
| underscore | 被滥用的强调动词 | emphasize, highlight, stress, reinforce |
| multifaceted | 空泛复杂性 claim | complex, varied, diverse, multilayered |
| nuanced | 常空洞 | subtle, detailed, fine-grained, qualified |
| comprehensive | 常无依据 | thorough, extensive, broad, detailed |
| robust | 空泛质量 claim | reliable, strong, rigorous, resilient |
| intricate | 同 multifaceted | complex, detailed, elaborate, involved |
| cornerstone | 陈词比喻 | foundation, basis, core element, pillar |
| paradigm | 科哲外被滥用 | framework, model, approach（"paradigm shift"在科哲中标准） |
| synergy | 商业 jargon | interaction, cooperation, combined effect |
| holistic | 未定义时含糊 | comprehensive, integrated, whole-system |
| streamline | 非学术 | simplify, optimize, improve efficiency |
| cutting-edge | 陈词 | recent, advanced, state-of-the-art, novel |
| groundbreaking | 膨胀 | novel, innovative, pioneering, original |

**例外规则**：若被标词是目标学科的标准术语，豁免——"paradigm shift"（科哲）、"landscape"（生态/地理字面义）、"robust"（统计 robust estimator）、"navigate"（寻路研究字面义）。

## 6.3 Inflated-claim wordlist（软化或标记，除非数据真支撑）

不自动生成 "first"/"only"/"best" 等高风险 claim；作者稿里有也别默默保留——软化，或标记让作者确认证据。

- **English**：extraordinary, exceptional, remarkable, unprecedented, revolutionary, groundbreaking, new paradigm, best, superior, state-of-the-art, proves, conclusively, perfectly, first（无证据）, innovative, pioneering, transformative, surpass, excel, breakthrough。
- **Chinese**：卓越、首次、唯一、最高、完美、碾压、遥遥领先、颠覆性、最优。

更安全的替换方向：
- prove → show / suggest（看证据）
- conclusively → 删，或 "to our knowledge"
- best / superior → among the strongest / performs competitively
- unprecedented → 删，或限定到具体 scope
- first → "to our knowledge, the first"（仅当真查过），或限定到所研究 cohort/setting

要点不是削弱每个强词，而是让 claim 强度匹配证据强度。证据强且 scope 已述时，强动词是对的。

## 6.4 标点与结构模式复查（ARS）

- **Em dash（—）**：旁注是在澄清论证还是不必要地打断？可能改为逗号/括号/独立句。直接引语保留原标点。
- **分号**：被链接的从句是否紧密相关、易读？过载时用句号拆开。
- **冒号-列表序列**：重复列表是在澄清可比项还是碎片化论证？可整合进 prose。
- **Rule of Three 强迫症**：不是每个论证都分三点。两个强点胜过三个凑数点，用证据所需的数量（2 可以，5 也可以，别凑 3）。
- **段落长度/镜像结构**：让结构随内容需要，不为变化而变化、也不为统一而统一。
- **Synonym Cycling**：同一 construct 用一致术语；仅在含义不同时才换词；保留有意义的技术区分与引语原文。
- **二元对比滥用**：对比是在标出受支持的区分，还是强加假两分？含糊时直陈实际关系。

## 6.5 Throat-clearing 开头（ARS + concision，删或正说）

只报幕不给信息的开头，删掉把观点正面说出来：

| 短语 | 怎么办 |
|---|---|
| "In the realm of…" | 删，直接写真正的主题 |
| "It's important to note that…" / "It is worth mentioning that…" | 删，重要的话内容自会说明 |
| "In today's rapidly evolving…" | 删，带时间戳的陈词无信息 |
| "This serves as a testament to…" | 换直陈："This demonstrates…" |
| "It goes without saying that…" | 不言自明就别说 |
| "In order to…" | 换 "To…" |
| "It should be noted that…" / "It is worth noting that…" | 删，直接记 |
| "As a matter of fact…" | 删，陈述事实本身 |
| "When it comes to…" | 直接写主语："X shows…" |
| "With that being said…" | 删，或用 "However"（若确有对比） |
| ZH：值得注意的是 / 需要指出 / 众所周知 / 不难发现 / 可以看出 | 直接删，正面说观点 |

**元评论**（描述论文在做什么而非去做）："This section will discuss…" → 直接 discuss；"The following paragraph examines…" → 直接 examine；"We now turn our attention to…" → 直接转。例外：引言的 roadmap 句（"Section 2 reviews the literature; Section 3 describes the methodology"）是标准学术惯例，保留。

## 6.6 Concision 精简 6 步清单（按顺序过）

1. **删铺垫/throat-clearing**：见 §6.5。
2. **冗语压到核心**（concision wordlist，含中文）：

   | 冗 / Wordy | 精 / Tight |
   |---|---|
   | in order to | to |
   | due to the fact that | because |
   | at the present time | now |
   | has the ability to | can |
   | a large number of | many |
   | conduct an investigation of | investigate |
   | 对……进行优化 / 加以改进 | 优化…… / 改进…… |
   | 进行……的分析 | 分析…… |
   | ……的过程中 | ……时 / ……中（常可删） |
   | 起到了……的作用 | （用实义动词替代） |

3. **删空范畴词**：`在性能方面的问题` → `性能问题`；`一个……的情况` → 删；`所谓的`、`的相关`、`方面`、`问题`（泛指时）；EN `the process of`、`the field of`、`in terms of`、`the fact that`。
4. **合并同义反复**：两个分句说同一件事 → 只留一句。**一概念一名**（同段别轮流换名）。
5. **压缩 hedge 堆叠**："可能大约或许会在一定程度上" → 留一个。hedge 只在承载真实不确定性时保留（需复现的结果、相关推因果、小样本外推）；装饰性 hedge 删。
6. **空泛 → 具体（仅当具体信息已有）**："许多研究" → 点名出处；"显著提升" → 给数字。**绝不**为了具体去编造；手里没有就保留原样并标记待补。

精简流程：读该段→想清每句真实信息→按 1→6 过一遍→交付精简文字 + ≤5 行说明主要删改点；任何可能触及原意的删改单独标出让作者确认。

精简禁忌：不要因"某段很长"就删（那是内容不是废话，指出来让作者定）；不要为替换空泛词编造数字/出处；不要把 hedge 一律删光（要配证据强度）；不要把每句压成等长短句（信息密度高≠句子都短，保留节奏）；不碰数字、主张、引用、专名与结构。

精简示例：
- ZH 同义反复+空范畴词：原"该方法在准确率方面实现了显著的提升，使准确率得到了大幅提高" → 改"该方法显著提升了准确率"。
- EN filler+wordy：Before "It is important to note that, due to the fact that the buffer has a limited capacity, it has the ability to hold only a small number of entries." → After "Because the buffer is small, it holds few entries."
- hedge 堆叠：原"这可能也许大约会在一定程度上提升性能" → 改"这可能提升性能"。
- 保留不可压：原"方法在数据集 A 上的准确率为 93.2%，在数据集 B 上为 71.5%" → 不动（两个数字都是真信息，压缩会丢内容——句子长但不废）。

## 6.7 边界声明（ARS writing_quality_check）

此清单改进写作质量，**不是 humanizer**，不以骗过 AI 检测器为目标，目标是清晰、精确、多变的学术 prose。作者要求与目标 venue 规则优先，其次学科惯例。这些模式是供判断的非阻断提示，不是词汇禁令、标点配额、段落模板或通过/不通过分数。仅当确有清晰度/精确度/支撑问题时才改。保留正式字数限制、引用与证据要求、引语原文与授权的修改范围。

---

# §7 摘要

> 来源：ARS `abstract_writing_guide`。另见 §4.5（paper-writer 版 Abstract 契约：200–250 词、最后写、无引用无未定义缩写）与 §4.6 / §8（Supervisor 五句公式）。

## 7.1 长度与关键词规制（venue 声明的限制优先）

| Paper type | L1 摘要（zh-TW, CJK 字符） | L2 摘要（en, 词） | 每语言关键词数 |
|---|---|---|---|
| Standard | 300–500 字符 | 150–250 词 | 5–7 |
| Conference | 300–800 字符 | 200–500 词 | 5–7 |
| Extended abstract | 不声明 | 500–1,000 词 | 不声明 |
| Dissertation | 500–1,000 字符 | 至多 350 词 | 5–7 |

说明：IMRaD / literature_review / theoretical / case_study 读 **Standard** 行；conference 读 **Conference** 行；policy_brief **无摘要行**（交付物是 Executive Summary）。

## 7.2 摘要类型

- **Structured Abstract**：有显式标签分节，社科/医学许多期刊要求。节：Background, Purpose/Objective, Method, Results/Findings, Conclusion/Implications。
- **Unstructured Abstract**：单段流畅无标签，人文与部分社科常见。流：Context → Problem → Purpose → Method → Key Findings → Implications。
- **Extended Abstract**：会议投稿用的较长版，可含简短文献综述与初步结果。

## 7.3 五组件模型（英文，带句式）

**C1 Background（1–2 句）**：确立情境、点出问题。句式："[Topic] has become increasingly important because…" / "Despite growing interest in [topic], little is known about…" / "Recent developments in [field] have raised questions about…"。避免：以 "This paper…" 开头（太突兀）、泛化陈述（"Education is important"）、过长历史。

**C2 Purpose（1 句）**：陈述具体目标/研究问题。句式："This study examines [what] in [context]." / "The purpose of this research is to [verb] [object]." / "This paper proposes [framework/model] for [application]."。

**C3 Method（1–2 句）**：描述方法、数据、分析。句式："Using [method], this study analyzed [data] from [source]." / "A [design] approach was employed, involving [participants/data]." / "Data were collected through [instrument] and analyzed using [technique]."。

**C4 Findings（2–3 句）**：呈现关键结果，要具体。句式："The results indicate that [finding 1]. Additionally, [finding 2]." / "Three key findings emerged: (a)…, (b)…, and (c)…." / "The analysis revealed [main finding], with [specific metric]."。含：有则给具体数字（百分比、effect size）、最重要的发现（非全部）。避免："Results will be discussed"（摘要本身就是 discussion）、空泛发现（"significant results were found"）。

**C5 Implications（1–2 句）**：陈述意义/实践含义/建议。句式："These findings have implications for [practice/policy/theory]." / "The results suggest that [stakeholders] should [action]." / "This research contributes to [field] by [contribution]."。

英文摘要范例（教育）：
> Declining enrollment poses existential challenges for private higher education institutions in Taiwan, yet institutional responses remain poorly understood. This study examines the strategic adaptation patterns of 12 private universities experiencing enrollment declines exceeding 20% between 2018 and 2023. Using a multiple case study design, we analyzed institutional documents, enrollment data, and 36 semi-structured interviews with administrators. Three distinct adaptation strategies emerged: program consolidation (n = 5), niche specialization (n = 4), and merger pursuit (n = 3). Institutions adopting niche specialization demonstrated the highest enrollment recovery rates (mean = 12.3%). However, successful adaptation was contingent upon early action — institutions that initiated strategic changes within two years of enrollment decline showed significantly better outcomes than late movers (p < .01). These findings suggest that private institutions should adopt proactive monitoring systems and consider niche specialization as a primary survival strategy.
>
> **Keywords**: higher education, enrollment decline, private universities, institutional strategy, Taiwan

中文摘要五组件句式：C1 研究背景（"随着……成为……的重要议题" / "在……脉络下，……面临……的挑战" / "尽管……已受广泛关注，……仍缺乏系统研究"）；C2 研究目的（"本研究旨在探讨……" / "本文以……为对象，分析……的影响" / "本研究目的在于建构……的框架"）；C3 研究方法（"本研究采用……研究法，以……为对象，透过……蒐集资料" / "运用……分析……资料"）；C4 研究发现（"研究结果发现：(1)…；(2)…；(3)…" / "分析结果显示……。此外，……"）；C5 研究意义（"本研究对……兼具理论与实务贡献" / "研究结果可供……参考，并为……提供具体建议"）。

## 7.4 关键词选择

英文关键词构成：核心概念（主变量/construct，2–3）+ 情境（地理/机构/时间，1–2）+ 方法（若有特色，0–1）+ 领域（学科/子领域，1）。规则：小写（专名除外）；补充标题（勿逐字重复标题词）；用既有术语（查期刊关键词表）。中文同理，用正式学术术语、避免完全重复标题、可参考主题词表。

## 7.5 双语摘要质量清单

| 检查 |
|---|
| 两份摘要都覆盖全部 5 组件 |
| 摘要长度在上表规制内（按 pair 与 paper type） |
| 两份独立撰写（非翻译） |
| 关键发现在两语言间一致 |
| 定量数据在两版本间一致 |
| 每语言关键词数在规制内 |
| 关键词补充（非重复）标题 |
| 摘要内无引用 |
| 摘要内无未定义缩写 |

---

# §8 审稿与自检

> 两套审稿系统并列：**8.A Supervisor pre-submission-reviewer**（STEM/技术论文投前自审，五维度 + CRITICAL/MAJOR/MINOR 严重度 + forbidden patterns）；**8.B ARS 期刊式审稿**（criteria framework + 判断形式 + editorial 决策标准 + 三棱镜/反方自检 Devil's Advocate）。技术会议论文用 8.A，期刊/社科/人文投审仿真用 8.B，两者可叠加。§8.C 给跨两套通用的写作判断框架。

## 8.A Supervisor Pre-Submission Reviewer（技术论文投前自审）

输出不是重写，而是按严重度标注、带具体修复建议的 findings 清单；CRITICAL 项在解决前阻断投稿。

### 8.A.0 先定范式与 venue 契合

- **范式**（按研究方法判，不同范式"严重"的定义不同）：STEM/技术（CS/工程/材料/化学：重引言链、贡献-section 映射、baseline 覆盖、基于 ablation 的归因、图质量；benchmark 论文另查覆盖/可复现/污染；化学材料查表征完整性/纯度/对照/重复）；人文（重 thesis 是否显式可辩护、核心概念跨节稳定、文献真交锋、材料能否扛 claim；**不要求 baseline/ablation**，查子论证是否层层递进而非并列、结论是否超出材料）；实证社科（重操作化 RQ、抽样与数据源论证、统计匹配数据类型、结论受样本约束；理论论文"实验"读作"证明"）；金融/经济（重识别可信度、内生性处理、稳健性检验缺失即首轮红旗、经济显著性 vs 仅统计显著）；法律（重法条/判例号/holding 准确性——错误引用即 rejection-level）。范式不清先问作者，别用错尺子审。
- **venue 契合**：目标 venue scope 与论文明显错配是真实 rejection 风险，不是口味问题——标为 finding 并建议 2–3 个更合适 venue。

### 8.A.1 严重度分类（Severity taxonomy）

- **CRITICAL（阻断投稿）**：贡献不映射到 section；引言 flowchart 断裂；无真实世界 running example；终稿含栅格图；缺关键 baseline；超页数。
- **MAJOR（reviewer 首轮会标）**：3+ 段缺 topic sentence；em-dash 出现 5+ 处；某禁用 AI 词出现 3+ 次；Table 1 对比缺失；图表类型与数据不匹配。
- **MINOR（打磨）**：两句可拆的长句；默认 Matplotlib 样式；单处冠词错误。

严重度诚实双向：列一堆 MINOR 却漏掉唯一 rejection 级缺陷会给作者假信心；把口味问题夸成 CRITICAL 会毁信任。总体建议须匹配 findings：任一未解决 CRITICAL 禁止"ready to submit"；near-ready 需零 CRITICAL 且至多两 MAJOR。评分 9/10 需零 CRITICAL 且至多两 MAJOR。

### 8.A.2 五维度检查

**维度 1 宏观逻辑**（每处链断是 CRITICAL）：引言 flowchart 完整（Background/Limitations/Goal 或 Key Idea/Challenges/Methodology/Contributions）；贡献与方法模块、section 号一对一；实验验证论文主 claim 而非旁枝；Related Work 覆盖必要先行art；running example 跨 引言/方法/实验 一致；头条结果归因被隔离（ablation 分离核心机制与外围因素——routing 步、后处理、更强 base model、有利样本；无此 ablation 标 "attribution unverified" MAJOR）；claim 匹配证据（"solves" 比多数论文挣得的强，通常是 "improves"；"state-of-the-art" 需 benchmark 与条件；"we are the first" 要查或标）。检索可用时另做：Novelty 核验（提 2–3 组关键词检索最近 3–5 篇最相关，Related Work 已覆盖则定位成立，高相关未覆盖是 MAJOR "missed X, Author et al., Year"）；引用完整性（检索领域近期代表作与经典作对比参考文献，缺经典 baseline/奠基作/近期 survey 是 MAJOR）。检索结果只支撑 metadata 级判断，绝不从 snippet 引数字或方法细节。

**维度 2 写作细节**：每段有 topic sentence；段间平滑过渡、无孤儿段；段落不超 10 行（超则拆）；无重复/冗余段；Abstract 覆盖 problem/method/result。

**维度 3 英语语法**（非母语作者常犯）：冠词（a/an/the）；主谓一致（第三人称单数）；时态一致（Related Work 过去、method 现在）；被动语态过度；which vs that；句长（在 "Specifically," 处拆长句）；中式英语。

**维度 4 LaTeX 格式**：公式编号连续、每个编号公式被引用；图表有 caption 且 caption 详细（描述 finding 而非仅 setup）；引用用正确命令与不间断波浪号（`ResNet~\cite{X}`，绝不 `ResNet\cite{X}`）；label 用下划线不用空格/连字符（`\label{fig:system_overview}` 对，含空格或连字符错）；矢量图格式无栅格（PDF/EPS/SVG，终稿绝不插 PNG/JPG）；页数合规；图表在 prose 中先被引用再出现；dash 三型（hyphen `-` 复合形容词、en-dash `--` 数字区间、em-dash `---` 项目规则禁用正文）；引号用 LaTeX 规范 `` `` `` 开 `` '' `` 闭，绝不用直 ASCII `"`。

**维度 5 图质量**：矢量格式；缩放后字号够大；色盲安全调色板 + 双重编码；caption 自足且首句即 finding；无 chartjunk；motivated example 具体且能揭示失败；solution overview 的标签与 section 标题匹配。

### 8.A.3 Forbidden patterns（禁用模式扫描）

**Em-dash 误用**（项目规则：正文禁作句子连接，每处正文出现是 MAJOR，引语/代码内 MINOR）：
- 误用 A 连接两独立从句：Bad "… closes the research loop, from literature analysis to deployment." → Good（逗号+从属从句）"… closes the research loop, covering literature analysis, hypothesis generation, simulation, validation, and deployment."
- 误用 B 插入旁注：Bad "This approach, though simple, is highly effective." → Good（从属从句）"Although simple, this approach is highly effective."
- 学术写作里可接受的 em-dash 罕见，拿不准就不用；逗号/冒号/句号几乎能处理一切。

**禁用 AI 腔词汇**（某词 3+ 次是 MAJOR，单次 MINOR；case-insensitive 子串计数）：
- 创新夸张：innovative, pioneering, revolutionary paradigm, transformative framework
- 性能夸张：superior, surpass, excel, remarkable, unprecedented, achieves SOTA, breakthrough performance
- 贡献总结标记：general-purpose, is capable of
- 逻辑连接标记：notably, yet, yielding, at its essence
- 滥用动词：encompass, differentiate, reveal, underscore, surpass, exhibit superior capability, exceed, pave the way for, highlight the potential of
- 滥用短语：profound challenges（标准写作无此搭配）, stems from
- 滥用形容词/动词：rigid, impede
- 替换为中性技术动词：propose, introduce, design, present, show, demonstrate, report, observe。

**Chartjunk**（每处按严重度 MINOR/MAJOR）：3D 柱/饼、柱/点阴影、非编码连续变量的渐变填充、重网格线、装饰性交叉阴影、重复 caption 的图标题、超 6 项的图例（改分组）。

**Overclaim**（每处 MAJOR；reviewer 对引言 overclaim 记仇、整个评审周期累加成本）：无限定的 "state-of-the-art"（说在哪个 benchmark、什么条件）；"Comprehensive experiments" 当贡献（实验是预期，具体展示了什么？）；"Extensive analysis"（分析发现了什么，而非存在分析）；"We solve the problem of X"（通常是 improves 非 solves）；"We are the first to"（仔细核验，错了 reviewer 会引用）。

**Plagiarism 红线**（CRITICAL 阻断投稿）：绝不从他人论文（含作者自己前作而无显式复用声明）抄句子，涵盖 Related Work 对前作方法的概述、引言对前作的引用、与 baseline 论文自述相似的方法描述。Related Work/引言若过近转述前作，用自己的话重写。最终投稿建议用外部查重工具。

### 8.A.4 逻辑与结构失败模式（检测与严重度）

| 模式 | 检测 | 严重度 |
|---|---|---|
| 引言 flowchart 断裂 | 六段之一缺失 | CRITICAL |
| 孤儿贡献 | 贡献无 section | CRITICAL |
| running example 引言后被弃 | 方法与实验里搜不到该 example | MAJOR |
| 缺 leading text | 某 section/子节以密集段开头 | MAJOR |
| 缺 topic sentence | 抽查某段，主点不在首句 | MAJOR |
| 模块名不符 | 方法子节标题 ≠ 引言模块名 | MAJOR |
| Related Work 与 Limitations 矛盾 | 引言批评的方法在 Related Work 无批评地出现 | MAJOR |
| 段落超 10 行 | 长度检查 | MINOR |
| 段落少于 2 句 | 长度检查 | MINOR |

四条结构规则：**Logic First**（每句有目的、每两句有连接、每 claim 带证据、每批评引据——最高优先级，逻辑铁则强 prose 也补不了）；**Self-contained**（论文不借外部材料即可基本读懂：每缩写/符号首用定义、每被引方法用一句解释后再用、图 caption 脱离正文可读）；**Leading Text**（每 section/子节/段以一句导语开头，陈述目标、预览结构、连接前文）；**Running Example**（引言 P1 的例子应在方法作走查、实验作案例、结论可选收尾；只出现在引言是叙事未围绕单一锚点的信号）。段落纪律：首句 topic sentence、3–8 句、收尾句作结或搭桥、一段一题。

### 8.A.5 各节审稿公式（section guides）

**Abstract 五句公式**：①解决什么问题（情境+意义）②为何值得解（无人做过，或现有失败）③挑战是什么（须具体，是问题的挑战非方法的）④如何解决（方法名+关键组件，对应挑战）⑤效果多好（真实数据集+具体数字+代码链接）。常见病：what/why 太抽象、缺挑战句、结果句无具体数字、首句炒作词（revolutionary/groundbreaking 读作心虚）。

**Introduction 六段公式**：见 §3.A（P1 问题+motivating example；P2 现有方法与局限、高度浓缩至多三条；P3 问题本质与硬约束、目标或 Key Idea；P4 关键挑战、问题的挑战非方法的；P5 解决方案概览、与挑战一对一；P6 贡献 3–4、各映射 section）。关键约束：吸引 reviewer（多半决定接收）、凸显新颖性与技术深度、显式陈述与现有工作的差异、写论文自己的想法（他人工作归 Related Work）、术语精确。

**Problem Formulation**：三步——用 prose 描述问题让读者懂 scope；给带记号与公式的形式定义；用具体例子锚定理解。关键约束：一篇解一个问题，强 running example 胜过额外形式机器。

**Framework/Methodology**：组织原则 overall-to-detail（先架构后组件，每组件子节重复此模式）：架构概览（读完高层理解技术）→工作流走查（端到端追踪输入）→简单组件（Framework 节内联描述）→复杂组件（此处高层、细节留专节）。必备：显式陈述新颖性与贡献、总体架构图、无新颖性组件最小化覆盖、后续子节按新颖性排序（最强先）、自足+良好图示+每子节导语。避免：详述为何拒绝替代方法（归 Related Work 或 ablation）、前作记号碎片混入本文记号、符号跨子节漂移。

**Experiments**（过去时）：设置——先陈述实验目标、至少三数据集、指标命名并论证、baseline 谨慎选（明显 baseline 不可省；若引用证明 A 胜 B/C 则只需 A 并解释）。总体对比——先对所有 baseline 端到端比、分析前先陈述指标、陈述增益→解释原因→提炼发现。Ablation——评估每个提出组件的贡献；三组件 A/B/C 报 All、-A、-B、-C；变关键超参。必备：真实数据集与有说服力 baseline、显式陈述结论（实验证明了什么、为何）。

**Related Work**（位置：若论文依赖前作理解则 Section 2；若自足则倒数第二节，强论文首选倒数第二）：用自己的话概述（绝不抄句）、公允署信不过度批评、聚焦高层概述、自足并解释与相关工作的差异、按方法类别分组再陈述差异（最相关工作直接批评，次相关少批评多致意）、引用用会议缩写（SIGMOD/VLDB/ICDE/TKDE）。

**Conclusion**（现在完成时 we have shown/proposed）：总结贡献与意义，不重复引言（引言面向未读者，结论面向已读完者）；以含义/未来方向 1–2 句收尾，避免空泛"impact"。

### 8.A.6 Integrity gate（投前内部自检，静默跑，不打印逐门报告）

[inspection] 类（从文本核验）：每条 finding 引具体文本（句/短语/图名），无"引言不清"式空话；每条 CRITICAL 有具体修复建议而非"整体重写"；无捏造引文（只用材料里真有的文本）；严重度遵循分类（不因口味标 CRITICAL）；语法 finding 引具体语法规则；最终评分匹配 CRITICAL+MAJOR 计数（9/10 需零 CRITICAL 且至多两 MAJOR）。[attestation] 类（声明已跑过并说明范围）：禁用词扫描对全文而非抽样跑完；极长论文声明分块策略。

## 8.B ARS 期刊式审稿（criteria framework + editorial 标准 + 反方自检）

> 来源：ARS `review_criteria_framework`、`quality_rubrics`、`editorial_decision_standards`、`review_quality_thinking`。适用：期刊/社科/人文的审稿仿真与投前预审。**不做数值打分或聚合**：用绑定于具体 criterion 的类别判断。

### 8.B.1 通用审稿维度与判断形式

| 维度 | 核心问题 |
|---|---|
| Originality | 相对相关文献与目标 venue，论文做了什么可辩护的贡献？ |
| Methodological Rigor | 设计、执行、分析、报告能否支撑所下推断？ |
| Evidence Sufficiency | 每个 material claim 是否有恰当类型/质量/相关性/覆盖的证据？ |
| Argument Coherence | 问题、gap、问题、方法、发现、含义是否构成可追溯的论证？ |
| Writing Quality | 推理是否传达得足够精确以供解读与核验（不把语言打磨等同研究质量）？ |
| Literature Integration | 是否批判性整合了其问题/替代/贡献所需的文献？ |
| Significance & Impact | 所声明的含义是否源于证据并对所述受众要紧？ |

每个适用维度用 `EXCEEDS` / `MEETS` / `PARTLY_MEETS` / `DOES_NOT_MEET` / `NOT_ASSESSED`，并附：criterion 来源、evidence anchors（具体稿件位置或有界的"缺失"锚点）、rationale（所引证据如何关乎该 criterion）、uncertainty/scope limit、是否 decision-bearing 及原因。这些标签绑定具体 criterion，**不得转成点数、权重、总分、百分比或隐含排名**。

### 8.B.2 论文类型专属 criterion（增补）

- **Empirical**：假设清晰（可测、与理论一致）、变量操作化定义、内部效度（混淆与替代解释）、外部效度（泛化 scope 受支撑）、统计报告完整（effect size/不确定性/假设/排除）、结论保守（不超出设计与数据）。
- **Theoretical/Conceptual**：概念定义精确、论证逻辑结构（前提→推断→结论链完整）、反论处理、理论新颖性（推进而非改名）、可测性（能生成可区分命题）。
- **Literature Review/Meta-analysis**：检索策略（充分且可复现）、纳入/排除标准（清晰、论证、一致应用）、偏倚风险评估、异质性处理、综合方法、发表偏倚。
- **Case Study**：案例选择论证、抽样逻辑（理论/分析扎根）、三角验证、情境细节、transferability（超案例的 claim 有界且论证）、研究者反身性。
- **Policy Analysis/Brief**：政策问题定义、利益相关者分析、政策选项分析（显式标准比较）、可行性评估、证据质量、非预期后果。

### 8.B.3 判断形式（quality_rubrics 必填字段）

每个适用维度报：| Criterion 来源 | Judgement（五值）| Evidence anchors | Rationale | Uncertainty/scope limit | Decision bearing? |。

Calibration 状态默认 `NOT_CALIBRATED`（无匹配当前领域/类型/venue/rubric/配置/模式的经验目标 profile 时）。证据不足判断时用 `NOT_ASSESSED` 或陈述不确定；不要取中点或平均 reviewer 制造虚假精确。关于证据充分性：**无通用最小来源数、无通用同行评审来源比例**，仅当目标 venue/报告标准/protocol 显式要求时才用数值要求并引该权威，不越 scope 泛化。

### 8.B.4 常见审稿陷阱与纠正纪律

| 陷阱 | 纠正纪律 |
|---|---|
| Hypercriticism | 承认真实优点、区分 decision-bearing 发现与 copyediting、避免 finding 配额 |
| Confirmation bias | 主动找反证与合理替代解释 |
| Preference projection | 问作者方法是否回答问题，而非是否是 reviewer 偏好的方法 |
| Paradigm bias | 用适配论文范式与类型的 criterion |
| Prestige bias | 评稿件证据，不评机构/作者地位 |
| Novelty bias | 判所声明贡献；复制与边界测试可有价值 |
| Length bias | 评证据与论证覆盖，不评页数/引用数 |
| Language discrimination | 把"意义问题"与非母语措辞/表层打磨分开 |

建设性反馈原则：①具体（指出错在哪、在何处）②解释为何关乎某命名 criterion ③有解时提相称可行的补救 ④区分必需修订与可选建议 ⑤陈述不确定性与 reviewer scope 限制。

### 8.B.5 Devil's Advocate 三棱镜 + 反方自检（review_quality_thinking）

每篇论文同时过三棱镜：

**Lens 1 内部效度**——"证据支撑 claim 吗？"：①中心 claim 是什么？②给了什么证据？③从证据到 claim 有逻辑链吗（warrant）？④作者没考虑的替代解释？⑤删掉任一单条证据论证会崩吗？若 ⑤ 是，论证依赖单一 linchpin——标出来，贡献只和那一条证据一样强。

**Lens 2 外部效度**——"这在本研究之外要紧吗？"：①目标人群是谁？②样本代表该人群吗？③��件可复现吗？④在不同情境/文化/时间下成立吗？⑤作者没提的边界条件？启发：拿稿件声明的泛化 scope 对比其抽样框——一校一国的样本不能无限定地 claim "general"。

**Lens 3 贡献**——"So what?"：①这篇之前我们知道什么？②之后呢？③delta 有意义吗（不只是统计显著）？④谁因知道此而受益？⑤它开启了什么新问题？启发：若一句话说不出 delta，要么贡献弱要么没传达清——两者都是值得写的审稿观察。

反方自检陷阱：方法隧道视野（只批方法忽略问题是否要紧——先过 Lens 3 再 Lens 1）；Novelty bias（复制有价值，按执行质量评）；Expertise projection（按所选方法自身评）；Positivity-severity 摇摆（评论太客气、终判太狠——在打磨评论前先锁定 criterion/证据/类别判断）；见树不见林（列 20 个小问题漏掉唯一致命缺陷——永远先陈述最重要的那一个）。

起草审稿后的校准问题：①这篇原样发表会误导读者吗？（是→Major Revision 或 Reject）②作者能在一个修订周期内合理解决我的顾虑吗？（否→Reject）③我对这篇比对自己的工作更苛刻吗？④我承认了找到的每个真实优点、且没编造任何优点吗？⑤即便 reject，我的审稿能帮作者改进吗？

### 8.B.6 Editorial 决策标准（四值）

决策对称与 register 独立：Accept 与 Reject 承担同等证据负担（Accept 需对每个 criterion 的正面锚定核验，与 Reject 需失败的锚定证据一样）；决策随 criterion 不随分布（不锚定接收率/期望分布）；tone 规则只管措辞，绝不降低 finding 严重度或软化决策。**无数值总分阈值**；一个维度的强判断不能算术抵消另一维度的 decision-bearing 失败。

- **Accept**：每个适用核心 criterion 正面核验；无未解决 decision-bearing 弱点；至少 3/4 reviewer 建议 Accept 或 Minor；无未解决重大学术问题。可含小 copyediting 建议，无需再送审。
- **Minor Revision**：根本上可接受、剩余问题有限；无需重构核心论证/方法；至少 3/4 reviewer 建议 Accept 或 Minor；2–4 周可解决。典型项：补少量引用、澄清方法细节、改善论证清晰度、修引用格式、补局限讨论、调结论措辞避免 overclaim。
- **Major Revision**：一处或多处 material 弱点需实质修订但可修（非致命）；至少 2/4 reviewer 建议 Major 或更好；6–8 周工作。典型项：重分析数据、大改文献综述、补数据采集、重组结构、修重大方法缺陷、强化理论框架、加稳健性检验。通常最多 2 轮 Major。
- **Reject**（满足任一可触发）：某核心 criterion 根本不可修复失败；修订也无法适配此 venue；至少 3/4 reviewer 建议 Reject。子类型：Out of Scope（荐更合适期刊）/ Fundamental Flaw（荐重设计）/ Insufficient Contribution（荐如何强化贡献）/ Premature（荐具体改进方向）/ Resubmit Encouraged（有潜力但需根本重构，给详细重构建议）。即便 Reject 也须：确认真实优点（不编造赞美来软化）、给具体改进建议、scope 问题荐更合适期刊、保持专业尊重语气。

决策矩阵（基于 reviewer 建议，节选）：全 Accept→Accept；Accept+Accept+Accept+Minor→Accept(带建议)；含两个 Minor 两个 Accept→Minor；全 Minor→Minor；Minor+Minor+Major+Major→Major；Major+Major+Major+Reject→Major(最后机会)；Major+Major+Reject+Reject→Reject(鼓励 resubmit)；全 Reject→Reject。特殊：均分裂（Accept+Accept+Reject+Reject）由 synthesizer 深析分歧、按仲裁原则（证据优先、专长优先）解决，真正不可解的分裂记录异见并让作者在修订中回应，不以"向更严判四舍五入"为策略；单一 outlier（Minor×3+Reject）仔细查 Reject 理由，成立且他人漏则升 Major，不足则维持 Minor 但在决策信里提及。1–5 confidence 字段仅为 reviewer 自报 scope 与不确定性，不是概率/投票/机械权重。

决策综合（跨维度）：保留分歧与非补偿性弱点；报告①已正面核验的 criteria ②未解决 decision-bearing criteria 及证据锚点 ③可修复性与所需工作 ④material 不确定性/reviewer scope 限制 ⑤据适用决策标准得出的建议。decision-bearing 失败不能被别处优点抵消；reviewer 分歧须可见而非被平均掉。

## 8.C 写作判断框架（跨两套通用，ARS writing_judgment_framework）

**清晰度测试**：对每段问"删掉它论文还通吗？"——是且无损→删；是但丢情境→留但保持短（支撑段）；否、论证会断→load-bearing 段，值得最仔细打磨。启发：多数 AI 生成文本因每段等权而过不了此测试；load-bearing 段多稿，支撑段一稿。

**读者旅程**：任意处读者都应能答——①我在哪？（结构、signposting）②我为何在此？（连到研究问题）③我该带走什么？（本节的点）④我往哪去？（过渡逻辑）。任一不清即需修订，无论内容多准。

**"So What"层级**：Introduction→为何我该在意此题？（用真实后果或知识缺口钩住）；Literature Review→我们已知的缺什么？（建向 gap，别只总结）；Methodology→我能信这些结果吗？（展示严谨、前置承认局限）；Results→你到底发现了什么？（先 finding 后统计检验）；Discussion→这对领域意味什么？（连回 gap、清楚陈述 delta）；Conclusion→我该记住什么？（一句话抓住贡献）。

**修订决策矩阵**（据 reviewer 反馈）：说"不清"→总是重写求清（零成本）；说"缺引用"→相关才加（查是否真填缺口还是自引推广）；说"方法错"→评估、论证或改（方法可辩护则用证据论证，否则可能需 Major）；说"不够新"→强化 framing（重框贡献，别加无谓分析）；说"太长"→逐段过清晰度测试、狠删。









