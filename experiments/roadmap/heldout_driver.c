// heldout_driver.c — 冻结编译器盲测集（12 个未见算子）真实二进制故障注入评测裁判程序
// 链接 libharness_rt.a + libatft_rt.a + 经冻结 AdaptiveFTPass 与 FaultInjectorPass 处理的目标模块。
#include "atft_runtime.h"
#include "harness.h"
#include <math.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern void bench_ho_vit_qkt(int M, int N, int D, double scale, const double *Q, const double *K, double *S);
extern void bench_ho_kalman_fpft(int n, const double *F, const double *P, double *Tmp, double *P_out);
extern void bench_ho_array_gram(int m, int len, double alpha, double beta, const double *X, double *G);
extern void bench_ho_tri_gain(int m, int n, double gamma, const double *R, double *U);
extern void bench_ho_mha_outproj(int B, int H, int D, const double *Ctx, const double *W, double *O, double *slice);
extern void bench_ho_plate_diff2d(int steps, int nx, int ny, double *uA, double *uB);
extern void bench_ho_waveguide3d(int steps, int n, double *fA, double *fB);
extern void bench_ho_od_normal_eq(int n, double *N_mat, const double *rhs, double *dx, double *y_tmp);
extern void bench_ho_minplus_tropical(int n, const double *A, const double *B, double *D);
extern void bench_ho_gauss_seidel_sor(int steps, int n, double *u);
extern void bench_ho_csr_spmv(int nrows, const int *row_ptr, const int *col_idx, const double *val, const double *x, double *y);
extern void bench_ho_dense_gemv(int m, int n, const double *A, const double *x, double *y);

static sigjmp_buf g_jmp;
static void sig_handler(int sig) {
    (void)sig;
    siglongjmp(g_jmp, 1);
}

typedef struct {
    double *A0, *B0;
    double *W1, *W2, *W3, *W4;
    int *row_ptr, *col_idx;
    double *csr_val;
} bufs_t;

static void init_bufs(bufs_t *b) {
    size_t cap = 64ULL * 64ULL * 64ULL;
    b->A0 = (double *)calloc(cap, sizeof(double));
    b->B0 = (double *)calloc(cap, sizeof(double));
    b->W1 = (double *)calloc(cap, sizeof(double));
    b->W2 = (double *)calloc(cap, sizeof(double));
    b->W3 = (double *)calloc(cap, sizeof(double));
    b->W4 = (double *)calloc(cap, sizeof(double));
    for (size_t i = 0; i < cap; ++i) {
        b->A0[i] = 0.15 + 0.01 * (double)((i * 13 + 7) % 89);
        b->B0[i] = 0.20 + 0.01 * (double)((i * 17 + 3) % 83);
    }
    int nr = 64, nnz_per_row = 12;
    b->row_ptr = (int *)calloc((size_t)(nr + 1), sizeof(int));
    b->col_idx = (int *)calloc((size_t)(nr * nnz_per_row), sizeof(int));
    b->csr_val = (double *)calloc((size_t)(nr * nnz_per_row), sizeof(double));
    int p = 0;
    for (int i = 0; i < nr; ++i) {
        b->row_ptr[i] = p;
        for (int k = 0; k < nnz_per_row; ++k) {
            b->col_idx[p] = (i * 5 + k * 7) % nr;
            b->csr_val[p] = 0.25 + 0.02 * (double)((i + k) % 19);
            p++;
        }
    }
    b->row_ptr[nr] = p;
}

static void run_case(int id, bufs_t *b, const double **out_ptr, int *out_len) {
    switch (id) {
        case 0: { // vit_qkt
            int M = 40, N = 40, D = 32;
            bench_ho_vit_qkt(M, N, D, 0.176776695, b->A0, b->B0, b->W1);
            *out_ptr = b->W1; *out_len = M * N;
            break;
        }
        case 1: { // kalman_fpft
            int n = 36;
            bench_ho_kalman_fpft(n, b->A0, b->B0, b->W1, b->W2);
            *out_ptr = b->W2; *out_len = n * n;
            break;
        }
        case 2: { // array_gram
            int m = 44, len = 40;
            memcpy(b->W1, b->B0, (size_t)(m * m) * sizeof(double));
            bench_ho_array_gram(m, len, 0.8, 0.5, b->A0, b->W1);
            *out_ptr = b->W1; *out_len = m * m;
            break;
        }
        case 3: { // tri_gain
            int m = 40, n = 36;
            memcpy(b->W1, b->B0, (size_t)(m * n) * sizeof(double));
            bench_ho_tri_gain(m, n, 1.25, b->A0, b->W1);
            *out_ptr = b->W1; *out_len = m * n;
            break;
        }
        case 4: { // mha_outproj
            int B = 4, H = 4, D = 24;
            bench_ho_mha_outproj(B, H, D, b->A0, b->B0, b->W1, b->W2);
            *out_ptr = b->W1; *out_len = B * H * D;
            break;
        }
        case 5: { // plate_diff2d
            int nx = 44, ny = 48;
            memcpy(b->W1, b->A0, (size_t)(nx * ny) * sizeof(double));
            memcpy(b->W2, b->B0, (size_t)(nx * ny) * sizeof(double));
            bench_ho_plate_diff2d(12, nx, ny, b->W1, b->W2);
            *out_ptr = b->W1; *out_len = nx * ny;
            break;
        }
        case 6: { // waveguide3d
            int n = 18;
            size_t nn = (size_t)(n * n * n);
            memcpy(b->W1, b->A0, nn * sizeof(double));
            memcpy(b->W2, b->B0, nn * sizeof(double));
            bench_ho_waveguide3d(6, n, b->W1, b->W2);
            *out_ptr = b->W1; *out_len = (int)nn;
            break;
        }
        case 7: { // od_normal_eq
            int n = 36;
            for (int i = 0; i < n; ++i) {
                for (int j = 0; j < n; ++j) {
                    int d = (i > j) ? (i - j) : (j - i);
                    b->W1[i * n + j] = (i == j) ? ((double)n + 5.0) : (0.2 / (double)(1 + d));
                }
                b->W2[i] = 1.0 + 0.03 * (double)i;
                b->W3[i] = 0.0;
                b->W4[i] = 0.0;
            }
            bench_ho_od_normal_eq(n, b->W1, b->W2, b->W3, b->W4);
            *out_ptr = b->W3; *out_len = n;
            break;
        }
        case 8: { // minplus_tropical
            int n = 36;
            bench_ho_minplus_tropical(n, b->A0, b->B0, b->W1);
            *out_ptr = b->W1; *out_len = n * n;
            break;
        }
        case 9: { // gauss_seidel_sor
            int n = 40;
            memcpy(b->W1, b->A0, (size_t)(n * n) * sizeof(double));
            bench_ho_gauss_seidel_sor(12, n, b->W1);
            *out_ptr = b->W1; *out_len = n * n;
            break;
        }
        case 10: { // csr_spmv
            int nr = 64;
            bench_ho_csr_spmv(nr, b->row_ptr, b->col_idx, b->csr_val, b->A0, b->W1);
            *out_ptr = b->W1; *out_len = nr;
            break;
        }
        case 11: { // dense_gemv
            int m = 64, n = 64;
            bench_ho_dense_gemv(m, n, b->A0, b->B0, b->W1);
            *out_ptr = b->W1; *out_len = m;
            break;
        }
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
    int trials = (argc > 1) ? atoi(argv[1]) : 300;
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

    static const char *names[12] = {
        "ho_vit_qkt", "ho_kalman_fpft", "ho_array_gram", "ho_tri_gain",
        "ho_mha_outproj", "ho_plate_diff2d", "ho_waveguide3d", "ho_od_normal_eq",
        "ho_minplus_tropical", "ho_gauss_seidel_sor", "ho_csr_spmv", "ho_dense_gemv"
    };

    bufs_t bufs;
    init_bufs(&bufs);
    double *golden = (double *)calloc(262144, sizeof(double));

    printf("kernel,dyn_insts,trials,sdc_pct,det_rec_pct,due_pct,masked_pct\n");
    for (int id = 0; id < 12; ++id) {
        const double *out = NULL;
        int n = 0;

        // Phase 1: 无故障 Golden 与动态目标指令数剖析
        harness_fi_reset_profile();
        (void)atft_dmr_take_flag();
        run_case(id, &bufs, &out, &n);
        memcpy(golden, out, (size_t)n * sizeof(double));
        uint64_t dyn_total = harness_fi_get_total_dyn_insts();
        if (dyn_total == 0) {
            printf("%s,0,%d,0.00,0.00,0.00,100.00\n", names[id], trials);
            continue;
        }

        int n_sdc = 0, n_rec = 0, n_due = 0, n_mask = 0;
        uint64_t rng = 0x9E3779B97F4A7C15ULL ^ ((uint64_t)(id + 1) * 0xBF58476D1CE4E5B9ULL);
        for (int t = 0; t < trials; ++t) {
            uint64_t step = (xorshift64(&rng) % dyn_total) + 1ULL;
            uint32_t bit = (uint32_t)(xorshift64(&rng) % 64ULL);

            atft_reset_stats();
            (void)atft_dmr_take_flag();
            uint64_t base_abft_f = g_atft_abft.flagged;
            harness_fi_arm_mbu_or_burst(&step, &bit, 1, 1);
            harness_fi_set_step_budget(dyn_total * 8ULL + 10000ULL);

            int crashed = 0;
            if (sigsetjmp(g_jmp, 1) == 0) {
                run_case(id, &bufs, &out, &n);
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
                run_case(id, &bufs, &out, &n);
            }

            harness_qor_metrics_t qor;
            harness_compute_qor(n, golden, out, 10.0, &qor);
            int corrupted = qor.has_nan_or_inf || (qor.rel_l2_err > 1e-4);

            if (!corrupted) {
                if (detected) n_rec++;
                else n_mask++;
            } else {
                if (detected) n_due++;
                else n_sdc++;
            }
        }

        printf("%s,%llu,%d,%.2f,%.2f,%.2f,%.2f\n",
               names[id], (unsigned long long)dyn_total, trials,
               100.0 * (double)n_sdc / (double)trials,
               100.0 * (double)n_rec / (double)trials,
               100.0 * (double)n_due / (double)trials,
               100.0 * (double)n_mask / (double)trials);
        fflush(stdout);
    }
    free(golden);
    return 0;
}
