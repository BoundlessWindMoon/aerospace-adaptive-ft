/* Disjoint, typed array prefixes. The trusted execution uses copies of all
 * arguments, including the initial state of output accumulators. Only observed
 * writes are delivered. Input-only storage is never written by the guard. */
#include <errno.h>
#include <fenv.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "entry.h"

static _Thread_local int status = -1, invalid;
struct footprint { uint64_t bytes[NSLOT], capacity[NSLOT]; };
#include "shape_cache.h"
static _Thread_local void *space[NSLOT];

int atft_last_status(void) { return status; }
int atft_set_mode(int mode) { return mode ? -1 : 0; }
void *atft_workspace(unsigned i) { return space[i]; }
void atft_capacity(unsigned i, uint64_t n) { shapes[active].data.capacity[i] = n; }
void atft_touch(unsigned i, uint64_t count) {
    if (count > MAX_BYTES / width[i]) {
        invalid = 1;
        return;
    }
    shapes[active].data.bytes[i] = count * width[i];
}

static int measure(int *dims) {
    for (int i = 0; i < NARG; ++i)
        if (kind[i] == DIM && (dims[i] < 1 || dims[i] > MAX_DIM)) return -1;
    if (lookup_shape(dims)) return 0;
    invalid = 0;
    extent(dims);
    if (invalid) return -1;
    const struct footprint *p = &shapes[active].data;
    for (int i = NARG; i < NSLOT; ++i)
        if (p->bytes[i] > p->capacity[i] || p->capacity[i] > MAX_BYTES) return -1;
    shapes[active].valid = 1;
    return 0;
}

#ifdef TRIAL
static _Thread_local int stage = -1, bit, slot, hits;
static _Thread_local size_t word;
static _Thread_local void *observed[NARG];
void capture(void **out) { memcpy(observed, out, sizeof observed); }
void arm(int when, int i, size_t j, int pos) {
    stage = when; slot = i; word = j; bit = pos; hits = 0;
}
int hit_count(void) { return hits; }
int sizes(int *dims, uint64_t *out) {
    if (measure(dims)) return -1;
    const uint64_t *bytes = shapes[active].data.bytes;
    for (int i = 0; i < NARG; ++i) out[i] = width[i] ? bytes[i] / width[i] : 0;
    return 0;
}
static void perturb(int now, void **buf) {
    const uint64_t *bytes = shapes[active].data.bytes;
    if (stage != now || slot < 0 || slot >= NARG || !width[slot] ||
        word >= bytes[slot] / width[slot] || bit < 0 || bit >= 8 * width[slot]) return;
    unsigned char *p = buf[slot];
    p[word * width[slot] + bit / 8] ^= 1u << (bit % 8);
    ++hits;
}
#else
#define perturb(now, buf) ((void)0)
#endif

static int execute(int *dims, double *scalar, void **buf) {
    int incoming = errno;
    fenv_t env;
    if (fegetenv(&env) || measure(dims)) return -1;
    const uint64_t *bytes = shapes[active].data.bytes;
    const uint64_t *capacity = shapes[active].data.capacity;
    size_t total = 0, offset[NSLOT];
    for (int i = 0; i < NSLOT; ++i) {
        if (!width[i]) continue;
        size_t n = i < NARG ? bytes[i] : capacity[i];
        size_t pad = (16 - total % 16) % 16;
        if (pad > MAX_BYTES - total || n > MAX_BYTES - total - pad) return -1;
        offset[i] = total + pad;
        total = offset[i] + n;
        if (i >= NARG) continue;
        uintptr_t a = (uintptr_t)buf[i];
        if (!a || a > UINTPTR_MAX - n) return -1;
        for (int j = 0; n && j < i; ++j) if (bytes[j]) {
            uintptr_t b = (uintptr_t)buf[j];
            if (a < b + bytes[j] && b < a + n) return -1;
        }
    }
    unsigned char *copy = malloc(total ? total : 1);
    if (!copy) return -1;
    void *saved[NARG] = {0};
    for (int i = 0; i < NARG; ++i) if (width[i]) {
        saved[i] = copy + offset[i];
        memcpy(saved[i], buf[i], bytes[i]);
    }
    for (int i = NARG; i < NSLOT; ++i) {
        space[i] = copy + offset[i];
        memset(space[i], 0, capacity[i]);
    }
    errno = incoming;
    perturb(0, buf);
    replay(dims, scalar, buf);
    perturb(1, buf);
#ifdef TRIAL
    for (int i = 0; i < NARG; ++i)
        if (observed[i] && bytes[i]) memcpy(observed[i], buf[i], bytes[i]);
#endif
    for (int i = NARG; i < NSLOT; ++i) memset(space[i], 0, capacity[i]);
    /* Discard the primary's libm flags and errno. Expose the trusted run's. */
    if (fesetenv(&env)) { free(copy); return -1; }
    errno = incoming;
    replay(dims, scalar, saved);
    int result_errno = errno;
    int alarm = 0;
    for (int i = 0; i < NARG; ++i) if (bytes[i])
        alarm |= memcmp(buf[i], saved[i], bytes[i]) != 0;
    if (alarm)
        for (int i = 0; i < NARG; ++i) if (kind[i] == WRITE)
            memcpy(buf[i], saved[i], bytes[i]);
    free(copy);
    errno = result_errno;
    return alarm;
}

int GUARDED(SIGNATURE, double tolerance) {
    status = -1;
    if (!(tolerance > 0 && tolerance <= 1)) return -1;
    status = execute(DIMS, SCALARS, BUFFERS);
    return status;
}
void exposed(SIGNATURE) __asm__(ORIGINAL);
void exposed(SIGNATURE) {
    if (GUARDED(ARGUMENTS, TOLERANCE) < 0) abort();
}
