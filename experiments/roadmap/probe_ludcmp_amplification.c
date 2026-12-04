// probe_ludcmp_amplification.c — 量化现象验证：为什么 pb_ludcmp 在 kappa(A) >= 10^5 时
// 逆映射验算 L*U == A && L*y == b && U*x == y 会发生条件数相变，以及“后向稳定性（Backward
// Stability）vs 前向相对误差（Forward Error）”的精确数学关系：
//
//   ||x_hat - x_clean||_2 / ||x_clean||_2  <=  kappa(A) * ||r_backward||_inf / ||A||_inf
//
// 同时实验验证：若把 atft_fact_post 的固定启发式常数 1e-8 / 1e-7 收紧到与 FP64 机器精度对齐的
// 理论舍入界 (kappa_round * u_fp64 * N * ||A||_inf ≈ 64 * 1.11e-16 * N * ||A||_inf ≈ 3.4e-13 * ||A||_inf)，
// 相变阈值 kappa_crit 是否精确右移 5 个数量级（从 10^4 推至 10^9），且无故障误报率仍为 0！

#include "benchmarks.h"
#include "harness.h"
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint64_t xorshift64(uint64_t *s) {
    uint64_t x = *s;
    x ^= x << 13; x ^= x >> 7; x ^= x << 17;
    return *s = x;
}

static void build_controlled_spd(int N, double target_kappa, double *A_out, double *x_true, double *b_out) {
    double *u = (double *)calloc((size_t)N, sizeof(double));
    double *lam = (double *)calloc((size_t)N, sizeof(double));
    double uu = 0.0;
    for (int i = 0; i < N; ++i) {
        u[i] = sin(0.61803398875 * (double)(i + 1) + 0.31);
        uu += u[i] * u[i];
        double frac = (N > 1) ? ((double)i / (double)(N - 1)) : 0.0;
        lam[i] = 10.0 * pow(target_kappa, -frac);
    }
    for (int i = 0; i < N; ++i)
        for (int j = 0; j < N; ++j) {
            double s = 0.0;
            for (int k = 0; k < N; ++k) {
                double q_ik = ((i == k) ? 1.0 : 0.0) - 2.0 * u[i] * u[k] / uu;
                double q_jk = ((j == k) ? 1.0 : 0.0) - 2.0 * u[j] * u[k] / uu;
                s += q_ik * lam[k] * q_jk;
            }
            A_out[i * N + j] = s;
        }
    for (int i = 0; i < N; ++i) x_true[i] = 1.0 + 0.05 * cos(0.7 * (double)i);
    for (int i = 0; i < N; ++i) {
        double s = 0.0;
        for (int j = 0; j < N; ++j) s += A_out[i * N + j] * x_true[j];
        b_out[i] = s;
    }
    free(u); free(lam);
}

// Compute maximum backward residual of LU + Solve:
//   res_fact = max_i |(L*U*r0)_i - (A_orig*r0)_i| / (N * ||A||_max)
//   res_axb  = ||A_orig * x - b||_2 / (||A||_2_est * ||x||_2 + ||b||_2)
static void check_residuals(int N, const double *A_orig, const double *LU,
                            const double *b, const double *x, const double *y,
                            double tol_coeff, int *flagged_out,
                            double *bwd_rel_out) {
    double nrm_a = 0.0, nrm_b = 0.0;
    for (int i = 0; i < N * N; ++i) if (fabs(A_orig[i]) > nrm_a) nrm_a = fabs(A_orig[i]);
    for (int i = 0; i < N; ++i) if (fabs(b[i]) > nrm_b) nrm_b = fabs(b[i]);

    double r0[64], z0[64], u0[64];
    for (int j = 0; j < N; ++j) r0[j] = 1.0 + 0.37 * sin(0.731 * (double)(j + 1) + 0.41);
    for (int i = 0; i < N; ++i) {
        double s = 0.0;
        for (int j = 0; j < N; ++j) s += A_orig[i * N + j] * r0[j];
        z0[i] = s;
    }
    for (int i = 0; i < N; ++i) {
        double s = 0.0;
        for (int j = i; j < N; ++j) s += LU[i * N + j] * r0[j];
        u0[i] = s;
    }

    double tol_f = tol_coeff * (1.0 + (double)N * nrm_a);
    double tol_s = (tol_coeff * 10.0) * (1.0 + nrm_b + (double)N * nrm_a);
    int bad = 0;
    for (int i = 0; i < N; ++i) {
        double w = u0[i];
        for (int j = 0; j < i; ++j) w += LU[i * N + j] * u0[j];
        if (!isfinite(w) || fabs(w - z0[i]) > tol_f) { bad = 1; break; }
    }
    if (!bad) {
        for (int i = 0; i < N; ++i) {
            double ly = y[i];
            for (int j = 0; j < i; ++j) ly += LU[i * N + j] * y[j];
            double ux = 0.0;
            for (int j = i; j < N; ++j) ux += LU[i * N + j] * x[j];
            if (!isfinite(ly) || !isfinite(ux) ||
                fabs(ly - b[i]) > tol_s ||
                fabs(ux - y[i]) > tol_s * (1.0 + fabs(y[i]))) {
                bad = 1; break;
            }
        }
    }
    *flagged_out = bad;

    // True backward error ||A*x - b||_2 / (||A||_F * ||x||_2 + ||b||_2)
    double num2 = 0.0, af2 = 0.0, x2 = 0.0, b2 = 0.0;
    for (int i = 0; i < N * N; ++i) af2 += A_orig[i] * A_orig[i];
    for (int i = 0; i < N; ++i) {
        double ax = 0.0;
        for (int j = 0; j < N; ++j) ax += A_orig[i * N + j] * x[j];
        double d = ax - b[i];
        num2 += d * d;
        x2 += x[i] * x[i];
        b2 += b[i] * b[i];
    }
    *bwd_rel_out = sqrt(num2) / (sqrt(af2) * sqrt(x2) + sqrt(b2) + 1e-30);
}

int main(void) {
    const int N = 48, trials = 300;
    double A0[64 * 64], W[64 * 64], x_true[64], b[64], x_gold[64], x[64], y[64];
    double kappas[8] = {1e1, 1e3, 1e5, 1e7, 1e9, 1e11, 1e12, 1e13};
    double tol_coeffs[2] = {1e-8, 2e-14}; // Current fixed 1e-8 vs Machine-epsilon derived 2e-14 (~180 * u_fp64)

    printf("tol_scheme,tol_coeff,kappa,clean_fa,"
           "fwd_sdc_1e4_pct,bwd_sdc_1e4_pct,max_silent_fwd_err,max_silent_bwd_err\n");

    for (int ti = 0; ti < 2; ++ti) {
        const char *sname = (ti == 0) ? "current_heuristic_1e-8" : "unit_roundoff_bound_2e-14";
        double tc = tol_coeffs[ti];
        for (int ki = 0; ki < 8; ++ki) {
            double kap = kappas[ki];
            build_controlled_spd(N, kap, A0, x_true, b);

            harness_fi_reset_profile();
            memcpy(W, A0, (size_t)(N * N) * sizeof(double));
            memset(x_gold, 0, sizeof(x_gold)); memset(y, 0, sizeof(y));
            bench_pb_ludcmp(N, W, b, x_gold, y);
            uint64_t dyn_total = harness_fi_get_total_dyn_insts();

            int clean_fa = 0; double clean_bwd = 0.0;
            check_residuals(N, A0, W, b, x_gold, y, tc, &clean_fa, &clean_bwd);

            int n_fwd_sdc = 0, n_bwd_sdc = 0;
            double max_fwd = 0.0, max_bwd = 0.0;
            uint64_t rng = 0x517CC1B727220A95ULL ^ ((uint64_t)6 * 0x94D049BB133111EBULL) ^ ((uint64_t)(ki + 1) * 0xBF58476D1CE4E5B9ULL);

            for (int t = 0; t < trials; ++t) {
                uint64_t step = (xorshift64(&rng) % dyn_total) + 1ULL;
                uint32_t bit = (uint32_t)(xorshift64(&rng) % 64ULL);
                memcpy(W, A0, (size_t)(N * N) * sizeof(double));
                memset(x, 0, sizeof(x)); memset(y, 0, sizeof(y));

                harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
                bench_pb_ludcmp(N, W, b, x, y);
                harness_fi_reset_profile();

                int flagged = 0; double bwd_err = 0.0;
                check_residuals(N, A0, W, b, x, y, tc, &flagged, &bwd_err);
                if (!flagged) {
                    harness_qor_metrics_t qf;
                    harness_compute_qor(N, x_gold, x, 10.0, &qf);
                    double fwd_err = qf.has_nan_or_inf ? 1e9 : qf.rel_l2_err;
                    if (fwd_err > 1e-4) n_fwd_sdc++;
                    if (!isfinite(bwd_err) || bwd_err > 1e-4) n_bwd_sdc++;
                    if (fwd_err > max_fwd) max_fwd = fwd_err;
                    if (bwd_err > max_bwd) max_bwd = bwd_err;
                }
            }
            printf("%s,%.1e,%.0e,%d,%.2f,%.2f,%.3e,%.3e\n",
                   sname, tc, kap, clean_fa,
                   100.0 * n_fwd_sdc / trials,
                   100.0 * n_bwd_sdc / trials,
                   max_fwd, max_bwd);
        }
    }
    return 0;
}
