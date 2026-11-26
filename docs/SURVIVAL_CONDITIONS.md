# 冗余在编译优化下的存活条件：SSA 级形式化（P4 理论件）

**Date**: 2026-11-20（v2，吸收一轮对抗理论审查）
**状态**: 理论稿 v2。v1 → v2 的修正：显式公理化（§2 分析类与假设）；oracle 从"充要"降级为限定适用范围的可审计判据（§6）；launder 构造选择补对比论证（§3）；逐 pass 表补 SCCP/CVP/JumpThreading/SimplifyCFG/IPO/LoopUnroll（§4）。
**配套**: 失效实证与四点对抗见 `docs/KILL_ARGUMENT.md` P4 节；测试协议（COAST 交叉验证、LLVM 版本矩阵）见 §7–8。

---

## 1. 对象与问题

编译期注入的软件冗余（EDDI/SWIFT/TMR/DMR 一族）在 IR 上是一个三元组 $R=(O,S,C)$：

- $O$：原计算链（SSA DAG，叶子为常量/参数/load，内部节点为纯算术）
- $S$：影子链（与 $O$ 结构同构的克隆，$|S|$ 份）
- $C$：校验（消费 $O$ 与 $S$ 的结果，产出到某个汇）

**问题**：$-O3$ 之后 $R$ 还剩多少是真的？两种失败：
- **存活失败**（假保护）：$S$ 被优化器折叠进 $O$，机器码里冗余根本没执行（实测：标量影链 packed fmadd 计数与 native 相同，24=24）；
- **生成失败**（静默零保护）：冗余生成器自以为注入了，实际产出 0 条冗余指令（实测：in-pass PassBuilder 不带 TargetMachine 时向量化器退化，全内核 zmm=0）。

## 2. 分析类与公理（Assumptions）

本文所有谓词相对一个**显式声明的分析类**求值，不做无界"任何优化器"的全称声明。

- **A1（折叠通道）**：IR 级消除冗余值的通道只有两类——(i) **同余闭包类**：值编号（GVN/NewGVN/EarlyCSE）与建立在其上的常量折叠（SCCP/ConstantFold）；(ii) **路径敏感值蕴含**：由支配分支条件推出值相等的 pass（CorrelatedValuePropagation、JumpThreading、NewGVN 的 predicate-info 组件）。
- **A2（asm 不透明公理）**：带副作用的空 inline-asm（`""`, `"=r,0"`, `hasSideEffects=true`）对一切现行 IR 值分析不透明（其语义在 IR 表达式语言之外，分析对它保守）。**注意：LangRef 不承诺这一点，它是社区惯例（Google Benchmark `DoNotOptimize` 同款），本文将其列为公理而非定理**；版本矩阵（§8）实测的就是这条公理在各版本是否仍成立。
- **A3（求值闭包）**：谓词在固定 CFG 与固定函数属性闭包下求值；IPO（function-attrs 推断、内联、DAE）改变这两个闭包时谓词需重新求值（§3、§4 给出稳健性条件）。

## 3. 核心引理：同余通道的折叠条件

值编号 $VN$ 自底向上构造（Alpern–Wegman–Zadeck）：纯节点 $VN=f(\text{opcode},VN_1,VN_2)$；load $VN=g(VN(\text{ptr}),\text{clobber})$；常量/参数为自身。

**引理（叶全等 ⇒ 同余通道可折叠）**：若 $S$ 与 $O$ 的每对对应叶子 $VN$ 相等且 clobber 相同，则两链每层内部节点同余，$S$ 可经同余通道折叠进 $O$。

**逆（一叶破 ⇒ 同余不可证，非"折叠不可发生"）**：若某叶子对 $VN$ 不可证相等，则该叶子后继子树内同余**不可证**——这是分析的失败声明，不是折叠不可能性定理。两个边界情况：
- **语义简化再收敛**：`mul(x,0)`、`select(true,a,b)` 这类节点两边可各自塌缩成同一常量，同余在破叶下游被重新建立。但这恰好是良性情形：**不执行的计算本来就不会被故障打中**——正确表述是"被折叠掉的子树退出保护范围"，而非存活失败。保护范围 = 实际执行的计算。
- **发散简化**：$O$ 侧 load 携带 `!range`/`!invariant.load` 等元数据而 $S$ 侧（asm 结果）不携带时，两边 known-bits 简化不同步，$O$/$S$ 的"结构同构"前提被打破。这不妨碍存活，但影子构造器应避免给 $O$ 侧引入影子侧没有的元数据通道。

由于常量与参数天然同 $VN$，**影子链上唯一可能打破同余的叶子是 load**（让指针操作数 $VN$ 不可证相等的唯一叶子类型）。特例：常量全局地址的 load 还另有一条折叠通道（`ConstantFoldLoadFromConstPtr` 直接折成初始化值）——它是**最需要** opaque 处理的叶子，不是可豁免的特例。

**路径敏感通道的补谓词**：影子值不得出现在"支配条件可证其与 $O$ 相等"的下游（CVP/JumpThreading 在此可合法用 $O$ 替换 $S$）。我们的构造天然满足：校验比较的结果只喂 commit call 实参，不作为支配 $S$ 使用的分支条件。

## 4. 两个谓词

$$\text{Survives}(R) \equiv \text{LeafBreak}(R) \wedge \text{EscapeRooted}(C) \wedge \text{NoDominatingEquality}(R)$$

- $\text{LeafBreak}(R)$：$S$ 的每个 load 叶子的指针与 $O$ 对应指针，对 A1(i) 类分析不可证 $VN$ 相等（经 opaque 构造）。
- $\text{EscapeRooted}(C)$：校验值到达副作用汇，且**该汇的副作用属性对属性推断与内联不可消除**（外部定义 / asm 实现）。模块内定义的 commit 若被 function-attrs 推出 `memory(none)` 或被内联成空体，则后一次 ADCE 可合法杀链——谓词会在管线中途从真变假（违反 A3）。
- $\text{NoDominatingEquality}(R)$：§3 的路径敏感补谓词（A1(ii) 通道）。

$$\text{Correct}(R) \equiv \text{MemEquiv} \wedge \text{CheckSound}$$

- $\text{MemEquiv}$：运行时两指针同地址、同 clobber（MemorySSA 同一版本）。
- $\text{CheckSound}$：校验比较的是对应值（接线正确）。**本形式化不刻画 CheckSound 的验证方法，见 §6 的诚实边界**。

**张力**：存活要求编译器**证不出**相等，正确性要求运行时**实际**相等。launder 正卡在这个张力点上。

## 5. launder 构造的选择（对比论证）

"最小构造"只能在约束下声明：**(i) 对 A1 全类语义不透明；(ii) 零运行时代价；(iii) 不阻断向量化**——三约束下我们所知的最小构造是带副作用的空 inline-asm。候选对比：

| 构造 | (i) 不透明 | (ii) 零代价 | (iii) 可向量化 | 判定 |
|---|---|---|---|---|
| 空 inline-asm `"=r,0"` + sideEffects | ✓（A2 公理） | ✓（后端 nop） | ✓（不挡 SLP/LV 对数据的处理） | **采用** |
| `llvm.launder.invariant.group` | ✗ 两处不足：`memory(none)`，两个相同调用自身可被 CSE 合并（正是我们实测过的"无副作用 launder 被合并"失效）；且按 LangRef 返回值与参数 MustAlias，只击败 `!invariant.group` 转发通道，不击败通用 AA 的 load 值转发 | ✓ | ✓ | 语义不够强，弃 |
| volatile load | ✓ | ✓ | ✗ volatile 不可向量化，直接撞 lane 方案；且引入排序语义、禁 LICM | 代价维度过重，弃 |
| 外部恒等函数 call | ✗ 被内联即回到原点；不内联有真实 call 开销；IPO 可推断属性 | △ | ✓ | 弃 |
| `ptrtoint`/`inttoptr` 往返 | ✗ InstCombine 看穿 | ✓ | ✓ | 弃 |
| `restrict` 承诺 | ✗ no-alias 是不等承诺，与"可证相等"正交 | ✓ | ✓ | 无效 |

副作用属性的必要性（`AdaptiveFTPass.cpp:3667` 实测）：无副作用的两条相同 asm 调用自身可被 CSE 合并，指针回到可证相等，LeafBreak 在 launder 层被撤销——这是引理的直接推论。

## 6. 真假保护 oracle（限定适用范围的可审计判据）

对**复制族方案**（DMR/TMR/EDDI/SWIFT，不含 ABFT/AN 码/时间冗余——这些族的冗余算术与主计算不成方式数比例，本判据必要性不成立）：

$$\text{真实保护的可审计判据} = \underbrace{\frac{\#\text{机器码冗余算术}}{\#\text{原计算算术}} \ge \text{方式数下限}}_{\text{排除存活/生成失败}} \;\wedge\; \underbrace{\text{FI 下 SDC 显著下降}}_{\text{声明故障模型与统计功效}}$$

**oracle 不排除的失效类（诚实边界）**：
- **CheckSound 部分错接**：影子 lane 错接（如 4 路影子同取 lane 0）时，机器码计数满足、FI 下 SDC 仍显著下降（部分故障面被检），但保护不健全。oracle 不覆盖接线健全性；补法=故意的错接阴性对照实验（错接构造必须被 oracle+FI 揪出），列入协议 A。
- 故障模型外的 fault class；
- 采样统计功效极限（200 trials 区分不了 90% 与 99% 覆盖率）。

相对 ASP-DAC'26 的覆盖率分析（自认"充分非必要一阶近似"），本判据在其适用域内同时排除"假阳性存活"与"假阴性存活"，是方法论增量——但声称范围就限于这个域。

## 7. 逐 pass 判定表

| pass | 通道 | 对 $R$ 的作用 | 存活条件 | 实测状态 |
|---|---|---|---|---|
| GVN / NewGVN | A1(i) | 同余折叠 | LeafBreak | 已实测（24=24 假保护；launder 后存活） |
| EarlyCSE | A1(i) | 支配域内同余 | 同上 | 同 GVN |
| SCCP / IPSCCP | A1(i) | 常量传播；全常量输入时双链同塌（良性，退出保护范围）；可证校验结果常量→分支折叠 | LeafBreak（asm 在稀疏格上为 unknown，传播天然阻断） | 机理推断 |
| InstCombine | A1(i) | 模式折叠（`xor(x,x)→0`、shuffle 窄化） | 校验两侧不可证相等；冗余 lane 由 opaque load 构造 | 已实测（wide-DMR 无 launder 时高半被折叠） |
| CVP / JumpThreading | A1(ii) | 支配条件蕴含的值相等→路径敏感替换 | NoDominatingEquality | **v2 新增谓词，待实测** |
| SimplifyCFG | A1(ii) 耦合 | 折叠校验分支→撤销"到达" | 归约到 LeafBreak（条件可证恰被 LeafBreak 排除） | 机理推断 |
| DCE / ADCE | 活性 | 杀不到达副作用汇的链 | EscapeRooted（含汇属性稳健性条款，§4） | 设计内满足 |
| DSE | 死存储消除 | 杀不可读 store | 逃逸内存 store 口径 | 设计内满足 |
| Inlining + function-attrs + DAE | A3 闭包 | 改变汇的副作用属性/跨边界杀影子中间值 | 汇属性不可推断（外部定义/asm） | **待实测** |
| LICM | — | 外提，不合并异 $VN$ | 中性 | 已实测（循环不变 delta 被提出，无害） |
| LoopUnroll | — | 克隆（asm 副本间不可 CSE）；不对称展开会扰动 §6 计数口径 | 中性（计数口径需分函数/分循环核对） | 已实测无害 |
| GVNHoist / PRE / LoopDeletion | — | 不合并异编号 | 中性 | 机理推断 |
| SLP Vectorizer | 同构子树合并 | 结构同构且叶子同类型时合并；launder 使叶子 asm-call ≠ load，同构破坏 | LeafBreak 的推论 | 文献观察（COAST 后端合并 TMR）；IR 级未复现，**证据等级：待验证** |
| LoopVectorize | （使能侧） | 合法即可向量化，免费造数据并行 lane | 与存活正交 | 已实测（generic DMR 覆盖 29 函数） |
| 后端 MIR（SelectionDAG/Machine CSE） | 未刻画 | 同构机器子树合并 | **开放项**——恰是 ASP-DAC'26 宣布的 future work | 下一步边界 |

## 8. 三个实测失效模式的谓词解释

| 失效 | 现象 | 谓词解释 |
|---|---|---|
| 标量影链假保护 | fmadd 24=24，SDC 不降 | LeafBreak 不成立（叶子全共享）→ 引理保证同余通道全链折叠 |
| 无副作用 launder | 影子仍折叠 | launder 自身被 CSE 合并，LeafBreak 在指针层被撤销（§5） |
| in-pass 无 TargetMachine | zmm=0，SDC 不降、时间虚低 | 生成失败：TTI 退化→向量化器不工作→无数据并行形态。oracle（§6）的机器码计数项可直接检出此类失败 |

## 9. 测试协议 A：COAST 交叉验证（P4 补强②）

目的：把"自证"变成"判据在第三方系统上的预测命中率"。COAST 在 `_refs/coast`。

**预测先行**（实验前冻结；每条标注证据等级）：

| COAST 配置 | 谓词预测 | 依据与等级 |
|---|---|---|
| TMR 全复制（保护 pass 排在 IR 优化之后） | IR 级存活；后端 SLP/Machine CSE 可能合并同构子树 → 机器码算术 < 3× 预期 | §7 SLP 行；等级：文献观察+机理推断 |
| store 不同步（默认，假设内存 ECC） | sync 点 call 满足 EscapeRooted → 存活 | §4；等级：构造分析 |
| 错接阴性对照（人为改坏 sync 接线） | oracle+FI 必须揪出（检出率掉或 SDC 不降） | §6 边界；等级：实验设计 |

核对：oracle 双条件 + FI 裁判层实测。产出 = 预测命中/未命中表；未命中即谓词需修正的点，本身就是发现。

## 10. 测试协议 B：LLVM 版本存活矩阵 + 谓词的机械证书（P4 补强③）

- **版本矩阵**：LLVM 15/17/19 × gemm/heat3d/jacobi2d/seidel2d/cholesky × native/generic-DMR/wide-DMR；oracle 双条件。通过判据：各版本存活判定同号（时间税可异——成本维度版本敏感，不影响存活谓词）。**实测的核心是 A2 公理在各版本是否仍成立**（§2 已声明其为公理而非定理）。
- **机械证书**（谓词从描述性变操作性的关键工件）：一个 harness——对注入后 IR 单独重跑 GVN/NewGVN/EarlyCSE/CVP，diff 前后影子指令存活率。谓词预测存活 ⇒ harness 应报 100% 存活；预测折叠 ⇒ 复现折叠。这把"不可证"从名词变成可机械检查的证书，也是 §9/§10 所有实验的共用工具。

## 11. 与最近工作的差异化（一段话版）

ASP-DAC'26（Baroffio et al.）枚举 101 个 pass 做覆盖率扫描，回答"哪个 pass 有害"并直接删 pass 防御，自认一阶近似；EDCC'26《The Compiler Stole My Fault Tolerance》立题"没有 idiomatic 方法标注 intentional redundancy"但无解法。本文回答下一层：**折叠的两类通道与同余通道的折叠条件（§3 引理）、存活-正确性张力与构造选择空间（§4–5）、以及复制族可机械审计的判据（§6+§10 证书 harness）**。差异化 = 机理 + 结构性防御 + 操作化判据，对标 = 量化 + 删 pass + 一阶近似。

## 12. 明确的边界（Threats to Validity 材料）

- 谓词相对 §2 的分析类与三条公理求值；A2（asm 不透明）是社区惯例非 LangRef 承诺，其失效风险由版本矩阵监控
- 覆盖 IR 级；后端 MIR 级存活未刻画（§7 开放项）
- 基于 LLVM 语义；GCC（ dominator 树值编号）语义同构但未验证
- 语义简化再收敛使被折叠子树退出保护范围（§3）——覆盖率口径需声明"保护范围=实际执行的计算"
- CheckSound 不由形式化与 oracle 覆盖，靠阴性对照实验补
- 存活≠高效：开销是 P2 资源轴的事
