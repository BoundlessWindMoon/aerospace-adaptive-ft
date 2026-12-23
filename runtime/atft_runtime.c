#include "atft_runtime.h"
#include <float.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>

// 计量变体（-DATFT_STATS_NOCOUNT）：关掉纯统计用的 total_votes / fault_free_votes
// 两个全局计数器在表决热路径上的 read-modify-write。它们只为出实验报告
// （votes_per_iter），不参与任何保护判定；检出/恢复/不可恢复计数与 SPRT 事件流保持不变。
// 用于隔离"插桩开销"与"冗余计算开销"两根杠杆。默认未定义时逐位等价于原来的 x++。
#ifdef ATFT_STATS_NOCOUNT
#define ATFT_STAT_INC(field) ((void)0)
#else
#define ATFT_STAT_INC(field) (g_atft_state.field++)
#endif

// 时间驱动降档（ATFT_SPRT_TIME_DRIVEN）：无事件流逝的时间也作为 H0 的证据。
// 默认开启(见 atft_init_sprt);设 ATFT_SPRT_TIME_DRIVEN=0 退回事件驱动以逐位复现旧基线。
static int g_atft_sprt_time_driven = 1;


atft_runtime_state_t g_atft_state = {
    .total_votes = 0,
    .fault_free_votes = 0,
    .detected_faults = 0,
    .exact_branch_faults = 0,
    .approx_branch_faults = 0,
    .recovered_by_approx = 0,
    .recovered_by_reexec = 0,
    .unrecoverable_faults = 0,
    .retired_inst_counter = 0,
    .last_ecc_inst_stamp = 0,
    .calm_avg_interval = 10000.0,
    .theta_ratio = 4.0,
    .consec_short_intervals = 0,
    .metric_a_threshold_n = 3,
    .window_ecc_count = 0,
    .metric_b_threshold = 4,
    .calm_windows_count = 0,
    .downgrade_threshold_m = 3,
    .current_mode = ATFT_MODE_LOW,
    .mode_switch_count = 0,
    .fi_enabled = 0,
    .fi_prob = 0.0,
    .fi_target_branch = -1,
    .fi_injected_count = 0
};

static uint64_t g_rng_state = 0x853c49e6748fea9bULL;

// ============================================================================
// 逐负载表决阈值与无故障包络剖析 (D3)
// ============================================================================
double   g_atft_delta_abs = -1.0;
double   g_atft_delta_obs_max = 0.0;
uint64_t g_atft_delta_obs_cnt = 0;
int      g_atft_replica_exact = 0;

// fp32 单位舍入 2^-24：精确 fp64 链与 f32 近似副本之间可能出现的最小相对分歧
#define ATFT_U_FP32 5.9604644775390625e-08
// 地板系数：阈值不低于 kappa 倍单位舍入，避免剖析样本未覆盖到的末位抖动误报
#define ATFT_DELTA_FLOOR_KAPPA 4.0

void atft_set_replica_exact(int on) {
    g_atft_replica_exact = on ? 1 : 0;
}

void atft_set_delta(double delta_abs) {
    g_atft_delta_abs = delta_abs;
}

// 观测量与表决器使用的判据同形：|R - A| / (1 + |A|)。同形才能把剖析值直接当
// 阈值用，不需要再引入换算系数。
void atft_delta_profile_observe(double r_exact, double a_approx) {
    if (!isfinite(r_exact) || !isfinite(a_approx)) return;
    double rel = fabs(r_exact - a_approx) / (1.0 + fabs(a_approx));
    if (rel > g_atft_delta_obs_max) g_atft_delta_obs_max = rel;
    g_atft_delta_obs_cnt++;
}

void atft_delta_profile_reset(void) {
    g_atft_delta_obs_max = 0.0;
    g_atft_delta_obs_cnt = 0;
}

double atft_delta_profile_max(void) {
    return g_atft_delta_obs_max;
}

static inline uint64_t xorshift64(void) {
    uint64_t x = g_rng_state;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    g_rng_state = x;
    return x;
}

static inline double rng_uniform01(void) {
    return (double)(xorshift64() & 0x1fffffffffffffULL) / (double)(1ULL << 53);
}

void atft_init(double calm_interval, double theta, uint32_t n_short, uint32_t win_thresh, uint32_t m_calm) {
    memset(&g_atft_state, 0, sizeof(g_atft_state));
    g_atft_state.calm_avg_interval = (calm_interval > 0.0) ? calm_interval : 10000.0;
    g_atft_state.theta_ratio = (theta > 1.0) ? theta : 4.0;
    g_atft_state.metric_a_threshold_n = (n_short > 0) ? n_short : 3;
    g_atft_state.metric_b_threshold = (win_thresh > 0) ? win_thresh : 4;
    g_atft_state.downgrade_threshold_m = (m_calm > 0) ? m_calm : 3;
    g_atft_state.current_mode = ATFT_MODE_LOW;
    g_atft_state.fi_target_branch = -1;
}

void atft_init_sprt(double calm_interval, double rate_ratio, double alpha, double beta) {
    atft_init(calm_interval, 4.0, 3, 4, 3);
    if (!(rate_ratio > 1.0)) rate_ratio = 2.0;
    if (!(alpha > 0.0 && alpha < 1.0)) alpha = 0.01;
    if (!(beta > 0.0 && beta < 1.0)) beta = 0.01;
    g_atft_state.sprt_enabled = 1;
    g_atft_state.sprt_rate_ratio = rate_ratio;
    g_atft_state.sprt_log_r = log(rate_ratio);
    g_atft_state.sprt_bound_a = log((1.0 - beta) / alpha);
    g_atft_state.sprt_bound_b = log(beta / (1.0 - alpha));
    g_atft_state.sprt_llr = 0.0;
    // 时间驱动是默认行为:平静段"无事件流逝的时间"连续贡献降档证据,
    // 否则降档要等下一个事件(间隔~1/lambda0,轨道周期量级),回落滞后结构性过长。
    // 仅当显式设 ATFT_SPRT_TIME_DRIVEN=0 时退回旧的事件驱动规则(用于复现对照)。
    const char *td = getenv("ATFT_SPRT_TIME_DRIVEN");
    g_atft_sprt_time_driven = (td && td[0] == '0') ? 0 : 1;
}

void atft_reset_stats(void) {    g_atft_state.total_votes = 0;
    g_atft_state.fault_free_votes = 0;
    g_atft_state.detected_faults = 0;
    g_atft_state.exact_branch_faults = 0;
    g_atft_state.approx_branch_faults = 0;
    g_atft_state.recovered_by_approx = 0;
    g_atft_state.recovered_by_reexec = 0;
    g_atft_state.unrecoverable_faults = 0;
    g_atft_state.fi_injected_count = 0;
}

atft_prot_mode_t atft_get_mode(void) {
    return g_atft_state.current_mode;
}

// ============================================================================
// 运行时监控与动态决策 (对应开题报告 3.3.3.2 & 3.3.3.3)
// ============================================================================
void atft_advance_insts(uint64_t inst_count) {
    g_atft_state.retired_inst_counter += inst_count;
    if (!g_atft_state.sprt_enabled || !g_atft_sprt_time_driven) return;

    // 时间驱动的降档判决。
    //
    // 原来 LLR 只在事件到达时更新，于是平静段里"没有事件"这件事不产生任何证据，
    // 降档必须等到下一次事件 —— 而平静段的事件间隔 ~ 1/lambda0 就是轨道周期量级。
    // 实测回落滞后 108~154 min，超过平静段 83.5 min，系统基本不回 LOW，
    // 占空比收益只剩 1.07x（见 docs/HANDOFF.md 第 8 节）。这不是参数没调好，
    // 是事件驱动的序贯检验在低速率段的结构性缺陷。
    //
    // 正确的连续时间形式：泊松过程在 [0,T] 上观测到 n 个事件时
    //     LLR = n * ln r - (r - 1) * lambda0 * T
    // 时间项应当随时间连续累减，每条退休指令减 (r-1)/T_calm；事件只贡献 +ln r。
    // 总量与原来的分段形式相同，但判决点从"事件时刻"变成"任意时刻"。
    double t_norm = (double)inst_count / g_atft_state.calm_avg_interval;
    g_atft_state.sprt_llr -= (g_atft_state.sprt_rate_ratio - 1.0) * t_norm;
    if (g_atft_state.sprt_llr < g_atft_state.sprt_bound_b)
        g_atft_state.sprt_llr = g_atft_state.sprt_bound_b;
    if (g_atft_state.current_mode == ATFT_MODE_HIGH &&
        g_atft_state.sprt_llr <= g_atft_state.sprt_bound_b) {
        g_atft_state.current_mode = ATFT_MODE_LOW;
        g_atft_state.mode_switch_count++;
    }
}

void atft_report_ecc_event(void) {
    uint64_t delta_inst = g_atft_state.retired_inst_counter - g_atft_state.last_ecc_inst_stamp;
    g_atft_state.last_ecc_inst_stamp = g_atft_state.retired_inst_counter;

    // ---- SPRT 判决（D6）：观测量不变，换判定规则 ----
    //
    // 到达间隔与窗口计数是同一泊松过程的两个充分统计量，用两个独立阈值并列判决
    // 既冗余、也对误报率与检测延迟毫无保证。改为 Wald 序贯概率比检验：
    //   H0: 速率 lambda0 = 1 / T_calm      H1: lambda1 = r * lambda0
    //   每观测到一个间隔 t，对数似然比累加 ln r - (r - 1) * t / T_calm
    //   累加值 >= ln((1-beta)/alpha) 判 H1 (升档)，<= ln(beta/(1-alpha)) 判 H0 (降档)
    // 两侧边界即 Wald 边界，alpha / beta 是**指定**的误报率与漏检率，
    // 不再是拍定的 theta / N / 窗口阈值 / M / 降档水位五个常数。
    // 反射式截断（clamp 到两侧边界）使它成为重复 SPRT，等价于 CUSUM 的
    // 对数似然形式，天然带滞回，无需另设降档计数器。
    // 参考：Wald, Sequential Analysis, 1947；Page, Biometrika 41(1), 1954；
    //       Poisson 速率在线变点检测的 Gamma 共轭闭式后验。
    if (g_atft_state.sprt_enabled) {
        double t_norm = (double)delta_inst / g_atft_state.calm_avg_interval;
        // 时间驱动模式下，时间项已经由 atft_advance_insts 连续累减过了，
        // 事件在这里只贡献 +ln r，否则会把同一段时间算两遍。
        g_atft_state.sprt_llr += g_atft_state.sprt_log_r
                               - (g_atft_sprt_time_driven ? 0.0
                                  : (g_atft_state.sprt_rate_ratio - 1.0) * t_norm);
        if (g_atft_state.sprt_llr > g_atft_state.sprt_bound_a)
            g_atft_state.sprt_llr = g_atft_state.sprt_bound_a;
        if (g_atft_state.sprt_llr < g_atft_state.sprt_bound_b)
            g_atft_state.sprt_llr = g_atft_state.sprt_bound_b;

        g_atft_state.window_ecc_count++;
        if (g_atft_state.current_mode == ATFT_MODE_LOW &&
            g_atft_state.sprt_llr >= g_atft_state.sprt_bound_a) {
            g_atft_state.current_mode = ATFT_MODE_HIGH;
            g_atft_state.mode_switch_count++;
        } else if (g_atft_state.current_mode == ATFT_MODE_HIGH &&
                   g_atft_state.sprt_llr <= g_atft_state.sprt_bound_b) {
            g_atft_state.current_mode = ATFT_MODE_LOW;
            g_atft_state.mode_switch_count++;
        }
        return;
    }

    // 指标 A: 连续两次 ECC 事件间隔 T_ECC < \bar{T} / \theta
    double short_limit = g_atft_state.calm_avg_interval / g_atft_state.theta_ratio;
    if ((double)delta_inst < short_limit) {
        g_atft_state.consec_short_intervals++;
    } else {
        g_atft_state.consec_short_intervals = 0;
    }

    // 指标 B: 当前窗口内发生的 ECC 事件数累积
    g_atft_state.window_ecc_count++;

    // 决策算法: 当指标 A 和指标 B 同时满足时，从 LOW 切换至 HIGH
    int metric_a_met = (g_atft_state.consec_short_intervals >= g_atft_state.metric_a_threshold_n);
    int metric_b_met = (g_atft_state.window_ecc_count >= g_atft_state.metric_b_threshold);

    if (g_atft_state.current_mode == ATFT_MODE_LOW && metric_a_met && metric_b_met) {
        g_atft_state.current_mode = ATFT_MODE_HIGH;
        g_atft_state.calm_windows_count = 0;
        g_atft_state.mode_switch_count++;
    }
}

void atft_step_window(void) {
    // SPRT 模式下降档由对数似然比越过下边界触发，不需要窗口计数与 M 个平静窗口
    if (g_atft_state.sprt_enabled) {
        g_atft_state.window_ecc_count = 0;
        return;
    }
    // 当系统处于 HIGH 且连续观察到 M 个窗口低于降级阈值时，切换回 LOW 状态
    uint32_t low_water_mark = (g_atft_state.metric_b_threshold > 2) ? (g_atft_state.metric_b_threshold / 2) : 1;
    if (g_atft_state.current_mode == ATFT_MODE_HIGH) {
        if (g_atft_state.window_ecc_count < low_water_mark) {
            g_atft_state.calm_windows_count++;
            if (g_atft_state.calm_windows_count >= g_atft_state.downgrade_threshold_m) {
                g_atft_state.current_mode = ATFT_MODE_LOW;
                g_atft_state.consec_short_intervals = 0;
                g_atft_state.calm_windows_count = 0;
                g_atft_state.mode_switch_count++;
            }
        } else {
            g_atft_state.calm_windows_count = 0;
        }
    }
    g_atft_state.window_ecc_count = 0;
}

// ============================================================================
// EDDI (IEEE TR'02) / SWIFT (CGO'05) 双模冗余一致性检查器 (DMR Checker)
// 双模指令复制仅能检测主路与影子路不一致 (将静默数据损坏 SDC 转化为检出不可恢复错误 DUE)，
// 无法像三模冗余那样判定哪一路正确并在线恢复
// ============================================================================
double atft_eddi_swift_check_f64(double r_master, double r_shadow) {
    ATFT_STAT_INC(total_votes);
    const double eps = 1e-11 * (1.0 + fabs(r_master));
    if (isfinite(r_master) && isfinite(r_shadow) && fabs(r_master - r_shadow) <= eps) {
        ATFT_STAT_INC(fault_free_votes);
        return r_master;
    }
    g_atft_state.detected_faults++;
    g_atft_state.unrecoverable_faults++;
    return r_master;
}

// 移植自 third_party/LLTFI/llvm_passes/instruction_duplication/shared_lib/SIDHelperFunctions.cpp:14
// LLTFI 的 compareFloatValues: 当两路副本不一致时，对 IEEE-754 的 sign, exponent, mantissa 分别做按位与 (&)，
// 从而把 0->1 的高位指数爆炸翻回 0（无需重算即可抑制 NaN/Inf 尖峰，但对 1->0 的翻转会产生偏小近似误差）
double atft_lltfi_sid_compare_f64(double val1, double val2) {
    ATFT_STAT_INC(total_votes);
    union { double d; uint64_t u; } f1 = {.d = val1}, f2 = {.d = val2}, ret;
    if (f1.u == f2.u) {
        ATFT_STAT_INC(fault_free_votes);
        return val1;
    }
    g_atft_state.detected_faults++;
    g_atft_state.recovered_by_approx++;
    ret.u = f1.u & f2.u;
    return ret.d;
}

// ============================================================================
// 传统精确 TMR 表决器 (COAST Baseline, IEEE TNS'19)
// ============================================================================
double atft_voter_exact_f64(double r1, double r2, double r3) {
    ATFT_STAT_INC(total_votes);
    const double eps = 1e-12;
    int c12 = (fabs(r1 - r2) <= eps);
    int c13 = (fabs(r1 - r3) <= eps);
    int c23 = (fabs(r2 - r3) <= eps);

    if (c12 && c13) {
        ATFT_STAT_INC(fault_free_votes);
        return r1;
    }
    g_atft_state.detected_faults++;
    atft_report_ecc_event();
    if (c12 || c13) {
        g_atft_state.recovered_by_reexec++;
        return r1;
    }
    if (c23) {
        g_atft_state.recovered_by_reexec++;
        return r2;
    }
    g_atft_state.unrecoverable_faults++;
    return r1;
}

int32_t atft_voter_exact_i32(int32_t r1, int32_t r2, int32_t r3) {
    ATFT_STAT_INC(total_votes);
    if (r1 == r2 && r1 == r3) {
        ATFT_STAT_INC(fault_free_votes);
        return r1;
    }
    g_atft_state.detected_faults++;
    atft_report_ecc_event();
    if (r1 == r2 || r1 == r3) {
        g_atft_state.recovered_by_reexec++;
        return r1;
    }
    if (r2 == r3) {
        g_atft_state.recovered_by_reexec++;
        return r2;
    }
    g_atft_state.unrecoverable_faults++;
    return r1;
}

// ============================================================================
// 混合误差容忍与判定机制 (对应开题报告 3.4.4.2 & 3.4.4.3)
// ============================================================================
double atft_voter_approx_reexec_f64(double r_exact, double r_reexec,
                                    double a1_approx, double a2_approx,
                                    double delta, int32_t crit_level) __attribute__((always_inline));

double atft_voter_approx_reexec_f64(double r_exact, double r_reexec,
                                    double a1_approx, double a2_approx,
                                    double delta, int32_t crit_level) {
    ATFT_STAT_INC(total_votes);

    // D3: 逐负载阈值优先于编译期常数；地板量取 fp32 单位舍入的 kappa 倍，
    // 不再用 2e-6 这个无来源的硬下限
    double base_delta = delta;
    double floor_delta = 2e-6;
    if (g_atft_delta_abs > 0.0) {
        base_delta = g_atft_delta_abs;
        floor_delta = ATFT_U_FP32 * ATFT_DELTA_FLOOR_KAPPA;
    }

    double ref_scale = fabs(a1_approx);
    if (fabs(a2_approx) < ref_scale) ref_scale = fabs(a2_approx);
    double eff_delta = base_delta * (1.0 + ref_scale);
    if (eff_delta < floor_delta) eff_delta = floor_delta;

    // 副本一致性判据：两条近似副本是同一条 f32 链的复制，无故障时逐位相同
    double agree_fast = g_atft_replica_exact ? 0.0 : (1e-6 * (1.0 + ref_scale));
    double agree_cold = g_atft_replica_exact ? 0.0 : (1e-5 * (1.0 + ref_scale));

    double diff_r_a1 = fabs(r_exact - a1_approx);
    double diff_a1_a2 = fabs(a1_approx - a2_approx);

    // Fast-path: 无软错误直接返回 r_exact
    if (__builtin_expect((diff_r_a1 <= eff_delta) && (diff_a1_a2 <= agree_fast), 1)) {
        ATFT_STAT_INC(fault_free_votes);
        return r_exact;
    }

    // Cold-path: 检测到软错误异常时的分级恢复逻辑 (对应开题报告 3.4.4.3)
    double diff_r_a2 = fabs(r_exact - a2_approx);
    int r_a1_ok = (diff_r_a1 <= eff_delta) && isfinite(r_exact) && isfinite(a1_approx);
    int r_a2_ok = (diff_r_a2 <= eff_delta) && isfinite(r_exact) && isfinite(a2_approx);
    int a1_a2_ok = (diff_a1_a2 <= agree_cold) && isfinite(a1_approx) && isfinite(a2_approx);

    g_atft_state.detected_faults++;
    atft_report_ecc_event();

    // 情况 1: 两条近似副本一致 (a1_a2_ok)，说明主路 R 发生位翻转 -> 按代码段关键性等级分级恢复:
    //   - 关键代码段 (CRITICAL)     : 校验并采纳冷路径精确重执行结果 r_reexec (零精度损失恢复)
    //   - 次关键代码段 (SUB_CRITICAL): 直接采纳近似计算结果 a1_approx 替代 (免重执行开销)
    //   - 非关键代码段 (NON_CRITICAL): 采用安全回退值
    if (a1_a2_ok && (!r_a1_ok || !r_a2_ok)) {
        g_atft_state.exact_branch_faults++;
        if (crit_level >= ATFT_CRIT_CRITICAL) {
            g_atft_state.recovered_by_reexec++;
            if (isfinite(r_reexec) && fabs(r_reexec - a1_approx) <= eff_delta) {
                return r_reexec;
            }
            return a1_approx;
        } else if (crit_level == ATFT_CRIT_SUB_CRITICAL) {
            g_atft_state.recovered_by_approx++;
            return a1_approx;
        } else {
            g_atft_state.recovered_by_approx++;
            return isfinite(a1_approx) ? a1_approx : 0.0;
        }
    }

    // 情况 2: 某一条近似链路发生软错误 (含变为 NaN/Inf 或大幅偏离)，主路 R 完好:
    if (isfinite(r_exact)) {
        if (isfinite(a1_approx)) {
            double d1_lim = base_delta * (1.0 + fabs(a1_approx));
            if (d1_lim < floor_delta) d1_lim = floor_delta;
            if (fabs(r_exact - a1_approx) <= d1_lim) {
                g_atft_state.approx_branch_faults++;
                g_atft_state.recovered_by_reexec++;
                return r_exact;
            }
        }
        if (isfinite(a2_approx)) {
            double d2_lim = base_delta * (1.0 + fabs(a2_approx));
            if (d2_lim < floor_delta) d2_lim = floor_delta;
            if (fabs(r_exact - a2_approx) <= d2_lim) {
                g_atft_state.approx_branch_faults++;
                g_atft_state.recovered_by_reexec++;
                return r_exact;
            }
        }
    }

    // 情况 3: 若冷路径提供了精确重执行副本 r_reexec 且与主路一致或与单路近似一致:
    if (crit_level >= ATFT_CRIT_CRITICAL && isfinite(r_reexec)) {
        if (isfinite(r_exact) && fabs(r_exact - r_reexec) <= 1e-11 * (1.0 + fabs(r_reexec))) {
            g_atft_state.approx_branch_faults++;
            g_atft_state.recovered_by_reexec++;
            return r_reexec;
        }
        if (isfinite(a1_approx) && fabs(r_reexec - a1_approx) <= eff_delta) {
            g_atft_state.exact_branch_faults++;
            g_atft_state.recovered_by_reexec++;
            return r_reexec;
        }
    }

    g_atft_state.unrecoverable_faults++;
    if (isfinite(r_exact)) return r_exact;
    if (isfinite(a1_approx)) return a1_approx;
    if (isfinite(a2_approx)) return a2_approx;
    return 0.0;
}

double atft_voter_approx_f64(double r_exact, double a1_approx, double a2_approx,
                             double delta, int32_t crit_level) __attribute__((always_inline));

double atft_voter_approx_f64(double r_exact, double a1_approx, double a2_approx,
                             double delta, int32_t crit_level) {
    return atft_voter_approx_reexec_f64(r_exact, a1_approx, a1_approx, a2_approx, delta, crit_level);
}

int32_t atft_voter_approx_i32(int32_t r_exact, int32_t a1_approx, int32_t a2_approx,
                              int32_t delta, int32_t crit_level) {
    ATFT_STAT_INC(total_votes);
    int64_t d1 = llabs((int64_t)r_exact - (int64_t)a1_approx);
    int64_t d2 = llabs((int64_t)r_exact - (int64_t)a2_approx);
    int64_t d12 = llabs((int64_t)a1_approx - (int64_t)a2_approx);

    if (d1 <= delta && d2 <= delta && d12 == 0) {
        ATFT_STAT_INC(fault_free_votes);
        return r_exact;
    }

    g_atft_state.detected_faults++;
    atft_report_ecc_event();

    if (d12 == 0 && (d1 > delta || d2 > delta)) {
        g_atft_state.exact_branch_faults++;
        if (crit_level >= ATFT_CRIT_CRITICAL) {
            g_atft_state.recovered_by_reexec++;
        } else {
            g_atft_state.recovered_by_approx++;
        }
        return a1_approx;
    }

    g_atft_state.approx_branch_faults++;
    g_atft_state.recovered_by_reexec++;
    return r_exact;
}

// ============================================================================
// 函数计算近似库 (对应开题报告 3.4.2.2: 低阶多项式拟合替代标准库超越函数)
// ============================================================================
float atft_approx_sinf(float x) {
    // 范围规约到 [-pi, pi]
    const float inv_two_pi = 0.15915494309189535f;
    const float two_pi = 6.283185307179586f;
    const float pi = 3.141592653589793f;
    const float half_pi = 1.5707963267948966f;
    float k = roundf(x * inv_two_pi);
    float r = x - k * two_pi;
    if (r > half_pi) r = pi - r;
    if (r < -half_pi) r = -pi - r;
    // 7阶泰勒多项式近似: r - r^3/6 + r^5/120 - r^7/5040 (最大误差 < 2e-6，纯乘加无分支)
    float r2 = r * r;
    return r * (1.0f - r2 * (0.16666667f - r2 * (0.00833333f - r2 * 0.00019841f)));
}

float atft_approx_cosf(float x) {
    return atft_approx_sinf(x + 1.5707963267948966f);
}

float atft_approx_expf(float x) {
    if (x < -20.0f) return 0.0f;
    if (x > 20.0f) x = 20.0f;
    // Range reduction: e^x = 2^k * e^r, where k = round(x / ln2), r in [-ln2/2, ln2/2]
    const float inv_ln2 = 1.44269504089f;
    const float ln2     = 0.69314718056f;
    int k = (int)roundf(x * inv_ln2);
    float r = x - (float)k * ln2;
    // 4th-order Taylor polynomial on [-0.346, 0.346] (max error < 3e-5)
    float p = 1.0f + r * (1.0f + r * (0.5f + r * (0.16666667f + r * 0.04166667f)));
    return ldexpf(p, k);
}

typedef float v2f32 __attribute__((ext_vector_type(2)));







// ============================================================================
// 代数校验层（ABFT）：通用校验器
//
// 校验式由等价饱和自动合成（见 experiments/eqsat_checker.py 与 METHOD.md）：
//   gemm   : sum_j C[i][j] == beta*sum_j C_old[i][j] + alpha*sum_k A[i][k]*(sum_j B[k][j])
//   matvec : sum_i y[i]    == sum_j (sum_i A[i][j]) * x[j]
// 本文件只实现"按式子算一遍再比对"的通用过程，维度与步长全部由调用方传入，
// 没有任何内核专用分支。阈值由 fp64 单位舍入导出，与 D3 的 delta 同源。
// ============================================================================
atft_abft_stats_t g_atft_abft = {0, 0, 0};
int g_atft_abft_enabled = 0;
int g_atft_abft_repair = 1;
int g_atft_abft_colcheck = 0;

#define ATFT_U_FP64 2.220446049250313e-16
// kappa 原来写死 32。离线实测（experiments/abft_capability.py）无故障残差只需
// kappa >= 0.0031~0.0045，而每把 kappa 翻一倍就多吃掉约 1/53 的可检测尾数位
// （n=64 实测 1.5~1.9pp 检出率/倍频）。所以它应当由残差量出来，而不是给一个常数。
// 默认仍是 32.0，冻结基线行为不变；ATFT_ABFT_KAPPA 可覆盖。
static double g_abft_kappa = 32.0;
static int g_abft_row_bound = 0;
enum { RELU_ROWS, RELU_COLUMNS, RELU_NEEDED, RELU_AUTO };
static int g_relu_columns = RELU_ROWS;
static int g_relu_split_ecc = 0;

// Serial, like the ReLU scope. Positive gain favors the extra projection.
typedef struct {
    double gain_us;
    unsigned samples, skipped;
} relu_cost_t;
static relu_cost_t relu_cost[2][32];
static struct {
    relu_cost_t *cost;
    double start_us, replay_us, column_us;
    atft_relu_status_t result;
} relu_pending;
static double dl_now_us(void);
#define ATFT_ABFT_KAPPA g_abft_kappa

// 双向校验无法完成或无法唯一定位的次数，仅用于诊断报告
static unsigned long long g_abft_rc_ambiguous = 0;

// 行列双向校验的核心（定义在下面 post_gemm 之前）
static int atft_abft_rowcol_core(double *C, const double *A, const double *B,
                                 int ni, int nj, int nk, long ldc, long lda,
                                 long ldb, double alpha, double beta,
                                 const double *rowpre, const double *colpre,
                                 double init_c, const double *linepre);

static void atft_abft_report(void) {
    fprintf(stderr, "ATFT_ABFT_STATS,checks=%llu,flagged=%llu,repaired=%llu,"
                    "rc_ambiguous=%llu,kappa=%g\n",
            (unsigned long long)g_atft_abft.checks,
            (unsigned long long)g_atft_abft.flagged,
            (unsigned long long)g_atft_abft.repaired,
            g_abft_rc_ambiguous, g_abft_kappa);
}

void atft_abft_set(int enabled, int repair) {
    g_atft_abft_enabled = enabled ? 1 : 0;
    g_atft_abft_repair = repair ? 1 : 0;
    const char *columns = getenv("ATFT_ABFT_RELU_COLUMNS");
    g_relu_split_ecc = columns && !strcmp(columns, "auto-ecc");
    g_relu_columns = g_relu_split_ecc || (columns && !strcmp(columns, "auto")) ? RELU_AUTO :
                     columns && !strcmp(columns, "needed") ? RELU_NEEDED :
                     columns && atoi(columns) != 0 ? RELU_COLUMNS : RELU_ROWS;
    memset(relu_cost, 0, sizeof(relu_cost));
    relu_pending.cost = NULL;
    const char *bound = getenv("ATFT_ABFT_ROW_BOUND");
    g_abft_row_bound = bound && atoi(bound) != 0;
    const char *k = getenv("ATFT_ABFT_KAPPA");
    if (k) {
        double v = atof(k);
        if (v > 0.0) g_abft_kappa = v;
    }
    g_atft_abft_colcheck = getenv("ATFT_ABFT_COLCHECK") ? 1 : 0;
    // 诊断用：退出时报一次校验次数，用来确认插桩真的被执行到
    if (g_atft_abft_enabled && getenv("ATFT_ABFT_VERBOSE")) atexit(atft_abft_report);
}

void atft_abft_pre_rowsum(const double *C, int ni, int nj, long ldc, double *rowsum) {
    if (!g_atft_abft_enabled) return;
    for (int i = 0; i < ni; i++) {
        double s = 0.0;
        const double *row = C + (long)i * ldc;
        for (int j = 0; j < nj; j++) s += row[j];
        rowsum[i] = s;
    }
}

void atft_abft_pre_copy(const double *C, int ni, int nj, long ldc, double *dst) {
    if (!g_atft_abft_enabled || !dst) return;
    for (int i = 0; i < ni; i++)
        memcpy(dst + (long)i * nj, C + (long)i * ldc, sizeof(double) * (size_t)nj);
}

// Keep the original GEMM ABI's snapshot policy and row summation order.
// The packed copy is also the DMR input only if byte offsets are identical.
const double *atft_abft_pre_region(const double *C, int ni, int nj, long ldc,
                                   double *rowsum, double *dst) {
    if (!g_atft_abft_enabled || ni <= 0 || nj <= 0) return C;
    if (!rowsum || !dst) {
        if (rowsum) atft_abft_pre_rowsum(C, ni, nj, ldc, rowsum);
        else atft_loop_vote_commit(0);
        return C;
    }
    for (int i = 0; i < ni; ++i) {
        const double *row = C + (long)i * ldc;
        double *out = dst + (long)i * nj;
        double sum = 0.0;
        for (int j = 0; j < nj; ++j) {
            double x = row[j];
            sum += x;
            out[j] = x;
        }
        rowsum[i] = sum;
    }
    return ldc == nj ? dst : C;
}

// 列方向预和：取代 O(n^2) 的 pre_copy，只要 O(n)。
void atft_abft_pre_colsum(const double *C, int ni, int nj, long ldc, double *colsum) {
    if (!g_atft_abft_enabled || !colsum) return;
    for (int j = 0; j < nj; j++) colsum[j] = 0.0;
    for (int i = 0; i < ni; i++) {
        const double *row = C + (long)i * ldc;
        for (int j = 0; j < nj; j++) colsum[j] += row[j];
    }
}

// beta != 0 的整矩阵路径：行列双向校验版本，不需要原数据副本。
void atft_abft_post_gemm_rc(double *C, const double *A, const double *B,
                            int ni, int nj, int nk, long ldc, long lda, long ldb,
                            double alpha, double beta, const double *rowsum_pre,
                            const double *colsum_pre) {
    if (!g_atft_abft_enabled || !rowsum_pre || !colsum_pre) return;
    if (!atft_abft_rowcol_core(C, A, B, ni, nj, nk, ldc, lda, ldb, alpha, beta,
                               rowsum_pre, colsum_pre, 0.0, NULL))
        g_abft_rc_ambiguous++;
}

// ----------------------------------------------------------------------------
// H(X)=Xw+X^T w. Store the first d-1 entries. Permute the median
// label to the omitted position, then center the weight grid. See
// experiments/structural_audit/line_geometry.py for the inverse norm.
// The two compile-time controls are for isolated geometry ablations.
static double abft_weight(int t, int d) {
#ifndef ATFT_LINE_OMIT_END
    int mid = (d-1)/2;
    if (t == mid) t = d-1;
    else if (t == d-1) t = mid;
#endif
#ifdef ATFT_LINE_UNCENTERED
    return t;
#else
    return t - 0.5*(d-1);
#endif
}

static double abft_max_weight(int d) {
#ifdef ATFT_LINE_UNCENTERED
    return d-1;
#else
    return 0.5*(d-1);
#endif
}

static void abft_line_sum(const double *C, int m, int n, long ldc, double *h) {
    int q = (m > n ? m : n) - 1;
    for (int t = 0; t < q; t++) h[t] = 0.0;
    for (int i = 0; i < m; i++) {
        double weighted = 0.0;
        for (int j = 0; j < n; j++) {
            double x = C[(long)i * ldc + j];
            weighted += abft_weight(j,q+1) * x;
            if (j < q) h[j] += abft_weight(i,q+1) * x;
        }
        if (i < q) h[i] += weighted;
    }
}

void atft_abft_pre_line(const double *C, int m, int n, long ldc, double *buf) {
    if (!g_atft_abft_enabled || !buf || m <= 0 || n <= 0) return;
    atft_abft_pre_colsum(C, m, n, ldc, buf);
    abft_line_sum(C, m, n, ldc, buf + n);
}

void atft_abft_post_gemm_line(double *C, const double *A, const double *B,
                              int ni, int nj, int nk, long ldc, long lda, long ldb,
                              double alpha, double beta, const double *rowsum_pre,
                              const double *buf) {
    if (!g_atft_abft_enabled || !rowsum_pre || !buf || ni <= 0 || nj <= 0) return;
    if (!atft_abft_rowcol_core(C, A, B, ni, nj, nk, ldc, lda, ldb, alpha, beta,
                               rowsum_pre, buf, 0.0, buf + nj))
        g_abft_rc_ambiguous++;
}

// For a projection P with nonnegative absolute coefficients |P|, put
// Z=|P||observed| and T=|P|(|alpha| |A||B|). Let E be the difference
// from the clean *floating-point* output, not the exact product.
// Let X=|beta| |P||old|. Use gamma_l = lu/(1-lu), u=2^-53.
// The longest paths for the clean GEMM, projected prediction, and
// observed checksum have lengths k+2, d+k+6, d+3. Their gammas are g,f,z.
// |s-PE| <= z*Z + (g+f)*(T+X).
// (1-g)*X <= Z + |P||E| + (1+g)*T, so for c >= (g+f)/(1-g)
// |s-PE| <= b + c |P||E|, b=(z+c)*Z+2*c*T.
// No old magnitudes need to survive the update. Assumes finite normal
// binary64 operations, round to nearest, no reassociation or FTZ.
// For signed 32-bit dimensions the 1.0001 margin covers gamma denominators
// and rounding in these positive bounds (each path has < 2^34 operations).
static double abft_noise_factor(int m, int n, int k) {
    return ((m > n ? m : n) + 2.0*k + 8.0) * 0x1p-53 * 1.0001;
}

// Compute ordinary row/column projections of cz*|C| + cp*|A||B|
// without forming the product. bc has n+2*k working entries.
static void abft_abs_projections(const double *C, const double *A, const double *B,
                                 int m, int n, int k, long ldc, long lda, long ldb,
                                 double cz, double cp, double *br, double *bc) {
    double *sa = bc + n, *sb = sa + k;
    for (int p = 0; p < k; p++) {
        sa[p] = sb[p] = 0.0;
        for (int j = 0; j < n; j++) sb[p] += fabs(B[(long)p * ldb + j]);
    }
    for (int j = 0; j < n; j++) bc[j] = 0.0;
    for (int i = 0; i < m; i++) {
        double z = 0.0, prod = 0.0;
        for (int j = 0; j < n; j++) {
            double x = fabs(C[(long)i * ldc + j]);
            z += x;
            bc[j] += x;
        }
        for (int p = 0; p < k; p++) {
            double x = fabs(A[(long)i * lda + p]);
            sa[p] += x;
            prod += x * sb[p];
        }
        br[i] = cz*z + cp * prod;
    }
    for (int j = 0; j < n; j++) bc[j] *= cz;
    for (int p = 0; p < k; p++) {
        double x = cp * sa[p];
        for (int j = 0; j < n; j++) bc[j] += x * fabs(B[(long)p * ldb + j]);
    }
}

static double abft_max_entry(const double *x, int m, int n, long ld) {
    double bound = 0.0;
    for (int i = 0; i < m; i++)
        for (int j = 0; j < n; j++) {
            double a = fabs(x[(long)i*ld+j]);
            if (!isfinite(a)) return INFINITY;
            if (a > bound) bound = a;
        }
    return bound;
}

// Pre-update bound for beta*C + AB. S bounds X+T on each ordinary
// checksum. For the perpendicular checksum of a component e, no flag
// implies |e| <= 2*b+c*|e|. Since Z <= (1+g)*S+|e| and z<=c,
// |e| <= (8+4*g)*c*S/(1-5*c) < 9*c*S for the supported dimensions.
// This concerns missed errors, not the residual after a flagged update.
// The reference path requires the exact scalar multiply/add order.
#if defined(__GNUC__) && !defined(__clang__)
__attribute__((optimize("fp-contract=off")))
#endif
double *atft_abft_pre_adaptive(const double *C, const double *A, const double *B,
                               int m, int n, int k, long ldc, long lda, long ldb,
                               double beta, double atol, double *rs, double *cs) {
#ifdef __clang__
#pragma clang fp contract(off)
#endif
    if (!g_atft_abft_enabled || m <= 0 || n <= 0 || k <= 0) return NULL;
    long double largest = fabsl(beta) * abft_max_entry(C,m,n,ldc);
    long double scale = largest +
                        (long double)k * abft_max_entry(A,m,k,lda) * abft_max_entry(B,k,n,ldb);
    long double factor = 9.0L * abft_noise_factor(m,n,k);
    long double bound = factor * (m>n ? m : n) * scale;
    // A large entry need not fill a whole row. Refine only at the
    // decision boundary. The largest row/column mass is at least the
    // largest entry of |beta*C|, even when the product is sparse.
    if (bound > atol && factor * largest <= atol) {
        double *mass = atft_abft_scratch(22, (long)m + n + 2L*k);
        if (mass) {
            abft_abs_projections(C,A,B,m,n,k,ldc,lda,ldb,fabs(beta),1.0,mass,mass+m);
            bound = factor * abft_max_entry(mass,1,m,0);
            bound = fmaxl(bound, factor * abft_max_entry(mass+m,1,n,0));
        }
    }
    if (rs && cs && beta != 0.0 && isfinite(bound) && bound <= atol) {
        atft_abft_pre_rowsum(C,m,n,ldc,rs);
        atft_abft_pre_line(C,m,n,ldc,cs);
        return rs;
    }
    if ((size_t)m > SIZE_MAX / sizeof(double) / (size_t)n) return NULL;
    double *ref = atft_abft_scratch(23, (long)m*n);
    if (!ref) return NULL;
    for (int i = 0; i < m; i++) {
        double *r = ref + (long)i*n;
        for (int j = 0; j < n; j++) r[j] = beta * C[(long)i*ldc+j];
        for (int p = 0; p < k; p++)
            for (int j = 0; j < n; j++)
                r[j] += A[(long)i*lda+p] * B[(long)p*ldb+j];
    }
    return ref;
}

void atft_abft_post_adaptive(double *C, const double *A, const double *B,
                             int m, int n, int k, long ldc, long lda, long ldb,
                             double beta, const double *rs, const double *cs,
                             const double *choice) {
    if (!g_atft_abft_enabled || m <= 0 || n <= 0 || k <= 0) return;
    if (choice && choice == rs) {
        if (cs && atft_abft_rowcol_core(C,A,B,m,n,k,ldc,lda,ldb,1.0,beta,rs,cs,0.0,cs+n))
            return;
        choice = NULL; // Treat unavailable checker scratch as inconclusive.
    }
    int bad = 0, valid = choice != NULL;
    if (choice) {
        for (int i = 0; i < m; i++)
            for (int j = 0; j < n; j++) {
                double x = choice[(long)i*n+j];
                valid &= isfinite(x);
                bad |= C[(long)i*ldc+j] != x;
            }
        g_atft_abft.checks += (uint64_t)m*n;
    }
    if (valid && !bad) return;
    g_atft_abft.flagged++;
    g_atft_state.detected_faults++;
    if (!valid) {
        g_abft_rc_ambiguous++;
        return;
    }
    if (!g_atft_abft_repair) return;
    for (int i = 0; i < m; i++)
        memcpy(C+(long)i*ldc, choice+(long)i*n, (size_t)n*sizeof(double));
    g_atft_abft.repaired++;
    g_atft_state.recovered_by_reexec++;
}

// A perpendicular checksum observes one error component. Eliminate the
// unknown |E_t| from |s_t-E_t| <= b_t + c |E_t|.
static double abft_radius(double s, double b, double c) {
    return 1.00001 * (b + c * fabs(s)) / (1.0 - c);
}

// Both orientations are possible at a singleton intersection. Bound
// both worlds before touching C, including all subthreshold components.
static int abft_intersection(double *pos, int i, int j, int m, int n,
                             const double *sr, const double *sc,
                             const double *br, const double *bc, double c) {
    double delta = 0.5 * sr[i] + 0.5 * sc[j];
    double fixed = *pos - delta;
    if (!isfinite(fixed)) return 0;
    for (int axis = 0; axis < 2; axis++) {
        const double *s = axis ? sc : sr, *b = axis ? bc : br;
        int p = axis ? j : i;
        double r = abft_radius(s[p], b[p], c);
        double lower = fabs(s[p]) - r;
        double upper = fabs(s[p]-delta) + r + 0x1p-52 * fabs(fixed);
        for (int t = 0; t < (axis ? n : m); t++)
            if (t != p)
                upper = fmax(upper, fabs(s[t]) + abft_radius(s[t], b[t], c));
        if (!(2.0001 * upper < lower)) return 0;
    }
    *pos = fixed;
    return 1;
}

// Two or more significant perpendicular sums force the orientation.
// Escalate to H only if ordinary sums cannot locate the damaged line.
// One surviving candidate is sufficient because the true candidate
// satisfies every interval test under the stated single-line model.
static int abft_decode_line(double *C, const double *A, const double *B,
                            int m, int n, int k, long ldc, long lda, long ldb,
                            double alpha, double beta, const double *pre,
                            double *va, double *vb, const double *v,
                            int row, int hit, const double *br, const double *bc,
                            double c) {
    int length = row ? n : m, count = row ? m : n;
    int d = m > n ? m : n;
    const double *b = row ? bc : br;
    double lower = 0.0, mass = 0.0, dot = 0.0, dot_err = 0.0;
    for (int t = 0; t < length; t++) {
        double r = abft_radius(v[t], b[t], c);
        double w = abft_weight(t,d);
        lower = fmax(lower, fabs(v[t])-r);
        mass += fabs(v[t])+r;
        dot += w*v[t];
        dot_err += fabs(w)*r;
    }
    if (!isfinite(mass) || !isfinite(dot) || !isfinite(dot_err)) return 0;
    if (hit < 0) {
        if (!pre) return 0;
        double *h = atft_abft_scratch(21, d);
        if (!h) return 0;
        abft_line_sum(C, m, n, ldc, h);
        for (int p = 0; p < k; p++) {
            va[p] = vb[p] = 0.0;
            for (int i = 0; i < m; i++) va[p] += abft_weight(i,d) * A[(long)i * lda + p];
            for (int j = 0; j < n; j++) vb[p] += abft_weight(j,d) * B[(long)p * ldb + j];
        }
        for (int t = 0; t < d-1; t++) {
            double x = 0.0, y = 0.0;
            for (int p = 0; p < k; p++) {
                if (t < m) x += A[(long)t * lda + p] * vb[p];
                if (t < n) y += va[p] * B[(long)p * ldb + t];
            }
            h[t] -= beta * pre[t] + alpha * (x+y);
            if (!isfinite(h[t])) return 0;
        }
        double wmax = abft_max_weight(d);
        for (int r = 0; r < count; r++) {
            int match = 1;
            for (int t = 0; t < d-1; t++) {
                double w = abft_weight(r,d);
                double pred = (t < length ? w*v[t] : 0.0) + (r == t ? dot : 0.0);
                double err = (t < length ? fabs(w)*abft_radius(v[t],b[t],c) : 0.0)
                           + (r == t ? dot_err : 0.0);
                // H combines row t and column t. Include error in h,
                // measured v and rounding of the prediction itself.
                double noise = wmax * ((t<m ? br[t] : 0.0) + (t<n ? bc[t] : 0.0)
                                       + 4.0*c*mass);
                double tol = 1.00001 * (err+noise);
                if (!isfinite(tol) || !isfinite(pred)) return 0;
                if (fabs(pred-h[t]) > tol) { match = 0; break; }
            }
            if (match) {
                if (hit >= 0) return 0;
                hit = r;
            }
        }
    }
    if (hit < 0) return 0;
    double *base = C + (row ? (long)hit * ldc : hit);
    long stride = row ? 1 : ldc;
    // Require a factor-two reduction of ||E||_inf before any write.
    // Do not modify components consistent with zero.
    for (int t = 0; t < length; t++) {
        double fixed = base[t*stride] - v[t];
        double upper = abft_radius(v[t],b[t],c) +
                       (fabs(v[t]) > b[t] ? 0x1p-52 * fabs(fixed) : fabs(v[t]));
        if (!isfinite(fixed) || !(2.0001 * upper < lower)) return 0;
    }
    for (int t = 0; t < length; t++)
        if (fabs(v[t]) > b[t]) base[t*stride] -= v[t];
    return 1;
}

// If the total error on one damaged line is zero, its index is missing.
// Probe one perpendicular line with nonzero syndrome. With trusted inputs,
// exact arithmetic and one damaged line, exactly one probe differs. Reuse
// that dot product when replaying the line: at most ni+nj-1 dot products.
static double abft_entry(const double *A, const double *B, long lda, long ldb,
                         int nk, int i, int j, double alpha, double init_c) {
    double s = 0.0;
    for (int k = 0; k < nk; k++)
        s += A[(long)i * lda + k] * B[(long)k * ldb + j];
    return init_c + alpha * s;
}

static int abft_replay_line(double *C, const double *A, const double *B,
                            int ni, int nj, int nk, long ldc, long lda, long ldb,
                            double alpha, double init_c, int row, int line,
                            int probe, double *buffer) {
    int length = row ? nj : ni;
    int missing = line < 0;
    if (missing) {
        double largest = 0.0;
        for (int t = 0; t < (row ? ni : nj); t++) {
            int i = row ? t : probe, j = row ? probe : t;
            double ref = abft_entry(A, B, lda, ldb, nk, i, j, alpha, init_c);
            double delta = fabs(C[(long)i * ldc + j] - ref);
            if (!isfinite(delta)) return 0;
            if (delta > largest) {
                largest = delta;
                line = t;
                buffer[probe] = ref;
            }
        }
        if (line < 0) return 0;
    }
    for (int t = 0; t < length; t++) {
        if (missing && t == probe) continue;
        buffer[t] = abft_entry(A, B, lda, ldb, nk, row ? line : t,
                               row ? t : line, alpha, init_c);
        if (!isfinite(buffer[t])) return 0;
    }
    for (int t = 0; t < length; t++)
        C[(long)(row ? line : t) * ldc + (row ? t : line)] = buffer[t];
    return 1;
}

static int atft_abft_rowcol_core(double *C, const double *A, const double *B,
                                 int ni, int nj, int nk, long ldc, long lda,
                                 long ldb, double alpha, double beta,
                                 const double *rowpre, const double *colpre,
                                 double init_c, const double *linepre) {
    double *vb = atft_abft_scratch(2, nk);
    double *va = atft_abft_scratch(4, nk);
    double *srow = atft_abft_scratch(5, ni);
    double *scol = atft_abft_scratch(6, nj);
    double *rcol = atft_abft_scratch(7, nj);
    if (!vb || !va || !srow || !scol || !rcol) return 0;

    double nrm_a = 0.0, nrm_b = 0.0;
    for (int k = 0; k < nk; k++) {
        double s = 0.0, rmax = 0.0;
        const double *row = B + (long)k * ldb;
        for (int j = 0; j < nj; j++) {
            s += row[j];
            double t = fabs(row[j]);
            if (t > rmax) rmax = t;
        }
        vb[k] = s;
        if (rmax > nrm_b) nrm_b = rmax;
    }
    for (int k = 0; k < nk; k++) va[k] = 0.0;
    for (int i = 0; i < ni; i++) {
        const double *row = A + (long)i * lda;
        double rmax = 0.0;
        for (int k = 0; k < nk; k++) {
            va[k] += row[k];
            double t = fabs(row[k]);
            if (t > rmax) rmax = t;
        }
        if (rmax > nrm_a) nrm_a = rmax;
    }

    int scaled = colpre && beta != 0.0;
    double c = abft_noise_factor(ni, nj, nk);
    double *br = NULL, *bc = NULL;
    if (scaled) {
        br = atft_abft_scratch(22, (long)ni + nj + 2L*nk);
        if (!br) return 0;
        bc = br + ni;
        double cz = c + ((ni > nj ? ni : nj) + 3.0) * 0x1p-53 * 1.0001;
        abft_abs_projections(C, A, B, ni, nj, nk, ldc, lda, ldb,
                             cz, 2.0*c*fabs(alpha), br, bc);
    }
    double base_tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 * (double)nk *
                      fabs(alpha) * nrm_a * nrm_b;
    int bad_i = -1, bad_j = -1, n_bad_i = 0, n_bad_j = 0, invalid = 0;

    for (int i = 0; i < ni; i++) {
        const double *crow = C + (long)i * ldc;
        const double *arow = A + (long)i * lda;
        double lhs = 0.0;
        for (int j = 0; j < nj; j++) lhs += crow[j];
        double acc = 0.0;
        for (int k = 0; k < nk; k++) acc += arow[k] * vb[k];
        double rhs = (rowpre ? beta * rowpre[i] : (double)nj * init_c) + alpha * acc;
        double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
        srow[i] = lhs - rhs;
        g_atft_abft.checks++;
        double tol = base_tol + ATFT_ABFT_KAPPA * ATFT_U_FP64 * scale * (double)nj;
        if (scaled) tol = br[i];
        if (!isfinite(srow[i]) || !isfinite(tol)) invalid = 1;
        if (fabs(srow[i]) > tol) {
            n_bad_i++;
            if (bad_i < 0 || fabs(srow[i]) > fabs(srow[bad_i])) bad_i = i;
        }
    }

    // Even a zero row syndrome leaves every zero-sum row error possible.
    for (int j = 0; j < nj; j++) {
        scol[j] = 0.0;
        rcol[j] = colpre ? beta * colpre[j] : (double)ni * init_c;
    }
    for (int i = 0; i < ni; i++) {
        const double *crow = C + (long)i * ldc;
        for (int j = 0; j < nj; j++) scol[j] += crow[j];
    }
    for (int k = 0; k < nk; k++) {
        const double *brow = B + (long)k * ldb;
        double w = alpha * va[k];
        for (int j = 0; j < nj; j++) rcol[j] += w * brow[j];
    }
    for (int j = 0; j < nj; j++) {
        scol[j] -= rcol[j];
        g_atft_abft.checks++;
        double tol = base_tol + ATFT_ABFT_KAPPA * ATFT_U_FP64 *
                                fmax(1.0, fabs(rcol[j])) * (double)ni;
        if (scaled) tol = bc[j];
        if (!isfinite(scol[j]) || !isfinite(tol)) invalid = 1;
        if (fabs(scol[j]) > tol) {
            n_bad_j++;
            if (bad_j < 0 || fabs(scol[j]) > fabs(scol[bad_j])) bad_j = j;
        }
    }
    if (!invalid && !n_bad_i && !n_bad_j) return 1;
    g_atft_abft.flagged++;
    g_atft_state.detected_faults++;
    if (!g_atft_abft_repair) return 1;

    // A single damaged row or column cannot have multiple significant
    // syndromes on BOTH axes. Never report a partial replay as recovery.
    int ok = 0;
    if (invalid || (n_bad_i > 1 && n_bad_j > 1)) {
        g_abft_rc_ambiguous++;
        return 1;
    }
    if (scaled) {
        if (n_bad_i == 1 && n_bad_j == 1) {
            ok = abft_intersection(C + (long)bad_i * ldc + bad_j, bad_i, bad_j,
                                   ni, nj, srow, scol, br, bc, c);
        } else if (n_bad_i > 1 || n_bad_j > 1) {
            int row = n_bad_j > 1;
            ok = abft_decode_line(C, A, B, ni, nj, nk, ldc, lda, ldb, alpha, beta,
                                  linepre, va, vb, row ? scol : srow, row,
                                  row ? bad_i : bad_j, br, bc, c);
        }
    } else if (n_bad_i == 1 && n_bad_j == 1) {
        double fixed = abft_entry(A, B, lda, ldb, nk, bad_i, bad_j, alpha, init_c);
        if (isfinite(fixed)) {
            C[(long)bad_i * ldc + bad_j] = fixed;
            ok = 1;
        }
    } else {
        // Multiple bad columns imply one damaged row, and vice versa.
        // If only a single sum fires, replay that whole line.
        int row = n_bad_j > 1 || (n_bad_i == 1 && n_bad_j == 0);
        ok = abft_replay_line(C, A, B, ni, nj, nk, ldc, lda, ldb, alpha, init_c,
                              row, row ? bad_i : bad_j, row ? bad_j : bad_i,
                              row ? scol : srow);
    }
    if (ok) {
        g_atft_abft.repaired++;
        g_atft_state.recovered_by_reexec++;
    } else {
        g_abft_rc_ambiguous++;
    }
    return 1;
}

void atft_abft_post_gemm(double *C, const double *A, const double *B,
                         int ni, int nj, int nk, long ldc, long lda, long ldb,
                         double alpha, double beta, const double *rowsum_pre,
                         const double *c_old) {
    if (!g_atft_abft_enabled) return;
    if (ni <= 0 || nj <= 0) return;
    if (!rowsum_pre) {
        atft_loop_vote_commit(0);
        return;
    }

    // 搜到的式子要求先把 B 沿 j 方向求和（O(n^2)），这一步被提到 i 循环之外，
    // 正是乘法从 O(n^3) 降到 O(n^2) 的来源
    double *vb = (double *)malloc(sizeof(double) * (size_t)nk);
    if (!vb) return;
    double nrm_a = 0.0, nrm_b = 0.0;
    for (int k = 0; k < nk; k++) {
        double s = 0.0, rowmax = 0.0;
        const double *row = B + (long)k * ldb;
        for (int j = 0; j < nj; j++) {
            s += row[j];
            double a = fabs(row[j]);
            if (a > rowmax) rowmax = a;
        }
        vb[k] = s;
        if (rowmax > nrm_b) nrm_b = rowmax;
    }
    for (int i = 0; i < ni; i++) {
        double rowmax = 0.0;
        const double *row = A + (long)i * lda;
        for (int k = 0; k < nk; k++) {
            double a = fabs(row[k]);
            if (a > rowmax) rowmax = a;
        }
        if (rowmax > nrm_a) nrm_a = rowmax;
    }

    double tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 * (double)nk * nrm_a * nrm_b;
    for (int i = 0; i < ni; i++) {
        double lhs = 0.0;
        double *crow = C + (long)i * ldc;
        for (int j = 0; j < nj; j++) lhs += crow[j];
        double acc = 0.0;
        const double *arow = A + (long)i * lda;
        for (int k = 0; k < nk; k++) acc += arow[k] * vb[k];
        double rhs = beta * rowsum_pre[i] + alpha * acc;
        double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
        g_atft_abft.checks++;
        if (!(fabs(lhs - rhs) <= tol + ATFT_ABFT_KAPPA * ATFT_U_FP64 * scale * (double)nj)) {
            g_atft_abft.flagged++;
            g_atft_state.detected_faults++;
            // 重算该行需要 C 的原值（C_new = beta*C_old + alpha*A*B）。
            // 只有行和是不够的 —— 这是 ABFT 的经典取舍：校验和 O(n) 足够检错，
            // 要**纠错**就得留下 O(n^2) 的原数据副本。副本仍是 O(n^2)，
            // 相对 O(n^3) 的原计算渐近免费。beta == 0 时不需要副本。
            if (g_atft_abft_repair && (beta == 0.0 || c_old)) {
                const double *old_row = c_old ? (c_old + (long)i * (long)nj) : NULL;
                for (int j = 0; j < nj; j++) {
                    double s = 0.0;
                    for (int k = 0; k < nk; k++)
                        s += arow[k] * B[(long)k * ldb + j];
                    crow[j] = (old_row ? beta * old_row[j] : 0.0) + alpha * s;
                }
                g_atft_abft.repaired++;
                g_atft_state.recovered_by_reexec++;
            }
        }
    }
    free(vb);
}

void atft_abft_check_matvec(const double *y, const double *A, const double *x,
                            int m, int n, long lda, int mode) {
    if (!g_atft_abft_enabled) return;
    double lhs = 0.0;
    int ylen = (mode == 0) ? m : n;
    for (int i = 0; i < ylen; i++) lhs += y[i];

    double rhs = 0.0, nrm_a = 0.0, nrm_x = 0.0;
    if (mode == 0) {
        // y[i] = sum_j A[i][j]*x[j]  ->  sum_i y[i] = sum_j (sum_i A[i][j]) * x[j]
        for (int j = 0; j < n; j++) {
            double col = 0.0;
            for (int i = 0; i < m; i++) {
                double a = A[(long)i * lda + j];
                col += a;
                if (fabs(a) > nrm_a) nrm_a = fabs(a);
            }
            rhs += col * x[j];
            if (fabs(x[j]) > nrm_x) nrm_x = fabs(x[j]);
        }
    } else {
        // y[j] = sum_i A[i][j]*x[i]  ->  sum_j y[j] = sum_i (sum_j A[i][j]) * x[i]
        for (int i = 0; i < m; i++) {
            double row = 0.0;
            for (int j = 0; j < n; j++) {
                double a = A[(long)i * lda + j];
                row += a;
                if (fabs(a) > nrm_a) nrm_a = fabs(a);
            }
            rhs += row * x[i];
            if (fabs(x[i]) > nrm_x) nrm_x = fabs(x[i]);
        }
    }
    double tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 * (double)(m > n ? m : n) * nrm_a * nrm_x;
    double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
    g_atft_abft.checks++;
    if (!(fabs(lhs - rhs) <= tol + ATFT_ABFT_KAPPA * ATFT_U_FP64 * scale * (double)ylen)) {
        g_atft_abft.flagged++;
        g_atft_state.detected_faults++;
    }
}

// ----------------------------------------------------------------------------
// 编译期自动插桩需要的暂存缓冲：行和与原数据副本。
// Pass 不方便在 IR 里做内存管理，所以由运行时给两块按需增长的静态缓冲。
// which: 0 = 行和（n 个 double），1 = 原数据副本（n 个 double）
// ----------------------------------------------------------------------------
// 三个槽位：0 = 行和，1 = 原数据副本，2 = B 的列和 vb
// 行列双向校验另用：3 = C 的列和快照，4 = A 的列和 va，5 = 行 syndrome，
//                  6 = 列 syndrome，7 = 列 rhs 暂存
static double *g_scratch[24] = {0};
static size_t  g_scratch_cap[24] = {0};

double *atft_abft_scratch(int which, long n) {
    if (which < 0 || which >= 24 || n <= 0) return NULL;
    size_t need = (size_t)n;
    if (g_scratch_cap[which] < need) {
        double *grown = (double *)realloc(g_scratch[which], sizeof(double) * need);
        if (!grown) return NULL;
        g_scratch[which] = grown;
        g_scratch_cap[which] = need;
    }
    return g_scratch[which];
}

// ----------------------------------------------------------------------------
// 行级校验的分解形式。与等价饱和搜到的式子**结构一致**：
//     sum_j C[i][j] - pre == alpha * sum_k A[i][k] * vb[k],  vb[k] = sum_j B[k][j]
// vb 与 i 无关，所以它被提到最外层只算一次（这正是 e-graph 把 sum_j 提出去的那一步），
// 每行只花 O(nj + nk)，整体 O(n^2)，相对内核的 O(n^3) 降一阶。
// ----------------------------------------------------------------------------
void atft_abft_colsum_into(const double *B, int nk, int nj, long ldb, double *vb) {
    static int once = 0;
    if (!once && getenv("ATFT_ABFT_VERBOSE")) {
        once = 1;
        fprintf(stderr, "ATFT_ABFT_BIND,nk=%d,nj=%d,ldb=%ld,vb=%p,enabled=%d\n",
                nk, nj, ldb, (void *)vb, g_atft_abft_enabled);
    }
    if (!g_atft_abft_enabled || !vb) return;
    for (int k = 0; k < nk; k++) {
        double s = 0.0;
        const double *row = B + (long)k * ldb;
        for (int j = 0; j < nj; j++) s += row[j];
        vb[k] = s;
    }
}

void atft_abft_check_row(double *crow, const double *arow, const double *B,
                         const double *vb, const double *crow_old,
                         int nj, int nk, long ldb, double alpha, double pre_sum) {
    if (!g_atft_abft_enabled || !vb) return;
    double lhs = 0.0;
    for (int j = 0; j < nj; j++) lhs += crow[j];
    double acc = 0.0, nrm_a = 0.0, nrm_v = 0.0;
    for (int k = 0; k < nk; k++) {
        acc += arow[k] * vb[k];
        double a = fabs(arow[k]), v = fabs(vb[k]);
        if (a > nrm_a) nrm_a = a;
        if (v > nrm_v) nrm_v = v;
    }
    double rhs = pre_sum + alpha * acc;
    double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
    double tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 *
                 ((double)nk * nrm_a * nrm_v + scale * (double)nj);
    g_atft_abft.checks++;
    if (fabs(lhs - rhs) <= tol) return;

    g_atft_abft.flagged++;
    g_atft_state.detected_faults++;
    if (g_atft_abft_repair && crow_old && B) {
        for (int j = 0; j < nj; j++) {
            double s = 0.0;
            for (int k = 0; k < nk; k++) s += arow[k] * B[(long)k * ldb + j];
            crow[j] = crow_old[j] + alpha * s;
        }
        g_atft_abft.repaired++;
        g_atft_state.recovered_by_reexec++;
    }
}

double atft_abft_row_presum(const double *crow, int nj, double *crow_copy) {
    if (!g_atft_abft_enabled) return 0.0;
    double s = 0.0;
    for (int j = 0; j < nj; j++) {
        s += crow[j];
        if (crow_copy) crow_copy[j] = crow[j];
    }
    return s;
}

// ----------------------------------------------------------------------------
// 累加器被**常量初始化**时的整矩阵校验。
//
// 不需要快照：归约开始前每个元素的值已知（就是那个常量 c），所以
//     sum_j C[i][j] == nj*c + alpha * sum_k A[i][k] * (sum_j B[k][j])
// 这把"归约区域必须排除其它写入"放宽成"其它写入的值是已知的"，
// 比做循环分布更一般 —— 分布只是让快照点存在，而这里直接把初值算出来。
// 重算也不需要原数据副本：原值就是 c。
// ----------------------------------------------------------------------------
void atft_abft_check_matrix_const_rc(double *C, const double *A, const double *B,
                                     int ni, int nj, int nk, long ldc, long lda,
                                     long ldb, double alpha, double init_c) {
    if (!g_atft_abft_enabled) return;
    if (!atft_abft_rowcol_core(C, A, B, ni, nj, nk, ldc, lda, ldb, alpha,
                               1.0, NULL, NULL, init_c, NULL))
        g_abft_rc_ambiguous++;
}

void atft_abft_check_matrix_const(double *C, const double *A, const double *B,
                                  int ni, int nj, int nk, long ldc, long lda,
                                  long ldb, double alpha, double init_c) {
    if (!g_atft_abft_enabled) return;
    if (g_atft_abft_colcheck) {
        atft_abft_check_matrix_const_rc(C, A, B, ni, nj, nk, ldc, lda, ldb, alpha, init_c);
        return;
    }
    double *vb = atft_abft_scratch(2, nk);
    if (!vb) return;
    for (int k = 0; k < nk; k++) {
        double s = 0.0;
        const double *row = B + (long)k * ldb;
        for (int j = 0; j < nj; j++) s += row[j];
        vb[k] = s;
    }
    for (int i = 0; i < ni; i++) {
        double *crow = C + (long)i * ldc;
        const double *arow = A + (long)i * lda;
        double lhs = 0.0;
        for (int j = 0; j < nj; j++) lhs += crow[j];
        double acc = 0.0, nrm_a = 0.0, nrm_v = 0.0;
        for (int k = 0; k < nk; k++) {
            acc += arow[k] * vb[k];
            double a = fabs(arow[k]), v = fabs(vb[k]);
            if (a > nrm_a) nrm_a = a;
            if (v > nrm_v) nrm_v = v;
        }
        double rhs = (double)nj * init_c + alpha * acc;
        double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
        double tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 *
                     ((double)nk * nrm_a * nrm_v + scale * (double)nj);
        g_atft_abft.checks++;
        if (fabs(lhs - rhs) <= tol) continue;
        g_atft_abft.flagged++;
        g_atft_state.detected_faults++;
        if (g_atft_abft_repair) {
            for (int j = 0; j < nj; j++) {
                double s = 0.0;
                for (int k = 0; k < nk; k++) s += arow[k] * B[(long)k * ldb + j];
                crow[j] = init_c + alpha * s;
            }
            g_atft_abft.repaired++;
            g_atft_state.recovered_by_reexec++;
        }
    }
}

// ----------------------------------------------------------------------------
// 整数通路的双模检错 + 冷路径重执行
//
// 第三份副本在无故障时提供零信息（与第二份逐位相同），有故障时只提供"被打中了"
// 这一个 bit。单次执行的期望故障数 a <= 4e-6，所以把常驻的第三份换成
// "检到不一致才整段重算"：平时 2 份 + 汇点比对，期望开销远低于三模的
// 3 份计算 + 4 条表决。
// 置位与取用分开，取用时清零，这样重算只做一次。
// ----------------------------------------------------------------------------
// 插桩直接按位或写这个全局（无分支无调用），运行时只负责取用与清零
int g_atft_dmr_hit = 0;
uint64_t g_atft_dmr_mismatches = 0;
uint64_t g_atft_dmr_reexecs = 0;

int atft_dmr_take_flag(void) {
    int f = g_atft_dmr_hit;
    g_atft_dmr_hit = 0;
    if (f) {
        g_atft_dmr_mismatches++;
        g_atft_state.detected_faults++;
        g_atft_dmr_reexecs++;
        g_atft_state.recovered_by_reexec++;
    }
    return f;
}

// 循环级检错的提交点：ok==0 表示本函数内某次表决不一致。检错(置检测标志)，
// 不就地纠错——恢复交系统级回滚(空天 checkpoint)。复用 DMR 检测标志通路，
// 使裁判层已有的检测统计能看到它。
void atft_loop_vote_commit(int ok) {
    if (!ok) {
        g_atft_dmr_hit = 1;
        g_atft_state.detected_faults++;
    }
}

// ============================================================================
// 广义二维步长 + 下三角前缀同态双线性校验（覆盖转置操作数、扁平化索引、syrk/syr2k 等）
// ============================================================================
// A caller declares the output contract for one GEMM. No inference from
// function names, and no change to the policy of unrelated checks.
static struct {
    const double *out;
    int rows, cols, seen, zero_start;
    double rtol, radius;
    int radius_bin;
    double start_us;
    atft_relu_status_t status;
} relu_scope;

void atft_abft_relu_begin(const double *out, int rows, int cols, double rtol) {
    relu_pending.cost = NULL;
    memset(&relu_scope, 0, sizeof(relu_scope));
    if (!out || rows <= 0 || cols <= 0 || !(rtol > 0 && rtol < 1)) return;
    relu_scope.out = out;
    relu_scope.rows = rows;
    relu_scope.cols = cols;
    relu_scope.rtol = rtol;
    if (g_relu_columns == RELU_AUTO) relu_scope.start_us = dl_now_us();
}

atft_relu_status_t atft_abft_relu_end(void) {
    return atft_abft_relu_end_bound(NULL);
}

atft_relu_status_t atft_abft_relu_end_bound(double *radius) {
    atft_relu_status_t status = relu_scope.status;
    if (relu_scope.out && g_atft_dmr_hit) status = ATFT_RELU_ALARM;
    if (radius) *radius = status == ATFT_RELU_SINGLE ? relu_scope.radius : INFINITY;
    if (relu_pending.cost && status != relu_pending.result) relu_pending.cost = NULL;
    memset(&relu_scope, 0, sizeof(relu_scope));
    return status;
}

// Both actions retain exactly the same acceptance rule. Neither a cheap
// estimate nor a calm ECC history can turn a missing proof into SINGLE.
static int relu_try_columns(void) {
    if (g_relu_columns != RELU_AUTO) return g_relu_columns != RELU_ROWS;
    // Pool samples unless the monitor is explicitly used as a predictor.
    int high = g_relu_split_ecc && atft_get_mode() == ATFT_MODE_HIGH;
    relu_cost_t *cost = &relu_cost[high][relu_scope.radius_bin];
    // Only a projection reveals its value. Probe on first use and after
    // 15 skips. Never force an expensive replay just to measure its cost.
    if (cost->samples && cost->gain_us <= 0 && ++cost->skipped < 16) return 0;
    cost->skipped = 0;
    relu_pending.cost = cost;
    relu_pending.start_us = dl_now_us();
    relu_pending.replay_us = relu_pending.start_us - relu_scope.start_us;
    return 1;
}

void atft_abft_relu_finish(int replay_changed) {
    relu_cost_t *cost = relu_pending.cost;
    if (!cost) return;
    relu_pending.cost = NULL;
    // SINGLE avoids the check run. ALARM avoids a third run only when
    // the first output actually differs from the retry (e.g. ReLU can
    // mask a pre-activation error). Otherwise only the column cost remains.
    int saved = relu_pending.result == ATFT_RELU_SINGLE ||
                (relu_pending.result == ATFT_RELU_ALARM && replay_changed);
    double gain = (saved ? relu_pending.replay_us : 0) - relu_pending.column_us;
    if (cost->samples < 16) cost->samples++;
    cost->gain_us += (gain - cost->gain_us) / cost->samples;
}

const double *atft_abft_pre_bilinear_source(const double *C, int ni, int nj,
                                            long ldc_i, long ldc_j, int tri_mode,
                                            double *rowsum_pre, double *c_copy) {
    if (!g_atft_abft_enabled) return C;
    int zero = g_relu_columns && C == relu_scope.out && !tri_mode &&
               ni == relu_scope.rows && nj == relu_scope.cols && ldc_i == nj && ldc_j == 1;
    int nocopy = getenv("ATFT_ABFT_NOCOPY") != NULL;
    for (int i = 0; i < ni; i++) {
        int jlim = (tri_mode == 1) ? (i + 1) : nj;
        double s = 0.0;
        for (int j = 0; j < jlim; j++) {
            double v = C[(long)i * ldc_i + (long)j * ldc_j];
            s += v;
            if (zero && v != 0.0) zero = 0;
            if (c_copy && !nocopy) c_copy[(long)i * nj + j] = v;
        }
        if (rowsum_pre) rowsum_pre[i] = s;
    }
    if (C == relu_scope.out) relu_scope.zero_start = zero;
    return c_copy && !nocopy && ldc_i == nj && ldc_j == 1 && ni > 0 && nj > 0
           && (!tri_mode || ni == nj) ? c_copy : C;
}

void atft_abft_pre_bilinear_gen(const double *C, int ni, int nj,
                                long ldc_i, long ldc_j, int tri_mode,
                                double *rowsum_pre, double *c_copy) {
    (void)atft_abft_pre_bilinear_source(C, ni, nj, ldc_i, ldc_j, tri_mode,
                                       rowsum_pre, c_copy);
}

// On an accepted row, |s-e| <= b+c|e| and |s| <= b give
// (s-b)/(1-c) <= e <= (s+b)/(1-c).  Keep the two signs separate.
static long double relu_limit(double b, double signed_s, double c) {
    return ((long double)b + signed_s) * (1.0L + 1e-12L) / (1.0L - c);
}

// v is the observed activation and delta is the change to its clean value.
// The excess squared error is convex in delta for 0 < eps < 1, so testing
// the two endpoints covers the whole interval, including zero.
static int relu_endpoint_ok(long double v, long double delta,
                            long double lower, long double eps2) {
    long double clean = lower + delta * (2*v + delta);
    return clean > 0 && delta * delta <= eps2 * clean;
}

static int relu_interval_ok(long double z, long double lo, long double hi,
                            long double lower, long double eps2) {
    // Avoid subtracting two nearly equal positive activations.
    long double v = z > 0 ? z : 0;
    long double left = z > 0 ? -fminl(hi, z) : 0;
    long double right = z > 0 ? -lo : fmaxl(0, z - lo);
    return relu_endpoint_ok(v, left, lower, eps2) &&
           relu_endpoint_ok(v, right, lower, eps2);
}

// A shortcut may request a column, but it cannot authorize release
// except when ReLU is identically zero over the row interval.
static int relu_needs_column(long double z, long double lo, long double hi,
                             long double lower, long double eps2, int wide) {
    if (z <= lo) return 0;
    if (wide && z >= 0) return 1;
    return !relu_interval_ok(z, lo, hi, lower, eps2);
}

typedef struct {
    const double *B, *sum_a, *abs_a;
    long bk, bj;
    int k;
    double c;
    double *s, *bound;
} relu_columns_t;

// Both evaluation orders use the same projection and rounding envelope.
static int relu_measure_column(relu_columns_t *cols, const double *C, int m, int n, int j) {
    double lhs = 0, z = 0, rhs = 0, t = 0;
    for (int i = 0; i < m; i++) {
        double value = C[(long)i*n + j];
        lhs += value;
        z += fabs(value);
    }
    for (int p = 0; p < cols->k; p++) {
        double b = cols->B[(long)p*cols->bk + (long)j*cols->bj];
        rhs += cols->sum_a[p] * b;
        t += cols->abs_a[p] * fabs(b);
    }
    double s = lhs - rhs, tol = 2.0 * cols->c * (z + t);
    if (!isfinite(tol) || !isfinite(s)) return 0;
    g_atft_abft.checks++;
    if (fabs(s) > tol) {
        g_atft_abft.flagged++;
        g_atft_state.detected_faults++;
        return -1;
    }
    cols->s[j] = s;
    cols->bound[j] = tol;
    return 1;
}

static atft_relu_status_t assess_relu(const double *C, int m, int n, double c,
                                     const double *residual, const double *bound,
                                     double energy, double max_radius,
                                     relu_columns_t *cols, double max_col) {
    // Row sums of squares followed by a sum of rows have path length <=
    // m+n+2. With signed int dimensions gamma_path < 5e-7. Discount tiny
    // squares as well. Never divide by a zero or unrepresentable norm.
    double lower = energy * (1.0 - 1e-6) - DBL_MIN * (double)m * n;
    if (!isfinite(lower) || lower <= DBL_MIN || !isfinite(max_radius))
        return ATFT_RELU_UNAVAILABLE;
    long double eps = relu_scope.rtol * (1.0L - 1e-12L);
    // Either direction independently bounds the same single change.
    long double radius = relu_limit(max_radius, 0, c);
    int needed = cols && g_relu_columns == RELU_NEEDED;
    if (cols && !needed) radius = fminl(radius, relu_limit(max_col, 0, cols->c));
    relu_scope.radius = nextafter((double)radius, INFINITY);
    long double budget = eps * sqrtl(lower) / (1 + eps);
    if (radius <= budget) return ATFT_RELU_SINGLE;
    if (!cols && g_relu_columns == RELU_AUTO) {
        // Relative to the SAME error budget as the decision, before any
        // column access. Bucketing affects cost prediction only.
        long double ratio = budget > 0 ? radius / budget : INFINITY;
        relu_scope.radius_bin = ratio < 0x1p31L ? ilogbl(ratio) : 31;
    }

    int single = 1, sign = 1, small = 0;
    for (int i = 0; i < m; i++) {
        long double pos = relu_limit(bound[i], residual[i], c);
        long double neg = relu_limit(bound[i], -residual[i], c);
        if (pos <= budget && neg <= budget) continue;
        // Let q = min(pos,neg). For z in [0,q], adding q is hardest
        // to rule out at smaller z. For z >= q, subtracting q is harder
        // than adding it at z=q. One failed test covers all z >= 0.
        long double q = pos < neg ? pos : neg;
        int wide = needed && !relu_endpoint_ok(q, q, lower, eps*eps);
        for (int j = 0; j < n; j++) {
            long double hi = pos, lo = -neg;
            long double z = C[(long)i*n + j];
            if (cols) {
                // An unread column is needed only if the row interval
                // admits a harmful change here. Cache it for later rows.
                if (needed && cols->bound[j] < 0) {
                    if (!relu_needs_column(z, lo, hi, lower, eps*eps, wide)) continue;
                    int ok = relu_measure_column(cols, C, m, n, j);
                    if (ok < 0) return ATFT_RELU_ALARM;
                    if (!ok) return ATFT_RELU_UNRESOLVED;
                    if (relu_limit(cols->bound[j] + fabs(cols->s[j]), 0, cols->c) <= budget) {
                        if (++small == n) return ATFT_RELU_SINGLE;
                        continue;
                    }
                }
                double b = cols->bound[j], s = cols->s[j];
                // |s| <= b and cols->c < 1e-6 for int dimensions. A
                // previously measured small column protects every row.
                if (needed && b <= budget * 0.25L) continue;
                hi = fminl(hi, relu_limit(b, s, cols->c));
                lo = fmaxl(lo, -relu_limit(b, -s, cols->c));
                if (hi <= budget && -lo <= budget) continue;
            }
            if (single && !relu_interval_ok(z, lo, hi, lower, eps*eps)) {
                // No other column can shrink this intersection. Stop only
                // for replay: a later column could still signal an alarm.
                if (needed) return ATFT_RELU_UNRESOLVED;
                single = 0;
            }
            if (needed) continue;
            // A sign flip requires e = 2z, changing the activation by -z.
            if (sign && lo <= 2*z && 2*z <= hi &&
                !relu_endpoint_ok(z > 0 ? z : 0, -z, lower, eps*eps))
                sign = 0;
            if (!single && !sign) return ATFT_RELU_UNRESOLVED;
        }
    }
    return single ? ATFT_RELU_SINGLE : ATFT_RELU_SIGN_ONLY;
}

// Optional second measurement, triggered by an inconclusive row check. This
// direction needs the old column sums. For C initially zero they are known
// exactly, even with snapshots disabled. Reuse the row checker's K-vectors.
static atft_relu_status_t refine_relu_columns(
    const double *C, const double *A, const double *B, int m, int n, int k,
    long ai, long ak, long bk, long bj, double *sum_a, double *abs_a,
    double row_c, const double *residual, const double *bound,
    double energy, double max_radius, atft_relu_status_t prior) {
    double *columns = atft_abft_scratch(9, 2L*n);
    if (!columns) return prior;
    double max_col = 0.0;
    double col_c = abft_noise_factor(1, m, k);
    for (int p = 0; p < k; p++) {
        double total = 0, mass = 0;
        for (int i = 0; i < m; i++) {
            double a = A[(long)i*ai + (long)p*ak];
            total += a;
            mass += fabs(a);
        }
        sum_a[p] = total;
        abs_a[p] = mass;
    }
    relu_columns_t cols = {B, sum_a, abs_a, bk, bj, k, col_c, columns, columns+n};
    if (g_relu_columns == RELU_NEEDED) {
        // A valid tolerance is nonnegative, even when the column is zero.
        for (int j = 0; j < n; j++) cols.bound[j] = -1;
    } else {
        for (int j = 0; j < n; j++) {
            int ok = relu_measure_column(&cols, C, m, n, j);
            if (ok < 0) return ATFT_RELU_ALARM;
            if (!ok) return prior;
            double radius = fabs(cols.s[j]) + cols.bound[j];
            if (radius > max_col) max_col = radius;
        }
    }
    return assess_relu(C, m, n, row_c, residual, bound, energy, max_radius, &cols, max_col);
}

void atft_abft_post_bilinear_gen(
    double *C, const double *A1, const double *B1,
    const double *A2, const double *B2,
    int ni, int nj, int nk,
    long ldc_i, long ldc_j,
    long lda1_i, long lda1_k, long ldb1_k, long ldb1_j,
    long lda2_i, long lda2_k, long ldb2_k, long ldb2_j,
    double alpha, double beta, int tri_mode, int has_init_const, double init_c,
    const double *rowsum_pre, const double *c_copy) {
    if (!g_atft_abft_enabled || !C || !A1 || !B1 || ni <= 0 || nj <= 0 || nk <= 0)
        return;
    // Use the row projection of the line-check noise bound only for
    // rectangular C += A*B. Keep the legacy threshold for other contracts.
    int supported = !tri_mode && !A2 && !B2 && alpha == 1.0 && beta == 1.0 &&
                    (!has_init_const || init_c == 0.0);
    int assess = 0;
    if (C == relu_scope.out) {
        relu_scope.status = ATFT_RELU_UNAVAILABLE;
        assess = !relu_scope.seen && supported && ni == relu_scope.rows &&
                 nj == relu_scope.cols && ldc_i == nj && ldc_j == 1;
        relu_scope.seen = 1;
    }
    int bounded = supported && (g_abft_row_bound || assess);
    double *vb1 = atft_abft_scratch(8, (bounded ? 2L * nk : nk) + (assess ? 2L * ni : 0));
    double *vb2 = (A2 && B2) ? atft_abft_scratch(9, nk) : NULL;
    if (bounded && (!vb1 || (!has_init_const && !rowsum_pre))) {
        atft_loop_vote_commit(0);
        return;
    }
    if (!vb1 || ((A2 && B2) && !vb2)) return;
    double *abs_b = bounded ? vb1 + nk : NULL;
    double coeff = bounded ? 2.0 * abft_noise_factor(1, nj, nk) : 0.0;
    double *residual = assess ? abs_b + nk : NULL;
    double *bound = assess ? residual + ni : NULL;
    double energy = 0.0, max_radius = 0.0;

    if (tri_mode == 1) {
        memset(vb1, 0, sizeof(double) * (size_t)nk);
        if (vb2) memset(vb2, 0, sizeof(double) * (size_t)nk);
    } else {
        for (int k = 0; k < nk; k++) {
            double s1 = 0.0, mass = 0.0;
            for (int j = 0; j < nj; j++) {
                double b = B1[(long)k * ldb1_k + (long)j * ldb1_j];
                s1 += b;
                if (bounded) mass += fabs(b);
            }
            vb1[k] = s1;
            if (bounded) abs_b[k] = mass;
            if (vb2) {
                double s2 = 0.0;
                for (int j = 0; j < nj; j++) s2 += B2[(long)k * ldb2_k + (long)j * ldb2_j];
                vb2[k] = s2;
            }
        }
    }

    for (int i = 0; i < ni; i++) {
        int jlim = (tri_mode == 1) ? (i + 1) : nj;
        if (tri_mode == 1) {
            for (int k = 0; k < nk; k++) {
                vb1[k] += B1[(long)k * ldb1_k + (long)i * ldb1_j];
                if (vb2) vb2[k] += B2[(long)k * ldb2_k + (long)i * ldb2_j];
            }
        }
        double lhs = 0.0, observed = 0.0, product = 0.0, row_energy = 0.0;
        for (int j = 0; j < jlim; j++) {
            double value = C[(long)i * ldc_i + (long)j * ldc_j];
            lhs += value;
            if (bounded) observed += fabs(value);
            if (assess && value > 0) row_energy += value * value;
        }

        double acc = 0.0, nrm_a = 0.0, nrm_v = 0.0;
        for (int k = 0; k < nk; k++) {
            double a1 = A1[(long)i * lda1_i + (long)k * lda1_k];
            double v1 = vb1[k];
            acc += a1 * v1;
            if (bounded) product += fabs(a1) * abs_b[k];
            if (fabs(a1) > nrm_a) nrm_a = fabs(a1);
            if (fabs(v1) > nrm_v) nrm_v = fabs(v1);
            if (vb2) {
                double a2 = A2[(long)i * lda2_i + (long)k * lda2_k];
                double v2 = vb2[k];
                acc += a2 * v2;
                if (fabs(a2) > nrm_a) nrm_a = fabs(a2);
                if (fabs(v2) > nrm_v) nrm_v = fabs(v2);
            }
        }
        double pre = has_init_const ? ((double)jlim * init_c)
                                    : (beta * (rowsum_pre ? rowsum_pre[i] : 0.0));
        double rhs = pre + alpha * acc;
        // For clean data (z+c)*Z + 2*c*T <= 2*c*(Z+T). Unlike a
        // fixed absolute floor, this scales with binary rescaling of B and C.
        double tol;
        if (bounded) {
            tol = coeff * (observed + product);
        } else {
            double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
            tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 *
                  ((double)nk * (vb2 ? 2.0 : 1.0) * nrm_a * nrm_v + scale * (double)jlim);
        }
        g_atft_abft.checks++;
        double s = lhs - rhs;
        if ((!bounded || isfinite(tol)) && fabs(s) <= tol) {
            if (assess) {
                energy += row_energy;
                residual[i] = s;
                bound[i] = tol;
                if (fabs(s) + tol > max_radius) max_radius = fabs(s) + tol;
            }
            continue;
        }

        if (assess) {
            relu_scope.status = ATFT_RELU_ALARM;
            assess = 0; // a repaired row must not certify the original execution
        }
        g_atft_abft.flagged++;
        g_atft_state.detected_faults++;
        // The low policy still passes scratch storage when pre_bilinear_gen
        // skips the snapshot. Never recover beta*C from stale scratch data.
        if (g_atft_abft_repair && (has_init_const || beta == 0.0 ||
                                   (c_copy && !getenv("ATFT_ABFT_NOCOPY")))) {
            for (int j = 0; j < jlim; j++) {
                double s = 0.0;
                for (int k = 0; k < nk; k++) {
                    s += A1[(long)i * lda1_i + (long)k * lda1_k] *
                         B1[(long)k * ldb1_k + (long)j * ldb1_j];
                    if (vb2) {
                        s += A2[(long)i * lda2_i + (long)k * lda2_k] *
                             B2[(long)k * ldb2_k + (long)j * ldb2_j];
                    }
                }
                double c0 = has_init_const ? init_c
                                           : ((beta == 0.0 || !c_copy) ? 0.0 : beta * c_copy[(long)i * nj + j]);
                C[(long)i * ldc_i + (long)j * ldc_j] = c0 + alpha * s;
            }
            g_atft_abft.repaired++;
            g_atft_state.recovered_by_reexec++;
        }
    }
    if (assess) {
        atft_relu_status_t result = assess_relu(C, ni, nj, coeff * 0.5, residual, bound,
                                                energy, max_radius, NULL, 0);
        if ((has_init_const || relu_scope.zero_start) &&
            (result == ATFT_RELU_UNRESOLVED || result == ATFT_RELU_SIGN_ONLY) &&
            relu_try_columns()) {
            result = refine_relu_columns(C, A1, B1, ni, nj, nk,
                                         lda1_i, lda1_k, ldb1_k, ldb1_j, vb1, abs_b,
                                         coeff * 0.5, residual, bound, energy, max_radius, result);
            if (g_relu_columns == RELU_AUTO) {
                relu_pending.column_us = dl_now_us() - relu_pending.start_us;
                relu_pending.result = result;
            }
        }
        relu_scope.status = result;
    }
}

// ============================================================================
// 批量切片向量-矩阵缩并校验（覆盖 4D 张量缩并 doitgen 等）
// ============================================================================
void atft_abft_mat_rowsum_strided(const double *M, int ns, int np,
                                  long ldm_s, long ldm_p, double *vm) {
    if (!g_atft_abft_enabled || !M || !vm) return;
    for (int s = 0; s < ns; s++) {
        double acc = 0.0;
        for (int p = 0; p < np; p++) acc += M[(long)s * ldm_s + (long)p * ldm_p];
        vm[s] = acc;
    }
}

void atft_abft_check_vecmat_batched(double *sum_vec, const double *v_slice,
                                    const double *M, const double *vm,
                                    int np, int ns, long lds_p, long ldv_s,
                                    long ldm_s, long ldm_p,
                                    double alpha, double init_c) {
    if (!g_atft_abft_enabled || !sum_vec || !v_slice || !vm || np <= 0 || ns <= 0)
        return;
    double lhs = 0.0;
    for (int p = 0; p < np; p++) lhs += sum_vec[(long)p * lds_p];
    double acc = 0.0, nrm_v = 0.0, nrm_m = 0.0;
    for (int s = 0; s < ns; s++) {
        double vv = v_slice[(long)s * ldv_s];
        double mv = vm[s];
        acc += vv * mv;
        if (fabs(vv) > nrm_v) nrm_v = fabs(vv);
        if (fabs(mv) > nrm_m) nrm_m = fabs(mv);
    }
    double rhs = (double)np * init_c + alpha * acc;
    double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
    double tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 *
                 ((double)ns * nrm_v * nrm_m + scale * (double)np);
    g_atft_abft.checks++;
    if (fabs(lhs - rhs) <= tol) return;

    g_atft_abft.flagged++;
    g_atft_state.detected_faults++;
    if (g_atft_abft_repair && M) {
        for (int p = 0; p < np; p++) {
            double s_acc = 0.0;
            for (int s = 0; s < ns; s++)
                s_acc += v_slice[(long)s * ldv_s] * M[(long)s * ldm_s + (long)p * ldm_p];
            sum_vec[(long)p * lds_p] = init_c + alpha * s_acc;
        }
        g_atft_abft.repaired++;
        g_atft_state.recovered_by_reexec++;
    }
}

// ============================================================================
// 编译期自动提取系数的 1D/2D/3D 乒乓对称模板（Stencil）谱模态 + 离散极值校验
// ============================================================================
static struct {
    int valid;
    int cached_dim, cached_n1, cached_n2, cached_n3;
    double cached_c0, cached_c1, cached_c2, cached_c3;
    double proj0[3];
    double src[3];
    double lam[3];
    double lo, hi;
    int has_extremum;
    size_t total_elems;
} g_stencil_ctx;

static void stencil_build_sin(int n, int k_harm, double *dst) {
    dst[0] = 0.0;
    dst[n - 1] = 0.0;
    double w = 3.14159265358979323846 * (double)k_harm / (double)(n - 1);
    for (int i = 1; i < n - 1; i++) dst[i] = sin(w * (double)i);
}

static void stencil_project3(int dim, int n1, int n2, int n3, const double *F,
                             const double *s1a, const double *s1b,
                             const double *s2a, const double *s2b,
                             const double *s3a, const double *s3b,
                             double out[3]) {
    out[0] = out[1] = out[2] = 0.0;
    if (dim == 1) {
        double a0 = 0.0, a1 = 0.0, a2 = 0.0;
        for (int i = 1; i < n1 - 1; i++) {
            double v = F[i];
            a0 += s1a[i] * v;
            a1 += s1b[i] * v;
            a2 += s2a[i] * v; // third 1D mode stored in s2a
        }
        out[0] = a0; out[1] = a1; out[2] = a2;
    } else if (dim == 2) {
        double a0 = 0.0, a1 = 0.0, a2 = 0.0;
        for (int i = 1; i < n1 - 1; i++) {
            const double *row = F + (size_t)i * (size_t)n2;
            double r_ja = 0.0, r_jb = 0.0;
            for (int j = 1; j < n2 - 1; j++) {
                double v = row[j];
                r_ja += s2a[j] * v;
                r_jb += s2b[j] * v;
            }
            a0 += s1a[i] * r_ja; // (1,1)
            a1 += s1a[i] * r_jb; // (1,2)
            a2 += s1b[i] * r_ja; // (2,1)
        }
        out[0] = a0; out[1] = a1; out[2] = a2;
    } else if (dim == 3) {
        double a0 = 0.0, a1 = 0.0, a2 = 0.0;
        for (int i = 1; i < n1 - 1; i++) {
            double p0 = 0.0, p1 = 0.0;
            for (int j = 1; j < n2 - 1; j++) {
                const double *row = F + ((size_t)i * (size_t)n2 + (size_t)j) * (size_t)n3;
                double rk_a = 0.0, rk_b = 0.0;
                for (int k = 1; k < n3 - 1; k++) {
                    double v = row[k];
                    rk_a += s3a[k] * v;
                    rk_b += s3b[k] * v;
                }
                p0 += s2a[j] * rk_a; // j=1, k=1
                p1 += s2a[j] * rk_b; // j=1, k=2
                a2 += s1a[i] * s2b[j] * rk_a; // (1,2,1)
            }
            a0 += s1a[i] * p0; // (1,1,1)
            a1 += s1a[i] * p1; // (1,1,2)
        }
        out[0] = a0; out[1] = a1; out[2] = a2;
    }
}

static void stencil_apply_half(int dim, int n1, int n2, int n3,
                               const double *src, double *dst,
                               double c0, double c1, double c2, double c3) {
    if (dim == 1) {
        for (int i = 1; i < n1 - 1; i++)
            dst[i] = c0 * src[i] + c1 * (src[i - 1] + src[i + 1]);
    } else if (dim == 2) {
        for (int i = 1; i < n1 - 1; i++)
            for (int j = 1; j < n2 - 1; j++) {
                size_t p = (size_t)i * (size_t)n2 + (size_t)j;
                dst[p] = c0 * src[p] + c1 * (src[p - n2] + src[p + n2])
                       + c2 * (src[p - 1] + src[p + 1]);
            }
    } else if (dim == 3) {
        size_t s_i = (size_t)n2 * (size_t)n3, s_j = (size_t)n3;
        for (int i = 1; i < n1 - 1; i++)
            for (int j = 1; j < n2 - 1; j++)
                for (int k = 1; k < n3 - 1; k++) {
                    size_t p = (size_t)i * s_i + (size_t)j * s_j + (size_t)k;
                    dst[p] = c0 * src[p] + c1 * (src[p - s_i] + src[p + s_i])
                           + c2 * (src[p - s_j] + src[p + s_j])
                           + c3 * (src[p - 1] + src[p + 1]);
                }
    }
}

static inline double stencil_b1_val(int q, int n1, const double *A0, const double *B0, double c1) {
    if (q == 0 || q == n1 - 1) return B0[q];
    if (q > 1 && q < n1 - 2) return 0.0;
    double a_l = (q - 1 == 0) ? A0[0] : 0.0;
    double a_r = (q + 1 == n1 - 1) ? A0[n1 - 1] : 0.0;
    return c1 * (a_l + a_r);
}

static inline double stencil_b2_val(int ii, int jj, int n1, int n2,
                                    const double *A0, const double *B0,
                                    double c1, double c2) {
    if (ii == 0 || ii == n1 - 1 || jj == 0 || jj == n2 - 1)
        return B0[(size_t)ii * (size_t)n2 + (size_t)jj];
    if (ii > 1 && ii < n1 - 2 && jj > 1 && jj < n2 - 2) return 0.0;
    double s = 0.0;
    if (ii - 1 == 0) s += c1 * A0[(size_t)jj];
    if (ii + 1 == n1 - 1) s += c1 * A0[(size_t)(n1 - 1) * (size_t)n2 + (size_t)jj];
    if (jj - 1 == 0) s += c2 * A0[(size_t)ii * (size_t)n2];
    if (jj + 1 == n2 - 1) s += c2 * A0[(size_t)ii * (size_t)n2 + (size_t)(n2 - 1)];
    return s;
}

static inline double stencil_b3_val(int ii, int jj, int kk, int n1, int n2, int n3,
                                    size_t s_i, size_t s_j,
                                    const double *A0, const double *B0,
                                    double c1, double c2, double c3) {
    if (ii == 0 || ii == n1 - 1 || jj == 0 || jj == n2 - 1 || kk == 0 || kk == n3 - 1)
        return B0[(size_t)ii * s_i + (size_t)jj * s_j + (size_t)kk];
    if (ii > 1 && ii < n1 - 2 && jj > 1 && jj < n2 - 2 && kk > 1 && kk < n3 - 2)
        return 0.0;
    double s = 0.0;
    if (ii - 1 == 0) s += c1 * A0[(size_t)jj * s_j + (size_t)kk];
    if (ii + 1 == n1 - 1) s += c1 * A0[(size_t)(n1 - 1) * s_i + (size_t)jj * s_j + (size_t)kk];
    if (jj - 1 == 0) s += c2 * A0[(size_t)ii * s_i + (size_t)kk];
    if (jj + 1 == n2 - 1) s += c2 * A0[(size_t)ii * s_i + (size_t)(n2 - 1) * s_j + (size_t)kk];
    if (kk - 1 == 0) s += c3 * A0[(size_t)ii * s_i + (size_t)jj * s_j];
    if (kk + 1 == n3 - 1) s += c3 * A0[(size_t)ii * s_i + (size_t)jj * s_j + (size_t)(n3 - 1)];
    return s;
}

// 仅在距边界 <=2 的薄壳上计算一步边界源项：复杂度 O(N^{d-1})，不触碰内部体元！
static void stencil_boundary_source_shell(
    int dim, int n1, int n2, int n3, const double *A0, const double *B0,
    double c0, double c1, double c2, double c3,
    const double *s1a, const double *s1b, const double *s2a, const double *s2b,
    const double *s3a, const double *s3b, double src_out[3]) {
    src_out[0] = src_out[1] = src_out[2] = 0.0;
    if (dim == 1) {
        for (int i = 1; i < n1 - 1; i++) {
            if (i > 2 && i < n1 - 3) continue;
            double v = c0 * stencil_b1_val(i, n1, A0, B0, c1)
                     + c1 * (stencil_b1_val(i - 1, n1, A0, B0, c1) +
                             stencil_b1_val(i + 1, n1, A0, B0, c1));
            src_out[0] += s1a[i] * v;
            src_out[1] += s1b[i] * v;
            src_out[2] += s2a[i] * v;
        }
    } else if (dim == 2) {
        for (int i = 1; i < n1 - 1; i++) {
            int i_near = (i <= 2 || i >= n1 - 3);
            for (int j = 1; j < n2 - 1; j++) {
                if (!i_near && j > 2 && j < n2 - 3) continue;
                double v = c0 * stencil_b2_val(i, j, n1, n2, A0, B0, c1, c2)
                         + c1 * (stencil_b2_val(i - 1, j, n1, n2, A0, B0, c1, c2) +
                                 stencil_b2_val(i + 1, j, n1, n2, A0, B0, c1, c2))
                         + c2 * (stencil_b2_val(i, j - 1, n1, n2, A0, B0, c1, c2) +
                                 stencil_b2_val(i, j + 1, n1, n2, A0, B0, c1, c2));
                src_out[0] += s1a[i] * s2a[j] * v;
                src_out[1] += s1a[i] * s2b[j] * v;
                src_out[2] += s1b[i] * s2a[j] * v;
            }
        }
    } else if (dim == 3) {
        size_t s_i = (size_t)n2 * (size_t)n3, s_j = (size_t)n3;
        for (int i = 1; i < n1 - 1; i++) {
            int i_near = (i <= 2 || i >= n1 - 3);
            for (int j = 1; j < n2 - 1; j++) {
                int ij_near = i_near || (j <= 2 || j >= n2 - 3);
                for (int k = 1; k < n3 - 1; k++) {
                    if (!ij_near && k > 2 && k < n3 - 3) continue;
                    double v = c0 * stencil_b3_val(i, j, k, n1, n2, n3, s_i, s_j, A0, B0, c1, c2, c3)
                             + c1 * (stencil_b3_val(i - 1, j, k, n1, n2, n3, s_i, s_j, A0, B0, c1, c2, c3) +
                                     stencil_b3_val(i + 1, j, k, n1, n2, n3, s_i, s_j, A0, B0, c1, c2, c3))
                             + c2 * (stencil_b3_val(i, j - 1, k, n1, n2, n3, s_i, s_j, A0, B0, c1, c2, c3) +
                                     stencil_b3_val(i, j + 1, k, n1, n2, n3, s_i, s_j, A0, B0, c1, c2, c3))
                             + c3 * (stencil_b3_val(i, j, k - 1, n1, n2, n3, s_i, s_j, A0, B0, c1, c2, c3) +
                                     stencil_b3_val(i, j, k + 1, n1, n2, n3, s_i, s_j, A0, B0, c1, c2, c3));
                    src_out[0] += s1a[i] * s2a[j] * s3a[k] * v;
                    src_out[1] += s1a[i] * s2a[j] * s3b[k] * v;
                    src_out[2] += s1a[i] * s2b[j] * s3a[k] * v;
                }
            }
        }
    }
}

void atft_stencil_pre(int dim, int tsteps, int n1, int n2, int n3,
                      const double *A, const double *B,
                      double c0, double c1, double c2, double c3) {
    g_stencil_ctx.valid = 0;
    if (!g_atft_abft_enabled || !A || !B || tsteps <= 0 || n1 < 5) return;
    if (dim >= 2 && n2 < 5) return;
    if (dim >= 3 && n3 < 5) return;

    size_t nn = (size_t)n1 * (size_t)(dim >= 2 ? n2 : 1) * (size_t)(dim >= 3 ? n3 : 1);
    g_stencil_ctx.total_elems = nn;

    int maxn = n1;
    if (dim >= 2 && n2 > maxn) maxn = n2;
    if (dim >= 3 && n3 > maxn) maxn = n3;
    double *sin_buf = atft_abft_scratch(10, (long)maxn * 6);
    if (!sin_buf) return;
    double *s1a = sin_buf, *s1b = sin_buf + maxn;
    double *s2a = sin_buf + 2 * maxn, *s2b = sin_buf + 3 * maxn;
    double *s3a = sin_buf + 4 * maxn, *s3b = sin_buf + 5 * maxn;

    if (g_stencil_ctx.cached_dim != dim || g_stencil_ctx.cached_n1 != n1 ||
        g_stencil_ctx.cached_n2 != n2 || g_stencil_ctx.cached_n3 != n3 ||
        g_stencil_ctx.cached_c0 != c0 || g_stencil_ctx.cached_c1 != c1 ||
        g_stencil_ctx.cached_c2 != c2 || g_stencil_ctx.cached_c3 != c3) {
        stencil_build_sin(n1, 1, s1a);
        stencil_build_sin(n1, 2, s1b);
        if (dim == 1) {
            stencil_build_sin(n1, 3, s2a);
        } else {
            stencil_build_sin(n2, 1, s2a);
            stencil_build_sin(n2, 2, s2b);
        }
        if (dim == 3) {
            stencil_build_sin(n3, 1, s3a);
            stencil_build_sin(n3, 2, s3b);
        }
        const double PI = 3.14159265358979323846;
        if (dim == 1) {
            for (int m = 0; m < 3; m++) {
                double mu = c0 + 2.0 * c1 * cos(PI * (double)(m + 1) / (double)(n1 - 1));
                g_stencil_ctx.lam[m] = mu * mu;
            }
        } else if (dim == 2) {
            int ks[3] = {1, 1, 2}, ls[3] = {1, 2, 1};
            for (int m = 0; m < 3; m++) {
                double mu = c0 + 2.0 * c1 * cos(PI * ks[m] / (double)(n1 - 1))
                               + 2.0 * c2 * cos(PI * ls[m] / (double)(n2 - 1));
                g_stencil_ctx.lam[m] = mu * mu;
            }
        } else if (dim == 3) {
            int ka[3] = {1, 1, 1}, kb[3] = {1, 1, 2}, kc[3] = {1, 2, 1};
            for (int m = 0; m < 3; m++) {
                double mu = c0 + 2.0 * c1 * cos(PI * ka[m] / (double)(n1 - 1))
                               + 2.0 * c2 * cos(PI * kb[m] / (double)(n2 - 1))
                               + 2.0 * c3 * cos(PI * kc[m] / (double)(n3 - 1));
                g_stencil_ctx.lam[m] = mu * mu;
            }
        }
        g_stencil_ctx.cached_dim = dim;
        g_stencil_ctx.cached_n1 = n1;
        g_stencil_ctx.cached_n2 = n2;
        g_stencil_ctx.cached_n3 = n3;
        g_stencil_ctx.cached_c0 = c0;
        g_stencil_ctx.cached_c1 = c1;
        g_stencil_ctx.cached_c2 = c2;
        g_stencil_ctx.cached_c3 = c3;
    }

    stencil_project3(dim, n1, n2, n3, A, s1a, s1b, s2a, s2b, s3a, s3b, g_stencil_ctx.proj0);
    stencil_boundary_source_shell(dim, n1, n2, n3, A, B, c0, c1, c2, c3,
                                  s1a, s1b, s2a, s2b, s3a, s3b, g_stencil_ctx.src);

    double wsum = c0 + 2.0 * c1 + (dim >= 2 ? 2.0 * c2 : 0.0) + (dim >= 3 ? 2.0 * c3 : 0.0);
    g_stencil_ctx.has_extremum = (c0 >= -1e-12 && c1 >= -1e-12 &&
                                  (dim < 2 || c2 >= -1e-12) && (dim < 3 || c3 >= -1e-12) &&
                                  wsum <= 1.0 + 1e-9);
    if (g_stencil_ctx.has_extremum) {
        double lo = A[0], hi = A[0];
        for (size_t q = 0; q < nn; q++) {
            if (A[q] < lo) lo = A[q];
            if (A[q] > hi) hi = A[q];
            if (B[q] < lo) lo = B[q];
            if (B[q] > hi) hi = B[q];
        }
        if (wsum < 1.0 - 1e-9) {
            if (0.0 < lo) lo = 0.0;
            if (0.0 > hi) hi = 0.0;
        }
        g_stencil_ctx.lo = lo;
        g_stencil_ctx.hi = hi;
    }

    if (g_atft_abft_repair && !getenv("ATFT_ABFT_NOCOPY")) {
        double *bakA = atft_abft_scratch(11, (long)nn);
        double *bakB = atft_abft_scratch(12, (long)nn);
        if (bakA && bakB) {
            memcpy(bakA, A, nn * sizeof(double));
            memcpy(bakB, B, nn * sizeof(double));
        }
    }
    g_stencil_ctx.valid = 1;
}

void atft_stencil_post(int dim, int tsteps, int n1, int n2, int n3,
                       double *A, double *B,
                       double c0, double c1, double c2, double c3) {
    if (!g_atft_abft_enabled || !g_stencil_ctx.valid) return;
    g_stencil_ctx.valid = 0;

    int maxn = n1;
    if (dim >= 2 && n2 > maxn) maxn = n2;
    if (dim >= 3 && n3 > maxn) maxn = n3;
    double *sin_buf = atft_abft_scratch(10, (long)maxn * 6);
    if (!sin_buf) return;
    double *s1a = sin_buf, *s1b = sin_buf + maxn;
    double *s2a = sin_buf + 2 * maxn, *s2b = sin_buf + 3 * maxn;
    double *s3a = sin_buf + 4 * maxn, *s3b = sin_buf + 5 * maxn;

    double act[3];
    stencil_project3(dim, n1, n2, n3, A, s1a, s1b, s2a, s2b, s3a, s3b, act);

    int bad = 0;
    size_t nn = g_stencil_ctx.total_elems;
    for (int m = 0; m < 3; m++) {
        double pred = g_stencil_ctx.proj0[m];
        double lm = g_stencil_ctx.lam[m], sr = g_stencil_ctx.src[m];
        for (int t = 0; t < tsteps; t++) pred = lm * pred + sr;
        double scale = fabs(pred) > 1.0 ? fabs(pred) : 1.0;
        double tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 * ((double)nn + (double)tsteps * 16.0) * scale;
        if (tol < 1e-9 * scale) tol = 1e-9 * scale;
        if (!(fabs(act[m] - pred) <= tol)) bad = 1;
    }

    if (!bad && g_stencil_ctx.has_extremum) {
        double eps = (g_stencil_ctx.hi - g_stencil_ctx.lo) * 1e-9 + 1e-12;
        double lo = g_stencil_ctx.lo - eps, hi = g_stencil_ctx.hi + eps;
        for (size_t q = 0; q < nn; q++) {
            double v = A[q];
            if (!isfinite(v) || v < lo || v > hi) { bad = 1; break; }
        }
    } else if (!bad) {
        for (size_t q = 0; q < nn; q++)
            if (!isfinite(A[q])) { bad = 1; break; }
    }

    g_atft_abft.checks++;
    if (!bad) return;

    g_atft_abft.flagged++;
    g_atft_state.detected_faults++;
    if (g_atft_abft_repair && !getenv("ATFT_ABFT_NOCOPY")) {
        double *bakA = atft_abft_scratch(11, (long)nn);
        double *bakB = atft_abft_scratch(12, (long)nn);
        if (bakA && bakB) {
            memcpy(A, bakA, nn * sizeof(double));
            memcpy(B, bakB, nn * sizeof(double));
            for (int t = 0; t < tsteps; t++) {
                stencil_apply_half(dim, n1, n2, n3, A, B, c0, c1, c2, c3);
                stencil_apply_half(dim, n1, n2, n3, B, A, c0, c1, c2, c3);
            }
            g_atft_abft.repaired++;
            g_atft_state.recovered_by_reexec++;
        }
    }
}

// ============================================================================
// 5C. 原位三角算子行和同态与矩阵分解/求解逆映射事后投影验算
// ============================================================================
static struct {
    int valid;
    int has_backup;
    double nrm_b;
} g_trmm_ctx = {0};

void atft_trmm_pre(const double *B, int m, int n, long ldb_i, long ldb_j) {
    g_trmm_ctx.valid = 0;
    g_trmm_ctx.has_backup = 0;
    if (!g_atft_abft_enabled || !B || m <= 0 || n <= 0) return;

    double *spre = atft_abft_scratch(13, (long)m);
    if (!spre) return;

    double nrm_b = 0.0;
    for (int i = 0; i < m; i++) {
        double s = 0.0;
        const double *row = B + (long)i * ldb_i;
        for (int j = 0; j < n; j++) {
            double v = row[(long)j * ldb_j];
            s += v;
            double av = fabs(v);
            if (av > nrm_b) nrm_b = av;
        }
        spre[i] = s;
    }
    g_trmm_ctx.nrm_b = nrm_b;

    if (g_atft_abft_repair && !getenv("ATFT_ABFT_NOCOPY")) {
        double *bakB = atft_abft_scratch(14, (long)m * (long)n);
        if (bakB) {
            for (int i = 0; i < m; i++)
                for (int j = 0; j < n; j++)
                    bakB[(long)i * n + j] = B[(long)i * ldb_i + (long)j * ldb_j];
            g_trmm_ctx.has_backup = 1;
        }
    }
    g_trmm_ctx.valid = 1;
}

void atft_trmm_post(double *B, const double *A, int m, int n,
                    long ldb_i, long ldb_j, long lda_k, long lda_i,
                    double alpha) {
    if (!g_atft_abft_enabled || !g_trmm_ctx.valid || !B || !A) return;
    g_trmm_ctx.valid = 0;

    double *spre = atft_abft_scratch(13, (long)m);
    if (!spre) return;

    double nrm_a = 1.0;
    for (int i = 0; i < m; i++)
        for (int k = i + 1; k < m; k++) {
            double av = fabs(A[(long)k * lda_k + (long)i * lda_i]);
            if (av > nrm_a) nrm_a = av;
        }

    double base_tol = ATFT_ABFT_KAPPA * ATFT_U_FP64 * (double)(m + n) *
                      (fabs(alpha) + 1.0) * nrm_a * (g_trmm_ctx.nrm_b + 1.0);
    if (base_tol < 1e-10) base_tol = 1e-10;

    int bad = 0;
    for (int i = 0; i < m; i++) {
        double rhs = spre[i];
        for (int k = i + 1; k < m; k++)
            rhs += A[(long)k * lda_k + (long)i * lda_i] * spre[k];
        rhs *= alpha;

        double lhs = 0.0;
        const double *row = B + (long)i * ldb_i;
        for (int j = 0; j < n; j++) lhs += row[(long)j * ldb_j];

        g_atft_abft.checks++;
        double scale = fabs(rhs) > 1.0 ? fabs(rhs) : 1.0;
        if (!isfinite(lhs) || !(fabs(lhs - rhs) <= base_tol + 1e-10 * scale)) {
            bad = 1;
            break;
        }
    }
    if (!bad) return;

    g_atft_abft.flagged++;
    g_atft_state.detected_faults++;
    if (g_atft_abft_repair && g_trmm_ctx.has_backup) {
        double *bakB = atft_abft_scratch(14, (long)m * (long)n);
        if (bakB) {
            for (int i = 0; i < m; i++)
                for (int j = 0; j < n; j++)
                    B[(long)i * ldb_i + (long)j * ldb_j] = bakB[(long)i * n + j];
            for (int i = 0; i < m; i++) {
                for (int j = 0; j < n; j++) {
                    double s = B[(long)i * ldb_i + (long)j * ldb_j];
                    for (int k = i + 1; k < m; k++)
                        s += A[(long)k * lda_k + (long)i * lda_i] *
                             B[(long)k * ldb_i + (long)j * ldb_j];
                    B[(long)i * ldb_i + (long)j * ldb_j] = alpha * s;
                }
            }
            g_atft_abft.repaired++;
            g_atft_state.recovered_by_reexec++;
        }
    }
}

static struct {
    int valid;
    int has_backup;
    int cached_n;
    double nrm_a;
    double norm_inf_a;
    double nrm_b;
} g_fact_ctx = {0};

// ============================================================================
// 在线条件数估计与数值病态双门控（Condition-Number Gated Escalation）
// ============================================================================
static int      g_cond_gate_inited = 0;
static int      g_cond_gate_enabled = 0;
static double   g_cond_fwd_tol = 1e-4;
static int      g_cond_need_tmr = 0;
static int      g_cond_retry_pending = 0;
static double   g_cond_last_kappa = 1.0;
static uint64_t g_cond_escalations = 0;

static void cond_gate_lazy_init(void) {
    if (g_cond_gate_inited) return;
    g_cond_gate_inited = 1;
    const char *e = getenv("ATFT_COND_GATE");
    if (e && atoi(e) != 0) g_cond_gate_enabled = 1;
    const char *ft = getenv("ATFT_FWD_TOL");
    if (ft) {
        double v = atof(ft);
        if (v > 0.0) g_cond_fwd_tol = v;
    }
}

void atft_cond_gate_set(int enabled, double fwd_tol) {
    g_cond_gate_inited = 1;
    g_cond_gate_enabled = enabled ? 1 : 0;
    if (fwd_tol > 0.0) g_cond_fwd_tol = fwd_tol;
}

void atft_cond_gate_reset(void) {
    g_cond_need_tmr = 0;
    g_cond_retry_pending = 0;
    g_cond_last_kappa = 1.0;
    g_cond_escalations = 0;
}

int atft_cond_need_tmr(void) {
    cond_gate_lazy_init();
    return g_cond_gate_enabled ? g_cond_need_tmr : 0;
}

int atft_cond_consume_retry(void) {
    int r = g_cond_retry_pending;
    g_cond_retry_pending = 0;
    return r;
}

double atft_cond_last_kappa(void) {
    return g_cond_last_kappa;
}

uint64_t atft_cond_escalations(void) {
    return g_cond_escalations;
}

// ============================================================================
// 硬实时截止期感知的保护档在线选择（Deadline-Gated Tier Selection）
// ============================================================================
// 现象学基础（results/opt/roadmap/diag_tail_latency_deadline.csv）：故障击中触发
// 冷路径恢复时的尾延迟满足 rho = L_repair / L_clean = 1 + C_repair/C_kernel。
// 整核重算（seidel2d 通用 DMR）rho ≈ 3.3，行级局部修复（gemm ABFT）rho ≈ 1.09，
// 寄存器内三中值 VecTMR 无重算分支、尾延迟平坦（P99 ≈ P50）。因此给定单次调用
// 截止期 D 与环境故障概率 p_hat：只要 p_hat 超过任务容忍度且 L_repair > D，
// “检错+冷重算”档的期望违约率就不可接受，必须升档到无抖动精确冗余；辐射平静
// （p_hat 衰减回容忍度以下）则回退便宜档。本块对每个编译期生成的双版本调用点
// 做在线 EWMA 标定与选档判决，判决只依赖测量量，与具体内核形状无关。
#define ATFT_DL_MAX_SITES 32

typedef struct {
    const void *site;       // 调用点键（编译期传入的分发函数地址）
    double   clean_us;      // 无故障快档调用延迟 EWMA
    double   repair_us;     // 含恢复的整episode端到端延迟 EWMA（harness 上报或理论下界估计）
    double   tmr_us;        // 精确冗余档调用延迟 EWMA
    double   p_hat;         // 单次调用故障概率 EWMA
    uint64_t flagged0;      // begin 时刻的 ABFT flagged 计数（用于检出本调用内的异常）
    uint64_t fast_calls;
    uint64_t tmr_calls;
    uint64_t since_probe;   // 距上次快档探测的 TMR 档调用数
    int      tier;          // 当前档位 0=fast(检错+冷重算) 1=tmr(无抖动精确冗余)
    double   t0_us;         // 本次 begin 时刻（0 = 未在调用内）
} dl_site_t;

static dl_site_t g_dl_sites[ATFT_DL_MAX_SITES];
static int        g_dl_inited = 0;
static int        g_dl_enabled = 0;
static double     g_dl_deadline_us = 0.0;
static double     g_dl_miss_tol = 1e-3;
// EMA 标准定义 alpha = 2/(N+1)（Brown 1956 指数平滑），N 为估计器时间常数（次调用）。
// 默认 N=64；可用 ATFT_DL_EWMA_N 校准。这是估计器常数，不是拍脑袋阈值。
static double     g_dl_alpha = 2.0 / 65.0;
static uint64_t   g_dl_escalations = 0;
static dl_site_t *g_dl_last_site = NULL;
static int        g_dl_force = 0;   // 0=自动选档 1=锁快档 2=锁精确冗余档（消融对照用）

static double dl_now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e6 + (double)ts.tv_nsec * 1e-3;
}

static void dl_env_read(void) {
    static int env_read = 0;
    if (env_read) return;
    env_read = 1;
    const char *d = getenv("ATFT_DEADLINE_US");
    if (d) {
        double v = atof(d);
        if (v > 0.0) { g_dl_deadline_us = v; g_dl_enabled = 1; }
    }
    const char *m = getenv("ATFT_DL_MISS_TOL");
    if (m) {
        double v = atof(m);
        if (v >= 0.0) g_dl_miss_tol = v;
    }
    const char *a = getenv("ATFT_DL_EWMA_N");
    if (a) {
        double v = atof(a);
        if (v >= 1.0) g_dl_alpha = 2.0 / (v + 1.0);
    }
    const char *f = getenv("ATFT_DL_FORCE");
    if (f) g_dl_force = atoi(f);
}

static void dl_lazy_init(void) {
    if (g_dl_inited) return;
    g_dl_inited = 1;
    dl_env_read();
}

void atft_deadline_set(double deadline_us, double miss_tol) {
    dl_env_read();   // 先保证 ATFT_DL_FORCE 等环境已读，再应用显式覆盖
    g_dl_inited = 1;
    if (deadline_us > 0.0) {
        g_dl_deadline_us = deadline_us;
        g_dl_enabled = 1;
    } else {
        g_dl_enabled = 0;
    }
    if (miss_tol >= 0.0) g_dl_miss_tol = miss_tol;
}

void atft_deadline_reset(void) {
    memset(g_dl_sites, 0, sizeof(g_dl_sites));
    g_dl_escalations = 0;
    g_dl_last_site = NULL;
}

static dl_site_t *dl_site_of(const void *site) {
    for (int i = 0; i < ATFT_DL_MAX_SITES; ++i)
        if (g_dl_sites[i].site == site) return &g_dl_sites[i];
    for (int i = 0; i < ATFT_DL_MAX_SITES; ++i)
        if (g_dl_sites[i].site == NULL) {
            g_dl_sites[i].site = site;
            return &g_dl_sites[i];
        }
    return NULL;
}

int atft_dl_begin(const void *site) {
    dl_lazy_init();
    if (!g_dl_enabled) { g_dl_last_site = NULL; return 0; }
    dl_site_t *s = dl_site_of(site);
    if (!s) return 0;
    s->t0_us = dl_now_us();
    s->flagged0 = g_atft_abft.flagged;
    g_dl_last_site = s;

    if (g_dl_force == 1) return 0;   // 消融：锁快档（始终检错+冷重算）
    if (g_dl_force == 2) return 1;   // 消融：锁精确冗余档（始终无抖动三中值）

    if (s->tier == 1) {
        // TMR 档中值表决吸收故障、不产生检出事件，p_hat 在其间无新证据。
        // 每两个估计器时间常数做一次快档探测（explore），用真实证据驱动降档，
        // 平静期探测代价即快档本身；突发期探测最多引入 1/(2N) 比例的风险敞口。
        uint64_t probe_interval = (uint64_t)(2.0 / g_dl_alpha);
        if (s->since_probe >= probe_interval) {
            s->since_probe = 0;
            return 0;
        }
        // 平静证据足够（p_hat 已衰减回容忍度以下）-> 降档回便宜档（闭环）
        if (s->p_hat <= g_dl_miss_tol) s->tier = 0;
        return s->tier;
    }
    // 快档修复延迟超截止期 且 环境故障概率超任务容忍度 -> 升档无抖动精确冗余
    if (s->repair_us > g_dl_deadline_us && s->p_hat > g_dl_miss_tol) {
        s->tier = 1;
        g_dl_escalations++;
    }
    return s->tier;
}

void atft_dl_end(const void *site, int tier) {
    if (!g_dl_enabled) return;
    dl_site_t *s = dl_site_of(site);
    if (!s || s->t0_us <= 0.0) return;
    double dt = dl_now_us() - s->t0_us;
    s->t0_us = 0.0;

    if (tier == 1) {
        s->tmr_calls++;
        s->since_probe++;
        s->tmr_us = (s->tmr_calls == 1) ? dt : s->tmr_us + g_dl_alpha * (dt - s->tmr_us);
        return; // 表决吸收，无故障观测，p_hat 保持冻结
    }

    s->fast_calls++;
    int struck = (g_atft_dmr_hit != 0) || (g_atft_abft.flagged > s->flagged0);
    if (struck) {
        s->p_hat += g_dl_alpha * (1.0 - s->p_hat);
        // 修复 episode 全延迟由 harness 经 atft_dl_report_recovery 上报后覆盖；
        // 此处先给理论下界估计：冷路径恢复至少整核重算一次（C_repair >= C_kernel
        // => rho >= 2），而行级/内部修复的 dt 已含修复代价（dt >= clean）。
        double lb = dt;
        if (s->clean_us > 0.0 && 2.0 * s->clean_us > lb) lb = 2.0 * s->clean_us;
        s->repair_us = (s->repair_us <= 0.0) ? lb : s->repair_us + g_dl_alpha * (lb - s->repair_us);
    } else {
        s->p_hat += g_dl_alpha * (0.0 - s->p_hat);
        s->clean_us = (s->fast_calls == 1) ? dt : s->clean_us + g_dl_alpha * (dt - s->clean_us);
    }
}

void atft_dl_report_recovery(double total_us) {
    if (!g_dl_enabled || !g_dl_last_site) return;
    dl_site_t *s = g_dl_last_site;
    if (!(total_us > 0.0)) return;
    s->repair_us = (s->repair_us <= 0.0) ? total_us
                                         : s->repair_us + g_dl_alpha * (total_us - s->repair_us);
}

uint64_t atft_dl_escalations(void) {
    return g_dl_escalations;
}

int atft_dl_site_count(void) {
    int n = 0;
    for (int i = 0; i < ATFT_DL_MAX_SITES; ++i)
        if (g_dl_sites[i].site != NULL) n++;
    return n;
}

int atft_dl_site_stats(int idx, double *clean_us, double *repair_us, double *tmr_us,
                       double *p_hat, uint64_t *fast_calls, uint64_t *tmr_calls, int *tier) {
    int seen = -1;
    for (int i = 0; i < ATFT_DL_MAX_SITES; ++i) {
        if (g_dl_sites[i].site == NULL) continue;
        seen++;
        if (seen != idx) continue;
        if (clean_us)   *clean_us   = g_dl_sites[i].clean_us;
        if (repair_us)  *repair_us  = g_dl_sites[i].repair_us;
        if (tmr_us)     *tmr_us     = g_dl_sites[i].tmr_us;
        if (p_hat)      *p_hat      = g_dl_sites[i].p_hat;
        if (fast_calls) *fast_calls = g_dl_sites[i].fast_calls;
        if (tmr_calls)  *tmr_calls  = g_dl_sites[i].tmr_calls;
        if (tier)       *tier       = g_dl_sites[i].tier;
        return 1;
    }
    return 0;
}

// O(N^2) Cline-Higham 对抗选符号三角逆范数估计 + 对角主元比下界
// 利用刚算出的三角因子（LU 或 Cholesky），零 O(N^3) 求逆开销即可给出同数量级精确的 kappa(A)。
static double estimate_cond_from_factors(int kind, int n, const double *A,
                                         long lda_i, long lda_j, double norm_inf_a) {
    double *buf = atft_abft_scratch(19, (long)n * 2);
    if (!buf || n <= 0) return 1.0;
    double *v = buf, *w = buf + n;

    double dmax = 0.0, dmin = 1e300;
    for (int i = 0; i < n; i++) {
        double d = fabs(A[(long)i * lda_i + (long)i * lda_j]);
        if (!isfinite(d) || d <= 1e-300) return 1e16;
        if (d > dmax) dmax = d;
        if (d < dmin) dmin = d;
    }
    double k_diag = (kind == 2) ? ((dmax / dmin) * (dmax / dmin)) : (dmax / dmin);

    double wmax = 0.0;
    if (kind == 2) {
        // Solve L * v = e (e_i in {+1, -1} chosen adversarially to maximize |v_i|)
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double s = 0.0;
            for (int j = 0; j < i; j++) s += row[(long)j * lda_j] * v[j];
            double e = (s <= 0.0) ? 1.0 : -1.0;
            double d = row[(long)i * lda_j];
            v[i] = (e - s) / d;
        }
        // Solve L^T * w = v
        for (int i = n - 1; i >= 0; i--) {
            double s = v[i];
            for (int j = i + 1; j < n; j++)
                s -= A[(long)j * lda_i + (long)i * lda_j] * w[j];
            double d = A[(long)i * lda_i + (long)i * lda_j];
            w[i] = s / d;
            double aw = fabs(w[i]);
            if (aw > wmax) wmax = aw;
        }
    } else {
        // Solve L_unit * v = e (adversarial sign choice)
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double s = 0.0;
            for (int j = 0; j < i; j++) s += row[(long)j * lda_j] * v[j];
            double e = (s <= 0.0) ? 1.0 : -1.0;
            v[i] = e - s;
        }
        // Solve U * w = v
        for (int i = n - 1; i >= 0; i--) {
            const double *row = A + (long)i * lda_i;
            double s = v[i];
            for (int j = i + 1; j < n; j++) s -= row[(long)j * lda_j] * w[j];
            double d = row[(long)i * lda_j];
            w[i] = s / d;
            double aw = fabs(w[i]);
            if (aw > wmax) wmax = aw;
        }
    }

    if (!isfinite(wmax)) return 1e16;
    double k_est = norm_inf_a * wmax;
    return (k_est > k_diag) ? k_est : k_diag;
}

static void fact_ensure_probes(int n, double **r0_out, double **r1_out) {
    double *rbuf = atft_abft_scratch(15, (long)n * 2);
    if (!rbuf) { *r0_out = *r1_out = NULL; return; }
    double *r0 = rbuf, *r1 = rbuf + n;
    if (g_fact_ctx.cached_n != n) {
        for (int j = 0; j < n; j++) {
            r0[j] = 1.0 + 0.37 * sin(0.731 * (double)(j + 1) + 0.41);
            r1[j] = 1.0 + 0.41 * cos(1.193 * (double)(j + 1) + 0.27);
        }
        g_fact_ctx.cached_n = n;
    }
    *r0_out = r0;
    *r1_out = r1;
}

void atft_fact_pre(int kind, int n, const double *A, long lda_i, long lda_j,
                   const double *b, long ldb) {
    g_fact_ctx.valid = 0;
    g_fact_ctx.has_backup = 0;
    if (!g_atft_abft_enabled || !A || n <= 0) return;

    double *r0 = NULL, *r1 = NULL;
    fact_ensure_probes(n, &r0, &r1);
    double *zbuf = atft_abft_scratch(16, (long)n * 2);
    if (!r0 || !r1 || !zbuf) return;
    double *z0 = zbuf, *z1 = zbuf + n;

    double nrm_a = 0.0;
    double norm_inf_a = 0.0;
    if (kind == 2) {
        double *rabs = atft_abft_scratch(20, (long)n);
        for (int i = 0; i < n; i++) {
            z0[i] = 0.0; z1[i] = 0.0;
            if (rabs) rabs[i] = 0.0;
        }
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double d = row[(long)i * lda_j];
            double ad = fabs(d);
            if (ad > nrm_a) nrm_a = ad;
            if (rabs) rabs[i] += ad;
            z0[i] += d * r0[i];
            z1[i] += d * r1[i];
            for (int j = 0; j < i; j++) {
                double v = row[(long)j * lda_j];
                double av = fabs(v);
                if (av > nrm_a) nrm_a = av;
                if (rabs) { rabs[i] += av; rabs[j] += av; }
                z0[i] += v * r0[j];
                z0[j] += v * r0[i];
                z1[i] += v * r1[j];
                z1[j] += v * r1[i];
            }
        }
        if (rabs) {
            for (int i = 0; i < n; i++)
                if (rabs[i] > norm_inf_a) norm_inf_a = rabs[i];
        } else {
            norm_inf_a = (double)n * nrm_a;
        }
    } else {
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double s0 = 0.0, s1 = 0.0, rsum = 0.0;
            for (int j = 0; j < n; j++) {
                double v = row[(long)j * lda_j];
                double av = fabs(v);
                if (av > nrm_a) nrm_a = av;
                rsum += av;
                s0 += v * r0[j];
                s1 += v * r1[j];
            }
            if (rsum > norm_inf_a) norm_inf_a = rsum;
            z0[i] = s0;
            z1[i] = s1;
        }
    }
    g_fact_ctx.nrm_a = nrm_a;
    g_fact_ctx.norm_inf_a = norm_inf_a;

    double nrm_b = 0.0;
    if (kind == 3 && b) {
        for (int i = 0; i < n; i++) {
            double av = fabs(b[(long)i * ldb]);
            if (av > nrm_b) nrm_b = av;
        }
    }
    g_fact_ctx.nrm_b = nrm_b;

    if (g_atft_abft_repair && !getenv("ATFT_ABFT_NOCOPY")) {
        double *bakA = atft_abft_scratch(17, (long)n * (long)n);
        if (bakA) {
            for (int i = 0; i < n; i++)
                for (int j = 0; j < n; j++)
                    bakA[(long)i * n + j] = A[(long)i * lda_i + (long)j * lda_j];
            g_fact_ctx.has_backup = 1;
        }
    }
    g_fact_ctx.valid = 1;
}

void atft_fact_post(int kind, int n, double *A, long lda_i, long lda_j,
                    const double *b, long ldb,
                    double *x, long ldx, double *y, long ldy) {
    if (!g_atft_abft_enabled || !g_fact_ctx.valid || !A || n <= 0) return;
    g_fact_ctx.valid = 0;

    double *r0 = NULL, *r1 = NULL;
    fact_ensure_probes(n, &r0, &r1);
    double *zbuf = atft_abft_scratch(16, (long)n * 2);
    double *ubuf = atft_abft_scratch(18, (long)n * 2);
    if (!r0 || !r1 || !zbuf || !ubuf) return;
    double *z0 = zbuf, *z1 = zbuf + n;
    double *u0 = ubuf, *u1 = ubuf + n;

    // Higham (2002, Theorem 9.3) 机器精度后向误差紧界（消除拍脑袋常数 1e-8/1e-7）：
    //   tau_fact = kappa_safe * (2n + 4) * u_fp64 * (n * ||A||_max * ||r||_inf)
    // 支持 ATFT_ABFT_FACT_LEGACY_TOL=1 切回旧启发式常数以便消融对照。
    int legacy_tol = getenv("ATFT_ABFT_FACT_LEGACY_TOL") != NULL;
    double gamma_n = 8.0 * (2.0 * (double)n + 4.0) * ATFT_U_FP64;
    double tol = legacy_tol
        ? (1e-8 * (1.0 + (double)n * g_fact_ctx.nrm_a))
        : (gamma_n * (1.0 + (double)n * g_fact_ctx.nrm_a * 1.42));
    int bad = 0;

    if (kind == 2) {
        for (int j = 0; j < n; j++) { u0[j] = 0.0; u1[j] = 0.0; }
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double ri0 = r0[i], ri1 = r1[i];
            for (int j = 0; j <= i; j++) {
                double v = row[(long)j * lda_j];
                u0[j] += v * ri0;
                u1[j] += v * ri1;
            }
        }
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double w0 = 0.0, w1 = 0.0;
            for (int j = 0; j <= i; j++) {
                double v = row[(long)j * lda_j];
                w0 += v * u0[j];
                w1 += v * u1[j];
            }
            if (!isfinite(w0) || !isfinite(w1) ||
                !(fabs(w0 - z0[i]) <= tol) || !(fabs(w1 - z1[i]) <= tol)) {
                bad = 1;
                break;
            }
        }
    } else {
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double s0 = 0.0, s1 = 0.0;
            for (int j = i; j < n; j++) {
                double v = row[(long)j * lda_j];
                s0 += v * r0[j];
                s1 += v * r1[j];
            }
            u0[i] = s0;
            u1[i] = s1;
        }
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double w0 = u0[i], w1 = u1[i];
            for (int j = 0; j < i; j++) {
                double v = row[(long)j * lda_j];
                w0 += v * u0[j];
                w1 += v * u1[j];
            }
            if (!isfinite(w0) || !isfinite(w1) ||
                !(fabs(w0 - z0[i]) <= tol) || !(fabs(w1 - z1[i]) <= tol)) {
                bad = 1;
                break;
            }
        }
    }

    if (!bad && kind == 3 && b && x && y) {
        double tol_s = legacy_tol
            ? (1e-7 * (1.0 + g_fact_ctx.nrm_b + (double)n * g_fact_ctx.nrm_a))
            : (2.0 * gamma_n * (1.0 + g_fact_ctx.nrm_b + (double)n * g_fact_ctx.nrm_a));
        for (int i = 0; i < n; i++) {
            const double *row = A + (long)i * lda_i;
            double ly = y[(long)i * ldy];
            for (int j = 0; j < i; j++)
                ly += row[(long)j * lda_j] * y[(long)j * ldy];
            double ux = 0.0;
            for (int j = i; j < n; j++)
                ux += row[(long)j * lda_j] * x[(long)j * ldx];
            double yi = y[(long)i * ldy];
            if (!isfinite(ly) || !isfinite(ux) ||
                !(fabs(ly - b[(long)i * ldb]) <= tol_s) ||
                !(fabs(ux - yi) <= tol_s * (1.0 + fabs(yi)))) {
                bad = 1;
                break;
            }
        }
    }

    g_atft_abft.checks++;
    if (!bad) {
        // 数值条件数在线门控：当启用 ATFT_COND_GATE 时，以 O(N^2) 估计 kappa(A)。
        // 若 kappa_est * (4 * tau_bwd_rel) > eps_fwd_target，说明后向验算的不可观测带
        // 经条件数放大后已危及前向目标精度，触发升级至精确指令级冗余副本！
        cond_gate_lazy_init();
        if (g_cond_gate_enabled) {
            double k_est = estimate_cond_from_factors(
                kind, n, A, lda_i, lda_j, g_fact_ctx.norm_inf_a);
            g_cond_last_kappa = k_est;
            double tau_bwd_rel = (kind == 3) ? (2.0 * gamma_n) : gamma_n;
            if (k_est * (4.0 * tau_bwd_rel) > g_cond_fwd_tol) {
                g_cond_need_tmr = 1;
                g_cond_escalations++;
                if (g_fact_ctx.has_backup) {
                    double *bakA = atft_abft_scratch(17, (long)n * (long)n);
                    if (bakA) {
                        for (int i = 0; i < n; i++)
                            for (int j = 0; j < n; j++)
                                A[(long)i * lda_i + (long)j * lda_j] = bakA[(long)i * n + j];
                        g_cond_retry_pending = 1;
                    }
                }
            } else {
                g_cond_need_tmr = 0;
            }
        }
        return;
    }

    g_atft_abft.flagged++;
    g_atft_state.detected_faults++;
    if (g_atft_abft_repair && g_fact_ctx.has_backup) {
        double *bakA = atft_abft_scratch(17, (long)n * (long)n);
        if (!bakA) return;
        for (int i = 0; i < n; i++)
            for (int j = 0; j < n; j++)
                A[(long)i * lda_i + (long)j * lda_j] = bakA[(long)i * n + j];
        if (kind == 2) {
            for (int i = 0; i < n; i++) {
                for (int j = 0; j < i; j++) {
                    double w = A[(long)i * lda_i + (long)j * lda_j];
                    for (int k = 0; k < j; k++)
                        w -= A[(long)i * lda_i + (long)k * lda_j] *
                             A[(long)j * lda_i + (long)k * lda_j];
                    A[(long)i * lda_i + (long)j * lda_j] =
                        w / A[(long)j * lda_i + (long)j * lda_j];
                }
                double w = A[(long)i * lda_i + (long)i * lda_j];
                for (int k = 0; k < i; k++) {
                    double aik = A[(long)i * lda_i + (long)k * lda_j];
                    w -= aik * aik;
                }
                A[(long)i * lda_i + (long)i * lda_j] = sqrt(w);
            }
        } else {
            for (int i = 0; i < n; i++) {
                for (int j = 0; j < i; j++) {
                    double w = A[(long)i * lda_i + (long)j * lda_j];
                    for (int k = 0; k < j; k++)
                        w -= A[(long)i * lda_i + (long)k * lda_j] *
                             A[(long)k * lda_i + (long)j * lda_j];
                    A[(long)i * lda_i + (long)j * lda_j] =
                        w / A[(long)j * lda_i + (long)j * lda_j];
                }
                for (int j = i; j < n; j++) {
                    double w = A[(long)i * lda_i + (long)j * lda_j];
                    for (int k = 0; k < i; k++)
                        w -= A[(long)i * lda_i + (long)k * lda_j] *
                             A[(long)k * lda_i + (long)j * lda_j];
                    A[(long)i * lda_i + (long)j * lda_j] = w;
                }
            }
            if (kind == 3 && b && x && y) {
                for (int i = 0; i < n; i++) {
                    double w = b[(long)i * ldb];
                    for (int j = 0; j < i; j++)
                        w -= A[(long)i * lda_i + (long)j * lda_j] * y[(long)j * ldy];
                    y[(long)i * ldy] = w;
                }
                for (int i = n - 1; i >= 0; i--) {
                    double w = y[(long)i * ldy];
                    for (int j = i + 1; j < n; j++)
                        w -= A[(long)i * lda_i + (long)j * lda_j] * x[(long)j * ldx];
                    x[(long)i * ldx] = w / A[(long)i * lda_i + (long)i * lda_j];
                }
            }
        }
        g_atft_abft.repaired++;
        g_atft_state.recovered_by_reexec++;
    }
}

