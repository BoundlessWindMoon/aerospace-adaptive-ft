# P4 编译存活条件机械验证与 COAST 交叉测试结果

**日期**：2026-12-03  
**脚本**：`experiments/roadmap/verify_survival_predicates.py`  
**数据**：`results/opt/roadmap/p4_predicate_matrix.csv`、`results/opt/roadmap/p4_pass_lane_oracle.csv`

---

## 1. 结论

- **存活三谓词必要性**：`Survives(R) ⇔ LeafBreak(R) ∧ EscapeRooted(C) ∧ NoDominatingEquality(R)` 缺一即折叠。关掉 `LeafBreak` 在 `EarlyCSE/GVN` 下由 8 条算术折叠回 4 条；关掉 `EscapeRooted` 在 `inline + function-attrs + ADCE` 下由 8 条删回 4 条；违反 `NoDominatingEquality`（前置相等分支支配后续影子计算）在 `GVN/NewGVN/CVP` 下由 8 条折叠回 4 条。
- **候选屏障构造筛选**：`readnone` 纯内联汇编、`@llvm.launder.invariant.group`、`ptrtoint/inttoptr` 往返在 `GVN`/`InstCombine` 下均退化为 4 条；带副作用空内联汇编 `asm sideeffect "", "=r,0"` 在全部 8 条 IR/后端流水线中 100% 保留目标算术且不生成额外机器指令。
- **第三方框架 COAST 交叉验证（关键新发现）**：COAST（`third_party/coast`）无 `LeafBreak`，依赖“把保护 Pass 排在 `opt` 最后、直接送 `llc`”的顺序规避。实测在 LLVM-15 默认后端 `llc -O2` 下：
  - `-noMemReplication` 模式（共享基址二次 load，预期 12 条 FP 算术）：被 SelectionDAG CSE 直接折叠回 **4 条**，多数决指令完全消失；
  - 完整克隆归纳变量 PHI + GEP 模式（预期 12 条）：逃过了旧 `GVN`（保留 12 条），但被 **`NewGVN`（乐观不动点同余）** 与 **`llc -O2`（`LoopStrengthReduce` 归纳变量合一 + SelectionDAG CSE）** 双双折叠回 **4 条**；
  - 给 COAST 补上 `LeafBreak` 后，全部 IR Pass、`llc -O2` 与 `clang -O3` 均完整保留 **12 条**（3.00×）。
- **机器码审计判据修正（通道加权）**：朴素机器码指令比会把后端 SLP 自动打包误判为折叠——`pb_seidel2d` 原生为 9 条标量 `vaddsd/vdivsd`（9 lane-ops），`dmr_generic` 被 LLVM SLP Vectorizer 自动打包为 9 条双通道 `vaddpd/vdivpd %xmm`（指令比 `1.00×`，通道加权算术比 `18/9 = 2.00×`，`tmr_generic` `27/9 = 3.00×`）。审计判据须定义为 `LaneOps(Protected) / LaneOps(Base) ≥ ways`。

---

## 2. 三谓词消融与 COAST 交叉测试矩阵（原生单链 = 4 FP ops）

| 构造变体 | 预期算术 | EarlyCSE | GVN | NewGVN | InstCombine+GVN | IPO+ADCE | `llc -O2` 直出 | `clang -O3` | 最低留存 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `native` | 4 | 4 | 4 | 4 | 4 | 4 | 4 | 4 | 4 | BASELINE |
| `V0_all_predicates_asm_sideeffect` | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | **8** | **SURVIVES** |
| `V1_no_leafbreak_shared_ssa` | 8 | 4 | 4 | 4 | 4 | 4 | 4 | 4 | 4 | COLLAPSED |
| `V3_pure_asm_readnone` | 8 | 4 | 4 | 4 | 4 | 4 | 8 | 4 | 4 | COLLAPSED |
| `V4_launder_invariant_group` | 8 | 8 | 4 | 8 | 4 | 4 | 4 | 4 | 4 | COLLAPSED |
| `V5_ptrtoint_roundtrip` | 8 | 4 | 4 | 8 | 4 | 4 | 8 | 4 | 4 | COLLAPSED |
| `V6_no_escape_internal_sink` | 8 | 8 | 8 | 8 | 8 | 4 | 8 | 4 | 4 | COLLAPSED |
| `V7_dom_equality_branch` | 8 | 8 | 4 | 4 | 4 | 4 | 8 | 8 | 4 | COLLAPSED |
| `COAST_TMR_noMemRep` | 12 | 4 | 4 | 4 | 4 | 4 | **4** | 4 | 4 | COLLAPSED |
| `COAST_TMR_clonedGEP` | 12 | 12 | 12 | **4** | 12 | 12 | **4** | 4 | 4 | COLLAPSED |
| `COAST_TMR_plus_LeafBreak` | 12 | 12 | 12 | 12 | 12 | 12 | **12** | **12** | **12** | **SURVIVES** |

---

## 3. 通道加权机器码审计（`AdaptiveFTPass` 实测）

| 负载 | Base 指令数 | DMR 指令数 | 朴素指令比 | Base Lane-Ops | DMR Lane-Ops | DMR 通道比 | TMR Lane-Ops | TMR 通道比 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pb_gemm` | 10 | 19 | 1.90× | 47 | 93 | **1.98×** | 139 | **2.96×** |
| `pb_jacobi2d` | 20 | 40 | 2.00× | 90 | 180 | **2.00×** | 270 | **3.00×** |
| `pb_heat3d` | 60 | 80 | 1.33× | 300 | 540 | **1.80×** | 810 | **2.70×** |
| `pb_seidel2d` | 9 | 9 | **1.00×**（SLP 打包） | 9 | 18 | **2.00×** | 27 | **3.00×** |
| `pb_cholesky` | 3 | 6 | 2.00× | 5 | 10 | **2.00×** | 15 | **3.00×** |
| `pb_lu` | 3 | 6 | 2.00× | 5 | 10 | **2.00×** | 15 | **3.00×** |
| `pb_durbin` | 7 | 11 | 1.57× | 25 | 54 | **2.16×** | 79 | **3.16×** |
