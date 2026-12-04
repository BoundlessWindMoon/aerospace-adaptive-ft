// debug_spectral_3d.c — 定位 heat-3d 谱递推：纯模态特征值 vs 解析值，边界源项。
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

static inline size_t idx3(int i, int j, int k, int N) {
    return ((size_t)i * N + j) * N + k;
}

static double proj1(const double *A, int N) {
    double x = 0.0;
    for (int i = 1; i < N - 1; ++i) {
        double si = sin(M_PI * i / (double)(N - 1));
        for (int j = 1; j < N - 1; ++j) {
            double sij = si * sin(M_PI * j / (double)(N - 1));
            for (int k = 1; k < N - 1; ++k)
                x += sij * sin(M_PI * k / (double)(N - 1)) * A[idx3(i, j, k, N)];
        }
    }
    return x;
}

int main(int argc, char **argv) {
    int N = argc > 1 ? atoi(argv[1]) : 16;
    size_t nn = (size_t)N * N * N;
    double *A = (double *)calloc(nn, sizeof(double));
    double *B = (double *)calloc(nn, sizeof(double));

    // 1) pure mode, zero boundary
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            for (int k = 1; k < N - 1; ++k)
                A[idx3(i, j, k, N)] = sin(M_PI * i / (double)(N - 1))
                                    * sin(M_PI * j / (double)(N - 1))
                                    * sin(M_PI * k / (double)(N - 1));
    double x0 = proj1(A, N);
    double *Aorig = (double *)malloc(nn * sizeof(double));
    memcpy(Aorig, A, nn * sizeof(double));
    double *Aker = (double *)malloc(nn * sizeof(double));
    memcpy(Aker, A, nn * sizeof(double));
    bench_pb_heat3d(1, N, Aker, B);
    double x1 = proj1(Aker, N);
    double te = 0.25 * (1.0 + 3.0 * cos(M_PI / (double)(N - 1)));
    double lam = te * te;
    printf("PURE3D N=%d x0=%.12e x1=%.12e ratio=%.12e analytic=%.12e diff=%.3e\n",
           N, x0, x1, x1 / x0, lam, fabs(x1 / x0 - lam));

    // 1b) manual two half-steps on the original pure mode
    double *C = (double *)calloc(nn, sizeof(double));
    double *D = (double *)calloc(nn, sizeof(double));
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            for (int k = 1; k < N - 1; ++k) {
                double c = 0.125 * (Aorig[idx3(i+1,j,k,N)] - 2.0*Aorig[idx3(i,j,k,N)] + Aorig[idx3(i-1,j,k,N)])
                         + 0.125 * (Aorig[idx3(i,j+1,k,N)] - 2.0*Aorig[idx3(i,j,k,N)] + Aorig[idx3(i,j-1,k,N)])
                         + 0.125 * (Aorig[idx3(i,j,k+1,N)] - 2.0*Aorig[idx3(i,j,k,N)] + Aorig[idx3(i,j,k-1,N)])
                         + Aorig[idx3(i,j,k,N)];
                C[idx3(i,j,k,N)] = c;
            }
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            for (int k = 1; k < N - 1; ++k) {
                double c = 0.125 * (C[idx3(i+1,j,k,N)] - 2.0*C[idx3(i,j,k,N)] + C[idx3(i-1,j,k,N)])
                         + 0.125 * (C[idx3(i,j+1,k,N)] - 2.0*C[idx3(i,j,k,N)] + C[idx3(i,j-1,k,N)])
                         + 0.125 * (C[idx3(i,j,k+1,N)] - 2.0*C[idx3(i,j,k,N)] + C[idx3(i,j,k-1,N)])
                         + C[idx3(i,j,k,N)];
                D[idx3(i,j,k,N)] = c;
            }
    printf("HALF3D N=%d ratio=%.12e analytic_half=%.12e diff=%.3e\n",
           N, proj1(C, N) / x0, te, fabs(proj1(C, N) / x0 - te));
    printf("TWOHALF3D N=%d ratio=%.12e analytic_full=%.12e diff=%.3e\n",
           N, proj1(D, N) / x0, lam, fabs(proj1(D, N) / x0 - lam));
    double maxdiff = 0.0;
    size_t worst = 0;
    for (size_t q = 0; q < nn; ++q) {
        double d = fabs(Aker[q] - D[q]);
        if (d > maxdiff) { maxdiff = d; worst = q; }
    }
    printf("KERNEL_VS_MANUAL N=%d maxdiff=%.3e at=%zu kernel=%.12e manual=%.12e\n",
           N, maxdiff, worst, Aker[worst], D[worst]);
    free(C);
    free(D);
    free(Aorig);
    free(Aker);

    // 2) constant field + boundary-only source
    for (size_t q = 0; q < nn; ++q) A[q] = 0.5;
    memset(B, 0, nn * sizeof(double));
    double y0 = proj1(A, N);
    bench_pb_heat3d(1, N, A, B);
    double y1 = proj1(A, N);

    double *Ab = (double *)malloc(nn * sizeof(double));
    for (size_t q = 0; q < nn; ++q) Ab[q] = 0.5;
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            memset(Ab + idx3(i, j, 1, N), 0, (size_t)(N - 2) * sizeof(double));
    memset(B, 0, nn * sizeof(double));
    bench_pb_heat3d(1, N, Ab, B);
    double src = proj1(Ab, N);
    printf("BOUND3D N=%d y0=%.12e y1=%.12e src=%.12e pred=%.12e diff=%.3e\n",
           N, y0, y1, src, lam * y0 + src, fabs(y1 - (lam * y0 + src)));

    free(A); free(B); free(Ab);
    return 0;
}
