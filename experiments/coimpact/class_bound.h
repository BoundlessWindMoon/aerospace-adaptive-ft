#pragma once
#include "atft_runtime.h"
#include <float.h>
#include <math.h>

// Prepared once per immutable FC model, never reused across weight updates.
typedef struct {
    double peak, columns[CLS_FLAT];
    int projected;
} class_bound_t;

static void prepare_class_bound(class_bound_t *bound, const double *fw, int project) {
    bound->projected = project;
    bound->peak = INFINITY;  // Failed preparation must force a recheck.
    if (!g_atft_abft_enabled) return;
    double peak = 0;
    for (int i = 0; i < CLS_FLAT * CLS_NCLS; ++i) {
        double w = fabs(fw[i]);
        if (!isfinite(w)) return;
        if (w > peak) peak = w;
    }
    if (project) {
        atft_abft_pre_colsum(fw, CLS_NCLS, CLS_FLAT, CLS_FLAT, bound->columns);
        for (int i = 0; i < CLS_FLAT; ++i)
            if (!isfinite(bound->columns[i])) return;
    }
    bound->peak = peak;
}

// One changed pre-activation changes at most one disjoint max-pool
// output, by at most radius. With a projection we also admit a single
// logit change after the readout, mutually exclusive with an upstream
// fault. The independent projection, weights and argmax remain trusted.
static int class_stable(const double *fw, const double *pool, const double *logits,
                        const class_bound_t *bound, double radius) {
    if (!isfinite(radius) || radius < 0) return 0;
    double peak = 0, mass = 0, ref = 0;
    if (bound) {
        peak = bound->peak;
        if (!isfinite(peak)) return 0;
    } else {
        for (int i = 0; i < CLS_FLAT * CLS_NCLS; ++i) {
            double w = fabs(fw[i]);
            if (!isfinite(w)) return 0;
            if (w > peak) peak = w;
        }
    }
    int project = bound && bound->projected;
    for (int i = 0; i < CLS_FLAT; ++i) {
        mass += fabs(pool[i]);
        if (project) ref += bound->columns[i] * pool[i];
    }
    double first = -INFINITY, second = -INFINITY;
    double sum = 0, absolute = 0;
    for (int i = 0; i < CLS_NCLS; ++i) {
        double y = logits[i];
        if (!isfinite(y)) return 0;
        if (project) { sum += y; absolute += fabs(y); }
        if (y > first) { second = first; first = y; }
        else if (y > second) second = y;
    }
    // 2*FLAT*epsilon exceeds gamma_(2*FLAT) with u=epsilon/2.
    // Additional slack for the computed mass, gap and bound. Reject
    // possible overflow even on the unobserved, fault-free path.
    double gamma = (2 * CLS_FLAT + 8) * DBL_EPSILON;
    if (!(peak * (mass + radius) < DBL_MAX / 2)) return 0;
    double err = peak * (radius + gamma * (2 * mass + radius)) + 8 * CLS_FLAT * DBL_MIN;
    double gap = first - second;
    if (!(gap > 2 * err * (1 + gamma))) return 0;
    if (!project) return 1;
    // A single stored score change moves any gap by at most |delta|.
    // Overbound roundoff in sum(y), column sums, FC dots, projected dot
    // and subtraction. Non-finite evidence always takes the old retry path.
    double scale = CLS_NCLS * peak * mass + absolute;
    double slack = 8 * gamma * scale + 8.0 * CLS_FLAT * CLS_NCLS * DBL_MIN * (1 + mass);
    double limit = (fabs(sum - ref) + slack) * (1 + gamma);
    return isfinite(gap) && isfinite(limit) && gap > limit;
}
