// roofline_cache_dram_sweep.c — Controlled Roofline Bottleneck Sweep (L1 -> L2 -> L3 -> DRAM)
// Same compiled dmr_generic vs dmr_base binary; only working-set size N changes.
// Because shadow loads hit the L1 line brought in by primary loads, extra DRAM traffic = 0,
// while FMA work is strictly 2.00x.
// Falsification test:
//   - Compute/L1-bound regime (small N, fits in L1/L2): overhead -> ~1.6x - 1.9x
//   - DRAM-bandwidth-bound regime (large N, >32MB): FMA ports idle on DRAM stalls -> overhead -> ~1.0x - 1.15x
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double now_s(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}
static int cmp_d(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

int main(int argc, char **argv) {
    const char *tag = argc > 1 ? argv[1] : "run";
    int Ns[5] = {64, 128, 512, 1024, 2048};
    int Ts[5] = {40,  40,  16,    8,     4};
    int Rs[5] = {15,  15,   9,    7,     7};

    for (int idx = 0; idx < 5; ++idx) {
        int N = Ns[idx], T = Ts[idx], reps = Rs[idx];
        size_t nn = (size_t)N * (size_t)N;
        double *A = (double *)aligned_alloc(64, nn * sizeof(double));
        double *B = (double *)aligned_alloc(64, nn * sizeof(double));
        for (size_t i = 0; i < nn; ++i) {
            A[i] = (double)(i % 97) * 0.01;
            B[i] = 0.0;
        }
        bench_pb_jacobi2d(2, N, A, B); // warmup
        double ts[15];
        for (int r = 0; r < reps; ++r) {
            double t0 = now_s();
            bench_pb_jacobi2d(T, N, A, B);
            ts[r] = now_s() - t0;
        }
        qsort(ts, (size_t)reps, sizeof(double), cmp_d);
        double ws_kb = (2.0 * (double)nn * 8.0) / 1024.0;
        printf("%s,%d,%d,%.1f,%.3f\n", tag, N, T, ws_kb, ts[reps / 2] * 1e3);
        free(A);
        free(B);
    }
    return 0;
}
