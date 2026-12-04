// stencil_checksum.c — stencil 的谱不变量 checksum 原型（roadmap 实验，不改上游 benchmark）
//
// 目的：测 jacobi-2d 的 Dirichlet 谱模态不变量作为廉价校验的开销、检出、静默率，
// 与“极值原理”范围校验对照。
//
// 为什么不用全局和：Dirichlet 边界下常量模态不是 5 点 stencil 的特征向量，
// 全局和会被边界相邻的内点“漏”掉（本文件早期版本实测漂移 ~1e3）。
// 正确的不变量是 Dirichlet 特征模态：
//   phi_{k,l}(i,j) = sin(pi*k*i/(N-1)) * sin(pi*l*j/(N-1)),  i,j = 1..N-2
//   T phi = (1 + 2cos(pi*k/(N-1)) + 2cos(pi*l/(N-1))) phi
//   一步（A->B->A）是两次半更新，故 lambda_full = (0.2 * T_eig)^2
//   X' = lambda_full * X + src, src 由固定边界决定（可预计算）。
//
// 输出 CSV：
//   OVERHEAD,N,T,K,M,base_s,prot_s,ratio,max_diff,tol
//   DETECT,N,T,K,bit,trials,detected,silent_spectral,silent_range,silent_union,range_det,masked
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <time.h>

static uint64_t g_state = 0x2545f4914f6cdd1dULL;
static uint64_t xr(void) {
    g_state ^= g_state << 13;
    g_state ^= g_state >> 7;
    g_state ^= g_state << 17;
    return g_state;
}

static double now_s(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}

#ifndef NMODE
#define NMODE 3
#endif

typedef struct { double v[NMODE]; } Inv;

static void build_modes(int N, double *phi[NMODE]) {
    static const int KS[3] = {1, 1, 2};
    static const int LS[3] = {1, 2, 1};
    size_t nn = (size_t)N * (size_t)N;
    for (int m = 0; m < NMODE; ++m)
        phi[m] = (double *)calloc(nn, sizeof(double));
    for (int m = 0; m < NMODE; ++m) {
        double wk = M_PI * (double)KS[m] / (double)(N - 1);
        double wl = M_PI * (double)LS[m] / (double)(N - 1);
        for (int i = 1; i < N - 1; ++i) {
            double si = sin(wk * (double)i);
            for (int j = 1; j < N - 1; ++j)
                phi[m][(size_t)i * (size_t)N + (size_t)j] = si * sin(wl * (double)j);
        }
    }
}

static void free_modes(double *phi[NMODE]) {
    for (int m = 0; m < NMODE; ++m) free(phi[m]);
}

static Inv invariants(const double *A, int N, double *phi[NMODE]) {
    Inv x;
    for (int m = 0; m < NMODE; ++m) x.v[m] = 0.0;
    for (int i = 1; i < N - 1; ++i) {
        const double *row = A + (size_t)i * (size_t)N;
        double acc[NMODE];
        for (int m = 0; m < NMODE; ++m) acc[m] = 0.0;
        for (int j = 1; j < N - 1; ++j) {
            double a = row[j];
            for (int m = 0; m < NMODE; ++m)
                acc[m] += phi[m][(size_t)i * (size_t)N + (size_t)j] * a;
        }
        for (int m = 0; m < NMODE; ++m) x.v[m] += acc[m];
    }
    return x;
}

static void init_field(double *A, int N) {
    for (size_t k = 0; k < (size_t)N * (size_t)N; ++k)
        A[k] = (double)(xr() % 1000u) / 1000.0;
}

static void boundary_only(const double *A0, double *Ab, int N) {
    memcpy(Ab, A0, (size_t)N * (size_t)N * sizeof(double));
    for (int i = 1; i < N - 1; ++i)
        memset(Ab + (size_t)i * (size_t)N + 1, 0,
               (size_t)(N - 2) * sizeof(double));
}

static void kernel(double *A, double *B, int N, int steps) {
    bench_pb_jacobi2d(steps, N, A, B);
}

static int outside_range(const double *A, int N, double lo, double hi, double eps) {
    for (size_t k = 0; k < (size_t)N * (size_t)N; ++k)
        if (A[k] < lo - eps || A[k] > hi + eps) return 1;
    return 0;
}

static void eigvals(int N, double lam[NMODE]) {
    static const int KS[3] = {1, 1, 2};
    static const int LS[3] = {1, 2, 1};
    for (int m = 0; m < NMODE; ++m) {
        double tk = 1.0 + 2.0 * cos(M_PI * (double)KS[m] / (double)(N - 1))
                        + 2.0 * cos(M_PI * (double)LS[m] / (double)(N - 1));
        double lh = 0.2 * tk;
        lam[m] = lh * lh;
    }
}

static void detection_trials(int N, int T, int K, int trials, int exp_bits,
                             const double *A0, const double *clean,
                             Inv src, double lam[NMODE], double tol[NMODE],
                             double *phi[NMODE], double lo, double hi, double eps,
                             long *detected, long *silent_spectral, long *silent_range,
                             long *silent_union, long *range_det, long *masked) {
    size_t nn = (size_t)N * (size_t)N;
    double *A = (double *)malloc(nn * sizeof(double));
    double *B = (double *)malloc(nn * sizeof(double));
    Inv pred0 = invariants(A0, N, phi);
    *detected = *silent_spectral = *silent_range = *silent_union = *range_det = *masked = 0;

    for (int trial = 0; trial < trials; ++trial) {
        memcpy(A, A0, nn * sizeof(double));
        memset(B, 0, nn * sizeof(double));
        int inject_t = (int)(xr() % (uint64_t)T);
        int ii = 1 + (int)(xr() % (uint64_t)(N - 2));
        int jj = 1 + (int)(xr() % (uint64_t)(N - 2));
        int bit = exp_bits ? (52 + (int)(xr() % 11u)) : (int)(xr() % 52u);

        Inv pred = pred0;
        int spec_det = 0;
        for (int t = 0; t < T; ++t) {
            if (t == inject_t) {
                size_t k = (size_t)ii * (size_t)N + (size_t)jj;
                union { double d; uint64_t u; } f;
                f.d = A[k];
                f.u ^= (1ULL << bit);
                A[k] = f.d;
            }
            kernel(A, B, N, 1);
            for (int m = 0; m < NMODE; ++m) pred.v[m] = lam[m] * pred.v[m] + src.v[m];
            if ((t % K == K - 1) || t == T - 1) {
                Inv act = invariants(A, N, phi);
                for (int m = 0; m < NMODE; ++m)
                    if (fabs(act.v[m] - pred.v[m]) > tol[m]) spec_det = 1;
            }
        }

        int differs = memcmp(A, clean, nn * sizeof(double)) != 0;
        int rdet = outside_range(A, N, lo, hi, eps);
        if (spec_det) (*detected)++;
        if (rdet) (*range_det)++;
        if (!differs) (*masked)++;
        if (differs && !spec_det) (*silent_spectral)++;
        if (differs && !rdet) (*silent_range)++;
        if (differs && !spec_det && !rdet) (*silent_union)++;
    }

    free(A);
    free(B);
}

int main(int argc, char **argv) {
    int N = argc > 1 ? atoi(argv[1]) : 256;
    int T = argc > 2 ? atoi(argv[2]) : 40;
    int reps = argc > 3 ? atoi(argv[3]) : 7;
    int trials = argc > 4 ? atoi(argv[4]) : 500;
    int Ks[5] = {1, 4, 8, 16, 32};
    size_t nn = (size_t)N * (size_t)N;

    double *A0 = (double *)malloc(nn * sizeof(double));
    double *A = (double *)malloc(nn * sizeof(double));
    double *B = (double *)malloc(nn * sizeof(double));
    double *Ab = (double *)malloc(nn * sizeof(double));
    double *clean = (double *)malloc(nn * sizeof(double));
    double *phi[NMODE];
    build_modes(N, phi);
    double lam[NMODE];
    eigvals(N, lam);

    init_field(A0, N);
    double lo = 1e300, hi = -1e300;
    for (size_t k = 0; k < nn; ++k) {
        if (A0[k] < lo) lo = A0[k];
        if (A0[k] > hi) hi = A0[k];
    }
    double eps = (hi - lo) * 1e-9 + 1e-12;

    // 源项：边界-only 网格跑一步，投影到各模态
    boundary_only(A0, Ab, N);
    memset(B, 0, nn * sizeof(double));
    kernel(Ab, B, N, 1);
    Inv src = invariants(Ab, N, phi);

    // 干净参考
    memcpy(A, A0, nn * sizeof(double));
    memset(B, 0, nn * sizeof(double));
    kernel(A, B, N, T);
    memcpy(clean, A, nn * sizeof(double));

    // baseline
    double tb = 0.0;
    for (int r = 0; r < reps; ++r) {
        memcpy(A, A0, nn * sizeof(double));
        memset(B, 0, nn * sizeof(double));
        double t0 = now_s();
        kernel(A, B, N, T);
        tb += now_s() - t0;
    }
    tb /= reps;

    double tolK[5][3];
    for (int ki = 0; ki < 5; ++ki) {
        int K = Ks[ki];
        double tt = 0.0;
        double md[3] = {0.0, 0.0, 0.0};
        for (int r = 0; r < reps; ++r) {
            memcpy(A, A0, nn * sizeof(double));
            memset(B, 0, nn * sizeof(double));
            Inv pred = invariants(A, N, phi);
            double t0 = now_s();
            for (int t = 0; t < T; t += K) {
                int k = (t + K <= T) ? K : T - t;
                kernel(A, B, N, k);
                for (int m = 0; m < NMODE; ++m)
                    for (int q = 0; q < k; ++q)
                        pred.v[m] = lam[m] * pred.v[m] + src.v[m];
                Inv act = invariants(A, N, phi);
                for (int m = 0; m < NMODE; ++m) {
                    double d = fabs(act.v[m] - pred.v[m]);
                    if (d > md[m]) md[m] = d;
                }
            }
            tt += now_s() - t0;
        }
        tt /= reps;
        for (int m = 0; m < NMODE; ++m) {
            tolK[ki][m] = fmax(1e-9, 10.0 * md[m]);
        }
        printf("OVERHEAD,%d,%d,%d,%d,%.6f,%.6f,%.6f,%.6e,%.6e,%.6e,%.6e,%.6e,%.6e\n",
               N, T, K, NMODE, tb, tt, tt / tb,
               md[0], md[1], md[2], tolK[ki][0], tolK[ki][1], tolK[ki][2]);
    }

    int detKs[3] = {1, 4, 16};
    for (int di = 0; di < 3; ++di) {
        int K = detKs[di];
        int ki = 0;
        for (int q = 0; q < 5; ++q) if (Ks[q] == K) ki = q;
        for (int exp_bits = 1; exp_bits >= 0; --exp_bits) {
            long det, ss, sr, su, rd, mk;
            detection_trials(N, T, K, trials, exp_bits, A0, clean, src, lam, tolK[ki],
                             phi, lo, hi, eps, &det, &ss, &sr, &su, &rd, &mk);
            printf("DETECT,%d,%d,%d,%s,%d,%ld,%ld,%ld,%ld,%ld,%ld\n",
                   N, T, K, exp_bits ? "exp" : "mant", trials,
                   det, ss, sr, su, rd, mk);
        }
    }

    free_modes(phi);
    free(A0);
    free(A);
    free(B);
    free(Ab);
    free(clean);
    return 0;
}
