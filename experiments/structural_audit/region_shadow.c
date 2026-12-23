// Only the FI binary calls the two event hooks. The timing binary uses the
// same compiled kernels without any event instrumentation.
#include "atft_runtime.h"
#include "benchmarks.h"
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <time.h>

enum { GEMM, TWO_MM, SYRK, SYR2K };
enum { BEFORE, AFTER, SCALE };
enum { MAX_N = 256, CAPACITY = MAX_N * MAX_N };
static double a[CAPACITY], b[CAPACITY], c[CAPACITY], tmp[CAPACITY];
static double old[CAPACITY], out[CAPACITY], ref[CAPACITY];
static int kernel, n, k, site, pos, target, count, fired;
static uint64_t mask;
static double alpha, beta;

static double flip(double x) {
    uint64_t u;
    memcpy(&u, &x, sizeof u);
    u ^= mask;
    memcpy(&x, &u, sizeof x);
    ++fired;
    return x;
}

void after_pre(double *p) {
    assert(p == out);
    if (site == AFTER) p[pos] = flip(p[pos]);
}

double scale_value(double x) {
    int at = count++;
    return site == SCALE && at == target ? flip(x) : x;
}

static void run_kernel(int op, int n, int k, double alpha, double beta, double *a,
                       double *b, double *c, double *tmp, double *out) {
    switch (op) {
    case GEMM: bench_pb_gemm(n,n,k,alpha,beta,a,b,out); break;
    case TWO_MM: bench_pb_2mm(n,k,k,n,alpha,beta,tmp,a,b,c,out); break;
    case SYRK: bench_pb_syrk(n,k,alpha,beta,out,a); break;
    case SYR2K: bench_pb_syr2k(n,k,alpha,beta,out,a,b); break;
    }
}

static void execute(void) {
    run_kernel(kernel, n, k, alpha, beta, a, b, c, tmp, out);
}

static size_t bytes(void) { return (size_t)n*n*sizeof(double); }
static int nelem(void) { return kernel >= SYRK ? n*(n+1)/2 : n*n; }

static void clean(void) {
    site = -1;
    count = fired = 0;
    memcpy(out, old, bytes());
    uint64_t flags = g_atft_abft.flagged;
    execute();
    assert(!atft_dmr_take_flag() && flags == g_atft_abft.flagged);
    assert(!fired);
}

const double *prepare(int op, int size, int inner, int cancel) {
    assert(op >= GEMM && op <= SYR2K && size > 0 && size <= MAX_N &&
           inner > 0 && inner <= MAX_N);
    kernel = op;
    n = size;
    k = inner;
    // PolyBench init_array with ni=nl=n, nj=n for GEMM and nj=k for 2MM.
    alpha = 1.5;
    beta = 1.2;
    for (int i=0; i<n; ++i) {
        for (int j=0; j<n; ++j) {
            double v = ((i*j+1)%n)/(double)n;
            if (op == TWO_MM) v = (i*(j+2)%k)/(double)k;
            if (op == SYRK) v = ((i*j+2)%k)/(double)k;
            if (op == SYR2K) v = ((i*j+3)%n)/(double)k;
            old[i*n+j] = cancel ? 1 : v;
        }
        for (int j=0; j<k; ++j) {
            double v = op == GEMM ? (i*(j+1)%k)/(double)k : ((i*j+1)%n)/(double)n;
            a[i*k+j] = cancel ? j == 0 : v;
            if (op == SYR2K) b[i*k+j] = cancel ? j == 0 : ((i*j+2)%k)/(double)k;
        }
    }
    for (int i=0; i<k; ++i) {
        for (int j=0; j<n; ++j) {
            if (op == GEMM) b[i*n+j] = cancel ? i == 0 : (i*(j+2)%n)/(double)n;
            c[i*n+j] = cancel ? i == 0 : ((i*(j+3)+1)%n)/(double)n;
        }
        if (op == TWO_MM)
            for (int j=0; j<k; ++j)
                b[i*k+j] = cancel ? i == 0 && j == 0 : (i*(j+1)%k)/(double)k;
    }
    if (cancel) {
        beta = 0.5;
        alpha = (-0.5 + 0x1p-49) / (op == SYR2K ? 2 : 1);
    }
    clean();
    memcpy(ref, out, bytes());
    if (cancel)
        for (int i=0; i<n; ++i)
            for (int j=0; j<(op >= SYRK ? i+1 : n); ++j)
                assert(ref[i*n+j] == 0x1p-49);
    return ref;
}

// One code per event. The driver compares the raw outputs across policies,
// not just the aggregate number of detected events.
void sweep(int where, uint8_t *codes, uint64_t *values) {
    long double norm2 = 0;
    for (int i=0; i<n; ++i)
        for (int j=0; j<(kernel >= SYRK ? i+1 : n); ++j) {
            long double x = ref[i*n+j];
            norm2 += x*x;
        }
    assert(norm2 > 0);
    int event = 0;
    target = 0;
    for (int i=0; i<n; ++i)
        for (int j=0; j<(kernel >= SYRK ? i+1 : n); ++j, ++target) {
            pos = i*n+j;
            for (int bit=0; bit<64; ++bit) {
                site = where;
                mask = UINT64_C(1) << bit;
                fired = count = 0;
                memcpy(out, old, bytes());
                if (where == BEFORE) out[pos] = flip(out[pos]);
                uint64_t flags = g_atft_abft.flagged;
                execute();
                assert(count == nelem() && fired == 1);
                int abft = flags != g_atft_abft.flagged, dmr = atft_dmr_take_flag();
                double x = out[pos];
                memcpy(&values[event], &x, sizeof x);
                int changed = memcmp(&x, &ref[pos], sizeof x) != 0;
                long double diff = (long double)x - ref[pos];
                int severe = !isfinite(x) || diff*diff > 0.0001L*norm2;
                out[pos] = ref[pos];
                assert(!memcmp(out, ref, bytes()));
                codes[event++] = abft | (dmr<<1) | (changed<<2) | (severe<<3);
            }
        }
    assert(event == 64*nelem());
}

// Two executions have identical rounded pre-sums and identical inputs to
// the scale loop. Read the actual saved row sum and copy after the check.
int observe_case(int after, double *observed) {
    prepare(GEMM, 16, 4, 1);
    memcpy(out, old, bytes());
    mask = UINT64_C(1) << 2;
    pos = count = fired = 0;
    site = after ? AFTER : -1;
    if (!after) out[0] = 1.0 + 0x1p-50;
    uint64_t flags = g_atft_abft.flagged;
    execute();
    assert(count == nelem() && fired == after && flags == g_atft_abft.flagged);
    assert(!memcmp(out+1, ref+1, bytes()-sizeof(double)));
    observed[0] = atft_abft_scratch(0,16)[0];
    observed[1] = atft_abft_scratch(1,256)[0];
    observed[2] = out[0];
    return atft_dmr_take_flag();
}

double measure(int iterations) {
    struct timespec t, u;
    uint64_t flags = g_atft_abft.flagged;
    clock_gettime(CLOCK_MONOTONIC, &t);
    for (int r=0; r<iterations; ++r) {
        memcpy(out, old, bytes());
        execute();
        assert(!atft_dmr_take_flag());
    }
    clock_gettime(CLOCK_MONOTONIC, &u);
    assert(!memcmp(out, ref, bytes()) && flags == g_atft_abft.flagged);
    return (1.e6*(u.tv_sec-t.tv_sec) + .001*(u.tv_nsec-t.tv_nsec))/iterations;
}

// Both schedules pass the same buffers to the selected, independently linked
// library. Include restoration, dispatch and alarm consumption in both times.
typedef void (*action)(int,int,int,double,double,double*,double*,double*,double*,double*);
void checked_call(int op, int n, int k, double alpha, double beta,
                  double *a, double *b, double *c, double *tmp, double *out) {
    uint64_t flags = g_atft_abft.flagged;
    run_kernel(op,n,k,alpha,beta,a,b,c,tmp,out);
    assert(!atft_dmr_take_flag() && flags == g_atft_abft.flagged);
}

double play(const uint8_t *plan, int steps, action reload, action snapshot) {
    action menu[] = {reload, snapshot};
    struct timespec t, u;
    clock_gettime(CLOCK_MONOTONIC, &t);
    for (int i=0; i<steps; ++i) {
        memcpy(out, old, bytes());
        menu[plan[i]](kernel,n,k,alpha,beta,a,b,c,tmp,out);
    }
    clock_gettime(CLOCK_MONOTONIC, &u);
    assert(!memcmp(out, ref, bytes()));
    return (1.e6*(u.tv_sec-t.tv_sec) + .001*(u.tv_nsec-t.tv_nsec))/steps;
}
