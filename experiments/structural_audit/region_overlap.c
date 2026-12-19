// Test-only translation unit. Reuse the runtime's private interval tests,
// without recording any labels or timings in the measured CNN binary.
#include "../../runtime/atft_runtime.c"

// Cost of a separate exact planning pass on the existing CNN row state.
// Excludes acquiring the row summaries and any subsequent verification.
static int count_columns(const double *z, const double *s, const double *bound,
                         double energy, double rtol) {
    const int m = 16, n = 256, k = 72;
    const double c = abft_noise_factor(1, n, k);
    const double lower = energy * (1.0 - 1e-6) - DBL_MIN * (double)m * n;
    if (!(lower > DBL_MIN) || !isfinite(lower)) return -1;
    const long double eps = rtol * (1.0L - 1e-12L);
    const long double budget = eps * sqrtl(lower) / (1 + eps);
    unsigned char mask[256] = {0};
    int count = 0;
    for (int i = 0; i < m; ++i) {
        long double pos = relu_limit(bound[i], s[i], c);
        long double neg = relu_limit(bound[i], -s[i], c);
        if (pos <= budget && neg <= budget) continue;
        long double q = pos < neg ? pos : neg;
        int wide = !relu_endpoint_ok(q, q, lower, eps*eps);
        for (int j = 0; j < n; ++j) {
            if (mask[j]) continue;
            if (relu_needs_column(z[i*n+j], -neg, pos, lower, eps*eps, wide)) {
                mask[j] = 1;
                if (++count == n) return n;
            }
        }
    }
    return count;
}

double time_count(const double *z, const double *s, const double *b,
                  double energy, double rtol, int expected, int reps) {
    double start = dl_now_us();
    for (int i = 0; i < reps; ++i) {
        __asm__ volatile("" ::: "memory");
        if (count_columns(z, s, b, energy, rtol) != expected) return -1;
    }
    return (dl_now_us()-start)/reps;
}

// Directly compare both predicates on asymmetric intervals as well.
int check_cell(double z, double a, double b, double lower, double eps) {
    long double q = fmin(a, b), eps2 = (long double)eps*eps;
    int wide = !relu_endpoint_ok(q, q, lower, eps2);
    int need = relu_needs_column(z, -a, b, lower, eps2, wide);
    return need == !relu_interval_ok(z, -a, b, lower, eps2);
}
