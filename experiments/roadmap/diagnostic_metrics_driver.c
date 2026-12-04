// diagnostic_metrics_driver.c — 面向权威多维容错指标（LLFI/SASSIFI/BYU-COAST/Ptolemy/BRAUM）
// 的细粒度真机二进制诊断驱动程序（不修改冻结 Pass / Runtime）。
//
// 支持四大诊断子实验（通过命令行 subcmd 选择）：
//   1. bitfield_spectrum : 按 IEEE-754 位域（Sign / Exponent / Mantissa_High / Mantissa_Low）
//      与全均匀位采样，输出完整 5 分类（BitExact_Masked / Benign_Drift / Det_Exact_Rec /
//      Det_Approx_Rec / False_Alarm / DUE / SDC_1e8 / SDC_1e4 / SDC_1e2）及残余误差分位数。
//   2. checker_attack    : 配对对比 Origin-Only vs 全模块（含 atft_runtime 校验器自身指令流）
//      盲注入，定量揭示校验器暴露窗口（Checker Exposure Window）与误报重算率（False Alarm Rate）。
//   3. cond_kappa_sweep  : 在矩阵分解/线性求解（pb_cholesky / pb_lu / pb_ludcmp）与双线性核上，
//      扫描输入矩阵条件数 kappa(A) 从良态 (~10^1) 到病态 (~10^13)，观测：
//        (a) 无故障假阳性率（Clean False Positive Rate）
//        (b) 故障注入下的检出率、恢复后相对误差放大、以及各容差阶（1e-8/1e-4/1e-2）SDC 相变。
//   4. tail_latency_qor  : 绑核稳频测量不同在轨单核击中概率 p_hit 下的端到端调用延迟分布
//      （Mean / P50 / P95 / P99 / P99.9 / Max）与实时控制截止期违约率（Deadline Miss Rate, DMR_rt）。

#define _GNU_SOURCE
#include "atft_runtime.h"
#include "benchmarks.h"
#include "harness.h"
#include <math.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static sigjmp_buf g_jmp;
static void sig_handler(int sig) {
    (void)sig;
    siglongjmp(g_jmp, 1);
}

static inline double now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e6 + (double)ts.tv_nsec * 1e-3;
}

static uint64_t xorshift64(uint64_t *s) {
    uint64_t x = *s;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    return *s = x;
}

typedef struct {
    double *A0, *B0;
    double *W1, *W2;
    double *v1, *v2, *v3;
} ws_t;

static void init_ws(ws_t *w, int maxN) {
    size_t cap = (size_t)maxN * (size_t)maxN;
    w->A0 = (double *)calloc(cap, sizeof(double));
    w->B0 = (double *)calloc(cap, sizeof(double));
    w->W1 = (double *)calloc(cap, sizeof(double));
    w->W2 = (double *)calloc(cap, sizeof(double));
    w->v1 = (double *)calloc((size_t)maxN, sizeof(double));
    w->v2 = (double *)calloc((size_t)maxN, sizeof(double));
    w->v3 = (double *)calloc((size_t)maxN, sizeof(double));
    for (size_t i = 0; i < cap; ++i) {
        w->A0[i] = 0.25 + 0.01 * (double)((i * 11 + 5) % 97);
        w->B0[i] = 0.30 + 0.01 * (double)((i * 19 + 3) % 89);
    }
    for (int i = 0; i < maxN; ++i) {
        w->v1[i] = 1.0 + 0.02 * (double)(i % 29);
    }
}

// 构造具有精确受控条件数 kappa = lambda_max / lambda_min 的对称正定矩阵：
// A = Q * diag(lambda_0, ..., lambda_{N-1}) * Q^T，其中 Q 为正交 Householder 矩阵 u u^T 反射：
// Q = I - 2 * u * u^T / ||u||^2，保证精确正交且谱精确等于预设对数等比序列！
static void build_controlled_spd(int N, double target_kappa, double *A_out, double *x_true, double *b_out) {
    double *u = (double *)calloc((size_t)N, sizeof(double));
    double *lam = (double *)calloc((size_t)N, sizeof(double));
    double uu = 0.0;
    for (int i = 0; i < N; ++i) {
        u[i] = sin(0.61803398875 * (double)(i + 1) + 0.31);
        uu += u[i] * u[i];
        double frac = (N > 1) ? ((double)i / (double)(N - 1)) : 0.0;
        // 令最大特征值固定为 10.0，最小特征值为 10.0 / target_kappa
        lam[i] = 10.0 * pow(target_kappa, -frac);
    }
    for (int i = 0; i < N; ++i) {
        for (int j = 0; j < N; ++j) {
            double s = 0.0;
            for (int k = 0; k < N; ++k) {
                double q_ik = ((i == k) ? 1.0 : 0.0) - 2.0 * u[i] * u[k] / uu;
                double q_jk = ((j == k) ? 1.0 : 0.0) - 2.0 * u[j] * u[k] / uu;
                s += q_ik * lam[k] * q_jk;
            }
            A_out[i * N + j] = s;
        }
    }
    if (x_true && b_out) {
        for (int i = 0; i < N; ++i) x_true[i] = 1.0 + 0.05 * cos(0.7 * (double)i);
        for (int i = 0; i < N; ++i) {
            double s = 0.0;
            for (int j = 0; j < N; ++j) s += A_out[i * N + j] * x_true[j];
            b_out[i] = s;
        }
    }
    free(u);
    free(lam);
}

static const char *KNAMES[7] = {
    "pb_gemm", "pb_syrk", "pb_trmm", "pb_jacobi2d", "pb_cholesky", "pb_ludcmp", "pb_seidel2d"
};

static void prep_kernel_id(int kid, int N, const double *M_spd, ws_t *w) {
    size_t nn = (size_t)N * (size_t)N;
    switch (kid) {
        case 0:
        case 1:
        case 2:
            memcpy(w->W1, w->B0, nn * sizeof(double));
            break;
        case 3:
            memcpy(w->W1, w->A0, nn * sizeof(double));
            memcpy(w->W2, w->B0, nn * sizeof(double));
            break;
        case 4:
            memcpy(w->W1, M_spd, nn * sizeof(double));
            break;
        case 5:
            memcpy(w->W1, M_spd, nn * sizeof(double));
            memset(w->v2, 0, (size_t)N * sizeof(double));
            memset(w->v3, 0, (size_t)N * sizeof(double));
            break;
        case 6:
            memcpy(w->W1, w->A0, nn * sizeof(double));
            break;
    }
}

static void exec_kernel_only(int kid, int N, const double *M_spd, const double *b_rhs,
                             ws_t *w, const double **out_ptr, int *out_len) {
    size_t nn = (size_t)N * (size_t)N;
    switch (kid) {
        case 0: // pb_gemm (Bilinear)
            bench_pb_gemm(N, N, N, 1.5, 1.2, M_spd ? M_spd : w->A0, w->B0, w->W1);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 1: // pb_syrk (Lower-Triangular Prefix)
            bench_pb_syrk(N, N, 1.5, 1.2, w->W1, w->A0);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 2: // pb_trmm (In-Place Triangular)
            bench_pb_trmm(N, N, 1.25, w->A0, w->W1);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 3: // pb_jacobi2d (2D Spectral + Extremum)
            bench_pb_jacobi2d(16, N, w->W1, w->W2);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 4: // pb_cholesky (Inverse-Map L*L^T)
            bench_pb_cholesky(N, w->W1);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 5: // pb_ludcmp (Inverse-Map LU + Solve)
            bench_pb_ludcmp(N, w->W1, (double *)(uintptr_t)b_rhs, w->v2, w->v3);
            *out_ptr = w->v2; *out_len = N;
            break;
        case 6: // pb_seidel2d (Irreducible -> Generic Vector DMR)
            bench_pb_seidel2d(12, N, w->W1);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
    }
}

static void run_kernel_id(int kid, int N, double kappa, const double *M_spd, const double *b_rhs,
                          ws_t *w, const double **out_ptr, int *out_len) {
    (void)kappa;
    prep_kernel_id(kid, N, M_spd, w);
    exec_kernel_only(kid, N, M_spd, b_rhs, w, out_ptr, out_len);
}

static int cmp_double(const void *a, const void *b) {
    double da = *(const double *)a, db = *(const double *)b;
    return (da < db) ? -1 : ((da > db) ? 1 : 0);
}

static int count_bitexact_diff(int n, const double *g, const double *t) {
    int diff = 0;
    for (int i = 0; i < n; ++i) {
        uint64_t ug = 0, ut = 0;
        memcpy(&ug, &g[i], sizeof(uint64_t));
        memcpy(&ut, &t[i], sizeof(uint64_t));
        if (ug != ut) diff++;
    }
    return diff;
}

static uint32_t sample_bit_in_zone(int zone, uint64_t *rng) {
    uint64_t r = xorshift64(rng);
    switch (zone) {
        case 0: return (uint32_t)(r % 64ULL);                 // All_64b
        case 1: return 63U;                                   // Sign (bit 63)
        case 2: return 52U + (uint32_t)(r % 11ULL);           // Exponent (52..62)
        case 3: return 32U + (uint32_t)(r % 20ULL);           // Mantissa_High (32..51)
        case 4: return (uint32_t)(r % 32ULL);                 // Mantissa_Low (0..31)
    }
    return (uint32_t)(r % 64ULL);
}

// ============================================================================
// Subcmd 1 & 2: Bitfield Spectrum & Checker Attack (Full 9-way Outcome + Error Spectrum)
// ============================================================================
static int run_spectrum_mode(int trials, int zones_mode) {
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    int retry_on = getenv("ATFT_RETRY_ON_DETECT") ? atoi(getenv("ATFT_RETRY_ON_DETECT")) : 0;
    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);

    const int N = 48;
    ws_t ws;
    init_ws(&ws, 64);
    double *M_spd = (double *)calloc(64 * 64, sizeof(double));
    double *x_true = (double *)calloc(64, sizeof(double));
    double *b_rhs = (double *)calloc(64, sizeof(double));
    build_controlled_spd(N, 50.0, M_spd, x_true, b_rhs);

    double *golden = (double *)calloc(64 * 64, sizeof(double));
    double *errs = (double *)calloc((size_t)trials, sizeof(double));

    static const char *ZNAMES[5] = {
        "All_64b", "Sign_b63", "Exp_b52_62", "MantHi_b32_51", "MantLo_b0_31"
    };
    int z_max = zones_mode ? 5 : 1;

    printf("kernel,bit_zone,dyn_sites,trials,"
           "masked_exact_pct,benign_silent_pct,det_rec_pct,"
           "false_alarm_pct,due_pct,sdc_1e8_pct,sdc_1e4_pct,sdc_1e2_pct,"
           "silent_max_rel_l2,silent_p99_rel_l2\n");

    for (int kid = 0; kid < 7; ++kid) {
        const double *out = NULL;
        int out_len = 0;

        // First measure native/kernel-only dyn_sites? No, record this binary's dyn_sites.
        harness_fi_reset_profile();
        (void)atft_dmr_take_flag();
        run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
        memcpy(golden, out, (size_t)out_len * sizeof(double));
        uint64_t dyn_total = harness_fi_get_total_dyn_insts();
        if (dyn_total == 0) dyn_total = 1;

        for (int z = 0; z < z_max; ++z) {
            int n_mask_ex = 0, n_benign = 0, n_det_rec = 0, n_fa = 0;
            int n_due = 0, n_sdc8 = 0, n_sdc4 = 0, n_sdc2 = 0;
            int n_silent_cnt = 0;

            uint64_t rng = 0x9E3779B97F4A7C15ULL ^
                           ((uint64_t)(kid + 1) * 0xBF58476D1CE4E5B9ULL) ^
                           ((uint64_t)(z + 1) * 0x94D049BB133111EBULL);

            for (int t = 0; t < trials; ++t) {
                uint64_t step = (xorshift64(&rng) % dyn_total) + 1ULL;
                uint32_t bit = sample_bit_in_zone(z, &rng);

                // Probe whether this (step, bit) corrupts kernel output BEFORE repair
                atft_abft_set(abft_on, 0);
                atft_reset_stats();
                (void)atft_dmr_take_flag();
                uint64_t base_f0 = g_atft_abft.flagged;
                harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
                harness_fi_set_step_budget(dyn_total * 8ULL + 20000ULL);
                int crash0 = 0;
                if (sigsetjmp(g_jmp, 1) == 0) {
                    run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
                } else {
                    crash0 = 1;
                }
                harness_fi_reset_profile();
                int dmr0 = atft_dmr_take_flag();
                int det0 = dmr0 || (g_atft_state.detected_faults > 0) || (g_atft_abft.flagged > base_f0);
                int pre_exact = (!crash0) && (count_bitexact_diff(out_len, golden, out) == 0);

                // Now run full policy WITH repair enabled
                atft_abft_set(abft_on, 1);
                atft_reset_stats();
                (void)atft_dmr_take_flag();
                uint64_t base_abft_f = g_atft_abft.flagged;
                harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
                harness_fi_set_step_budget(dyn_total * 8ULL + 20000ULL);

                int crashed = 0;
                if (sigsetjmp(g_jmp, 1) == 0) {
                    run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
                } else {
                    crashed = 1;
                }
                harness_fi_reset_profile();

                if (crashed) {
                    n_due++;
                    continue;
                }

                int dmr_flag = atft_dmr_take_flag();
                int detected = dmr_flag || (g_atft_state.detected_faults > 0) ||
                               (g_atft_abft.flagged > base_abft_f) || det0;
                if (dmr_flag && retry_on) {
                    run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
                }

                harness_qor_metrics_t qor;
                harness_compute_qor(out_len, golden, out, 50.0, &qor);
                int bit_diff = count_bitexact_diff(out_len, golden, out);
                double rl2 = qor.has_nan_or_inf ? 1e9 : qor.rel_l2_err;

                if (detected) {
                    if (!qor.has_nan_or_inf && rl2 <= 1e-4) {
                        if (pre_exact) n_fa++; // True False Positive (checker itself hit!)
                        else n_det_rec++;
                    } else {
                        n_due++;
                    }
                } else {
                    errs[n_silent_cnt++] = rl2;
                    if (bit_diff == 0) {
                        n_mask_ex++;
                    } else if (!qor.has_nan_or_inf && rl2 <= 1e-4) {
                        n_benign++;
                    }
                    if (qor.has_nan_or_inf || rl2 > 1e-8) n_sdc8++;
                    if (qor.has_nan_or_inf || rl2 > 1e-4) n_sdc4++;
                    if (qor.has_nan_or_inf || rl2 > 1e-2) n_sdc2++;
                }
            }

            double max_sil = 0.0, p99_sil = 0.0;
            if (n_silent_cnt > 0) {
                qsort(errs, (size_t)n_silent_cnt, sizeof(double), cmp_double);
                max_sil = errs[n_silent_cnt - 1];
                int idx99 = (int)(0.99 * (double)(n_silent_cnt - 1));
                p99_sil = errs[idx99];
            }

            printf("%s,%s,%llu,%d,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.3e,%.3e\n",
                   KNAMES[kid], ZNAMES[z], (unsigned long long)dyn_total, trials,
                   100.0 * n_mask_ex / trials,
                   100.0 * n_benign / trials,
                   100.0 * n_det_rec / trials,
                   100.0 * n_fa / trials,
                   100.0 * n_due / trials,
                   100.0 * n_sdc8 / trials,
                   100.0 * n_sdc4 / trials,
                   100.0 * n_sdc2 / trials,
                   max_sil, p99_sil);
            fflush(stdout);
        }
    }

    free(M_spd); free(x_true); free(b_rhs); free(golden); free(errs);
    return 0;
}

// ============================================================================
// Subcmd 3: Matrix Condition Number kappa(A) Phase-Transition Sweep
// ============================================================================
static int run_cond_sweep(int trials) {
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    int retry_on = getenv("ATFT_RETRY_ON_DETECT") ? atoi(getenv("ATFT_RETRY_ON_DETECT")) : 0;
    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);

    const int N = 48;
    ws_t ws;
    init_ws(&ws, 64);
    double *M_spd = (double *)calloc(64 * 64, sizeof(double));
    double *x_true = (double *)calloc(64, sizeof(double));
    double *b_rhs = (double *)calloc(64, sizeof(double));
    double *golden = (double *)calloc(64 * 64, sizeof(double));

    double kappas[8] = {1e1, 1e3, 1e5, 1e7, 1e9, 1e11, 1e12, 1e13};
    int target_kids[3] = {0, 4, 5}; // pb_gemm, pb_cholesky, pb_ludcmp

    printf("kernel,kappa,clean_false_alarm,clean_true_sol_err,trials,"
           "det_rec_pct,benign_pct,due_pct,sdc_1e8_pct,sdc_1e4_pct,sdc_1e2_pct,max_silent_err\n");

    for (int idx = 0; idx < 3; ++idx) {
        int kid = target_kids[idx];
        for (int ki = 0; ki < 8; ++ki) {
            double kap = kappas[ki];
            build_controlled_spd(N, kap, M_spd, x_true, b_rhs);

            const double *out = NULL;
            int out_len = 0;

            // 1. Clean (fault-free) check: does ill-conditioning trigger false alarms?
            harness_fi_reset_profile();
            atft_reset_stats();
            (void)atft_dmr_take_flag();
            uint64_t f0 = g_atft_abft.flagged;
            run_kernel_id(kid, N, kap, M_spd, b_rhs, &ws, &out, &out_len);
            int clean_fa = (g_atft_abft.flagged > f0) || (g_atft_state.detected_faults > 0);
            memcpy(golden, out, (size_t)out_len * sizeof(double));
            uint64_t dyn_total = harness_fi_get_total_dyn_insts();
            if (dyn_total == 0) dyn_total = 1;

            double clean_sol_err = 0.0;
            if (kid == 5) {
                harness_qor_metrics_t q_sol;
                harness_compute_qor(N, x_true, golden, 10.0, &q_sol);
                clean_sol_err = q_sol.rel_l2_err;
            }

            // 2. Fault injection trials at this kappa
            int n_rec = 0, n_ben = 0, n_due = 0, n_s8 = 0, n_s4 = 0, n_s2 = 0;
            double max_sil = 0.0;
            uint64_t rng = 0x517CC1B727220A95ULL ^
                           ((uint64_t)(kid + 1) * 0x94D049BB133111EBULL) ^
                           ((uint64_t)(ki + 1) * 0xBF58476D1CE4E5B9ULL);

            for (int t = 0; t < trials; ++t) {
                uint64_t step = (xorshift64(&rng) % dyn_total) + 1ULL;
                uint32_t bit = (uint32_t)(xorshift64(&rng) % 64ULL);

                atft_reset_stats();
                (void)atft_dmr_take_flag();
                uint64_t bf = g_atft_abft.flagged;
                harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
                harness_fi_set_step_budget(dyn_total * 8ULL + 20000ULL);

                int crashed = 0;
                if (sigsetjmp(g_jmp, 1) == 0) {
                    run_kernel_id(kid, N, kap, M_spd, b_rhs, &ws, &out, &out_len);
                } else {
                    crashed = 1;
                }
                harness_fi_reset_profile();
                if (crashed) { n_due++; continue; }

                int dmr_f = atft_dmr_take_flag();
                int det = dmr_f || (g_atft_state.detected_faults > 0) || (g_atft_abft.flagged > bf);
                if (dmr_f && retry_on) {
                    run_kernel_id(kid, N, kap, M_spd, b_rhs, &ws, &out, &out_len);
                }

                harness_qor_metrics_t qor;
                harness_compute_qor(out_len, golden, out, 50.0, &qor);
                double rl2 = qor.has_nan_or_inf ? 1e9 : qor.rel_l2_err;

                if (det) {
                    if (!qor.has_nan_or_inf && rl2 <= 1e-4) n_rec++;
                    else n_due++;
                } else {
                    if (rl2 > max_sil) max_sil = rl2;
                    if (!qor.has_nan_or_inf && rl2 <= 1e-4 && rl2 > 0.0) n_ben++;
                    if (qor.has_nan_or_inf || rl2 > 1e-8) n_s8++;
                    if (qor.has_nan_or_inf || rl2 > 1e-4) n_s4++;
                    if (qor.has_nan_or_inf || rl2 > 1e-2) n_s2++;
                }
            }

            printf("%s,%.0e,%d,%.3e,%d,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.3e\n",
                   KNAMES[kid], kap, clean_fa, clean_sol_err, trials,
                   100.0 * n_rec / trials,
                   100.0 * n_ben / trials,
                   100.0 * n_due / trials,
                   100.0 * n_s8 / trials,
                   100.0 * n_s4 / trials,
                   100.0 * n_s2 / trials,
                   max_sil);
            fflush(stdout);
        }
    }

    free(M_spd); free(x_true); free(b_rhs); free(golden);
    return 0;
}

// ============================================================================
// Subcmd 4: Real-Time Tail Latency & Deadline Miss Rate (BRAUM / Real-Time FT)
// ============================================================================
static int run_tail_latency(int samples) {
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    int retry_on = getenv("ATFT_RETRY_ON_DETECT") ? atoi(getenv("ATFT_RETRY_ON_DETECT")) : 0;
    const char *policy_tag = getenv("DIAG_POLICY_TAG") ? getenv("DIAG_POLICY_TAG") : "policy";
    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);

    const int N = 128;
    ws_t ws;
    init_ws(&ws, 140);
    double *M_spd = (double *)calloc(140 * 140, sizeof(double));
    double *x_true = (double *)calloc(140, sizeof(double));
    double *b_rhs = (double *)calloc(140, sizeof(double));
    build_controlled_spd(N, 50.0, M_spd, x_true, b_rhs);

    // 200ms CPU frequency warmup
    double t_warm = now_us();
    while (now_us() - t_warm < 200000.0) {
        const double *o = NULL; int ol = 0;
        run_kernel_id(0, 64, 50.0, M_spd, b_rhs, &ws, &o, &ol);
    }

    double *lats = (double *)calloc((size_t)samples, sizeof(double));
    double p_hits[4] = {0.0, 0.005, 0.02, 0.10}; // 0%, 0.5%, 2%, 10% per-call strike rate
    int target_kids[5] = {0, 2, 3, 4, 6}; // gemm, trmm, jacobi2d, cholesky, seidel2d

    printf("policy,kernel,p_hit,samples,mean_us,p50_us,p95_us,p99_us,max_us,rec_triggered_pct\n");

    for (int idx = 0; idx < 5; ++idx) {
        int kid = target_kids[idx];
        const double *out = NULL; int out_len = 0;
        harness_fi_reset_profile();
        (void)atft_dmr_take_flag();
        run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
        uint64_t dyn_total = harness_fi_get_total_dyn_insts();
        if (dyn_total == 0) dyn_total = 1;

        for (int pi = 0; pi < 4; ++pi) {
            double ph = p_hits[pi];
            int n_trig = 0;
            uint64_t rng = 0x243F6A8885A308D3ULL ^ ((uint64_t)(kid + 1) * 131ULL) ^ (uint64_t)pi;

            // Warm cache for this kernel
            for (int w = 0; w < 5; ++w) {
                harness_fi_reset_profile();
                run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
            }

            for (int s = 0; s < samples; ++s) {
                double u = (double)(xorshift64(&rng) & 0x1fffffffffffffULL) / (double)(1ULL << 53);
                int inject = (u < ph);
                uint64_t step = (xorshift64(&rng) % dyn_total) + 1ULL;
                // Inject into exponent/high-mantissa (bits 40..61) so faults actually trigger recovery!
                uint32_t bit = 40U + (uint32_t)(xorshift64(&rng) % 22ULL);

                atft_reset_stats();
                (void)atft_dmr_take_flag();
                uint64_t bf = g_atft_abft.flagged;
                if (inject) {
                    harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
                    harness_fi_set_step_budget(dyn_total * 8ULL + 50000ULL);
                } else {
                    harness_fi_reset_profile();
                }

                prep_kernel_id(kid, N, M_spd, &ws);
                double t0 = now_us();
                if (sigsetjmp(g_jmp, 1) == 0) {
                    exec_kernel_only(kid, N, M_spd, b_rhs, &ws, &out, &out_len);
                }
                int dmr_f = atft_dmr_take_flag();
                if (dmr_f && retry_on) {
                    prep_kernel_id(kid, N, M_spd, &ws);
                    exec_kernel_only(kid, N, M_spd, b_rhs, &ws, &out, &out_len);
                }
                double dt = now_us() - t0;
                harness_fi_reset_profile();

                if (dmr_f || (g_atft_abft.flagged > bf) || (g_atft_state.detected_faults > 0))
                    n_trig++;
                lats[s] = dt;
            }

            qsort(lats, (size_t)samples, sizeof(double), cmp_double);
            double sum = 0.0;
            for (int s = 0; s < samples; ++s) sum += lats[s];
            double mean = sum / (double)samples;
            double p50 = lats[(int)(0.50 * (samples - 1))];
            double p95 = lats[(int)(0.95 * (samples - 1))];
            double p99 = lats[(int)(0.99 * (samples - 1))];
            double mx  = lats[samples - 1];

            printf("%s,%s,%.4f,%d,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f\n",
                   policy_tag, KNAMES[kid], ph, samples,
                   mean, p50, p95, p99, mx, 100.0 * n_trig / samples);
            fflush(stdout);
        }
    }

    free(M_spd); free(x_true); free(b_rhs); free(lats);
    return 0;
}

// ============================================================================
// Subcmd 5: Deadline-Gated Tier Selection 端到端场景（GNC 硬实时 vs 星上批处理）
// ============================================================================
// 在 -atft-deadline-gate 编译的双版本二进制上，对通用指令冗余层内核（pb_seidel2d）
// 测量三种策略在同一辐射环境下的截止期表现：
//   ATFT_DL_FORCE=1  锁快档（检错+冷重算，always-DMR 消融）
//   ATFT_DL_FORCE=2  锁精确冗余档（always-TMR 消融）
//   ATFT_DL_FORCE=0  自动选档（deadline-gate 闭环）
// 场景由 DL_SCENARIO 选择：A=硬实时紧截止期+2% 击中率；B=批处理松截止期+2%；
// C=闭环轨迹（平静→突发→平静三相，观察升档/降档过程）。
static double dlg_measure_clean_p50(int kid, int N, const double *M_spd, const double *b_rhs,
                                    ws_t *w, int cal_samples) {
    const double *out = NULL; int out_len = 0;
    double *lats = (double *)calloc((size_t)cal_samples, sizeof(double));
    for (int s = 0; s < cal_samples; ++s) {
        harness_fi_reset_profile();
        (void)atft_dmr_take_flag();
        prep_kernel_id(kid, N, M_spd, w);
        double t0 = now_us();
        exec_kernel_only(kid, N, M_spd, b_rhs, w, &out, &out_len);
        lats[s] = now_us() - t0;
    }
    qsort(lats, (size_t)cal_samples, sizeof(double), cmp_double);
    double p50 = lats[(int)(0.50 * (cal_samples - 1))];
    free(lats);
    return p50;
}

static void dlg_run_phase(int kid, int N, const double *M_spd, const double *b_rhs,
                          ws_t *w, const double *golden, int out_len_g,
                          uint64_t dyn_total, double p_hit, double deadline_us,
                          int retry_on, int samples, uint64_t rng_seed,
                          const char *scen, const char *phase) {
    const double *out = NULL; int out_len = 0;
    double *lats = (double *)calloc((size_t)samples, sizeof(double));
    int n_trig = 0, n_miss = 0, n_sdc = 0;
    uint64_t esc0 = atft_dl_escalations();
    uint64_t rng = rng_seed;

    for (int s = 0; s < samples; ++s) {
        double u = (double)(xorshift64(&rng) & 0x1fffffffffffffULL) / (double)(1ULL << 53);
        int inject = (u < p_hit);
        uint64_t step = (xorshift64(&rng) % dyn_total) + 1ULL;
        uint32_t bit = 40U + (uint32_t)(xorshift64(&rng) % 22ULL);

        atft_reset_stats();
        (void)atft_dmr_take_flag();
        if (inject) {
            harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
            harness_fi_set_step_budget(dyn_total * 8ULL + 50000ULL);
        } else {
            harness_fi_reset_profile();
        }

        prep_kernel_id(kid, N, M_spd, w);
        double t0 = now_us();
        if (sigsetjmp(g_jmp, 1) == 0) {
            exec_kernel_only(kid, N, M_spd, b_rhs, w, &out, &out_len);
        }
        int dmr_f = atft_dmr_take_flag();
        if (dmr_f && retry_on) {
            prep_kernel_id(kid, N, M_spd, w);
            exec_kernel_only(kid, N, M_spd, b_rhs, w, &out, &out_len);
        }
        double dt = now_us() - t0;
        harness_fi_reset_profile();

        if (dmr_f) {
            n_trig++;
            atft_dl_report_recovery(dt); // 含冷重算的整 episode 端到端延迟
        }
        if (dt > deadline_us) n_miss++;
        if (golden && count_bitexact_diff(out_len_g, golden, out) != 0) n_sdc++;
        lats[s] = dt;
    }

    qsort(lats, (size_t)samples, sizeof(double), cmp_double);
    double sum = 0.0;
    for (int s = 0; s < samples; ++s) sum += lats[s];
    double p50 = lats[(int)(0.50 * (samples - 1))];
    double p99 = lats[(int)(0.99 * (samples - 1))];
    double mx  = lats[samples - 1];

    double clean_us = 0, repair_us = 0, tmr_us = 0, p_hat = 0;
    uint64_t fc = 0, tc = 0; int tier = 0;
    (void)atft_dl_site_stats(0, &clean_us, &repair_us, &tmr_us, &p_hat, &fc, &tc, &tier);

    printf("%s,%s,%s,%.4f,%.2f,%d,%.2f,%.2f,%.2f,%.2f,%.3f,%.3f,%llu,%llu,%llu,%.3f,%.2f,%.2f,%.2f,%.5f\n",
           scen, phase, KNAMES[kid], p_hit, deadline_us, samples,
           sum / samples, p50, p99, mx,
           100.0 * n_miss / samples, 100.0 * n_sdc / samples,
           (unsigned long long)(atft_dl_escalations() - esc0),
           (unsigned long long)fc, (unsigned long long)tc,
           100.0 * n_trig / samples, clean_us, repair_us, tmr_us, p_hat);
    fflush(stdout);
    free(lats);
}

static int run_deadline_gate(int samples) {
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    int retry_on = getenv("ATFT_RETRY_ON_DETECT") ? atoi(getenv("ATFT_RETRY_ON_DETECT")) : 0;
    const char *scen = getenv("DL_SCENARIO") ? getenv("DL_SCENARIO") : "A";
    double dl_mult = getenv("DL_MULT") ? atof(getenv("DL_MULT")) : 1.5;
    double miss_tol = getenv("DL_MISS_TOL") ? atof(getenv("DL_MISS_TOL")) : 1e-3;
    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);

    const int N = 128;
    const int kid = 6; // pb_seidel2d：通用指令冗余层的整核冷重算代表（现象二的 3.0x 反转核）
    ws_t ws;
    init_ws(&ws, 140);
    double *M_spd = (double *)calloc(140 * 140, sizeof(double));
    double *x_true = (double *)calloc(140, sizeof(double));
    double *b_rhs = (double *)calloc(140, sizeof(double));
    build_controlled_spd(N, 50.0, M_spd, x_true, b_rhs);

    // 200ms CPU frequency warmup
    double t_warm = now_us();
    while (now_us() - t_warm < 200000.0) {
        const double *o = NULL; int ol = 0;
        run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &o, &ol);
    }

    const double *out = NULL; int out_len = 0;
    harness_fi_reset_profile();
    (void)atft_dmr_take_flag();
    run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
    uint64_t dyn_total = harness_fi_get_total_dyn_insts();
    if (dyn_total == 0) dyn_total = 1;

    // Golden（无故障确定性输出；每次调用 prep 复位输入，输出应逐位一致）
    double *golden = (double *)calloc((size_t)out_len, sizeof(double));
    harness_fi_reset_profile();
    (void)atft_dmr_take_flag();
    run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &out, &out_len);
    memcpy(golden, out, (size_t)out_len * sizeof(double));

    // 截止期 = DL_MULT × 同二进制实测无故障 P50（FI 二进制为标量化延迟，故用
    // 同二进制相对口径，违约判据才可比；AVX-512 绝对开销由 perf 二进制另测）。
    double clean_p50 = dlg_measure_clean_p50(kid, N, M_spd, b_rhs, &ws, 301);
    double deadline_us = dl_mult * clean_p50;

    printf("scenario,phase,kernel,p_hit,deadline_us,samples,mean_us,p50_us,p99_us,max_us,"
           "miss_pct,sdc_pct,escalations,fast_calls,tmr_calls,strike_pct,"
           "ewma_clean_us,ewma_repair_us,ewma_tmr_us,ewma_p_hat\n");

    atft_deadline_reset();
    atft_deadline_set(deadline_us, miss_tol);
    uint64_t seed_base = 0x243F6A8885A308D3ULL ^ 0xD1ULL;

    if (strcmp(scen, "C") == 0) {
        // 闭环轨迹：平静 -> 2% 突发 -> 平静，每相 samples 次调用
        dlg_run_phase(kid, N, M_spd, b_rhs, &ws, golden, out_len, dyn_total,
                      0.0, deadline_us, retry_on, samples, seed_base ^ 1, scen, "calm1");
        dlg_run_phase(kid, N, M_spd, b_rhs, &ws, golden, out_len, dyn_total,
                      0.02, deadline_us, retry_on, samples, seed_base ^ 2, scen, "burst");
        dlg_run_phase(kid, N, M_spd, b_rhs, &ws, golden, out_len, dyn_total,
                      0.0, deadline_us, retry_on, samples, seed_base ^ 3, scen, "calm2");
    } else {
        // 场景 A（紧截止期）/ B（松截止期）：单一 2% 击中率相
        dlg_run_phase(kid, N, M_spd, b_rhs, &ws, golden, out_len, dyn_total,
                      0.02, deadline_us, retry_on, samples, seed_base, scen, "burst");
    }

    free(M_spd); free(x_true); free(b_rhs); free(golden);
    return 0;
}

// ============================================================================
// Subcmd 6: dlperf — 无 FI 挂钩纯性能二进制上的三要素真实计时
// ============================================================================
// 冷重算 episode 的延迟构成是确定的（被打中的执行 + 输入复位 + 整核重算），
// 不需要真实故障即可在保留 AVX-512 向量化的 perf 二进制上直接计时：
//   fast_clean : 快档无故障单次执行（ATFT_DL_FORCE=1）
//   tmr_clean  : 平坦档单次执行（ATFT_DL_FORCE=2；三中值无分支，击中即此延迟）
//   episode    : exec + prep + exec 的合成冷重算 episode（force=1）
// 输出一行：kernel,fast_clean_p50_us,tmr_clean_p50_us,episode_p50_us
static int run_dlperf(int samples) {
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);
    // 启用分发器计时通路但给一个永不触发的截止期，配合 ATFT_DL_FORCE 选档
    atft_deadline_reset();
    atft_deadline_set(1e15, -1.0);

    const int N = 128;
    const int kid = 6;
    ws_t ws;
    init_ws(&ws, 140);
    double *M_spd = (double *)calloc(140 * 140, sizeof(double));
    double *x_true = (double *)calloc(140, sizeof(double));
    double *b_rhs = (double *)calloc(140, sizeof(double));
    build_controlled_spd(N, 50.0, M_spd, x_true, b_rhs);

    double t_warm = now_us();
    while (now_us() - t_warm < 200000.0) {
        const double *o = NULL; int ol = 0;
        run_kernel_id(kid, N, 50.0, M_spd, b_rhs, &ws, &o, &ol);
    }

    const double *out = NULL; int out_len = 0;
    double *lats = (double *)calloc((size_t)samples, sizeof(double));

    // 1) 当前 force 档的无故障单次执行
    for (int s = 0; s < samples; ++s) {
        (void)atft_dmr_take_flag();
        prep_kernel_id(kid, N, M_spd, &ws);
        double t0 = now_us();
        exec_kernel_only(kid, N, M_spd, b_rhs, &ws, &out, &out_len);
        lats[s] = now_us() - t0;
    }
    qsort(lats, (size_t)samples, sizeof(double), cmp_double);
    double tier_p50 = lats[(int)(0.50 * (samples - 1))];

    // 2) 合成冷重算 episode：exec + prep + exec（episode 构成确定，与是否真击中无关）
    for (int s = 0; s < samples; ++s) {
        (void)atft_dmr_take_flag();
        double t0 = now_us();
        prep_kernel_id(kid, N, M_spd, &ws);
        exec_kernel_only(kid, N, M_spd, b_rhs, &ws, &out, &out_len);
        prep_kernel_id(kid, N, M_spd, &ws);
        exec_kernel_only(kid, N, M_spd, b_rhs, &ws, &out, &out_len);
        lats[s] = now_us() - t0;
    }
    qsort(lats, (size_t)samples, sizeof(double), cmp_double);
    double episode_p50 = lats[(int)(0.50 * (samples - 1))];

    const char *tag = getenv("DIAG_POLICY_TAG") ? getenv("DIAG_POLICY_TAG") : "dlperf";
    printf("policy,kernel,tier_p50_us,episode_p50_us\n");
    printf("%s,%s,%.2f,%.2f\n", tag, KNAMES[kid], tier_p50, episode_p50);

    free(M_spd); free(x_true); free(b_rhs); free(lats);
    return 0;
}

int main(int argc, char **argv) {
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = sig_handler;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGFPE, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    sigaction(SIGALRM, &sa, NULL);

    const char *mode = (argc > 1) ? argv[1] : "bitfield";
    int n = (argc > 2) ? atoi(argv[2]) : 300;

    if (strcmp(mode, "bitfield") == 0) return run_spectrum_mode(n, 1);
    if (strcmp(mode, "spectrum") == 0) return run_spectrum_mode(n, 0);
    if (strcmp(mode, "cond") == 0)     return run_cond_sweep(n);
    if (strcmp(mode, "tail") == 0)     return run_tail_latency(n);
    if (strcmp(mode, "dlgate") == 0)   return run_deadline_gate(n);
    if (strcmp(mode, "dlperf") == 0)   return run_dlperf(n);
    fprintf(stderr, "Unknown mode: %s\n", mode);
    return 1;
}
