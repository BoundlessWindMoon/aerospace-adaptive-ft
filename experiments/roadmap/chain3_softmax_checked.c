// chain3_softmax_checked.c — 在 softmax 链的第一级（jacobi 输出）加谱型+范围检查，
// 看能否在 A1 故障进入 LU 之前拦住，从而消掉下游决策翻转。
//
// 检查器：
//   - 谱型：3 个 Dirichlet 模态投影，与 clean 投影比较；
//   - 范围：极值原理，A1 落在初始场 [lo,hi] 外即命中。
// 对照：chain3_softmax（无检查）A1 故障决策翻转 7/1000，其中 6 例逐核<1%。
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <time.h>

#define NN 128
#define TSTEPS 20
#define NM 3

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
        for (int j = 0; j < n; ++j)
            s += A[(size_t)i * n + j] * x[j];
        z[i] = s;
    }
}
static int softmax(const double *z, double *p, int n, double *margin) {
    double mx = -INFINITY;
    int am = 0;
    for (int i = 0; i < n; ++i) if (z[i] > mx) { mx = z[i]; am = i; }
    double second = -INFINITY;
    for (int i = 0; i < n; ++i) if (i != am && z[i] > second) second = z[i];
    double sum = 0.0;
    for (int i = 0; i < n; ++i) { p[i] = exp(z[i] - mx); sum += p[i]; }
    for (int i = 0; i < n; ++i) p[i] /= sum;
    *margin = mx - second;
    return am;
}

static void build_modes(int n, double *phi[NM]) {
    static const int KS[3] = {1, 1, 2};
    static const int LS[3] = {1, 2, 1};
    size_t nn = (size_t)n * n;
    for (int m = 0; m < NM; ++m) phi[m] = (double *)calloc(nn, sizeof(double));
    for (int m = 0; m < NM; ++m) {
        double wk = M_PI * (double)KS[m] / (double)(n - 1);
        double wl = M_PI * (double)LS[m] / (double)(n - 1);
        for (int i = 1; i < n - 1; ++i) {
            double si = sin(wk * (double)i);
            for (int j = 1; j < n - 1; ++j)
                phi[m][(size_t)i * n + j] = si * sin(wl * (double)j);
        }
    }
}
static void free_modes(double *phi[NM]) {
    for (int m = 0; m < NM; ++m) free(phi[m]);
}
static void projections(const double *A, int n, double *phi[NM], double x[NM]) {
    for (int m = 0; m < NM; ++m) x[m] = 0.0;
    for (int i = 1; i < n - 1; ++i) {
        const double *row = A + (size_t)i * (size_t)n;
        double a0 = 0.0, a1 = 0.0, a2 = 0.0;
        const double *p0 = phi[0] + (size_t)i * (size_t)n;
        const double *p1 = phi[1] + (size_t)i * (size_t)n;
        const double *p2 = phi[2] + (size_t)i * (size_t)n;
        for (int j = 1; j < n - 1; ++j) {
            double a = row[j];
            a0 += p0[j] * a;
            a1 += p1[j] * a;
            a2 += p2[j] * a;
        }
        x[0] += a0; x[1] += a1; x[2] += a2;
    }
}
static int outside_range(const double *A, int n, double lo, double hi, double eps) {
    for (size_t k = 0; k < (size_t)n * n; ++k)
        if (A[k] < lo - eps || A[k] > hi + eps) return 1;
    return 0;
}

typedef struct {
    long per_sdc, prob_sdc, flips, flip_small, spec_det, range_det, union_det;
    long flips_undet, flip_small_undet, res_det, due, n_finite;
    double sum_per, sum_prob;
} Stat;

static void add_trial(Stat *s, double per, double prob, int flip, int spec, int range,
                      int res_hit, double per_thr, double prob_thr) {
    if (!isfinite(per) || !isfinite(prob)) { s->due++; return; }
    s->n_finite++;
    int p = per > per_thr, pr = prob > prob_thr;
    s->per_sdc += p;
    s->prob_sdc += pr;
    s->flips += flip;
    if (flip && per < per_thr) s->flip_small++;
    s->spec_det += spec;
    s->range_det += range;
    if (spec || range) s->union_det++;
    if (flip && !spec && !range) s->flips_undet++;
    if (flip && per < per_thr && !spec && !range) s->flip_small_undet++;
    s->res_det += res_hit;
    s->sum_per += per;
    s->sum_prob += prob;
}

int main(int argc, char **argv) {
    int n = argc > 1 ? atoi(argv[1]) : NN;
    int tsteps = argc > 2 ? atoi(argv[2]) : TSTEPS;
    int inits = argc > 3 ? atoi(argv[3]) : 10;
    int trials = argc > 4 ? atoi(argv[4]) : 100;
    double per_thr = 1e-2, prob_thr = 1e-2;
    size_t nn = (size_t)n * n;

    double *A1 = malloc(nn * sizeof(double));
    double *A0 = malloc(nn * sizeof(double));
    double *Btmp = malloc(nn * sizeof(double));
    double *M0 = malloc(nn * sizeof(double));
    double *M = malloc(nn * sizeof(double));
    double *b = malloc(n * sizeof(double));
    double *x = malloc(n * sizeof(double));
    double *y = malloc(n * sizeof(double));
    double *z = malloc(n * sizeof(double));
    double *p = malloc(n * sizeof(double));
    double *A1c = malloc(nn * sizeof(double));
    double *xc = malloc(n * sizeof(double));
    double *zc = malloc(n * sizeof(double));
    double *pc = malloc(n * sizeof(double));
    double *phi[NM];
    build_modes(n, phi);

    for (int init = 0; init < inits; ++init) {
        init_field(A1, n);
        memcpy(A0, A1, nn * sizeof(double));
        double lo = 1e300, hi = -1e300;
        for (size_t k = 0; k < nn; ++k) { if (A0[k] < lo) lo = A0[k]; if (A0[k] > hi) hi = A0[k]; }
        double range_eps = (hi - lo) * 1e-9 + 1e-12;

        double tj0 = now_s();
        bench_pb_jacobi2d(tsteps, n, A1, Btmp);
        double tj = now_s() - tj0;
        memcpy(A1c, A1, nn * sizeof(double));
        double X0[NM];
        double tc0 = now_s();
        projections(A1c, n, phi, X0);
        double tc = now_s() - tc0;
        double tol[NM];
        for (int m = 0; m < NM; ++m) tol[m] = 1e-9 * fmax(1.0, fabs(X0[m]));
        printf("CHECK_COST,%d,%.6f,%.6f,%.3f\n", init, tj * 1e3, tc * 1e3, tc / tj);

        make_M(A1c, M0, n);
        for (int i = 0; i < n; ++i) b[i] = 1.0;
        memcpy(M, M0, nn * sizeof(double));
        bench_pb_ludcmp(n, M, b, x, y);
        memcpy(xc, x, n * sizeof(double));
        matvec(A1c, xc, zc, n);
        double margin_c;
        int am_c = softmax(zc, pc, n, &margin_c);
        double res_clean = residual(M0, xc, b, n);
        double res_tol = fmax(10.0 * res_clean, 1e-12);
        printf("CLEAN,%d,%.6e,%d,%.6e,%.6e\n", init, margin_c, am_c, res_clean, res_tol);

        const char *modes[3] = {"A1", "b", "x"};
        for (int mode = 0; mode < 3; ++mode) {
            for (int exp_bits = 1; exp_bits >= 0; --exp_bits) {
                Stat s = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.0, 0.0};
                for (int tr = 0; tr < trials; ++tr) {
                    memcpy(A1, A1c, nn * sizeof(double));
                    make_M(A1c, M0, n);
                    double bb[NN];
                    for (int i = 0; i < n; ++i) bb[i] = 1.0;
                    double per = 0.0;
                    int spec_hit = 0, range_hit = 0;

                    if (mode == 0) {
                        flip(A1, (size_t)(xr() % nn), exp_bits);
                        per = rel_l2(A1, A1c, nn);
                        double Xf[NM];
                        projections(A1, n, phi, Xf);
                        for (int m = 0; m < NM; ++m)
                            if (fabs(Xf[m] - X0[m]) > tol[m]) spec_hit = 1;
                        range_hit = outside_range(A1, n, lo, hi, range_eps);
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
                    double res = residual(M0, x, bb, n);

                    matvec(A1, x, z, n);
                    double margin_f;
                    int am = softmax(z, p, n, &margin_f);
                    double prob = rel_l2(p, pc, n);
                    int flip_flag = (am != am_c);
                    add_trial(&s, per, prob, flip_flag, spec_hit, range_hit,
                              res > res_tol, per_thr, prob_thr);
                }
                double denom = s.n_finite > 0 ? (double)s.n_finite : 1.0;
                printf("CHK,%d,%.6e,%s,%s,%d,per_sdc=%ld,prob_sdc=%ld,flips=%ld,flip_small=%ld,"
                       "spec_det=%ld,range_det=%ld,union_det=%ld,flips_undet=%ld,"
                       "flip_small_undet=%ld,res_det=%ld,due=%ld,n_finite=%ld,"
                       "mean_per=%.3e,mean_prob=%.3e\n",
                       init, margin_c, modes[mode], exp_bits ? "exp" : "mant", trials,
                       s.per_sdc, s.prob_sdc, s.flips, s.flip_small,
                       s.spec_det, s.range_det, s.union_det, s.flips_undet,
                       s.flip_small_undet, s.res_det, s.due, s.n_finite,
                       s.sum_per / denom, s.sum_prob / denom);
            }
        }
    }

    free_modes(phi);
    free(A1); free(A0); free(Btmp); free(M0); free(M); free(b); free(x); free(y);
    free(z); free(p); free(A1c); free(xc); free(zc); free(pc);
    return 0;
}
