// stencil_checksum_3d.c — heat-3d 的 Dirichlet 谱模态不变量（roadmap 实验，不改上游 benchmark）
//
// 7 点 heat-3d：B = 0.125*(A[i+1]-2A[i]+A[i-1]) + ... + A[i]
//              = 0.125*neighbors + 0.25*A
// 模态 phi_{a,b,c} = sin(pi a i/(N-1)) sin(pi b j/(N-1)) sin(pi c k/(N-1))
// T_eig = 0.25*(1 + cos_a + cos_b + cos_c)，一步（A->B->A）lambda = T_eig^2。
//
// 输出 CSV：
//   OVERHEAD3D,N,T,K,M,base_s,prot_s,ratio,max_diff,tol
//   DETECT3D,N,T,K,bit,trials,detected,silent_spectral,silent_range,silent_union,range_det,masked
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <time.h>

#define NMODE 3

static uint64_t g_state = 0x9e3779b97f4a7c15ULL;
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

typedef struct { double v[NMODE]; } Inv;

static inline size_t idx3(int i, int j, int k, int N) {
    return ((size_t)i * (size_t)N + (size_t)j) * (size_t)N + (size_t)k;
}

static void build_modes(int N, double *phi[NMODE]) {
    size_t nn = (size_t)N * (size_t)N * (size_t)N;
    int a[NMODE] = {1, 1, 1};
    int b[NMODE] = {1, 1, 2};
    int c[NMODE] = {1, 2, 1};
    for (int m = 0; m < NMODE; ++m) {
        phi[m] = (double *)calloc(nn, sizeof(double));
        double wa = M_PI * (double)a[m] / (double)(N - 1);
        double wb = M_PI * (double)b[m] / (double)(N - 1);
        double wc = M_PI * (double)c[m] / (double)(N - 1);
        for (int i = 1; i < N - 1; ++i) {
            double si = sin(wa * (double)i);
            for (int j = 1; j < N - 1; ++j) {
                double sij = si * sin(wb * (double)j);
                for (int k = 1; k < N - 1; ++k)
                    phi[m][idx3(i, j, k, N)] = sij * sin(wc * (double)k);
            }
        }
    }
}

static void free_modes(double *phi[NMODE]) {
    for (int m = 0; m < NMODE; ++m) free(phi[m]);
}

static Inv invariants(const double *A, int N, double *phi[NMODE]) {
    Inv x;
    x.v[0] = x.v[1] = x.v[2] = 0.0;
    for (int i = 1; i < N - 1; ++i) {
        for (int j = 1; j < N - 1; ++j) {
            size_t base = idx3(i, j, 0, N);
            const double *row = A + base;
            const double *p0 = phi[0] + base;
            const double *p1 = phi[1] + base;
            const double *p2 = phi[2] + base;
            double a0 = 0.0, a1 = 0.0, a2 = 0.0;
            for (int k = 1; k < N - 1; ++k) {
                double a = row[k];
                a0 += p0[k] * a;
                a1 += p1[k] * a;
                a2 += p2[k] * a;
            }
            x.v[0] += a0;
            x.v[1] += a1;
            x.v[2] += a2;
        }
    }
    return x;
}

static void init_field(double *A, int N) {
    size_t nn = (size_t)N * (size_t)N * (size_t)N;
    for (size_t k = 0; k < nn; ++k)
        A[k] = (double)(xr() % 1000u) / 1000.0;
}

static void boundary_only(const double *A0, double *Ab, int N) {
    size_t nn = (size_t)N * (size_t)N * (size_t)N;
    memcpy(Ab, A0, nn * sizeof(double));
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            memset(Ab + idx3(i, j, 1, N), 0, (size_t)(N - 2) * sizeof(double));
}

static void heat3d_step(double *A, double *B, int N) {
    // 与 PolyBench heat-3d 相同的两步更新；官方 wrapper 的 tsteps 参数被
    // TSTEPS 宏覆盖（每条命令固定跑 MINI 的 20 步），所以这里用本地循环
    // 以支持逐 step 注入与检查。
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            for (int k = 1; k < N - 1; ++k) {
                size_t q = idx3(i, j, k, N);
                B[q] = 0.125 * (A[idx3(i+1,j,k,N)] - 2.0*A[q] + A[idx3(i-1,j,k,N)])
                     + 0.125 * (A[idx3(i,j+1,k,N)] - 2.0*A[q] + A[idx3(i,j-1,k,N)])
                     + 0.125 * (A[idx3(i,j,k+1,N)] - 2.0*A[q] + A[idx3(i,j,k-1,N)])
                     + A[q];
            }
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            for (int k = 1; k < N - 1; ++k) {
                size_t q = idx3(i, j, k, N);
                A[q] = 0.125 * (B[idx3(i+1,j,k,N)] - 2.0*B[q] + B[idx3(i-1,j,k,N)])
                     + 0.125 * (B[idx3(i,j+1,k,N)] - 2.0*B[q] + B[idx3(i,j-1,k,N)])
                     + 0.125 * (B[idx3(i,j,k+1,N)] - 2.0*B[q] + B[idx3(i,j,k-1,N)])
                     + B[q];
            }
}

static void kernel(double *A, double *B, int N, int steps) {
    for (int t = 0; t < steps; ++t) heat3d_step(A, B, N);
}

static int outside_range(const double *A, int N, double lo, double hi, double eps) {
    size_t nn = (size_t)N * (size_t)N * (size_t)N;
    for (size_t k = 0; k < nn; ++k)
        if (A[k] < lo - eps || A[k] > hi + eps) return 1;
    return 0;
}

static void eigvals(int N, double lam[NMODE]) {
    int a[NMODE] = {1, 1, 1};
    int b[NMODE] = {1, 1, 2};
    int c[NMODE] = {1, 2, 1};
    for (int m = 0; m < NMODE; ++m) {
        double te = 0.25 * (1.0
                 + cos(M_PI * (double)a[m] / (double)(N - 1))
                 + cos(M_PI * (double)b[m] / (double)(N - 1))
                 + cos(M_PI * (double)c[m] / (double)(N - 1)));
        lam[m] = te * te;
    }
}

static void detection_trials(int N, int T, int K, int trials, int exp_bits,
                             const double *A0, const double *clean,
                             Inv src, double lam[NMODE], double tol[NMODE],
                             double *phi[NMODE], double lo, double hi, double eps,
                             long *detected, long *silent_spectral, long *silent_range,
                             long *silent_union, long *range_det, long *masked) {
    size_t nn = (size_t)N * (size_t)N * (size_t)N;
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
        int kk = 1 + (int)(xr() % (uint64_t)(N - 2));
        int bit = exp_bits ? (52 + (int)(xr() % 11u)) : (int)(xr() % 52u);

        Inv pred = pred0;
        int spec_det = 0;
        for (int t = 0; t < T; ++t) {
            if (t == inject_t) {
                size_t q = idx3(ii, jj, kk, N);
                union { double d; uint64_t u; } f;
                f.d = A[q];
                f.u ^= (1ULL << bit);
                A[q] = f.d;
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
    int N = argc > 1 ? atoi(argv[1]) : 64;
    int T = argc > 2 ? atoi(argv[2]) : 20;
    int reps = argc > 3 ? atoi(argv[3]) : 5;
    int trials = argc > 4 ? atoi(argv[4]) : 300;
    int Ks[4] = {1, 2, 4, 8};
    size_t nn = (size_t)N * (size_t)N * (size_t)N;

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

    boundary_only(A0, Ab, N);
    memset(B, 0, nn * sizeof(double));
    kernel(Ab, B, N, 1);
    Inv src = invariants(Ab, N, phi);

    memcpy(A, A0, nn * sizeof(double));
    memset(B, 0, nn * sizeof(double));
    kernel(A, B, N, T);
    memcpy(clean, A, nn * sizeof(double));

    double tb = 0.0;
    for (int r = 0; r < reps; ++r) {
        memcpy(A, A0, nn * sizeof(double));
        memset(B, 0, nn * sizeof(double));
        double t0 = now_s();
        kernel(A, B, N, T);
        tb += now_s() - t0;
    }
    tb /= reps;

    double tolK[4][NMODE];
    for (int ki = 0; ki < 4; ++ki) {
        int K = Ks[ki];
        double tt = 0.0;
        double md[NMODE] = {0.0, 0.0, 0.0};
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
        for (int m = 0; m < NMODE; ++m) tolK[ki][m] = fmax(1e-9, 10.0 * md[m]);
        printf("OVERHEAD3D,%d,%d,%d,%d,%.6f,%.6f,%.6f,%.6e,%.6e,%.6e,%.6e,%.6e,%.6e\n",
               N, T, K, NMODE, tb, tt, tt / tb, md[0], md[1], md[2],
               tolK[ki][0], tolK[ki][1], tolK[ki][2]);
    }

    int detKs[3] = {1, 2, 4};
    for (int di = 0; di < 3; ++di) {
        int K = detKs[di];
        int ki = 0;
        for (int q = 0; q < 4; ++q) if (Ks[q] == K) ki = q;
        for (int exp_bits = 1; exp_bits >= 0; --exp_bits) {
            long det, ss, sr, su, rd, mk;
            detection_trials(N, T, K, trials, exp_bits, A0, clean, src, lam, tolK[ki],
                             phi, lo, hi, eps, &det, &ss, &sr, &su, &rd, &mk);
            printf("DETECT3D,%d,%d,%d,%s,%d,%ld,%ld,%ld,%ld,%ld,%ld\n",
                   N, T, K, exp_bits ? "exp" : "mant", trials,
                   det, ss, sr, su, rd, mk);
        }
    }

    free_modes(phi);
    free(A0); free(A); free(B); free(Ab); free(clean);
    return 0;
}
