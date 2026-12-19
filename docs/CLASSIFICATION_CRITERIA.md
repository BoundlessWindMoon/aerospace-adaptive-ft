# I/II/III 判定条件（冻结版）与 PolyBench-C 全集盲分类

> **历史记录**　本文保留早期实验的假设和数值。当前任务、预算与复现口径见[研究记录索引](README.md)。

**Date**: 2026-11-20（判定条件先冻结，分类在后；对应 KILL_ARGUMENT.md P1-P_4 critical 的收口）
**判据原则**: 分类的唯一裁决量是**最强可构造校验的渐近 verify/compute 代价比**，不是"看起来像不像线代"。

---

## 1. 判定条件（冻结）

设核的主计算代价为 $C(N)$，能构造的最强结果校验代价为 $V(N)$（校验必须基于核**现有输出**，不许可要求核额外产出见证/辅助量——保护对程序透明是前提）。

- **I 类（$V/C \to 0$）**：同时满足 ① $C(N)$ 超二次（super-quadratic）；② 计算是域上的（多）线性映射或存在保持等式的分解（matmul 族、$A=LL^\top$、$PA=LU$、$A=QR$ 等）；从而存在 Freivalds 型随机投影校验：取随机向量 $r$，以 $O(N^2)$ 探测 $O(N^3)$ 计算（如验 $A\cdot r \stackrel{?}{=} L(L^\top r)$）。
- **II 类（$V/C \to 1$，校验=重算量级）**：线性但无捷径。两个成因子类：
  - **II-a（BLAS2 型）**：$C(N)=O(N^2)$ 本身。任何校验至少要把矩阵读一遍，$V=\Theta(C)$。常数上有优化空间（单遍融合校验 vs 复制 2×）。
  - **II-b（迭代算子型）**：$u_T = M^T u_0$（stencil、递推滤波、串行递推）。无结合律捷径，$V=C$ 严格成立，无优化空间（已实测：Freivalds 要重跑=同代价）。
- **III 类（$V/C \approx 0$ 但覆盖有上界）**：无域线性结构（一般非线性），只有值域/不变量/守恒量界校验；代价比低但检出率受值域紧致性上界约束（实测：阶码翻转检出仅 17.8%）。

边界规则：超二次是 I 的**必要不充分**条件——还必须满足域结构（②）。判不了的核单列，不硬塞。

## 2. PolyBench-C 30 核盲分类

| 核 | 类 | 判定理由（一句话） | 关键代价式 |
|---|---|---|---|
| gemm / symm / syrk / syr2k / trmm | I | 矩乘族，域双线性 | $C{=}O(N^3)$，探针 $O(N^2)$ |
| 2mm / 3mm | I | 链式双线性，探针从右端逐次乘 | 同上 |
| doitgen | I | 张量-矩阵积，对 $x$ 侧双线性 | $C{=}O(n_r n_q n_p^2)$ 超二次 |
| cholesky | I | $A{=}LL^\top$ 分解（已实测 1.08–1.17×） | 探针 $A r$ vs $L(L^\top r)$ |
| lu / ludcmp | I | $A{=}LU$ 分解（已实测 1.03–1.07×） | 同上 |
| gramschmidt | I | $A{=}QR$ 分解 | $C{=}O(MN^2)$，探针 $O(MN)$ |
| correlation / covariance | I | $\Sigma = \tilde X^\top \tilde X$ 双线性型 | 探针 $\Sigma r$ |
| gemver / gesummv / atax / bicg / mvt | II-a | 全 $O(N^2)$ mat-vec，校验须再读 $A$ | $V=\Theta(C)$ |
| trisolv | II-a | 三角求解与残差校验同阶（最干净的 II-a 样本） | 均 $O(N^2)$ |
| durbin | II-b | Toeplitz 串行递推，无捷径 | $V=C$ |
| deriche | II-b | IIR 因果/反因果递推，线性但串行 | $V=C$ |
| floyd-warshall | II（边界） | $O(N^3)$ 但 $(\min,+)$ 半环非域——**超二次而不够 I 类的唯二样本**；certifying-algorithms 的见证机制要求核额外产出，被"透明"前提排除 | $V=C$ |
| nussinov | II（边界） | $(\max,+)$ DP，同上 | $V=C$ |
| adi / fdtd-2d / heat-3d / jacobi-1d / jacobi-2d / seidel-2d | II-b | 迭代线性算子（jacobi2d 已实测否证 Freivalds） | $V=C$ |

**计数：I 类 14/30（47%）、II 类 16/30（II-a 6 + II-b 10）、III 类 0、判不了 0**（边界案例 2 个已按规则归入 II 并标注）。

## 3. 四个发现

1. **III 类在 PolyBench 为空**。PolyBench 全部是线性/半环线代与 stencil，一般非线性核不在分布里。III 类的实证（17.8% 那组）目前靠 stencil 的界校验客串，名不正。两条路：声明 scope（III 类论断以 stencil 界校验为案例 + future work），或从其他套件补 2–3 个真非线性核（排序/非线性迭代/ML 推理核）。**这个"空"本身是诚实的分类结果，不是缺陷——但它决定了 III 类不能进主表。**
2. **超二次不是 I 的充分条件**。floyd-warshall/nussinov 是 $O(N^3)$ 但半环挡住随机投影。判定条件因此精化为"超二次 ∧ 域结构"——这是盲分类逼出来的真实修正，值得写进论文。
3. **II 类两个子类的优化前景完全不同**。II-a（BLAS2）渐近 $V/C\to1$ 但常数可压（单遍融合校验），且这类核访存受限——按 P2 资源轴，复制式保护在访存受限区本就近乎免费，所以 **II-a 的最优解大概率是 wide-DMR 而非校验**，与"verify vs replicate 菜单"的论断自洽。II-b 严格 $V=C$，只能走复制/粗粒度。
4. **47% 核数占比与既有实测互证**。ABFT 识别器的 48.7% 动态指令占比（按执行加权，矩乘族权重高）与本分类的 47% 核数占比相互印证，分类不是拍出来的。

## 4. 对主张与优化面的意义

- **对 P1 主张**：判定条件经受住了"先冻结后盲分"的检验（0 个判不了），且产出两条非平凡修正（§3-1/§3-2）——分类从"事后归纳"升级为"有预测力的判据"。P1 的 critical 未决项关闭。
- **I 类 14 核中，校验合成已落地的只有**：matmul 族（ABFT 识别器）+ cholesky + lu（Freivalds 原语）。**未落地：gramschmidt(QR)、doitgen、correlation、covariance、2mm/3mm 链式探针**——这是进攻面的精确靶子清单：每合成一个，该核从 ~2× 档落入 ~1× 档，直接改善下包络。
- **后续验证实验**：I 类各核做 $N$ 扫描确认 $V/C$ 下降形态；II-a 的 trisolv 做"融合校验 vs wide-DMR"的对照（验证 §3-3 的预测）；II-b 抽样复核 $V=C$。
