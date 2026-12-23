// The prefix is copied verbatim from experiments/closed_loop/driver.c through
// disagree(). Only the task and the chosen action are specialized at build time.
#include "driver.h"

extern void observe(int phase, const double *out);

void initialize(double *x, double *w, double *fc, int width, double a, double b, double tau) {
    data=x; cw=w; fw=fc; n=width;
    words=KIND==CNN ? 10 : n*n;
    parameters(a,b,tau);
    atft_abft_set(1,0);
    atft_dmr_take_flag();
    if (KIND==CNN) prepare_class_bound(&bound,fw,1);
}

// The same execute(), disagreement test and clean replay as batch(). No oracle
// is reachable here. Force requests an otherwise clean recovery for a separate
// conditional experiment. Return bits represent alarm, extra pass, third run.
int work(int sample, int force) {
    int alarm = execute(ACTION, sample, NULL);
    int retry = alarm || force;
    int third = 0;
    observe(1, y);
    if (ACTION == REPEAT || (ACTION == LEGACY && retry)) {
        memcpy(first, y, words*sizeof(double));
        execute(NATIVE, sample, NULL);
        if (disagree(first) || force) {
            alarm=1;
            observe(2, y);
            execute(NATIVE, sample, NULL);
            third=1;
        }
    } else if (ACTION != NATIVE && retry) {
        execute(NATIVE, sample, NULL);
    }
    if (ACTION == LEGACY) atft_abft_relu_finish(third);
    return !!alarm | ((ACTION==REPEAT || (ACTION!=NATIVE && retry)) << 1) | (third << 2);
}

const double *delivery(void) { return y; }

