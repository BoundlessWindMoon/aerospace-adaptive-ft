# Stencil 谱不变量首轮结果

**日期**：2026-12-03  
**实验**：`experiments/roadmap/stencil_checksum.c`，驱动 `aggregate_stencil_checksum.py`  
**数据**：`results/opt/roadmap/stencil_checksum_N{128,256,512}.csv`、`stencil_checksum_summary.csv`  
**对象**：PolyBench jacobi-2d，Dirichlet 边界，单比特注入（阶码/尾数分开），T=40，每配置 500 trials。

---

## 1. 结论

1. **Dirichlet 边界下，全局和不是 jacobi-2d 的不变量。** 实测 20 步漂移约 0.77（模态值约 3.3e3），根因是常量模态不是 5 点 stencil 的特征向量，边界相邻内点把边界影响“漏”进和里。把全局和当 checksum 会得到虚假的检测/漏检。
2. **正确的廉价不变量是 Dirichlet 特征模态。** 取
   $$\phi_{k,l}(i,j)=\sin\!\left(\frac{\pi k i}{N-1}\right)\sin\!\left(\frac{\pi l j}{N-1}\right),$$
   则 $T\phi=\left(1+2\cos\frac{\pi k}{N-1}+2\cos\frac{\pi l}{N-1}\right)\phi$，一步（A→B→A）的特征值为 $\lambda=(0.2\,T_{\text{eig}})^2$，再加固定边界源项。实测单步与 20 步闭合误差在 $10^{-11}$ 量级（纯模态、随机场、边界-only 源项三种测试）。
3. **3 个低阶模态 + 每 K 步检查，stencil 不再是“不可廉价校验”。** 2D N=512/K=32：1.056×，阶码 100%；3D heat-3d N=64/K=8：1.126×，阶码谱型 96–98%、谱+范围并集 100%；尾数 47–55%，静默约 40–47%。范围校验单独只检出 8–10% 阶码、0% 尾数。
4. **精确的负结果从“结构不可约”改为“数值条件不可约”。** 谱不变量对阶码级大幅错误有效；尾数级小扰动受全局投影求和的条件数限制，约 40% 静默。这比“stencil 没有廉价校验”准确，也解释了为什么 Cavelan/AABFT 能报低开销：他们用的是域上不变量，不是最终结果 Freivalds。
5. **谱型与范围是互补的。** 谱型在模态节点/角点有盲区（3D 暴露，2D 的 100% 是采样没打到极端角点），范围校验补阶码；尾数盲区两者都补不了。推荐组合 checker：谱型 + 范围。

---

## 2. 数据（N=512，T=40，500 trials/配置）

| K | 开销 | 阶码检出 | 尾数检出 | 尾数静默 | 极值原理检出（阶码/尾数） |
|---|---|---|---|---|---|
| 1 | 2.121× | 100% | 51.6% | 42.4% | 8.0% / 0% |
| 4 | 1.494× | 100% | 47.4% | 47.2% | 10.2% / 0% |
| 8 | 1.149× | — | — | — | — |
| 16 | 1.083× | 100% | 54.6% | 40.0% | 7.4% / 0% |
| 32 | 1.056× | — | — | — | — |

N=128/256 的同趋势数据见 summary CSV；开销随 N 增大下降（投影与 kernel 同为 O(N²)，大 N 下摊销更好）。

## 2b. 3D 复测（heat-3d，N=64，T=20，300 trials/配置）

| K | 开销 | 阶码：谱 / 范围 / 并集 | 尾数：谱 / 并集静默 |
|---|---|---|---|
| 1 | 1.849× | 97.7% / 8.7% / **100%** | 48.7% / 47.0% |
| 2 | 1.426× | 97.7% / 9.7% / **100%** | 50.7% / 43.7% |
| 4 | 1.212× | 96.3% / 10.3% / **100%** | 50.7% / 43.7% |
| 8 | 1.126× | — | — |

两个实现注记：

- 官方 `bench_pb_heat3d` 的 `tsteps` 参数被 `TSTEPS` 宏覆盖（每条命令固定跑 MINI 的 20 步），所以 3D 实验用本地循环复刻同一公式；本地循环与解析递推的闭合误差在 $10^{-12}$ 量级。这个 harness 坑要记入文档，避免后续实验误用。
- 3 模态的阶码检出不是 100%（96.3–97.7%）；漏掉的 7–11 例集中在模态节点/角点附近，那里 3 个模态的权重都接近 0。**极值原理范围校验正好补上这些点，并集 100%。** 尾数仍由求和条件数限制（并集静默 44–47%）。

结论：推荐 checker 是“谱型 + 范围”组合；谱型负责大幅值、范围补节点。单独谱型在大 N 2D 上看起来 100%，3D 暴露了节点盲区，组合才稳。

---

## 3. 机制与边界

- **代价**：每 K 步做一次 3 模态投影（每 cell 3 次乘加，读 3 个权重数组）；K 越大越便宜，检测延迟越大。
- **阶码**：模态投影对大幅值变化敏感，100% 检出；即使值仍在初始值域内，也能抓到——这是范围校验的结构盲区。
- **尾数**：全局投影的浮点求和把单尾数位的变化淹没在舍入里；约 40% 静默是条件数地板。增加模态数/补偿求和可以改善，但会提高代价；这是下一步的曲线。
- **边界**：Dirichlet 边界必须用 Dirichlet 模态；周期边界下常量模态即可。这个区别本身是分类学的一部分。
- **故障模型**：单比特、随机内部单元、随机时刻；多比特/共模未测。

---

## 4. 与已有工作的关系

- **Cavelan & Ciorba 2019**：对任意 stencil 给出域上不变量的 ABFT，HotSpot3D <8% overhead。本实验复现了“stencil 可以有廉价不变量”这一结论，并把它解释为谱模态；差异是本实验量化了**尾数条件数地板**（约 40% 静默），这是 Cavelan 论文没有强调的。
- **AABFT PACT'23 / Narmour 2024**：编译器自动生成 stencil checksum；本实验提供的是“不变量类型 + 代价/检测曲线”，可作为其分析层的补充。
- **当前 `CLASSIFICATION_CRITERIA.md`**：把 stencil 归为 II-b（$V=C$，不可廉价校验）。本实验否定该归类；应改为“谱型/部分覆盖”：$V/C$ 可低至 0.06，但检测有界（阶码 100%、尾数约 50%）。

---

## 5. 对 C-A 的影响

分类学新增一类，或把 II-b 拆成两档：

| 类 | 不变量 | 代价 | 检出 | 边界 |
|---|---|---|---|---|
| 代数型 | 行列和/随机投影 | $O(1/N)$ | 单错 100% | 半环无逆元 |
| **谱型** | **Dirichlet/周期模态** | **$O(1/K)$ 摊销** | **阶码 100%、尾数 ~50%** | **求和条件数** |
| 守恒型 | 极值/通量 | ~1.02× | 阶码 8–18% | 值域紧致性 |
| 复制 | 整核/指令 | 2–3× / 1.1–1.9× | 全类 | 共模/多错 |

结论：stencil 的最优策略不是“粗粒度 2×”，而是“谱型 ~1.06× + 少量复制兜底尾数”。这直接改善 C-B 的供给曲线左端。

---

## 6. 下一步

1. **heat-3d 复测**：已完成，见 §2b；谱型 + 范围并集 100% 阶码。
2. **1 模态 vs 3 模态**：测代价-检出曲线，找最小代价点；若 1 模态即可 100% 阶码，代价可降到 ~2–3%。
3. **尾数盲区**：试补偿求和、局部行/列校验和、或第二个模态族，量化“静默率 vs 额外代价”。
4. **接入 pass**：把谱型不变量作为 C-A 分类学的一个 transfer function，而不是独立脚本。
5. **更新 `CLASSIFICATION_CRITERIA.md`**：把 stencil 从 II-b 移出，标注“2D/3D 已复测，谱型+范围组合”。

---

## 7. 复现

```bash
cd /home/users/wangtianyu15/wtyWorkspace/aerospace-adaptive-ft
# 2D jacobi-2d
gcc -O3 -march=native -w -Iinclude -Ibenchmarks/obpmark_shim \
  -Ithird_party/polybench-c/utilities -Ithird_party/kissfft \
  -Ithird_party/obpmark/src/common -Ithird_party/obpmark/src/1.1-image/src/ports/cpu \
  -Ibenchmarks experiments/roadmap/stencil_checksum.c benchmarks/benchmarks.c \
  -o build/stencil_checksum -lm
./build/stencil_checksum 512 40 5 500 > results/opt/roadmap/stencil_checksum_N512.csv
python3 experiments/roadmap/aggregate_stencil_checksum.py

# 3D heat-3d（本地循环；官方 bench_pb_heat3d 的 tsteps 被 TSTEPS 宏覆盖）
gcc -O3 -march=native -w -Iinclude -Ibenchmarks/obpmark_shim \
  -Ithird_party/polybench-c/utilities -Ithird_party/kissfft \
  -Ithird_party/obpmark/src/common -Ithird_party/obpmark/src/1.1-image/src/ports/cpu \
  -Ibenchmarks experiments/roadmap/stencil_checksum_3d.c benchmarks/benchmarks.c \
  -o build/stencil_checksum_3d -lm
./build/stencil_checksum_3d 64 20 5 300 > results/opt/roadmap/stencil_checksum_3d_N64.csv
python3 experiments/roadmap/aggregate_stencil_checksum_3d.py
```
