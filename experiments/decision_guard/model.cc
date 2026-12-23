#include "model.h"

// The prediction kernel has no instrumentation or protection logic. The
// public decision is the lowest winning index. All other arrays are scratch.
extern "C" void dg_activate(const Model *m, Frame *f) {
    for (int j = 0; j < H; ++j)
        f->h[j] = quantize(f->z[j], m->mult);
}

extern "C" void dg_head(const Model *m, const Frame *f, int32_t *y) {
    for (int k = 0; k < K; ++k) {
        int32_t acc = m->v[k];
        for (int j = 0; j < H; ++j)
            acc += int32_t(f->h[j]) * m->w[k][j];
        y[k] = acc;
    }
}

extern "C" void dg_argmax(int n, const int32_t *y, int *result) {
    int best = 0;
    for (int k = 1; k < n; ++k)
        if (y[k] > y[best]) best = k;
    *result = best;
}

extern "C" void dg_compute(const Model *m, const int8_t *x, Frame *f, int32_t *y) {
    for (int j = 0; j < H; ++j)
        f->z[j] = neuron(m, x, j);
    dg_activate(m, f);
    dg_head(m, f, y);
}

extern "C" void dg_predict(const Model *m, const int8_t *x, Frame *f, int32_t *y, int *result) {
    dg_compute(m, x, f, y);
    dg_argmax(K, y, result);
}
