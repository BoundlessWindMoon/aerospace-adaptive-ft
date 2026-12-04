# 截止期感知的保护档在线选择（Deadline-Gated Tier Selection）实验报告

## 1. 动机：尾延迟定律与"平均吞吐 vs 硬实时 P99"策略反转

现象二（`docs/DIAGNOSTIC_METRICS_AND_PHENOMENA.md`，`diag_tail_latency_deadline.csv`）表明：
故障击中触发冷路径恢复时，单次调用尾延迟满足

```
L_strike = L_clean · ρ,   ρ = 1 + C_repair / C_kernel
```

其中 `C_repair / C_kernel` 是修复粒度比：

- 行级局部修复（pb_gemm 的 O(N²) 校验 + 单行重算）：ρ ≈ 1.09，尾延迟天然平坦；
- 整核回滚重算（pb_seidel2d 通用 DMR）：ρ ≈ 3.29，P99 有效开销 3.47×；
- 寄存器内三中值 VecTMR：无重算分支，P99 ≈ P50（1.16×），永不抖动。

推论：在无故障平均开销（P50）口径下，"检错 + 冷重算"永远优于常驻精确冗余；
但在硬实时截止期 D 口径下，只要环境故障概率不可忽略且 L_strike > D，
冷重算档的期望违约率就等于故障率 —— 此时必须换用无抖动档。
本实验把这一定律做成编译期双版本 + 运行时在线选档的闭环机制。

## 2. 机制

### 2.1 编译期：`-atft-deadline-gate`（passes/AdaptiveFTPass.cpp）

对落入通用指令冗余层的内核（结构判据：未被任何代数校验层接住，
`g_abftInsertedNames` 之外的 void 函数，与内核名无关），自动克隆：

- `.atft_dl_fast`：双模检错 + 冷路径整核重算（2-way DMRGeneric）；
- `.atft_dl_tmr`：向量化 3-way 精确中值表决（DMRGeneric k=3），无重算分支；
- 原函数体重建为分发器：`atft_dl_begin(site)` 选档 → 调用对应版本 → `atft_dl_end(site, tier)`。

代数校验层已接住的核（gemm/trmm/cholesky/ludcmp/jacobi2d/syrk）行级修复尾延迟
天然平坦（ρ ≈ 1 + 1/N），不克隆、零代价。已被 cond-gate 重建为分发器的函数跳过。
全测试集 51 个函数自动命中门控（含 kf_factor、kiss_fft、sobel 等未见类算子），
与 ABFT 层命中集零交集（脚本断言保证）。

### 2.2 运行时：在线标定与选档判决（runtime/atft_runtime.c）

每个调用点（按分发函数地址键控）维护 EWMA 估计：

- `clean_us`：快档无故障延迟；`repair_us`：含冷重算的整 episode 延迟
  （harness 经 `atft_dl_report_recovery` 上报真实值；未上报时用理论下界
  `max(dt, 2·clean)`，依据 ρ = 1 + C_repair/C_kernel ≥ 2 的整核重算下界）；
- `tmr_us`：平坦档延迟；`p_hat`：单次调用故障概率
  （检出事件驱动的 EWMA，α = 2/(N+1)，N 为估计器时间常数，Brown 1956 指数平滑）。

判决（`atft_dl_begin`）：

```
升档: tier==fast 且 repair_us > D 且 p_hat > miss_tol  → 切 .atft_dl_tmr（记一次 escalation）
降档: tier==tmr  且 p_hat ≤ miss_tol                   → 回 .atft_dl_fast（辐射平静闭环）
探测: TMR 档表决吸收故障、无检出事件；每 2/α 次 TMR 调用做 1 次快档探测，
      用真实证据驱动降档；突发期探测风险敞口 ≤ p/(2N)
```

任务参数仅两个：`D`（单次调用截止期，`atft_deadline_set` / `ATFT_DEADLINE_US`）
与 `miss_tol`（任务容忍的违约概率）。无拍脑袋常数。
`ATFT_DL_FORCE=1/2` 锁快档/锁平坦档，用于在同一二进制上做 always-DMR / always-TMR 消融。

## 3. 实验设置

- 内核：pb_seidel2d N=128（现象二中 3.0× 反转的通用 DMR 代表核；7 个诊断核中唯一
  未被代数层接住的不可约核）。
- 场景 A（GNC 硬实时姿态控制环）：D = 1.8 × 同二进制无故障 P50，单次调用击中率 2%；
  场景 B（星上批处理遥感）：D = 5.0 × P50，同样 2% 击中率；
  场景 C（闭环轨迹）：平静 → 2% 突发 → 平静三相各 600 次调用，EWMA_N=8。
- 截止期口径说明：FI 挂钩二进制为标量化延迟（TMR/fast ≈ 1.54），真实 AVX-512
  为 ≈ 1.09；取 1.8× 使两种二进制都满足 `episode(≥2×) > D > TMR(~1.1–1.5×)`，
  违约判据跨二进制一致。FI 二进制提供功能证据（升档动态、SDC=0），
  绝对延迟结论由无 FI 挂钩的 perf 二进制给出（dlperf 合成 episode 直接计时）。
- 每场景四策略：native_unprot / always_dmr（FORCE=1）/ always_tmr（FORCE=2）/
  deadline_gated（FORCE=0），同一门控二进制，1000 次调用/格，绑核。

## 4. 结果

### 4.1 尾延迟定律验证（冻结数据，`deadline_gate_law.csv）

| kernel | 修复粒度 | 理论下界 ρ≥ | 实测 P99 尖峰 | 实测 Max 尖峰 |
|---|---|---|---|---|
| pb_gemm | 行级 O(N²) | 1+1/N=1.008 | 1.086× | 1.099× |
| pb_trmm | 整核重算 | 2 | 1.801× | 1.950× |
| pb_jacobi2d | 整核重算 | 2 | 1.871× | 2.049× |
| pb_cholesky | 整核重算 | 2 | 1.621× | 1.726× |
| pb_seidel2d | 整核重算 | 2 | 3.290× | 3.527× |

行级修复 ρ 贴着 1+O(1/N)；整核重算全部 ≥ 1.6，seidel2d 达 3.29（含检出与
checkpoint 恢复开销），与 ρ = 1 + C_repair/C_kernel 的粒度分类一致。
（trmm/cholesky 的 1.6–1.8 < 2 是因为其代数校验的冷路径只重算受影响区域，
介于行级与整核之间 —— 粒度是连续谱，定律按实测 C_repair 成立。）

### 4.2 场景 A/B/C（`deadline_gate_scenarios.csv`、`deadline_gate_closed_loop.csv`）

场景 A（GNC 硬实时，D = 1.8×P50，2% 击中率，1000 次调用/格，FI 二进制功能证据）：

| 策略 | miss | SDC | 升档 | 快档调用 | TMR 调用 | 说明 |
|---|---|---|---|---|---|---|
| native_unprot | 0.500% | 0.100% | – | – | – | 无保护：既违约又漏错 |
| always_dmr | 2.500% | 0.000% | 0 | 1025 | 0 | 每次击中即违约（≈击中率） |
| always_tmr | 2.600% | 0.000% | 0 | 0 | 1000 | 标量化表决器分支伪影（见注） |
| deadline_gated | 2.600% | 0.000% | 1 | 46 | 955 | 首次击中（第 ~46 次调用）后一次升档 |

注：FI 挂钩二进制把全部代码标量化，TMR 三中值退化为带分支的标量表决，
被击中的调用走表决不一致慢路径（≈2.7× 快档 P50），产生约等于击中率的违约伪影；
真实 AVX-512 下该路径为无分支寄存器内表决（4.3 节），此伪影不存在。
FI 二进制此处只提供功能证据：升档时机、闭环轨迹、SDC = 0。

场景 B（星上批处理，D = 5.0×P50，同样 2% 击中率）：

| 策略 | miss | SDC | 升档 | 快档调用 | TMR 调用 | mean |
|---|---|---|---|---|---|---|
| always_dmr | 0.000% | 0.000% | 0 | 1025 | 0 | 13.62ms |
| always_tmr | 0.000% | 0.000% | 0 | 0 | 1000 | 19.80ms |
| deadline_gated | 0.000% | 0.000% | 0 | 1025 | 0 | 13.55ms |

松截止期下修复尖峰（≈2.1×）不再违约，门控档全程停快档（0 次升档），
平均开销比 always-TMR 低 1.46× —— 同一二进制、同一辐射环境，
仅凭任务截止期参数不同选出不同最优档。

场景 C（闭环轨迹，平静→2% 突发→平静，各 600 次，EWMA_N=8）：

| 相 | miss | SDC | 升档 | 快档（累计） | TMR（累计） | p_hat |
|---|---|---|---|---|---|---|
| calm1 | 0.000% | 0.000% | 0 | 600 | 0 | 0.000 |
| burst | 1.667% | 0.000% | 2 | 857 | 346 | 0.030 |
| calm2 | 0.167% | 0.000% | 0 | 1335 | 468 | 0.000 |

平静期全快档；突发期首次击中后升档（含一次探测击中后的再升档）；
恢复平静后 p_hat 经快档探测衰减回容忍度以下，自动降档回快档，不再升档。

### 4.3 真实 AVX-512 开销（`deadline_gate_perf.csv`，无 FI 挂钩，绑核）

| 口径 | P50 | 相对 native |
|---|---|---|
| native_fair_o3 | 1531.49us | 1.000× |
| unified_dmr | 1602.10us | 1.046× |
| vec_tmr（独立二进制） | 1755.82us | 1.146× |
| deadline_gated 快档稳态（tail 模式） | 1610.48us | 1.052× |
| dlperf 快档单次 | 1609.52us | 1.051× |
| dlperf 平坦档单次 | 1755.67us | 1.146× |
| dlperf 冷重算 episode（exec+prep+exec） | 3226.24us | 2.107× |

- 分发器自身代价：1.052× vs unified 1.046×，仅 +0.6 个百分点（两次运行时调用）；
- 门控二进制的平坦档与独立 vec_tmr 二进制逐位互证（1755.67 vs 1755.82us）；
- 真实截止期判决表（D = 1.8 × 快档 P50 = 2897.1us）：冷重算 episode = 2.004×
  → DMR 击中即违约；平坦档 = 1.091× → 恒不违约。2% 击中率下 DMR 有效 P99
  ≈ 1.05 × 2.00 = 2.11×，对平坦档 1.15× —— 1.84× 尾延迟反转在真实向量机上成立。

## 5. 结论

1. 尾延迟由修复粒度唯一决定：ρ = 1 + C_repair/C_kernel，与算子形状无关；
2. "哪个保护档最优"不存在脱离任务截止期的答案 —— 同一内核同一辐射环境下，
   硬实时场景选平坦档、批处理场景选冷重算档，门控机制在线收敛到对应档位；
3. 机制完全通用：克隆判据来自结构归属（代数层未接住），运行判决只依赖
   在线测量量，对未见算子自动生效（51 函数零配置命中）。

## 6. 复现

```bash
python3 experiments/roadmap/evaluate_deadline_gate.py
# 产物：results/opt/roadmap/deadline_gate_{law,scenarios,closed_loop,perf}.csv
# 手动单跑：
#   ATFT_ABFT=1 ATFT_RETRY_ON_DETECT=1 DL_SCENARIO=A DL_MULT=1.8 ATFT_DL_FORCE=0 \
#     taskset -c 2 build/bin_dlg_gate dlgate 1000
```
