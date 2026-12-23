#include "model.h"
#include <algorithm>
#include <cstdlib>
#include <cstring>

enum Policy { Native, Repeat, Layer, Select, Adaptive, Head, Count };
enum Outcome { Pass, HeadRetry, FullRetry, LocalRetry, Vote };
struct Plan {
    Model m;
    int32_t az[D], wy[H];
    int64_t bz, vy;
    int32_t bound[K][K];   // Score loss, including the lower-index tie break.
};

extern "C" Plan *dg_plan(const int8_t *a, const int32_t *b, const int8_t *w,
                         const int32_t *v, int32_t mult) {
    Plan *p = new Plan{};
    memcpy(p->m.a, a, H*D);
    memcpy(p->m.w, w, K*H);
    memcpy(p->m.b, b, H*sizeof(*b));
    memcpy(p->m.v, v, K*sizeof(*v));
    p->m.mult = mult;
    for (int j = 0; j < H; ++j) {
        p->bz += b[j];
        for (int i = 0; i < D; ++i) p->az[i] += a[j*D+i];
    }
    for (int k = 0; k < K; ++k) {
        p->vy += v[k];
        for (int j = 0; j < H; ++j) p->wy[j] += w[k*H+j];
        for (int r = 0; r < K; ++r) {
            int d = 0;
            for (int j = 0; j < H; ++j)
                d = std::max(d, std::abs(w[k*H+j] - w[r*H+j]));
            p->bound[k][r] = 255*d - (k <= r);
        }
    }
    return p;
}

extern "C" void dg_free(Plan *plan) { delete plan; }

// Use 64-bit sums, including the potentially corrupt element. Reference
// operands are bounded independently of bad z or y.
template<int N, class T>
static inline bool matches(const int32_t *row, const T *x, int64_t bias,
                           const int32_t *obs, int n) {
    int64_t sum = 0, ref = bias;
    for (int i = 0; i < n; ++i) sum += int64_t(obs[i]);
    for (int i = 0; i < N; ++i) ref += int64_t(x[i]) * row[i];
    return sum == ref;
}

static inline bool check_layer(const Plan &p, const int8_t *x, const Frame &f) {
    if (!matches<D>(p.az, x, p.bz, f.z, H)) return false;
    int diff = 0;
    for (int j = 0; j < H; ++j)
        diff |= int(f.h[j]) ^ int(quantize(f.z[j], p.m.mult));
    return diff == 0;
}

// A pair is safe if even the largest possible loss in its margin cannot
// change the winning index. This is only reached after validating y.
static inline bool safe(const Plan &p, const int32_t *y, int best) {
    int danger = 0;
    for (int r = 0; r < K; ++r)
        danger |= (y[best] - y[r] <= p.bound[best][r]);
    return !danger;
}

static int suspects(const Plan &p, const Frame &f, const int32_t *y, int best, uint8_t *mark) {
    memset(mark, 0, H);
    for (int r = 0; r < K; ++r) {
        int gap = y[best] - y[r];
        if (gap > p.bound[best][r]) continue;
        // A smaller-index challenger wins a tie. A larger one must lead by one.
        int needed = gap + (best < r);
        for (int j = 0; j < H; ++j) {
            int d = p.m.w[best][j] - p.m.w[r][j];
            int loss = d * (int(f.h[j]) - (d >= 0 ? 0 : 255));
            mark[j] |= uint8_t(loss >= needed);
        }
    }
    int n = 0;
    for (int j = 0; j < H; ++j) n += mark[j];
    return n;
}

struct Stats { int cheap, checked, outcome; };

static inline int replay_head(const Plan &p, Frame &f) {
    int label;
    int32_t y[K];
    dg_head(&p.m, &f, y);
    dg_argmax(K, y, &label);
    return label;
}

// Only the label is released. Unchecked scratch buffers must not escape.
template<Policy mode, bool record>
static int finish(const Plan &p, const int8_t *x, Frame &f, int32_t *y, Stats *s) {
    int best;
    dg_argmax(K, y, &best);
    if constexpr (mode == Native) return best;
    if constexpr (mode == Repeat) {
        int second, third;
        dg_predict(&p.m, x, &f, y, &second);
        if (best == second) return best;
        if constexpr (record) s->outcome = Vote;
        dg_predict(&p.m, x, &f, y, &third);
        return third;
    }
    if (!matches<H>(p.wy, f.h, p.vy, y, K)) {
        if constexpr (record) s->outcome = HeadRetry;
        return replay_head(p, f);
    }
    if constexpr (mode == Head) return best;
    if constexpr (mode != Layer) {
        if (safe(p, y, best)) {
            if constexpr (record) s->cheap = 1;
            return best;
        }
    }
    if constexpr (mode == Select) {
        uint8_t mark[H];
        int n = suspects(p, f, y, best, mark);
        if constexpr (record) s->checked = n;
        for (int j = 0; j < H; ++j) {
            if (!mark[j]) continue;
            auto correct = quantize(neuron(&p.m, x, j), p.m.mult);
            if (correct != f.h[j]) {
                f.h[j] = correct;
                if constexpr (record) s->outcome = LocalRetry;
                return replay_head(p, f);
            }
        }
        return best;
    }
    if (check_layer(p, x, f)) return best;
    if constexpr (record) s->outcome = FullRetry;
    dg_predict(&p.m, x, &f, y, &best);
    return best;
}

// The timer and the injection harness instantiate the same decision logic.
template<Policy mode>
static int apply(const Plan &p, const int8_t *x) {
    Frame f;
    int32_t y[K];
    int label;
    if constexpr (mode == Native || mode == Repeat) {
        dg_predict(&p.m, x, &f, y, &label);
        if constexpr (mode == Repeat) {
            int other;
            dg_predict(&p.m, x, &f, y, &other);
            if (label != other) dg_predict(&p.m, x, &f, y, &label);
        }
        return label;
    }
    __atft_prefix_dg_predict(&p.m, x, &f, y, &label);
    return finish<mode, false>(p, x, f, y, nullptr);
}
using Kernel = int (*)(const Plan&, const int8_t *);
static Kernel const kernels[] = {apply<Native>, apply<Repeat>, apply<Layer>,
                                 apply<Select>, apply<Adaptive>, apply<Head>};
extern "C" void dg_batch(const Plan *p, const int8_t *x, const uint8_t *actions,
                         int n, int reps, uint8_t *out) {
    for (int run = 0; run < reps; ++run)
        for (int i = 0; i < n; ++i)
            out[i] = kernels[actions[i]](*p, x + i*D);
}

using Check = int (*)(const Plan&, const int8_t *, Frame&, int32_t *, Stats *);
static Check const checks[] = {finish<Native,true>, finish<Repeat,true>, finish<Layer,true>,
                               finish<Select,true>, finish<Adaptive,true>, finish<Head,true>};
extern "C" int dg_observe(const Plan *p, const int8_t *x, int32_t *z, uint8_t *h,
                           int32_t *y, uint8_t *mark, int *quick) {
    Frame f;
    int b = -1;
    __atft_prefix_dg_predict(&p->m, x, &f, y, &b);
    if (b != -1) std::abort();
    memcpy(z, f.z, sizeof f.z);
    memcpy(h, f.h, sizeof f.h);
    dg_argmax(K, y, &b);
    *quick = safe(*p, y, b);
    suspects(*p, f, y, b, mark);
    return b;
}

static void flip32(int32_t &x, int bit) {
    uint32_t u;
    memcpy(&u, &x, sizeof(u));
    u ^= uint32_t(1) << bit;
    memcpy(&x, &u, sizeof(u));
}

// First-execution injection. Replay the unchanged deterministic prefix once
// per input, then execute every downstream consumer of the modified value.
extern "C" void dg_audit(const Plan *p, const int8_t *x, int n, int site, int64_t *tot) {
    const int size = site == 2 ? K : H, bits = site == 1 ? 8 : 32;
    for (int row = 0; row < n; ++row, x += D) {
        Frame clean;
        int32_t scores[K];
        int gold;
        dg_predict(&p->m, x, &clean, scores, &gold);
        for (int j = 0; j < size; ++j) for (int bit = 0; bit < bits; ++bit) {
            Frame f = clean;
            int32_t y[K];
            if (site == 0) {
                flip32(f.z[j], bit);
                dg_activate(&p->m, &f);
            }
            if (site == 1) f.h[j] ^= uint8_t(1u << bit);
            if (site != 2) dg_head(&p->m, &f, y);
            else {
                memcpy(y, scores, sizeof y);
                flip32(y[j], bit);
            }
            for (int m = 0; m < Count; ++m) {
                Frame sample = f;
                int32_t obs[K];
                memcpy(obs, y, sizeof y);
                Stats s{};
                int value = checks[m](*p, x, sample, obs, &s);
                int64_t *v = tot + 8*m;
                v[0]++;
                v[1] += value != gold;
                v[2] += s.cheap;
                v[3] += s.checked;
                if (s.outcome != Pass) v[3+s.outcome]++;
            }
        }
    }
}
