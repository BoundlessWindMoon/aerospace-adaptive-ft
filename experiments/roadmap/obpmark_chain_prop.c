// obpmark_chain_prop.c — 真实 ESA OBPMark v0.3 星载遥感两阶段流水线
// (Stage 1: bench_obpmark_image_prep [偏置校正 + 坏像元替换]
//  -> Stage 2: bench_obpmark_image_proc [辐射擦洗 f_scrub + 增益 + 2x2 合并 + 多帧累加])
// 实测 Stage 1 故障经 Stage 2 辐射擦洗与合并后的掩没率 vs Stage 2 内部故障直达输出的存活率。
#include "benchmarks.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>

static uint64_t g_rng = 0x71e2d3c4b5a69788ULL;
static uint64_t xr(void) {
    g_rng ^= g_rng << 13;
    g_rng ^= g_rng >> 7;
    g_rng ^= g_rng << 17;
    return g_rng;
}

static int any_diff_u16(const uint16_t *a, const uint16_t *b, size_t n) {
    return memcmp(a, b, n * sizeof(uint16_t)) != 0;
}
static int any_diff_u32(const uint32_t *a, const uint32_t *b, size_t n, double *rel_l2) {
    double num = 0.0, den = 0.0;
    int diff = 0;
    for (size_t i = 0; i < n; ++i) {
        if (a[i] != b[i]) diff = 1;
        double d = (double)a[i] - (double)b[i];
        num += d * d;
        den += (double)b[i] * (double)b[i];
    }
    *rel_l2 = sqrt(num / (den + 1e-30));
    return diff;
}

int main(void) {
    const int W = 48, H = 48, NF = 5, FI_FRAME = 2;
    const size_t npx = (size_t)W * H;
    const size_t nbin = (size_t)(W / 2) * (H / 2);
    const int trials = 1000;

    uint16_t *raw0 = calloc(npx, sizeof(uint16_t));
    uint16_t *offsets = calloc(npx, sizeof(uint16_t));
    uint8_t  *bad_px = calloc(npx, sizeof(uint8_t));
    uint16_t *all_frames0 = calloc(npx * NF, sizeof(uint16_t));
    uint16_t *gains = calloc(npx, sizeof(uint16_t));

    for (size_t i = 0; i < npx; ++i) {
        raw0[i] = (uint16_t)(1200 + (i * 17) % 400);
        offsets[i] = (uint16_t)(100 + (i % 20));
        bad_px[i] = (i % 197 == 0) ? 1 : 0;
        gains[i] = (uint16_t)(256 + (i % 32)); // ~1.0x in Q8.8
    }
    // Prepare clean reference stack of NF frames
    for (int f = 0; f < NF; ++f) {
        uint16_t *fr = all_frames0 + (size_t)f * npx;
        for (size_t i = 0; i < npx; ++i) fr[i] = (uint16_t)(raw0[i] + f * 2);
        bench_obpmark_image_prep(W, H, fr, offsets, bad_px);
    }

    uint16_t *prep_gold = malloc(npx * sizeof(uint16_t));
    memcpy(prep_gold, all_frames0 + (size_t)FI_FRAME * npx, npx * sizeof(uint16_t));

    uint16_t *work_frame = malloc(npx * sizeof(uint16_t));
    uint16_t *work_all = malloc(npx * NF * sizeof(uint16_t));
    uint32_t *bin_buf = calloc(nbin, sizeof(uint32_t));
    uint32_t *out_gold = calloc(nbin, sizeof(uint32_t));
    uint32_t *out_test = calloc(nbin, sizeof(uint32_t));

    // Golden full pipeline output for interior frame FI_FRAME (f_scrub requires 1 <= frame_i <= NF-2)
    memset(out_gold, 0, nbin * sizeof(uint32_t));
    memcpy(work_frame, all_frames0 + (size_t)FI_FRAME * npx, npx * sizeof(uint16_t));
    memcpy(work_all, all_frames0, npx * NF * sizeof(uint16_t));
    memset(bin_buf, 0, nbin * sizeof(uint32_t));
    bench_obpmark_image_proc(W, H, NF, FI_FRAME, work_frame, work_all, gains, bin_buf, out_gold);

    // Mode 1: Fault in Stage 1 output (prep -> proc, passes through f_scrub + f_2x2_bin + f_coadd)
    long s1_local_bit = 0, s1_e2e_bit = 0, s1_e2e_1pct = 0;
    for (int t = 0; t < trials; ++t) {
        memset(out_test, 0, nbin * sizeof(uint32_t));
        memcpy(work_all, all_frames0, npx * NF * sizeof(uint16_t));
        size_t idx = xr() % npx;
        int bit = (int)(xr() % 16u);
        work_all[(size_t)FI_FRAME * npx + idx] ^= (uint16_t)(1u << bit);
        memcpy(work_frame, work_all + (size_t)FI_FRAME * npx, npx * sizeof(uint16_t));
        if (any_diff_u16(work_frame, prep_gold, npx))
            s1_local_bit++;

        memset(bin_buf, 0, nbin * sizeof(uint32_t));
        bench_obpmark_image_proc(W, H, NF, FI_FRAME, work_frame, work_all, gains, bin_buf, out_test);
        double rl2 = 0.0;
        if (any_diff_u32(out_test, out_gold, nbin, &rl2)) s1_e2e_bit++;
        if (rl2 > 0.01) s1_e2e_1pct++;
    }

    // Mode 2: Fault after f_scrub inside Stage 2 (corrupting binned_frame before coadd)
    long s2_local_bit = 0, s2_e2e_bit = 0, s2_e2e_1pct = 0;
    for (int t = 0; t < trials; ++t) {
        memset(out_test, 0, nbin * sizeof(uint32_t));
        memcpy(work_frame, all_frames0 + (size_t)FI_FRAME * npx, npx * sizeof(uint16_t));
        memcpy(work_all, all_frames0, npx * NF * sizeof(uint16_t));
        memset(bin_buf, 0, nbin * sizeof(uint32_t));
        bench_obpmark_image_proc(W, H, NF, FI_FRAME, work_frame, work_all, gains, bin_buf, out_test);
        size_t idx = xr() % nbin;
        int bit = (int)(xr() % 16u);
        uint32_t delta = (bin_buf[idx] ^ (1u << bit)) - bin_buf[idx];
        out_test[idx] += delta;
        s2_local_bit++;
        double rl2 = 0.0;
        if (any_diff_u32(out_test, out_gold, nbin, &rl2)) s2_e2e_bit++;
        if (rl2 > 0.01) s2_e2e_1pct++;
    }

    printf("stage,trials,local_corrupt,e2e_bit_sdc,e2e_qor_1pct_sdc,scrub_mask_pct\n");
    printf("Stage1_Prep_Before_Scrub,%d,%ld,%ld,%ld,%.2f\n",
           trials, s1_local_bit, s1_e2e_bit, s1_e2e_1pct,
           100.0 * (double)(s1_local_bit - s1_e2e_bit) / (double)s1_local_bit);
    printf("Stage2_PostScrub_BinCoadd,%d,%ld,%ld,%ld,%.2f\n",
           trials, s2_local_bit, s2_e2e_bit, s2_e2e_1pct,
           100.0 * (double)(s2_local_bit - s2_e2e_bit) / (double)s2_local_bit);
    return 0;
}
