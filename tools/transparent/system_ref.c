/* Matched baselines. The driver supplies valid lengths before the clock starts.
 * Only the trial build contains fault hooks. No flags from one arm are reused. */
#include <errno.h>
#include <fenv.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "atft_runtime.h"
#include "driver.h"

typedef void (*routine)(SIGNATURE);
extern void local_body(SIGNATURE);
static routine reference;
static size_t length[NARG], offset[NARG], total;
static int status;

void setup(routine orig, const size_t *bytes) {
    reference = orig;
    atft_abft_set(1,0);
    total = 0;
    for (int i=0;i<NARG;++i) {
        length[i] = bytes[i];
        offset[i] = (total + 15) & ~(size_t)15;
        if (bytes[i]) total = offset[i] + bytes[i];
    }
}
int last_status(void) { return status; }

#ifdef TRIAL
static int site, slot, bit, hits;
static size_t word;
void arm(int event, int arg, size_t index, int b) {
    site=event; slot=arg; word=index; bit=b; hits=0;
}
int hit_count(void) { return hits; }
void fault(void *p, int event) {
    if (site != event) return;
    size_t pos = word * width[slot] + bit/8;
    if (pos >= length[slot] || bit < 0 || bit >= 8*width[slot]) abort();
    ((unsigned char *)p)[pos] ^= 1u << (bit%8);
    ++hits;
}
#endif

#if defined(TRIAL) && WOVEN
extern void raw_body(SIGNATURE);
#define PRIMARY raw_body
#else
#define PRIMARY reference
#endif
#if defined(TRIAL) && !WOVEN
#define INJECT(a,event) fault((a)[slot],event)
#else
#define INJECT(a,event) ((void)0)
#endif

#ifdef TRIAL
void raw(SIGNATURE) {
    void **a = BUFFERS;
    status = 0;
    INJECT(a,0);
    CALL(PRIMARY,a);
    INJECT(a,1);
}
#endif

/* Common recovery envelope. Dual always computes an independent result.
 * Local only replays after an existing AdaptiveFT alarm. */
static inline void protect(SIGNATURE, int local) {
    int saved_errno = errno;
    fenv_t env;
    if (HAS_MATH && fegetenv(&env)) abort();
    void **a = BUFFERS;
    void *saved[NARG] = {0};
    unsigned char *snapshot = malloc(total);
    if (!snapshot) abort();
    for (int i=0;i<NARG;++i) if (width[i]) {
        saved[i]=snapshot+offset[i];
        memcpy(saved[i],a[i],length[i]);
    }
    uint64_t flags = 0, detections = 0;
    if (local) {
        atft_dmr_take_flag();
        flags=g_atft_abft.flagged;
        detections=g_atft_state.detected_faults;
    }
    INJECT(a,0);
    if (local) CALL(local_body,a);
    else CALL(PRIMARY,a);
    INJECT(a,1);
    int alarm = local && (atft_dmr_take_flag() || g_atft_abft.flagged!=flags ||
                          g_atft_state.detected_faults!=detections);
    if (alarm || !local) {
        if (HAS_MATH) {
            if (fesetenv(&env)) abort();
            errno = saved_errno;
        }
        CALL(reference,saved);
        if (!local)
            for (int i=0;i<NARG;++i) if (output[i])
                alarm |= memcmp(a[i],saved[i],length[i]) != 0;
        if (alarm)
            for (int i=0;i<NARG;++i) if (output[i])
                memcpy(a[i],saved[i],length[i]);
    }
    free(snapshot);
    status = alarm;
}
void dual(SIGNATURE) { protect(ARGS,0); }
void local(SIGNATURE) { protect(ARGS,1); }

#ifndef TRIAL
static uint64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW,&t);
    return 1000000000ULL*t.tv_sec + t.tv_nsec;
}
double timer(routine run, void **a, void **init, int n, int reps, int cold) {
    uint64_t elapsed=0;
    for (int j=0;j<reps;++j) {
        if (cold) {
            for (int i=0;i<NARG;++i) if (width[i]) memcpy(a[i],init[i],length[i]);
            INVOKE(run,a,4);
        }
        for (int i=0;i<NARG;++i) if (width[i]) memcpy(a[i],init[i],length[i]);
        uint64_t t=now();
        INVOKE(run,a,n);
        elapsed += now()-t;
    }
    return (double)elapsed/reps;
}
#endif
