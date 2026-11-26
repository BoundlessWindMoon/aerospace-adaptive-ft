# 学位论文写作优化 Workflow（固化）

逐节优化 `aerospace-adaptive-ft` 论文正文的标准流程。结构与立意默认已定，不在本流程内。

**两个 skill 库位置**
- Supervisor-Skills：`/home/users/wangtianyu15/wtyWorkspace/Supervisor-Skills/skills/`
- ARS：`/home/users/wangtianyu15/wtyWorkspace/academic-research-skills/`

## 阶段（依赖优先，逐节按此序）

| 阶段 | gate（通过标准） | 用哪个 skill | 怎么跑 | 产出 |
|---|---|---|---|---|
| 1 证据 | 每个 claim / 图 / `[n]` 有真实可核来源 | ARS `deep-research/SKILL.md`（arXiv/Crossref/OpenAlex/SemanticScholar/中文文献 API 协议） | subagent | claim→来源映射 + 核验状态 |
| 2 成稿 | 有可用正文、叙事链成立 | Supervisor `intro-drafter` / `paper-writer` | subagent | 段落正文 |
| 3 打磨 | 用词/语体/去 AI 味 | Supervisor `paper-polish` + ARS `academic-paper/references/{academic_writing_style,writing_quality_check}` | subagent | 打磨稿 |
| 4 审稿 | 冻结稿审一次、判决不变 | Supervisor `pre-submission-reviewer`（主）；ARS `academic-paper-reviewer`（可选二审） | subagent | 问题清单→就地改好 |
| 图 | 三张图设计/核验（独立后置轨） | Supervisor `figure-designer` / ARS `statistical_visualization_standards`+`vlm_figure_verification` | subagent | 图与图注 |
| 格式 | 引用格式/中文 APA/AI 披露（全文级后置） | ARS `academic-paper` citation-check / format-convert / `apa7_chinese_citation_guide` / disclosure | subagent | 终稿格式 |

## 操作铁律

- 每节按 **证据 → 成稿 → 打磨 → 审稿** 走；图与格式作为独立后置轨，不阻塞正文。
- **每个 pass 用 fresh-context subagent 跑，一次只喂一个 skill，不混用**（混多个 skill 会产生奇怪组合）。
- **证据前置**：措辞定稿前先把 `[n]`、图、关键数字的来源坐实；成稿里不留占位标记。
- 不编造任何数字/引用/机制；作者自测数据等真实锚点原样保留。核验不到的引用直接说没有，不许凑 DOI。
- 审稿放最后、只审冻结稿、审一次；以"判决不变"为停点，深度按硕士答辩校准，不按顶会。
- 结构/立意默认已定，不在本流程内；如需变更，单独回到骨架阶段处理。

## 1.1 研究背景 — 当前进度

- 成稿 ✓ · 打磨 ✓（Supervisor paper-polish + ARS academic-paper 两视角）· 审稿 ✓（pre-submission-reviewer）
- 证据 ☐（进行中）· 图 —（暂缓）· 格式 —（全文级后置）
- **待作者定**：段1"约二十分之一"与真实数据 500 GB / 20 GB（≈1/25）口径不一致，未私改。

