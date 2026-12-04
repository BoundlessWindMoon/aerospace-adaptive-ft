// chain_stage_times.c — 测 3 核链各阶段在 N=128/T=20 的墙钟占比，供 composition-aware 分配用。
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>

static double now_s(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}

int main(int argc, char **argv) {
    int n = argc > 1 ? atoi(argv[1]) : 128;
    int T = argc > 2 ? atoi(argv[2]) : 20;
    int reps = argc > 3 ? atoi(argv[3]) : 50;
    size_t nn = (size_t)n * n;

    double *A0 = malloc(nn * sizeof(double));
    double *A1 = malloc(nn * sizeof(double));
    double *Btmp = malloc(nn * sizeof(double));
    double *M0 = malloc(nn * sizeof(double));
    double *M = malloc(nn * sizeof(double));
    double *b = malloc(n * sizeof(double));
    double *x = malloc(n * sizeof(double));
    double *y = malloc(n * sizeof(double));
    double *Bx = malloc(nn * sizeof(double));
    double *C = malloc(nn * sizeof(double));

    for (size_t i = 0; i < nn; ++i) A0[i] = (double)((i * 7919u + 104729u) % 1000u) / 1000.0;
    for (int i = 0; i < n; ++i) b[i] = 1.0;

    // clean jacobi
    memcpy(A1, A0, nn * sizeof(double));
    memset(Btmp, 0, nn * sizeof(double));
    bench_pb_jacobi2d(T, n, A1, Btmp);
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j)
            M0[(size_t)i * n + j] = A1[(size_t)i * n + j] + (i == j ? (double)n : 0.0);
    // clean LU
    memcpy(M, M0, nn * sizeof(double));
    bench_pb_ludcmp(n, M, b, x, y);
    for (int k = 0; k < n; ++k)
        for (int j = 0; j < n; ++j)
            Bx[(size_t)k * n + j] = x[k];

    double tj = 0, tl = 0, tg = 0;
    for (int r = 0; r < reps; ++r) {
        memcpy(A1, A0, nn * sizeof(double));
        memset(Btmp, 0, nn * sizeof(double));
        double t0 = now_s();
        bench_pb_jacobi2d(T, n, A1, Btmp);
        tj += now_s() - t0;

        memcpy(M, M0, nn * sizeof(double));
        memcpy(y, b, n * sizeof(double));
        t0 = now_s();
        bench_pb_ludcmp(n, M, b, x, y);
        tl += now_s() - t0;

        memset(C, 0, nn * sizeof(double));
        t0 = now_s();
        bench_pb_gemm(n, n, n, 1.0, 0.0, A1, Bx, C);
        tg += now_s() - t0;
    }
    tj /= reps; tl /= reps; tg /= reps;
    double tot = tj + tl + tg;
    printf("STAGE,n=%d,T=%d,reps=%d,jacobi_ms=%.4f,lu_ms=%.4f,gemm_ms=%.4f,"
           "share_jacobi=%.4f,share_lu=%.4f,share_gemm=%.4f\n",
           n, T, reps, tj * 1e3, tl * 1e3, tg * 1e3, tj / tot, tl / tot, tg / tot);

    free(A0); free(A1); free(Btmp); free(M0); free(M); free(b);
    free(x); free(y); free(Bx); free(C);
    return 0;
}
