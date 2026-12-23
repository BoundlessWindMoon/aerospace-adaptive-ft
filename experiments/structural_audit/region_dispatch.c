// Expose the same guard, recheck and retry path as eval_suite to the timer.
#define main suite_main
#include "../eval_suite.c"
#undef main

void measure_guard(double *in, double *weights, double *out, double *patch, int reps) {
    suite_workspace_t ws = {.cnn_in=in, .cnn_w=weights, .cnn_out=out, .cnn_patch=patch};
    g_abft_relu_guard = 1;
    for (int r = 0; r < reps; ++r) invoke_benchmark(&ws, 39);
}

// Test-only calls in the transformed IR. A single transient targets either
// a GEMM output before checks or a stored logit after the readout checks.
static int trial_layer, trial_index, trial_bit, trial_run;
static int conv_calls, fc_calls, injections;
void test_class_flip(double *data, int layer) {
    int call = layer ? ++fc_calls : ++conv_calls;
    if (layer != trial_layer || call != trial_run) return;
    uint64_t raw;
    memcpy(&raw, data + trial_index, sizeof(raw));
    raw ^= UINT64_C(1) << trial_bit;
    memcpy(data + trial_index, &raw, sizeof(raw));
    injections++;
}

#ifdef ATFT_REGION_ABLATION
// Test-only hooks for paired trials of the same compiled convolution.
// Count valid input loads (padding has no load) and ReLU predicates.
int use_region_alarm, region_alarms, region_visits[2], batch_retries;
enum { VALID_LOADS = (3*CLS_H-2)*(3*CLS_W-2), RELU_TESTS = CLS_COUT*CLS_H*CLS_W };
uint64_t clean_loads[VALID_LOADS], clean_tests[RELU_TESTS];
uint64_t test_primary(uint64_t raw, int stage) {
    int index = region_visits[stage - 2]++;
    if (trial_layer < 0) {
        if (stage == 2 && index < VALID_LOADS) clean_loads[index] = raw;
        if (stage == 3 && index < RELU_TESTS) clean_tests[index] = raw;
    }
    if (stage == trial_layer && index == trial_index) {
        injections++;
        return raw ^ (UINT64_C(1) << trial_bit);
    }
    return raw;
}

void test_region_vote(int ok) {
    region_alarms += !ok;
    if (use_region_alarm) atft_loop_vote_commit(ok);
}
#endif

enum { LOCAL_ONLY = 4, DIRECT_REPEAT = 5 };

// Serial harness only. The caller binds an immutable weight array for a
// measurement block and explicitly clears it before changing the model.
static class_bound_t prepared;
static const double *prepared_fw;
void class_prepare(const double *fw, int project) {
    prepared_fw = fw;
    if (fw) prepare_class_bound(&prepared, fw, project);
}

static int class_task(double *in, double *cw, double *fw, double *logits, int action) {
    double conv[CLS_COUT*CLS_H*CLS_W], pool[CLS_FLAT], patch[CLS_CIN*9*CLS_H*CLS_W], cls;
    suite_workspace_t ws = {.cls_in=in, .cls_cw=cw, .cls_fw=fw, .cls_logits=logits,
        .cls_conv=conv, .cls_pool=pool, .cnn_patch=patch, .cls_cls=&cls};
    if (action == CLS_GUARD && prepared_fw == fw) ws.cls_bound = &prepared;
    if (action == LOCAL_ONLY) {
        ws.cls_lowered = 1;
        // Negative control for the directed margin test.
        atft_abft_relu_begin(conv, CLS_COUT, CLS_H*CLS_W, g_cfg.sdc_rel_err);
        invoke_once(&ws, 42);
        atft_relu_status_t status = atft_abft_relu_end();
        if (atft_dmr_take_flag() || status != ATFT_RELU_SINGLE)
            check_cnn_again(&ws, 42, status == ATFT_RELU_ALARM);
    } else if (action == DIRECT_REPEAT) {
        invoke_with_policy(&ws, 42, CLS_DIRECT);
        check_cnn_again(&ws, 42, 0);
    } else {
        invoke_with_policy(&ws, 42, action);
    }
    return (int)cls;
}

int class_trial(double *in, double *cw, double *fw, double *logits, int action,
                int layer, int index, int bit, int run) {
    trial_layer = layer;
    trial_index = index;
    trial_bit = bit;
    trial_run = run;
    conv_calls = fc_calls = injections = 0;
#ifdef ATFT_REGION_ABLATION
    region_alarms = region_visits[0] = region_visits[1] = 0;
#endif
    int cls = class_task(in, cw, fw, logits, action);
#ifdef ATFT_REGION_ABLATION
    if (region_visits[0] != conv_calls * VALID_LOADS ||
        region_visits[1] != conv_calls * RELU_TESTS) return -1;
    // Only primary input-load and predicate faults disagree with the replica.
    if (region_alarms != ((action == CLS_GUARD || action == LOCAL_ONLY) && layer >= 2)) return -1;
#endif
    if (injections != (layer >= 0) || conv_calls != fc_calls) return -1;
    return 10 * conv_calls + cls;
}

// Compare paired batches with the same instrumented code. Include all
// recovery work but keep injection overhead out of the clean trace timer.
int class_fault_batch(double *tiles, double *cw, double *fw, int *events,
                      int *gold, int n, int action, int enable) {
    double logits[CLS_NCLS];
    int errors = 0;
#ifdef ATFT_REGION_ABLATION
    batch_retries = 0;
#endif
    for (int i = 0; i < n; ++i, events += 4) {
        int k = events[0];
        int out = class_trial(tiles + k*CLS_H*CLS_W, cw, fw, logits, action,
                              enable ? events[1] : -1, events[2], events[3], 1);
        if (out < 0) return -1;
        errors += out % 10 != gold[k];
#ifdef ATFT_REGION_ABLATION
        batch_retries += conv_calls > 1;
#endif
    }
    return errors;
}

// Cross-library function pointers let the timed trace switch between the
// clean native and Pass builds without per-task Python or FI hooks.
typedef int (*class_fn)(double *, double *, double *, double *, int);
class_fn class_entry(void) { return class_task; }

int class_trace(class_fn guarded, double *tiles, double *cw, double *fw,
                int *actions, int *indices, int *gold, int n) {
    double logits[CLS_NCLS];
    for (int i = 0; i < n; ++i) {
        int k = indices[i], action = actions[i];
        class_fn fn = action == CLS_GUARD ? guarded : class_task;
        if (fn(tiles + k*CLS_H*CLS_W, cw, fw, logits, action) != gold[k])
            return i;
    }
    return -1;
}
