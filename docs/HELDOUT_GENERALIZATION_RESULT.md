# 冻结编译器未见算子盲测泛化结果（Held-Out Generalization）

**日期**：2026-12-03  
**冻结编译器二进制校验值（SHA-256）**：`da4d94c85ad81d0981a62c428d8483f1e2809ee1571a68e3031c1b76eaf92ae6`（盲测前后逐位一致，Pass 与运行库零修改）  
**盲测源码与脚本**：`experiments/roadmap/heldout_unseen_kernels.c`、`experiments/roadmap/heldout_driver.c`、`experiments/roadmap/evaluate_heldout_generalization.py`  
**数据**：`results/opt/roadmap/heldout_generalization.csv`

---

## 1. 实验目的与协议

为排除“编译期不变量识别规则仅针对 PolyBench 设计集过拟合”的效度威胁，在完全冻结 `libAdaptiveFTPass.so` 的前提下，独立构造包含 **12 个开发期未见的外部空天、星上 AI 与数值计算算子**的盲测集（8 个理论可降阶正例 + 4 个横跨三类不可约边界的反例），检验：
1. 正例自动召回率与符号参数提取准确性；
2. 反例误报率（是否错误插桩破坏程序语义）；
3. 真实二进制指令级随机注错（每算子 300 次配对试验，共 3,600 次/策略）下的 SDC 抑制表现。

---

## 2. 核心结论

- **正例召回率 `8/8 (100%)`，反例误报率 `0/4 (0.00%)`**：
  - 冻结 Pass 自动识别出全部 8 个未见正例（9 个循环巢），包括转置右操作数的 ViT 自注意力分数缩并（`ho_vit_qkt`）、GNC 双级状态协方差传播（`ho_kalman_fpft`）、星敏经验协方差下三角更新（`ho_array_gram`）、姿态控制上三角增益更新（`ho_tri_gain`）、4D 多头批量投影（`ho_mha_outproj`）、全新系数的非方阵 2D 热传导（自动提取 $c_0=0.12, c_1=0.22$）与 3D 阻尼波导（自动提取 $c_0=0.34, c_1=0.10$）以及定轨法方程耦合求解（`ho_od_normal_eq`）；
  - 全部 8 个未见正例在仅启用不变量合成（`abft_ext`）时，FP64 SDC 即由无保护的 `8.67%–23.67%` **全部清零至 `0.00%`**。
- **三类不可降阶边界反例严格符合理论预测**：
  - 半环无加法逆元（`ho_minplus_tropical`）、单网格原位串行耦合（`ho_gauss_seidel_sor`）、CSR 间接寻址稀疏访存（`ho_csr_spmv`）与一阶无降阶裕度矩阵向量乘（`ho_dense_gemv`）均被精确拒绝（零误报），并由 `-atft-layer-exclusive` 自动转交通用冗余兜底；
  - 其中后 3 个实数域算子在低档通用向量双模（`unified_low`）下即降至 **`0.00%`**；而 `ho_minplus_tropical` 因编译器 `if-conversion` 将 `min` 降为 `fcmp + select` 控制选择耦合，在仅保护数据算术的 `unified_low` 下残余 `8.67%`（较无保护 `17.67%` 减半），升至含 `cmp-tmr` 的统一高档（`unified_high`）后同样降至 **`0.00%`**，从反面再次印证了半环算子的数据-控制耦合特征。

---

## 3. 12 个未见外部算子盲测与二进制注错总表（300 paired trials/算子）

| 未见算子 | 盲测角色 | 理论结构类别 | 预期命中 | 实测命中 | 自动合成标签 | 无保护 SDC% | 仅不变量合成 SDC% | 统一低档 SDC% | **统一高档 SDC%** |
|---|---|---|---:|---:|---|---:|---:|---:|---:|
| `ho_vit_qkt` | 正例 | 转置缩放双线性 ($QK^T/\sqrt{d}$) | 1 | **1** | `bilinear-gen(tri=0)` | 23.00 | **0.00** | **0.00** | **0.00** |
| `ho_kalman_fpft` | 正例 | 双级链式双线性 ($FPF^T$) | 1 | **1** | `bilinear-gen` ×2 | 19.33 | **0.00** | **0.00** | **0.00** |
| `ho_array_gram` | 正例 | 下三角前缀同态 ($c\le r$) | 1 | **1** | `bilinear-gen(tri=1)` | 19.00 | **0.00** | **0.00** | **0.00** |
| `ho_tri_gain` | 正例 | 原位上三角算子 | 1 | **1** | `inplace-trmm` | 21.00 | **0.00** | **0.00** | **0.00** |
| `ho_mha_outproj` | 正例 | 4D 多头批量切片缩并 | 1 | **1** | `batched-vecmat` | 21.00 | **0.00** | **0.00** | **0.00** |
| `ho_plate_diff2d` | 正例 | 非方阵 2D 乒乓 Stencil | 1 | **1** | `stencil-2D(0.12,0.22)` | 23.67 | **0.00** | **0.00** | **0.00** |
| `ho_waveguide3d` | 正例 | 3D 阻尼波导 Stencil | 1 | **1** | `stencil-3D(0.34,0.10)` | 16.33 | **0.00** | **0.00** | **0.00** |
| `ho_od_normal_eq` | 正例 | 逆映射耦合定轨法方程求解 | 1 | **1** | `inverse-coupled-lu-solve` | 8.67 | **0.00** | **0.00** | **0.00** |
| `ho_minplus_tropical` | 反例 | 半环无逆元（`fcmp+select`） | 0 | **0** | `fallback` | 17.67 | 17.67 | 8.67 | **0.00** |
| `ho_gauss_seidel_sor` | 反例 | 单网格原位串行耦合 | 0 | **0** | `fallback` | 25.67 | 25.67 | **0.00** | **0.00** |
| `ho_csr_spmv` | 反例 | 间接寻址稀疏访存 | 0 | **0** | `fallback` | 30.67 | 30.67 | **0.00** | **0.00** |
| `ho_dense_gemv` | 反例 | $O(N^2)$ 无渐近降阶裕度 | 0 | **0** | `fallback` | 22.67 | 22.67 | **0.00** | **0.00** |
