// chain3_propagation.c — 3 核链（jacobi-2d -> LU solve -> gemm）的误差传播与检查放置实验。
//
// 目的：测“逐核 SDC 相加 ≠ 端到端 SDC”是否成立，以及检查器放在哪一层有效。
// 故障模式：
//   A1  : jacobi 输出上一个 bit flip（上游数据错，进入 LU 的输入矩阵）
//   b   : LU 右端项上一个 bit flip（LU 的输入数据错）
//   x   : LU 输出上一个 bit flip（LU 的输出错，进入 gemm）
//   C   : gemm 输出上一个 bit flip（最终输出错）
// 每个模式分 exponent / mantissa 两类 bit。
//
// 关键对照：LU 后的残差 ||M x - b|| 能否检出。
//   - A1/b 故障：LU 解的是“被污染的系统”，残差仍然小 -> 输出侧残差检查检不出（GIGO）。
//   - x 故障：残差大 -> 输出侧残差检查检得出。
// 这就是“检查器放置”的数据依据。
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>

#define NN 128
#define TSTEPS 20

static uint64_t g_state = 0x243f6a8885a308d3ULL;
static uint64_t xr(void) {
    g_state ^= g_state << 13;
    g_state ^= g_state >> 7;
    g_state ^= g_state << 17;
    return g_state;
}

static double rel_l2(const double *A, const double *B, size_t n) {
    double num = 0.0, den = 0.0;
    for (size_t i = 0; i < n; ++i) {
        if (!isfinite(A[i]) || !isfinite(B[i])) return INFINITY;
        double d = A[i] - B[i];
        num += d * d;
        den += B[i] * B[i];
    }
    if (den == 0.0) return (num == 0.0) ? 0.0 : INFINITY;
    return sqrt(num / den);
}

static void init_field(double *A, int n) {
    for (size_t i = 0; i < (size_t)n * n; ++i)
        A[i] = (double)(xr() % 1000u) / 1000.0;
}

static void make_M(const double *A1, double *M, int n) {
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j)
            M[(size_t)i * n + j] = A1[(size_t)i * n + j] + (i == j ? (double)n : 0.0);
}

static double residual(const double *M, const double *x, const double *b, int n) {
    double num = 0.0, den = 0.0;
    for (int i = 0; i < n; ++i) {
        double r = -b[i];
        for (int j = 0; j < n; ++j)
            r += M[(size_t)i * n + j] * x[j];
        num += r * r;
        den += b[i] * b[i];
    }
    // 归一化：||Mx-b|| / (||M||_F ||x|| + ||b||)
    double mf = 0.0, xn = 0.0;
    for (size_t k = 0; k < (size_t)n * n; ++k) mf += M[k] * M[k];
    for (int i = 0; i < n; ++i) xn += x[i] * x[i];
    return sqrt(num) / (sqrt(mf) * sqrt(xn) + sqrt(den) + 1e-300);
}

static void flip(double *v, size_t idx, int exp_bits) {
    union { double d; uint64_t u; } f;
    f.d = v[idx];
    int bit = exp_bits ? (52 + (int)(xr() % 11u)) : (int)(xr() % 52u);
    f.u ^= (1ULL << bit);
    v[idx] = f.d;
}

typedef struct {
    long per_sdc, e2e_sdc, masked, amplified, res_det, due, n_finite;
    double sum_per, sum_e2e, max_per, max_e2e;
} Stat;

static void add_trial(Stat *s, double per, double e2e, int res_hit, double per_thr, double e2e_thr) {
    if (!isfinite(per) || !isfinite(e2e)) {
        s->due++;
        return;
    }
    s->n_finite++;
    int p = per > per_thr, e = e2e > e2e_thr;
    s->per_sdc += p;
    s->e2e_sdc += e;
    if (p && !e) s->masked++;
    if (!p && e) s->amplified++;
    s->res_det += res_hit;
    s->sum_per += per;
    s->sum_e2e += e2e;
    if (per > s->max_per) s->max_per = per;
    if (e2e > s->max_e2e) s->max_e2e = e2e;
}

int main(int argc, char **argv) {
    int n = argc > 1 ? atoi(argv[1]) : NN;
    int tsteps = argc > 2 ? atoi(argv[2]) : TSTEPS;
    int trials = argc > 3 ? atoi(argv[3]) : 300;
    double per_thr = 1e-2, e2e_thr = 1e-2;
    size_t nn = (size_t)n * n;

    double *A1 = malloc(nn * sizeof(double));
    double *Btmp = malloc(nn * sizeof(double));
    double *M0 = malloc(nn * sizeof(double));
    double *M = malloc(nn * sizeof(double));
    double *b = malloc(n * sizeof(double));
    double *x = malloc(n * sizeof(double));
    double *y = malloc(n * sizeof(double));
    double *Bx = malloc(nn * sizeof(double));
    double *C = malloc(nn * sizeof(double));

    double *A1c = malloc(nn * sizeof(double));
    double *xc = malloc(n * sizeof(double));
    double *Cc = malloc(nn * sizeof(double));

    // clean chain
    init_field(A1, n);
    bench_pb_jacobi2d(tsteps, n, A1, Btmp);
    memcpy(A1c, A1, nn * sizeof(double));
    make_M(A1c, M0, n);
    for (int i = 0; i < n; ++i) b[i] = 1.0;
    memcpy(M, M0, nn * sizeof(double));
    bench_pb_ludcmp(n, M, b, x, y);
    memcpy(xc, x, n * sizeof(double));
    for (int k = 0; k < n; ++k)
        for (int j = 0; j < n; ++j)
            Bx[(size_t)k * n + j] = xc[k];
    memset(C, 0, nn * sizeof(double));
    bench_pb_gemm(n, n, n, 1.0, 0.0, A1c, Bx, C);
    memcpy(Cc, C, nn * sizeof(double));
    double res_clean = residual(M0, xc, b, n);
    double res_tol = fmax(10.0 * res_clean, 1e-12);

    printf("CLEAN,n=%d,t=%d,res_clean=%.6e,res_tol=%.6e\n", n, tsteps, res_clean, res_tol);

    // Per-kernel reference SDC for a bit flip in each stage is measured inside the loop.
    const char *modes[4] = {"A1", "b", "x", "C"};
    for (int mode = 0; mode < 4; ++mode) {
        for (int exp_bits = 1; exp_bits >= 0; --exp_bits) {
            Stat s = {0, 0, 0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0};
            for (int tr = 0; tr < trials; ++tr) {
                // start from clean state each trial
                memcpy(A1, A1c, nn * sizeof(double));
                memcpy(M0, A1c, nn * sizeof(double));
                make_M(A1c, M0, n);

                double per = 0.0;
                double *src = NULL;
                if (mode == 0) {
                    flip(A1, (size_t)(xr() % nn), exp_bits);
                    per = rel_l2(A1, A1c, nn);
                }
                make_M(A1, M0, n);

                double bb[NN];
                for (int i = 0; i < n; ++i) bb[i] = 1.0;
                if (mode == 1) {
                    flip(bb, (size_t)(xr() % (uint64_t)n), exp_bits);
                }
                memcpy(M, M0, nn * sizeof(double));
                memcpy(y, bb, n * sizeof(double)); // y is scratch; b read-only
                bench_pb_ludcmp(n, M, bb, x, y);
                if (mode == 1) per = rel_l2(x, xc, n);
                if (mode == 2) {
                    flip(x, (size_t)(xr() % (uint64_t)n), exp_bits);
                    per = rel_l2(x, xc, n);
                }
                double res = residual(M0, x, bb, n);

                for (int k = 0; k < n; ++k)
                    for (int j = 0; j < n; ++j)
                        Bx[(size_t)k * n + j] = x[k];
                memset(C, 0, nn * sizeof(double));
                bench_pb_gemm(n, n, n, 1.0, 0.0, A1, Bx, C);
                if (mode == 3) {
                    flip(C, (size_t)(xr() % nn), exp_bits);
                    per = rel_l2(C, Cc, nn);
                }
                double e2e = rel_l2(C, Cc, nn);
                add_trial(&s, per, e2e, res > res_tol, per_thr, e2e_thr);
            }
            double denom = s.n_finite > 0 ? (double)s.n_finite : 1.0;
            printf("PROP,%s,%s,%d,per_sdc=%ld,e2e_sdc=%ld,masked=%ld,amplified=%ld,res_det=%ld,"
                   "due=%ld,n_finite=%ld,mean_per=%.3e,mean_e2e=%.3e,max_per=%.3e,max_e2e=%.3e\n",
                   modes[mode], exp_bits ? "exp" : "mant", trials,
                   s.per_sdc, s.e2e_sdc, s.masked, s.amplified, s.res_det,
                   s.due, s.n_finite, s.sum_per / denom, s.sum_e2e / denom,
                   s.max_per, s.max_e2e);
        }
    }

    free(A1); free(Btmp); free(M0); free(M); free(b); free(x); free(y);
    free(Bx); free(C); free(A1c); free(xc); free(Cc);
    return 0;
}
