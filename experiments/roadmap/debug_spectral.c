// debug_spectral.c — 定位谱不变量递推的偏差：纯模态特征值 vs 解析值，边界源项。
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

static double proj1(const double *A, int N) {
    double x = 0.0;
    for (int i = 1; i < N - 1; ++i) {
        double si = sin(M_PI * (double)i / (double)(N - 1));
        const double *row = A + (size_t)i * (size_t)N;
        for (int j = 1; j < N - 1; ++j)
            x += si * sin(M_PI * (double)j / (double)(N - 1)) * row[j];
    }
    return x;
}

int main(int argc, char **argv) {
    int N = argc > 1 ? atoi(argv[1]) : 16;
    size_t nn = (size_t)N * (size_t)N;
    double *A = (double *)calloc(nn, sizeof(double));
    double *B = (double *)calloc(nn, sizeof(double));

    // 1) pure mode interior, zero boundary
    for (int i = 1; i < N - 1; ++i)
        for (int j = 1; j < N - 1; ++j)
            A[(size_t)i * N + j] = sin(M_PI * i / (double)(N - 1))
                                  * sin(M_PI * j / (double)(N - 1));
    double x0 = proj1(A, N);
    bench_pb_jacobi2d(1, N, A, B);
    double x1 = proj1(A, N);
    double lh = 0.2 * (1.0 + 2.0 * cos(M_PI / (double)(N - 1))
                            + 2.0 * cos(M_PI / (double)(N - 1)));
    double lam = lh * lh;
    printf("PURE_MODE N=%d x0=%.12e x1=%.12e ratio=%.12e analytic=%.12e diff=%.3e\n",
           N, x0, x1, x1 / x0, lam, fabs(x1 / x0 - lam));

    // 2) random interior + random boundary; source from boundary-only
    for (size_t k = 0; k < nn; ++k) A[k] = 0.5;
    for (size_t k = 0; k < nn; ++k) B[k] = 0.0;
    double y0 = proj1(A, N);
    bench_pb_jacobi2d(1, N, A, B);
    double y1 = proj1(A, N);

    double *Ab = (double *)malloc(nn * sizeof(double));
    memcpy(Ab, A, nn * sizeof(double)); // A now is y1 state; rebuild boundary-only from a constant field
    for (size_t k = 0; k < nn; ++k) Ab[k] = 0.5;
    for (int i = 1; i < N - 1; ++i)
        memset(Ab + (size_t)i * N + 1, 0, (size_t)(N - 2) * sizeof(double));
    memset(B, 0, nn * sizeof(double));
    bench_pb_jacobi2d(1, N, Ab, B);
    double src = proj1(Ab, N);
    printf("BOUNDARY N=%d y0=%.12e y1=%.12e src=%.12e pred=%.12e diff=%.3e\n",
           N, y0, y1, src, lam * y0 + src, fabs(y1 - (lam * y0 + src)));

    // 3) multi-step closure test: constant field, T=20
    int T = 20;
    double *C = (double *)malloc(nn * sizeof(double));
    for (size_t k = 0; k < nn; ++k) C[k] = 0.5;
    double z0 = proj1(C, N);
    memset(B, 0, nn * sizeof(double));
    bench_pb_jacobi2d(T, N, C, B);
    double zT = proj1(C, N);
    double lamT = pow(lam, T);
    double predT = lamT * z0 + src * (1.0 - lamT) / (1.0 - lam);
    printf("MULTI N=%d T=%d z0=%.12e zT=%.12e predT=%.12e diff=%.3e\n",
           N, T, z0, zT, predT, fabs(zT - predT));

    free(C);
    free(A); free(B); free(Ab);
    return 0;
}
