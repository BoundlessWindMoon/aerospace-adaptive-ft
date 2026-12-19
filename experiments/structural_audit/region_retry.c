// Use the actual suite dispatcher, including mutable-buffer resets and retry.
#define main suite_main
#include "../eval_suite.c"
#undef main
#include <assert.h>

extern int64_t remaining;  // countdown in region_scale.inject
enum { N = CNN_H * CNN_W, K = CNN_CIN * 9, OUTPUTS = CNN_COUT * N };

static void trial(int power, int inject_run, int expected_runs) {
    static double x[CNN_CIN*N], w[CNN_COUT*K], y[OUTPUTS], patch[K*N];
    suite_workspace_t ws = {.cnn_in=x, .cnn_w=w, .cnn_out=y, .cnn_patch=patch};
    for (int i = 0; i < CNN_CIN*N; ++i) x[i] = 1;
    for (int i = 0; i < CNN_COUT; ++i) {
        w[i*K+4] = ldexp(1., power);
        w[i*K+13] = -w[i*K+4];
        w[i*K+22] = 1;
    }
    int64_t step = inject_run < 0 ? -1 : ((int64_t)inject_run*OUTPUTS+1)*K-1;
    remaining = step;
    uint64_t before = g_atft_state.detected_faults;
    invoke_benchmark(&ws, 39);
    assert(remaining == step - (int64_t)expected_runs * OUTPUTS * K);
    for (int i = 0; i < OUTPUTS; ++i) assert(y[i] == 1.);
    assert((g_atft_state.detected_faults > before) == (inject_run >= 0));
    assert(!g_atft_dmr_hit);
}

int main(void) {
    atft_abft_set(1, 0);
    g_abft_relu_guard = 1;
    trial(0, -1, 1);      // single-entry certificate
    trial(0, 0, 2);       // detected by ABFT
    trial(POWER, -1, 2);  // uncertain clean input, agreement on replay
    trial(POWER, 0, 3);   // first result wrong
    trial(POWER, 1, 3);   // replay itself wrong
    return 0;
}
