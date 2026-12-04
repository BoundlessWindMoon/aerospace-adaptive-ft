// pass_abft_scaling.c — 直接链接经 AdaptiveFTPass (-atft-abft-insert -atft-abft-ext)
// 编译插桩后的 benchmarks IR，采用预热稳频 + 同轮交替配对计时 + 每次调用独立干净输入，
// 精确测量全部 6 类自动合成不变量随问题规模 N 增大的真实开销渐近收敛曲线。
#include "atft_runtime.h"
#include "benchmarks.h"
#include <math.h>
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

typedef struct {
    double *A0;
    double *B0;
    double *A;
    double *B;
    double *C;
    double *v1;
    double *v2;
    double *v3;
} work_bufs_t;

typedef void (*prep_fn_t)(int N, work_bufs_t *w);
typedef void (*kern_fn_t)(int N, work_bufs_t *w);

static void prep_2d(int N, work_bufs_t *w) {
    size_t bytes = (size_t)N * (size_t)N * sizeof(double);
    memcpy(w->A, w->A0, bytes);
    memcpy(w->B, w->B0, bytes);
    memcpy(w->C, w->B0, bytes);
}

static void prep_spd(int N, work_bufs_t *w) {
    for (int i = 0; i < N; ++i) {
        double *row = w->A + (size_t)i * (size_t)N;
        for (int j = 0; j < N; ++j) {
            int d = (i > j) ? (i - j) : (j - i);
            row[j] = (i == j) ? ((double)N + 4.0) : (0.25 / (double)(1 + d));
        }
        w->v1[i] = 1.0 + 0.01 * (double)(i % 31);
        w->v2[i] = 0.0;
        w->v3[i] = 0.0;
    }
}

static void prep_doitgen(int N, work_bufs_t *w) {
    int n3 = N / 4;
    if (n3 < 16) n3 = 16;
    size_t bytes = (size_t)n3 * (size_t)n3 * (size_t)n3 * sizeof(double);
    memcpy(w->A, w->A0, bytes);
}

static void prep_1d(int N, work_bufs_t *w) {
    size_t n1 = (size_t)N * 16ULL;
    memcpy(w->A, w->A0, n1 * sizeof(double));
    memcpy(w->B, w->B0, n1 * sizeof(double));
}

static void prep_3d(int N, work_bufs_t *w) {
    size_t nn = (size_t)N * (size_t)N * (size_t)N;
    memcpy(w->A, w->A0, nn * sizeof(double));
    memcpy(w->B, w->B0, nn * sizeof(double));
}

static void run_gemm(int N, work_bufs_t *w) {
    bench_pb_gemm(N, N, N, 1.5, 1.2, w->A0, w->B0, w->C);
}
static void run_syrk(int N, work_bufs_t *w) {
    bench_pb_syrk(N, N, 1.5, 1.2, w->C, w->A0);
}
static void run_syr2k(int N, work_bufs_t *w) {
    bench_pb_syr2k(N, N, 1.5, 1.2, w->C, w->A0, w->B0);
}
static void run_trmm(int N, work_bufs_t *w) {
    bench_pb_trmm(N, N, 1.5, w->A0, w->B);
}
static void run_doitgen(int N, work_bufs_t *w) {
    int n3 = N / 4;
    if (n3 < 16) n3 = 16;
    bench_pb_doitgen(n3, n3, n3, w->A, w->B0, w->C);
}
static void run_conv_gemm(int N, work_bufs_t *w) {
    int h = 16, wd = N / 16;
    if (wd < 4) wd = 4;
    static double patch[16 * 9 * 4096];
    bench_cnn_conv_gemm(16, N / 2, h, wd, w->A0, w->B0, w->C, patch);
}
static void run_lu(int N, work_bufs_t *w) {
    bench_pb_lu(N, w->A);
}
static void run_cholesky(int N, work_bufs_t *w) {
    bench_pb_cholesky(N, w->A);
}
static void run_ludcmp(int N, work_bufs_t *w) {
    bench_pb_ludcmp(N, w->A, w->v1, w->v2, w->v3);
}
static void run_jacobi2d(int N, work_bufs_t *w) {
    bench_pb_jacobi2d(40, N, w->A, w->B);
}
static void run_jacobi1d(int N, work_bufs_t *w) {
    bench_pb_jacobi1d(80, N * 16, w->A, w->B);
}
static void run_heat3d(int N, work_bufs_t *w) {
    bench_pb_heat3d(20, N, w->A, w->B);
}

static double measure_batch(prep_fn_t prep, kern_fn_t fn, int N,
                            work_bufs_t *w, int batch) {
    double acc = 0.0;
    for (int b = 0; b < batch; ++b) {
        if (prep) prep(N, w);
        double t0 = now_s();
        fn(N, w);
        acc += (now_s() - t0);
    }
    return acc / (double)batch;
}

int main(void) {
    size_t max_elems = 4ULL * 1024ULL * 1024ULL;
    work_bufs_t wb;
    wb.A0 = (double *)calloc(max_elems, sizeof(double));
    wb.B0 = (double *)calloc(max_elems, sizeof(double));
    wb.A  = (double *)calloc(max_elems, sizeof(double));
    wb.B  = (double *)calloc(max_elems, sizeof(double));
    wb.C  = (double *)calloc(max_elems, sizeof(double));
    wb.v1 = (double *)calloc(8192, sizeof(double));
    wb.v2 = (double *)calloc(8192, sizeof(double));
    wb.v3 = (double *)calloc(8192, sizeof(double));

    for (size_t i = 0; i < max_elems; ++i) {
        wb.A0[i] = 0.2 + (double)(i % 97) * 0.01;
        wb.B0[i] = 0.3 + (double)(i % 89) * 0.01;
    }

    // 稳频预热 200ms，消除首次离开空闲态的睿频爬升漂移
    volatile double sink = 1.0;
    double w_end = now_s() + 0.20;
    while (now_s() < w_end) {
        for (int k = 0; k < 50000; ++k) sink = sink * 1.0000001 + 0.0001;
    }
    if (sink < 0.0) fprintf(stderr, "%f\n", sink);

    struct {
        const char *name;
        prep_fn_t prep;
        kern_fn_t fn;
        int Ns[4];
    } cases[] = {
        {"pb_gemm",       prep_2d,      run_gemm,      {64, 128, 256, 512}},
        {"pb_syrk",       prep_2d,      run_syrk,      {64, 128, 256, 512}},
        {"pb_syr2k",      prep_2d,      run_syr2k,     {64, 128, 256, 512}},
        {"pb_trmm",       prep_2d,      run_trmm,      {64, 128, 256, 512}},
        {"pb_doitgen",    prep_doitgen, run_doitgen,   {64, 128, 256, 512}},
        {"cnn_conv_gemm", NULL,         run_conv_gemm, {64, 128, 256, 512}},
        {"pb_lu",         prep_spd,     run_lu,        {64, 128, 256, 512}},
        {"pb_cholesky",   prep_spd,     run_cholesky,  {64, 128, 256, 512}},
        {"pb_ludcmp",     prep_spd,     run_ludcmp,    {64, 128, 256, 512}},
        {"pb_jacobi1d",   prep_1d,      run_jacobi1d,  {64, 128, 256, 512}},
        {"pb_jacobi2d",   prep_2d,      run_jacobi2d,  {64, 128, 256, 512}},
        {"pb_heat3d",     prep_3d,      run_heat3d,    {24, 32,  64,  96}},
    };
    int ncases = (int)(sizeof(cases) / sizeof(cases[0]));

    printf("benchmark,N,off_us,detect_us,repair_ready_us,detect_ov_x,repair_ov_x\n");
    for (int ci = 0; ci < ncases; ++ci) {
        for (int ni = 0; ni < 4; ++ni) {
            int N = cases[ci].Ns[ni];
            prep_fn_t prep = cases[ci].prep;
            kern_fn_t fn = cases[ci].fn;

            // 先试跑一次定出自适应批大小，保证每轮单模式有效计时 >= 12ms
            unsetenv("ATFT_ABFT_NOCOPY");
            atft_abft_set(0, 0);
            double probe = measure_batch(prep, fn, N, &wb, 1);
            int batch = 1;
            if (probe > 0.0 && probe < 0.012) {
                batch = (int)(0.012 / probe) + 1;
                if (batch > 80) batch = 80;
            }

            // 预热三种模式（填充正弦表与探针缓存）
            setenv("ATFT_ABFT_NOCOPY", "1", 1);
            atft_abft_set(1, 0);
            (void)measure_batch(prep, fn, N, &wb, 1);
            unsetenv("ATFT_ABFT_NOCOPY");
            atft_abft_set(1, 1);
            (void)measure_batch(prep, fn, N, &wb, 1);

            const int ROUNDS = 9;
            double off_s[9], det_s[9], rep_s[9];
            double det_r[9], rep_r[9];
            for (int r = 0; r < ROUNDS; ++r) {
                unsetenv("ATFT_ABFT_NOCOPY");
                atft_abft_set(0, 0);
                off_s[r] = measure_batch(prep, fn, N, &wb, batch);

                setenv("ATFT_ABFT_NOCOPY", "1", 1);
                atft_abft_set(1, 0);
                det_s[r] = measure_batch(prep, fn, N, &wb, batch);

                unsetenv("ATFT_ABFT_NOCOPY");
                atft_abft_set(1, 1);
                rep_s[r] = measure_batch(prep, fn, N, &wb, batch);

                det_r[r] = det_s[r] / off_s[r];
                rep_r[r] = rep_s[r] / off_s[r];
            }
            qsort(off_s, ROUNDS, sizeof(double), cmp_d);
            qsort(det_s, ROUNDS, sizeof(double), cmp_d);
            qsort(rep_s, ROUNDS, sizeof(double), cmp_d);
            qsort(det_r, ROUNDS, sizeof(double), cmp_d);
            qsort(rep_r, ROUNDS, sizeof(double), cmp_d);

            printf("%s,%d,%.2f,%.2f,%.2f,%.3f,%.3f\n",
                   cases[ci].name, N,
                   off_s[ROUNDS / 2] * 1e6,
                   det_s[ROUNDS / 2] * 1e6,
                   rep_s[ROUNDS / 2] * 1e6,
                   det_r[ROUNDS / 2],
                   rep_r[ROUNDS / 2]);
            fflush(stdout);
        }
    }

    free(wb.A0); free(wb.B0); free(wb.A); free(wb.B); free(wb.C);
    free(wb.v1); free(wb.v2); free(wb.v3);
    return 0;
}
