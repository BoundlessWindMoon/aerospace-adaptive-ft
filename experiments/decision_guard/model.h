#pragma once
#include <cstdint>

constexpr int D = 200, H = 256, K = 16;
struct Model {
    int8_t a[H][D], w[K][H];
    int32_t b[H], v[K], mult;
};
struct Frame {
    int32_t z[H];
    uint8_t h[H];
};

inline int32_t neuron(const Model *m, const int8_t *x, int j) {
    int32_t acc = m->b[j];
    for (int i = 0; i < D; ++i)
        acc += int32_t(x[i]) * m->a[j][i];
    return acc;
}
inline uint8_t quantize(int32_t z, int32_t mult) {
    if (z <= 0) return 0;
    int64_t scaled = (int64_t(z) * mult + (1 << 23)) >> 24;
    return scaled > 255 ? 255 : uint8_t(scaled);
}

extern "C" {
void dg_argmax(int, const int32_t *, int *);
void dg_predict(const Model *, const int8_t *, Frame *, int32_t *, int *);
// Generated from dg_predict by the project's LLVM decision prefix pass.
void __atft_prefix_dg_predict(const Model *, const int8_t *, Frame *, int32_t *, int *);
void dg_activate(const Model *, Frame *);
void dg_head(const Model *, const Frame *, int32_t *);
}
