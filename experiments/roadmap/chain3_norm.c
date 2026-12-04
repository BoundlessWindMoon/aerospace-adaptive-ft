// chain3_norm.c — 3 核链（jacobi-2d -> LU solve -> z-score 归一化）的放大/掩没实验。
//
// 对照：
//   gemm 下游（线性）掩没；softmax/argmax 下游放大决策；
//   归一化下游：y=(z-mean)/std。std 小的时候，小扰动会被放大；std 大时被掩没。
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>

#define NN 128
#define TSTEPS 20

static uint64_t g_state = 0xbe5466cf34e90c6cULL;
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
        for (int j = 0; j < n; ++j) r += M[(size_t)i * n + j] * x[j];
        num += r * r;
        den += b[i] * b[i];
    }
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
static void matvec(const double *A, const double *x, double *z, int n) {
    for (int i = 0; i < n; ++i) {
        double s = 0.0;
        for (int j = 0; j < n; ++j) s += A[(size_t)i * n + j] * x[j];
        z[i] = s;
    }
}
static void zscore(const double *z, double *y, int n, double *std_out) {
    double mean = 0.0;
    for (int i = 0; i < n; ++i) mean += z[i];
    mean /= n;
    double var = 0.0;
    for (int i = 0; i < n; ++i) {
        double d = z[i] - mean;
        var += d * d;
    }
    var /= n;
    double sd = sqrt(var);
    if (sd < 1e-300) sd = 1e-300;
    for (int i = 0; i < n; ++i) y[i] = (z[i] - mean) / sd;
    *std_out = sd;
}

typedef struct {
    long per_sdc, e2e_sdc, amplified, masked, due, n_finite;
    double sum_per, sum_e2e, sum_amp, max_per, max_e2e;
} Stat;

static void add_trial(Stat *s, double per, double e2e, double per_thr, double e2e_thr) {
    if (!isfinite(per) || !isfinite(e2e)) { s->due++; return; }
    s->n_finite++;
    int p = per > per_thr, e = e2e > e2e_thr;
    s->per_sdc += p;
    s->e2e_sdc += e;
    if (e2e > per) s->amplified++;
    if (e2e < per) s->masked++;
    s->sum_per += per;
    s->sum_e2e += e2e;
    s->sum_amp += e2e / (per + 1e-300);
    if (per > s->max_per) s->max_per = per;
    if (e2e > s->max_e2e) s->max_e2e = e2e;
}

int main(int argc, char **argv) {
    int n = argc > 1 ? atoi(argv[1]) : NN;
    int tsteps = argc > 2 ? atoi(argv[2]) : TSTEPS;
    int inits = argc > 3 ? atoi(argv[3]) : 10;
    int trials = argc > 4 ? atoi(argv[4]) : 100;
    double per_thr = 1e-2, e2e_thr = 1e-2;
    size_t nn = (size_t)n * n;

    double *A1 = malloc(nn * sizeof(double));
    double *Btmp = malloc(nn * sizeof(double));
    double *M0 = malloc(nn * sizeof(double));
    double *M = malloc(nn * sizeof(double));
    double *b = malloc(n * sizeof(double));
    double *x = malloc(n * sizeof(double));
    double *y = malloc(n * sizeof(double));
    double *z = malloc(n * sizeof(double));
    double *yn = malloc(n * sizeof(double));
    double *A1c = malloc(nn * sizeof(double));
    double *xc = malloc(n * sizeof(double));
    double *zc = malloc(n * sizeof(double));
    double *ync = malloc(n * sizeof(double));

    for (int init = 0; init < inits; ++init) {
        init_field(A1, n);
        bench_pb_jacobi2d(tsteps, n, A1, Btmp);
        memcpy(A1c, A1, nn * sizeof(double));
        make_M(A1c, M0, n);
        for (int i = 0; i < n; ++i) b[i] = 1.0;
        memcpy(M, M0, nn * sizeof(double));
        bench_pb_ludcmp(n, M, b, x, y);
        memcpy(xc, x, n * sizeof(double));
        matvec(A1c, xc, zc, n);
        double std_c;
        zscore(zc, ync, n, &std_c);
        double res_clean = residual(M0, xc, b, n);
        double res_tol = fmax(10.0 * res_clean, 1e-12);
        printf("CLEAN,%d,std=%.6e,res=%.6e,res_tol=%.6e\n",
               init, std_c, res_clean, res_tol);

        const char *modes[3] = {"A1", "b", "x"};
        for (int mode = 0; mode < 3; ++mode) {
            for (int exp_bits = 1; exp_bits >= 0; --exp_bits) {
                Stat s = {0, 0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0};
                for (int tr = 0; tr < trials; ++tr) {
                    memcpy(A1, A1c, nn * sizeof(double));
                    make_M(A1c, M0, n);
                    double bb[NN];
                    for (int i = 0; i < n; ++i) bb[i] = 1.0;
                    double per = 0.0;
                    if (mode == 0) {
                        flip(A1, (size_t)(xr() % nn), exp_bits);
                        per = rel_l2(A1, A1c, nn);
                    }
                    make_M(A1, M0, n);
                    if (mode == 1) flip(bb, (size_t)(xr() % (uint64_t)n), exp_bits);
                    memcpy(M, M0, nn * sizeof(double));
                    memcpy(y, bb, n * sizeof(double));
                    bench_pb_ludcmp(n, M, bb, x, y);
                    if (mode == 1) per = rel_l2(x, xc, n);
                    if (mode == 2) {
                        flip(x, (size_t)(xr() % (uint64_t)n), exp_bits);
                        per = rel_l2(x, xc, n);
                    }
                    matvec(A1, x, z, n);
                    double sd_f;
                    zscore(z, yn, n, &sd_f);
                    double e2e = rel_l2(yn, ync, n);
                    add_trial(&s, per, e2e, per_thr, e2e_thr);
                }
                double denom = s.n_finite > 0 ? (double)s.n_finite : 1.0;
                printf("NORM,%d,std=%.6e,%s,%s,%d,per_sdc=%ld,e2e_sdc=%ld,"
                       "amplified=%ld,masked=%ld,due=%ld,n_finite=%ld,"
                       "mean_per=%.3e,mean_e2e=%.3e,mean_amp=%.3f,max_per=%.3e,max_e2e=%.3e\n",
                       init, std_c, modes[mode], exp_bits ? "exp" : "mant", trials,
                       s.per_sdc, s.e2e_sdc, s.amplified, s.masked, s.due, s.n_finite,
                       s.sum_per / denom, s.sum_e2e / denom, s.sum_amp / denom,
                       s.max_per, s.max_e2e);
            }
        }
    }

    free(A1); free(Btmp); free(M0); free(M); free(b); free(x); free(y);
    free(z); free(yn); free(A1c); free(xc); free(zc); free(ync);
    return 0;
}
