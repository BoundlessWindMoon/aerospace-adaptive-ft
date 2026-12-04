// cond_gate_driver.c — 端到端验证 Higham 机器精度紧界 + “代数结构 × 条件数 κ(A)”双门控机制
// 覆盖标准 PolyBench 求解器（pb_ludcmp / pb_cholesky）与实测墙钟开销。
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
static void sig_handler(int sig) { (void)sig; siglongjmp(g_jmp, 1); }

static inline double now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e6 + (double)ts.tv_nsec * 1e-3;
}

static uint64_t xorshift64(uint64_t *s) {
    uint64_t x = *s;
    x ^= x << 13; x ^= x >> 7; x ^= x << 17;
    return *s = x;
}

// 精确正交 Householder 构造受控条件数 SPD 矩阵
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
    for (int i = 0; i < N; ++i) x_true[i] = 1.0 + 0.05 * cos(0.7 * (double)i);
    for (int i = 0; i < N; ++i) {
        double s = 0.0;
        for (int j = 0; j < N; ++j) s += A_out[i * N + j] * x_true[j];
        b_out[i] = s;
    }
    free(u); free(lam);
}

static int cmp_d(const void *a, const void *b) {
    double da = *(const double *)a, db = *(const double *)b;
    return (da < db) ? -1 : ((da > db) ? 1 : 0);
}

static void run_one(int kid, int N, const double *A0, const double *b0,
                    double *W, double *x, double *y,
                    const double **out_ptr, int *out_len) {
    memcpy(W, A0, (size_t)N * (size_t)N * sizeof(double));
    if (kid == 0) {
        memset(x, 0, (size_t)N * sizeof(double));
        memset(y, 0, (size_t)N * sizeof(double));
        bench_pb_ludcmp(N, W, (double *)(uintptr_t)b0, x, y);
        *out_ptr = x; *out_len = N;
    } else {
        bench_pb_cholesky(N, W);
        *out_ptr = W; *out_len = N * N;
    }
}

static int run_fi_sweep(int trials) {
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    int cond_on = getenv("ATFT_COND_GATE") ? atoi(getenv("ATFT_COND_GATE")) : 0;
    double fwd_tol = getenv("ATFT_FWD_TOL") ? atof(getenv("ATFT_FWD_TOL")) : 1e-4;
    const char *ptag = getenv("CG_POLICY_TAG") ? getenv("CG_POLICY_TAG") : "policy";

    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);
    atft_cond_gate_set(cond_on, fwd_tol);

    const int N = 48;
    double *A0 = (double *)calloc(64 * 64, sizeof(double));
    double *W  = (double *)calloc(64 * 64, sizeof(double));
    double *x_true = (double *)calloc(64, sizeof(double));
    double *b0 = (double *)calloc(64, sizeof(double));
    double *x  = (double *)calloc(64, sizeof(double));
    double *y  = (double *)calloc(64, sizeof(double));
    double *golden = (double *)calloc(64 * 64, sizeof(double));

    static const char *KNAMES[2] = {"pb_ludcmp", "pb_cholesky"};
    double kappas[8] = {1e1, 1e3, 1e5, 1e7, 1e8, 1e9, 1e11, 1e13};

    printf("policy,kernel,kappa_true,kappa_est,escalated,clean_fa,trials,"
           "sdc_1e8_pct,sdc_1e4_pct,due_pct,max_silent_err\n");

    for (int kid = 0; kid < 2; ++kid) {
        for (int ki = 0; ki < 8; ++ki) {
            double kap = kappas[ki];
            build_controlled_spd(N, kap, A0, x_true, b0);

            // Clean reference run (start from fresh gate state so first-call escalation is tested!)
            atft_cond_gate_reset();
            atft_reset_stats();
            harness_fi_reset_profile();
            uint64_t f0 = g_atft_abft.flagged;
            const double *out = NULL; int out_len = 0;
            run_one(kid, N, A0, b0, W, x, y, &out, &out_len);
            int clean_fa = (g_atft_abft.flagged > f0) || (g_atft_state.detected_faults > 0);
            int escalated = (atft_cond_escalations() > 0) || atft_cond_need_tmr();
            double kest = atft_cond_last_kappa();
            memcpy(golden, out, (size_t)out_len * sizeof(double));

            // Profile dynamic FI sites for steady-state mode at this kappa
            harness_fi_reset_profile();
            run_one(kid, N, A0, b0, W, x, y, &out, &out_len);
            uint64_t dyn_total = harness_fi_get_total_dyn_insts();
            if (dyn_total == 0) dyn_total = 1;

            int n_s8 = 0, n_s4 = 0, n_due = 0;
            double max_sil = 0.0;
            uint64_t rng = 0x517CC1B727220A95ULL ^
                           ((uint64_t)(kid + 1) * 0x94D049BB133111EBULL) ^
                           ((uint64_t)(ki + 1) * 0xBF58476D1CE4E5B9ULL);

            for (int t = 0; t < trials; ++t) {
                // Keep steady-state gate decision (as in streaming orbital workloads)
                // AND on t==0 test cold first-call detection too!
                if (t == 0) atft_cond_gate_reset();

                uint64_t step = (xorshift64(&rng) % dyn_total) + 1ULL;
                uint32_t bit = (uint32_t)(xorshift64(&rng) % 64ULL);

                atft_reset_stats();
                harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
                harness_fi_set_step_budget(dyn_total * 8ULL + 30000ULL);

                int crashed = 0;
                if (sigsetjmp(g_jmp, 1) == 0) {
                    run_one(kid, N, A0, b0, W, x, y, &out, &out_len);
                } else {
                    crashed = 1;
                }
                harness_fi_reset_profile();
                if (crashed) { n_due++; continue; }

                harness_qor_metrics_t qor;
                harness_compute_qor(out_len, golden, out, 50.0, &qor);
                double rl2 = qor.has_nan_or_inf ? 1e9 : qor.rel_l2_err;

                if (qor.has_nan_or_inf || rl2 > 1e-8) n_s8++;
                if (qor.has_nan_or_inf || rl2 > 1e-4) n_s4++;
                if (rl2 > max_sil) max_sil = rl2;
            }

            printf("%s,%s,%.0e,%.2e,%d,%d,%d,%.2f,%.2f,%.2f,%.3e\n",
                   ptag, KNAMES[kid], kap, kest, escalated, clean_fa, trials,
                   100.0 * n_s8 / trials,
                   100.0 * n_s4 / trials,
                   100.0 * n_due / trials,
                   max_sil);
            fflush(stdout);
        }
    }

    free(A0); free(W); free(x_true); free(b0); free(x); free(y); free(golden);
    return 0;
}

static int run_perf_sweep(int N) {
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    int cond_on = getenv("ATFT_COND_GATE") ? atoi(getenv("ATFT_COND_GATE")) : 0;
    double fwd_tol = getenv("ATFT_FWD_TOL") ? atof(getenv("ATFT_FWD_TOL")) : 1e-4;
    const char *ptag = getenv("CG_POLICY_TAG") ? getenv("CG_POLICY_TAG") : "policy";

    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);
    atft_cond_gate_set(cond_on, fwd_tol);

    double *A0 = (double *)calloc((size_t)N * (size_t)N, sizeof(double));
    double *W  = (double *)calloc((size_t)N * (size_t)N, sizeof(double));
    double *x_true = (double *)calloc((size_t)N, sizeof(double));
    double *b0 = (double *)calloc((size_t)N, sizeof(double));
    double *x  = (double *)calloc((size_t)N, sizeof(double));
    double *y  = (double *)calloc((size_t)N, sizeof(double));

    // Warmup CPU frequency 200ms
    build_controlled_spd(N, 1e2, A0, x_true, b0);
    double tw = now_us();
    while (now_us() - tw < 200000.0) {
        const double *o = NULL; int ol = 0;
        run_one(0, N, A0, b0, W, x, y, &o, &ol);
    }

    static const char *KNAMES[2] = {"pb_ludcmp", "pb_cholesky"};
    double kappas[2] = {1e2, 1e11}; // Well-conditioned vs Ill-conditioned regime
    const int ROUNDS = 15;
    double ts[15];

    printf("policy,kernel,N,kappa_true,escalated,median_us\n");
    for (int kid = 0; kid < 2; ++kid) {
        for (int ki = 0; ki < 2; ++ki) {
            build_controlled_spd(N, kappas[ki], A0, x_true, b0);
            atft_cond_gate_reset();
            const double *o = NULL; int ol = 0;
            // Warmup call (triggers condition gate if ill-conditioned)
            run_one(kid, N, A0, b0, W, x, y, &o, &ol);
            int esc = atft_cond_need_tmr();

            for (int r = 0; r < ROUNDS; ++r) {
                memcpy(W, A0, (size_t)N * (size_t)N * sizeof(double));
                memset(x, 0, (size_t)N * sizeof(double));
                memset(y, 0, (size_t)N * sizeof(double));
                double t0 = now_us();
                if (kid == 0) bench_pb_ludcmp(N, W, b0, x, y);
                else bench_pb_cholesky(N, W);
                ts[r] = now_us() - t0;
            }
            qsort(ts, ROUNDS, sizeof(double), cmp_d);
            printf("%s,%s,%d,%.0e,%d,%.2f\n",
                   ptag, KNAMES[kid], N, kappas[ki], esc, ts[ROUNDS / 2]);
            fflush(stdout);
        }
    }

    free(A0); free(W); free(x_true); free(b0); free(x); free(y);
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

    const char *mode = (argc > 1) ? argv[1] : "fi";
    int param = (argc > 2) ? atoi(argv[2]) : 300;
    if (strcmp(mode, "fi") == 0) return run_fi_sweep(param);
    if (strcmp(mode, "perf") == 0) return run_perf_sweep(param);
    return 1;
}
