// margin_flip.c — 决策边界的 margin–flip 曲线。
//
// 问题：给定 clean top-2 margin m 和一个相对扰动 eps（||dz||/||z||），
// argmax 翻转概率是多少？随机高斯扰动下有闭式：
//   sigma = eps*||z||/sqrt(N)
//   P(flip) = Phi(-m/(sqrt(2)*sigma)) = 0.5*erfc(m/(2*sigma))
// 同时测真实 bit-flip 模型：翻一个随机元素的 exponent/mantissa 位，
// 区分“top-2 互换”与“新最大值”两种翻转机制。
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <stdint.h>

static uint64_t g_state = 0x452821e638d01377ULL;
static uint64_t xr(void) {
    g_state ^= g_state << 13;
    g_state ^= g_state >> 7;
    g_state ^= g_state << 17;
    return g_state;
}
static double urand(void) {
    return (double)(xr() >> 11) * (1.0 / 9007199254740992.0);
}
static double gauss(void) {
    double u1 = urand(), u2 = urand();
    if (u1 < 1e-300) u1 = 1e-300;
    return sqrt(-2.0 * log(u1)) * cos(2.0 * M_PI * u2);
}

int main(int argc, char **argv) {
    int N = argc > 1 ? atoi(argv[1]) : 128;
    int trials = argc > 2 ? atoi(argv[2]) : 20000;
    int bit_trials = argc > 3 ? atoi(argv[3]) : 5000;

    double *z = malloc(N * sizeof(double));
    double *zp = malloc(N * sizeof(double));
    double *g = malloc(N * sizeof(double));

    // base logits in [0,1)
    for (int i = 0; i < N; ++i) z[i] = urand();
    int top1 = 0, top2 = -1;
    for (int i = 1; i < N; ++i) if (z[i] > z[top1]) top1 = i;
    for (int i = 0; i < N; ++i) if (i != top1 && (top2 < 0 || z[i] > z[top2])) top2 = i;
    double base_top2 = z[top2];

    double ms[] = {1e-6, 3e-6, 1e-5, 3e-5, 1e-4, 3e-4, 1e-3, 3e-3, 1e-2, 3e-2, 1e-1};
    double epss[] = {1e-4, 1e-3, 1e-2};
    int nms = sizeof(ms) / sizeof(ms[0]);
    int neps = sizeof(epss) / sizeof(epss[0]);

    printf("MARGIN,N,m,eps,m_over_delta,flip_rate,analytic,newmax_rate\n");
    for (int mi = 0; mi < nms; ++mi) {
        double m = ms[mi];
        z[top1] = base_top2 + m;
        double z2 = 0.0;
        for (int i = 0; i < N; ++i) z2 += z[i] * z[i];
        double zn = sqrt(z2);
        for (int ei = 0; ei < neps; ++ei) {
            double eps = epss[ei];
            double delta_abs = eps * zn;
            double sigma = delta_abs / sqrt((double)N);
            double analytic = 0.5 * erfc(m / (2.0 * sigma));
            long flips = 0, newmax = 0;
            for (int tr = 0; tr < trials; ++tr) {
                double norm = 0.0;
                for (int i = 0; i < N; ++i) { g[i] = gauss(); norm += g[i] * g[i]; }
                norm = sqrt(norm);
                double scale = delta_abs / norm;
                for (int i = 0; i < N; ++i) zp[i] = z[i] + scale * g[i];
                int am = 0;
                for (int i = 1; i < N; ++i) if (zp[i] > zp[am]) am = i;
                if (am != top1) {
                    flips++;
                    if (am != top2) newmax++;
                }
            }
            printf("MARGIN,%d,%.6e,%.6e,%.6e,%.6f,%.6f,%.6f\n",
                   N, m, eps, m / delta_abs, (double)flips / trials,
                   analytic, (double)newmax / trials);
        }
    }

    // real bit-flip model
    printf("BITFLIP,N,m,bit,flip_rate,swap_rate,newmax_rate\n");
    for (int mi = 0; mi < nms; ++mi) {
        double m = ms[mi];
        z[top1] = base_top2 + m;
        for (int exp_bits = 1; exp_bits >= 0; --exp_bits) {
            long flips = 0, swaps = 0, newmax = 0;
            for (int tr = 0; tr < bit_trials; ++tr) {
                for (int i = 0; i < N; ++i) zp[i] = z[i];
                int idx = (int)(xr() % (uint64_t)N);
                int bit = exp_bits ? (52 + (int)(xr() % 11u)) : (int)(xr() % 52u);
                union { double d; uint64_t u; } f;
                f.d = zp[idx];
                f.u ^= (1ULL << bit);
                zp[idx] = f.d;
                int am = 0;
                for (int i = 1; i < N; ++i) if (zp[i] > zp[am]) am = i;
                if (am != top1) {
                    flips++;
                    if (am == top2) swaps++;
                    else newmax++;
                }
            }
            printf("BITFLIP,%d,%.6e,%s,%.6f,%.6f,%.6f\n",
                   N, m, exp_bits ? "exp" : "mant",
                   (double)flips / bit_trials,
                   (double)swaps / bit_trials,
                   (double)newmax / bit_trials);
        }
    }

    free(z); free(zp); free(g);
    return 0;
}
