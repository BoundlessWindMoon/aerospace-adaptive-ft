// mbu_burst_driver.c — 空间相邻多比特翻转（MBU: 1/2/4/8-bit）与单次调用多粒子突发（2x/4x Burst）
// 真实二进制故障注入鲁棒性评测驱动程序。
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

static sigjmp_buf g_jmp;
static void sig_handler(int sig) {
    (void)sig;
    siglongjmp(g_jmp, 1);
}

typedef struct {
    double *A0, *B0, *SPD0;
    double *W1, *W2, *W3, *v1, *v2, *v3;
} ws_t;

static void init_ws(ws_t *w, int maxN) {
    size_t cap = (size_t)maxN * (size_t)maxN;
    w->A0   = (double *)calloc(cap, sizeof(double));
    w->B0   = (double *)calloc(cap, sizeof(double));
    w->SPD0 = (double *)calloc(cap, sizeof(double));
    w->W1   = (double *)calloc(cap, sizeof(double));
    w->W2   = (double *)calloc(cap, sizeof(double));
    w->W3   = (double *)calloc(cap, sizeof(double));
    w->v1   = (double *)calloc((size_t)maxN, sizeof(double));
    w->v2   = (double *)calloc((size_t)maxN, sizeof(double));
    w->v3   = (double *)calloc((size_t)maxN, sizeof(double));
    for (size_t i = 0; i < cap; ++i) {
        w->A0[i] = 0.2 + 0.01 * (double)((i * 11 + 5) % 97);
        w->B0[i] = 0.3 + 0.01 * (double)((i * 19 + 3) % 89);
    }
    for (int i = 0; i < maxN; ++i) {
        for (int j = 0; j < maxN; ++j) {
            int d = (i > j) ? (i - j) : (j - i);
            w->SPD0[i * maxN + j] = (i == j) ? ((double)maxN + 6.0) : (0.25 / (double)(1 + d));
        }
        w->v1[i] = 1.0 + 0.02 * (double)(i % 29);
    }
}

static void run_kernel(int kid, int N, ws_t *w, const double **out_ptr, int *out_len) {
    size_t nn = (size_t)N * (size_t)N;
    switch (kid) {
        case 0: // pb_gemm
            memcpy(w->W1, w->B0, nn * sizeof(double));
            bench_pb_gemm(N, N, N, 1.5, 1.2, w->A0, w->B0, w->W1);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 1: // pb_syrk
            memcpy(w->W1, w->B0, nn * sizeof(double));
            bench_pb_syrk(N, N, 1.5, 1.2, w->W1, w->A0);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 2: // pb_jacobi2d
            memcpy(w->W1, w->A0, nn * sizeof(double));
            memcpy(w->W2, w->B0, nn * sizeof(double));
            bench_pb_jacobi2d(16, N, w->W1, w->W2);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 3: // pb_cholesky
            for (int i = 0; i < N; ++i)
                for (int j = 0; j < N; ++j) {
                    int d = (i > j) ? (i - j) : (j - i);
                    w->W1[i * N + j] = (i == j) ? ((double)N + 6.0) : (0.25 / (double)(1 + d));
                }
            bench_pb_cholesky(N, w->W1);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
        case 4: // pb_ludcmp
            for (int i = 0; i < N; ++i) {
                for (int j = 0; j < N; ++j) {
                    int d = (i > j) ? (i - j) : (j - i);
                    w->W1[i * N + j] = (i == j) ? ((double)N + 6.0) : (0.25 / (double)(1 + d));
                }
                w->v2[i] = 0.0;
                w->v3[i] = 0.0;
            }
            bench_pb_ludcmp(N, w->W1, w->v1, w->v2, w->v3);
            *out_ptr = w->v2; *out_len = N;
            break;
        case 5: // pb_seidel2d (不可约，走通用向量 DMR 兜底)
            memcpy(w->W1, w->A0, nn * sizeof(double));
            bench_pb_seidel2d(12, N, w->W1);
            *out_ptr = w->W1; *out_len = (int)nn;
            break;
    }
}

static uint64_t xorshift64(uint64_t *s) {
    uint64_t x = *s;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    return *s = x;
}

int main(int argc, char **argv) {
    int trials = (argc > 1) ? atoi(argv[1]) : 400;
    int abft_on = getenv("ATFT_ABFT") ? atoi(getenv("ATFT_ABFT")) : 0;
    int retry_on = getenv("ATFT_RETRY_ON_DETECT") ? atoi(getenv("ATFT_RETRY_ON_DETECT")) : 0;
    atft_init(10000.0, 2.0, 3, 5, 3);
    atft_abft_set(abft_on, 1);

    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = sig_handler;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGFPE, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    sigaction(SIGALRM, &sa, NULL);

    static const char *knames[6] = {
        "pb_gemm", "pb_syrk", "pb_jacobi2d", "pb_cholesky", "pb_ludcmp", "pb_seidel2d"
    };
    struct { const char *mname; int nev; uint32_t width; } models[6] = {
        {"SEU_1bit",    1, 1},
        {"MBU_2bit",    1, 2},
        {"MBU_4bit",    1, 4},
        {"MBU_8bit",    1, 8},
        {"BURST_2xSEU", 2, 1},
        {"BURST_4xSEU", 4, 1},
    };

    const int N = 48;
    ws_t ws;
    init_ws(&ws, 64);
    double *golden = (double *)calloc(64 * 64, sizeof(double));

    printf("kernel,fault_model,num_events,mbu_width,trials,sdc_pct,det_rec_pct,due_pct,masked_pct\n");
    for (int kid = 0; kid < 6; ++kid) {
        const double *out = NULL;
        int out_len = 0;

        harness_fi_reset_profile();
        (void)atft_dmr_take_flag();
        run_kernel(kid, N, &ws, &out, &out_len);
        memcpy(golden, out, (size_t)out_len * sizeof(double));
        uint64_t dyn_total = harness_fi_get_total_dyn_insts();

        for (int mid = 0; mid < 6; ++mid) {
            int nev = models[mid].nev;
            uint32_t wid = models[mid].width;
            int n_sdc = 0, n_rec = 0, n_due = 0, n_mask = 0;
            uint64_t rng = 0xD1B54A32D192ED03ULL ^
                           ((uint64_t)(kid + 1) * 0x94D049BB133111EBULL) ^
                           ((uint64_t)(mid + 1) * 0xBF58476D1CE4E5B9ULL);

            for (int t = 0; t < trials; ++t) {
                uint64_t steps[4];
                uint32_t bits[4];
                for (int e = 0; e < nev; ++e) {
                    steps[e] = (xorshift64(&rng) % dyn_total) + 1ULL;
                    bits[e] = (uint32_t)(xorshift64(&rng) % (65ULL - wid));
                }

                atft_reset_stats();
                (void)atft_dmr_take_flag();
                uint64_t base_abft_f = g_atft_abft.flagged;
                harness_fi_arm_mbu_or_burst(steps, bits, nev, wid);
                harness_fi_set_step_budget(dyn_total * 8ULL + 10000ULL);

                int crashed = 0;
                if (sigsetjmp(g_jmp, 1) == 0) {
                    run_kernel(kid, N, &ws, &out, &out_len);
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
                               (g_atft_abft.flagged > base_abft_f);
                if (dmr_flag && retry_on) {
                    run_kernel(kid, N, &ws, &out, &out_len);
                }

                harness_qor_metrics_t qor;
                harness_compute_qor(out_len, golden, out, 50.0, &qor);
                int corrupted = qor.has_nan_or_inf || (qor.rel_l2_err > 1e-4);

                if (!corrupted) {
                    if (detected) n_rec++;
                    else n_mask++;
                } else {
                    if (detected) n_due++;
                    else n_sdc++;
                }
            }

            printf("%s,%s,%d,%u,%d,%.2f,%.2f,%.2f,%.2f\n",
                   knames[kid], models[mid].mname, nev, wid, trials,
                   100.0 * (double)n_sdc / (double)trials,
                   100.0 * (double)n_rec / (double)trials,
                   100.0 * (double)n_due / (double)trials,
                   100.0 * (double)n_mask / (double)trials);
            fflush(stdout);
        }
    }
    free(golden);
    return 0;
}
