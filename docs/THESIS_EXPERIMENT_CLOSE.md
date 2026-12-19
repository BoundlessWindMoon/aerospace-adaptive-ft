# 学位论文实验收口总账（2026-12-03 封板定稿版）

> **历史记录**　本文保留早期实验的假设和数值。当前任务、预算与复现口径见[研究记录索引](README.md)。

**状态**：全部核心主张、编译期 6 结构族（14 负载）自动合成、冻结编译器 12 未见外部算子盲测（100% 召回 / 0% 误报）、空间多比特 MBU 与多粒子突发（14,400 次注入 0.00% SDC）、绑核配对规模收敛、第三方 COAST 交叉验证、真实星载多算子应用、RISC-V 跨平台验证及 6 张新版论文主图均已封板闭环。

---

## 1. 四大核心支柱与实证闭环总表

| 论文模块 | 核心学术主张 | 关键实测指标（同口径核验） | 对应结果文档、数据与主图 |
|---|---|---|---|
| **地基（P4）**：编译存活判据与审计 | `Survives(R) ⇔ LeafBreak ∧ EscapeRooted ∧ NoDominatingEquality`；通道加权机器码判据 `LaneOps ≥ ways` | 关任一谓词或换 `launder.invariant.group` 均由 8 折回 4；**第三方框架 COAST 在 LLVM-15 `llc -O2` / `NewGVN` 下由 12 折回 4，补 `LeafBreak` 后完整保留 12（3.00×）**；修复 SLP 打包（`seidel-2d` `1.00×` 指令比实为 `2.00×` 通道算术）假阴性 | `docs/P4_SURVIVAL_VERIFICATION_RESULT.md`<br>`p4_predicate_matrix.csv`<br>`p4_pass_lane_oracle.csv`<br>`figures/thesis/fig3_ch4_survival_coast.pdf` |
| **结构轴（C-A）**：不变量分类学与编译自动合成 | 正向交换同态 + 逆映射事后验算统一谱系；编译期递归 SCEV 坐标偏导雅可比回代自动合成，无函数名特判 | 自动识别与插桩由 **3 函数扩至 14 函数 / 17 循环巢（6 结构族）**，4,200 次注错 **FP64 SDC 全 0.00%**，线代/分解收敛至 **`1.001×–1.050×`**；**冻结 Pass 盲测 12 个未见外部算子：正例召回 8/8（SDC 全 0.00%）、反例误报 0/4**；**空间 2/4/8-bit MBU 与 2x/4x 多粒子突发共 14,400 次注入 SDC 全 0.00%** | `docs/ABFT_PASS_EXTENSION_RESULT.md`<br>`docs/HELDOUT_GENERALIZATION_RESULT.md`<br>`docs/MBU_AND_BURST_ROBUSTNESS_RESULT.md`<br>`figures/thesis/fig2_ch3_synthesis_scaling.pdf` |
| **载体轴（C-C）**：瓶颈影子价格模型与跨 ISA 验证 | 冗余时间税由微架构瓶颈饱和度决定；`2×/3×` 仅为计算端口饱和特例；窄向量核上不变量合成降耗优势更大 | **同二进制受控扫描（`jacobi-2d`）**：L1 驻留（端口饱和）DMR `1.975×`/TMR `3.115×` → L3/DRAM 受限区降至 **DMR `1.012×–1.207×` / TMR `1.345×–1.513×`**；**RISC-V `qemu-riscv64`** 14/14 识别一致、统一高档 FP64/Branch SDC 清零；`rv64gcv` `VLEN=128` 下复制膨胀 `1.75×–2.00×`（TMR `3.20×–7.00×`），统一分派压回 **`1.00×–1.67×`** | `docs/ENERGY_AND_ROOFLINE_MODEL_RESULT.md`<br>`docs/RISCV_CROSS_PLATFORM_RESULT.md`<br>`roofline_cache_dram_sweep.csv`<br>`riscv_qemu_fi_evaluation.csv`<br>`riscv_rvv_vlen_sweep.csv`<br>`figures/thesis/fig4_ch4_roofline_riscv.pdf` |
| **环境与组合轴（C-B）**：凸包极点选档、端到端权重 $e_i w_i$ 与轨道能量调度 | 全量同构宽向量复制（`1.13×–1.87×`）跨维支配细粒度选择性复制（`3.44×–4.48×`）；轨道调度选下凸包极点；多阶段应用按端到端风险 $e_i w_i$ 分配 | **真实 ESA OBPMark 两阶段遥感链**：Stage 1 局部 SDC `50.5%` 经下游 `f_scrub` 擦洗后 `98.4%` 掩没（$e_1 w_1 = 0.81\%$），Stage 2 局部 `14.0%` 端到端实为 `11.05%`（**优先级反转 13.6×**）；**星上 CNN** `conv_gemm` `1.055×` 清零三类故障；**多核能量账本**较全程并行省电 **`50.4%–52.8%`** | `docs/AEROSPACE_PIPELINES_E2E_RESULT.md`<br>`docs/COMPOSITION_ALLOCATION_RESULT.md`<br>`docs/MARGIN_FLIP_RESULT.md`<br>`aerospace_workloads_e2e.csv`<br>`obpmark_chain_prop.csv`<br>`orbital_energy_pricing.csv`<br>`figures/thesis/fig5_ch5_hull_and_margin.pdf`<br>`figures/thesis/fig6_ch5_obpmark_energy.pdf` |

---

## 2. 经代码复核修正的五条口径纪律（写正文时严格遵守）

1. **为什么不做同机制内 0%–100% 细粒度选择性复制**：
   - 使用统一同构口径表述：在规则科学计算循环中各迭代步脆弱性均匀弥散，窄通道选择性复制（`selective_signature.csv`：`budget 1.0 → 0.3` 时间税仅 `4.48× → 3.44×`，SDC 漏至 `4.56%`）无法消除通道组装固定税，被保留自动向量化的全量同构复制（`dmr_generic`：`1.13×–1.87×`，FP64 SDC≈0）**跨维度 Pareto 支配**。
   - 离散档位由每个算子 $(o,e)$ 候选集的下凸包极点（Extreme Points）与星载代码体积约束共同决定；只有跨层引入正交低开销机制（如 Stencil 的谱+极值校验 `1.145×` 对比同 ISA `dmr_generic` `1.725×`，或高档五通路防崩溃保护）才生成新的凸包极点。
2. **“算中正向同态”与“算后逆映射验算”的严格区分**：
   - 矩阵分解（`lu`、`cholesky`、`ludcmp`）含主元除法 `fdiv` 与开方 `sqrt`，破坏线性正向同态，步内无快照代数定位纠错不可约；但其逆映射（$L_{\text{unit}}U = A$、$LL^T = A_{\text{sym}}$、$Ax=b$）为双线性映射，事后随机向量投影验算（Blum Program Checking）仅需 $O(N^2)$，配合冷路径快照重算即可实现渐近零开销保护（$N=512$ 实测 `1.013×–1.043×`）。
3. **分时复用的适用尺度**：
   - 严禁在单次算子调用内部切分保护与裸奔；分时仅在跨轨道弧段/跨多次独立任务调用的期望累积失效预算 $B = \int \lambda(t) e(t)\,dt$ 尺度上定义。
4. **数据值校验与控制/地址通路的边界**：
   - 算子级不变量天然覆盖算子内部循环计数与控制流损坏（`cnn_conv_gemm` 实测 `int_arith` 与 `cmp_branch` SDC 均降至 `0.00%`）；可能引发非法地址崩溃的指针越界故障由高档地址/分支三模覆盖。
5. **运行库与计时统计规范**：
   - `CMakeLists.txt` 已为 `atft_rt` 固定开启 `-O3 -march=native`；规模收敛表统一采用绑核（`taskset`）+ 稳频预热 + 同轮交替配对计时，彻底消除睿频爬升伪影。

---

## 3. 新版论文核心插图清单（`docs/figures/thesis/`）

- `fig1_overall_architecture.[pdf|svg|png]`：总体编译期不变量自动合成、抗消除冗余与轨道自适应调度框架图（第 1/3 章）
- `fig2_ch3_synthesis_scaling.[pdf|svg|png]`：6 类不变量（14 负载）二进制注错 SDC 清零与随规模 $N$ 收敛实测（第 3 章）
- `fig3_ch4_survival_coast.[pdf|svg|png]`：SSA 存活三谓词候选屏障消融与第三方框架 COAST 折叠复现及修复（第 4 章）
- `fig4_ch4_roofline_riscv.[pdf|svg|png]`：同二进制跨存储层次（L1→DRAM）时间税坍缩与星载窄向量 RISC-V 分派对比（第 4 章）
- `fig5_ch5_hull_and_margin.[pdf|svg|png]`：单算子下凸包极点支配关系与下游决策边界 `erfc` 翻转解析定律（第 5 章）
- `fig6_ch5_obpmark_energy.[pdf|svg|png]`：ESA `OBPMark` 遥感流水线 `13.6×` 优先级反转与三轨道多核能量账本（第 5 章）

---

## 4. 毕业论文建议章节映射（直接对齐现有完备证据）

- **第 1 章 绪论**：星载 COTS 算力需求 → 结构差异、时变辐射、编译消除与表决单点三类问题（配 `fig1`）。
- **第 2 章 国内外研究现状**：指令级冗余、算法级容错与程序验算、空天自适应容错、容错机制可信性。
- **第 3 章 编译期可校验性分析与多族不变量自动合成（对应 C-A）**：
  - 正向交换同态与逆映射事后验算统一谱系；
  - 三角/逆序循环上的递归 SCEV 坐标偏导雅可比回代算法与 6 族自动合成（矩形/扁平双线性、下三角前缀同态、原位三角算子、4D 批量缩并、1D/2D/3D 乒乓 Stencil 薄壳谱递推、原位 LU/Cholesky/LUDCMP 逆映射验算）；
  - 三条真不可降阶硬边界（半环无加法逆元、原位非对称强耦合递推、线性/二次访存极限无渐近裕度）与 14 负载实证（配 `fig2`）。
- **第 4 章 抗编译消除的低开销冗余复制与边际成本建模（对应 P4 + C-C）**：
  - SSA 存活三谓词、候选屏障消融、第三方 COAST 后端折叠复现与通道加权审计判据（配 `fig3`）；
  - 联合自动向量化同构复制与自检表决器；
  - 受控跨存储层次（L1→DRAM）Roofline 边际成本实证与 RISC-V `rv64gc/rv64gcv` 跨架构验证（配 `fig4`）。
- **第 5 章 面向空天多算子流水线与时变辐射的自适应保护调度（对应 C-B）**：
  - 单算子下凸包极点菜单与下游误差传播（掩没、归一化放大、决策边界 `erfc` 翻转定律）（配 `fig5`）；
  - 端到端加权风险分配 $e_i w_i$（ESA OBPMark `13.6×` 优先级反转）与星历+SPRT 时间/能量双约束轨道调度（LEO/SSO/GEO 省电 `50.4%–52.8%`，配 `fig6`）。
- **第 6 章 总结与展望**：全文总结、效度边界（软件二进制注错 vs 粒子束流、QEMU/静态 RVV vs 物理板卡）、在轨大模型推理（KV Cache 驻留暴露与量化元数据保护）展望。
