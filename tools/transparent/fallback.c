/* Numeric fallback for replayable, address-independent regions. Generated
 * signatures and call adapters live in entry.h. Execution is serial. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include "atft_runtime.h"
#include "entry.h"

enum { DUAL = 0, LOCAL = 1, CHECKED = 2 };
/* The default uses two independent passes. CHECKED adds local telemetry
 * to the first pass, without relaxing the final comparison. */
static _Thread_local int mode = DUAL;
static _Thread_local int status = -1;
struct footprint { uint64_t elements[NARG]; };
#include "shape_cache.h"
static const uint64_t *counts(void) { return shapes[active].data.elements; }
__attribute__((constructor)) static void start(void) { atft_abft_set(1,0); }
int atft_last_status(void) { return status; }
int atft_set_mode(int selected) {
    if (selected!=DUAL && !(HAS_LOCAL && (selected==CHECKED ||
                                          (ALLOW_LOCAL && selected==LOCAL)))) return -1;
    mode=selected;
    return 0;
}
#ifdef TRIAL
static int stage=-1, slot=-1, bit, hits;
static size_t word;
static size_t visited;
void arm(int when,int i,size_t j,int pos) {
    hits=0; visited=0; stage=when; slot=i; word=j; bit=pos;
}
int hit_count(void) { return hits; }
size_t arithmetic_count(void) { return visited; }
double probe_arithmetic(double x) {
    if (visited++==word && stage==2 && bit>=0 && bit<64) {
        uint64_t v;
        memcpy(&v,&x,8);
        v^=UINT64_C(1)<<bit;
        memcpy(&x,&v,8);
        ++hits;
    }
    return x;
}
static void perturb(int now, double **buf) {
    if (stage!=now || slot<0 || slot>=NARG || word>=counts()[slot] || bit<0 || bit>=64) return;
    uint64_t u;
    memcpy(&u,buf[slot]+word,8);
    u^=UINT64_C(1)<<bit;
    memcpy(buf[slot]+word,&u,8);
    ++hits;
}
#else
#define perturb(now,buf) ((void)0)
#endif

/* Cache only the shape, never contents. Data and pointer values are forbidden
 * dependencies of the integer control and address slice at compile time. */
static int measure(int *dims) {
    for (int i=0;i<NARG;++i)
        if (kind[i]==DIM && (dims[i]<1 || dims[i]>MAX_DIM)) return -1;
    if (!lookup_shape(dims)) {
        extent(dims,shapes[active].data.elements);
        shapes[active].valid=1;
    }
    return 0;
}
#ifdef TRIAL
int sizes(int *dims,uint64_t *out) {
    if (measure(dims)) return -1;
    memcpy(out,counts(),sizeof shapes[active].data.elements);
    return 0;
}
#endif
static int execute(int *dims,double *scalar,double **buf) {
    status=-1;
    if (measure(dims)) return -1;
    size_t total=0, bytes[NARG]={0};
    const uint64_t *count=counts();
    for (int i=0;i<NARG;++i) if (kind[i]==READ || kind[i]==WRITE) {
        if (!buf[i] || count[i]>(MAX_BYTES-total)/sizeof(double)) return -1;
        bytes[i]=count[i]*sizeof(double);
        total+=bytes[i];
        uintptr_t a=(uintptr_t)buf[i];
        if (a>UINTPTR_MAX-bytes[i]) return -1;
        for (int j=0;j<i;++j) if (bytes[j]) {
            uintptr_t b=(uintptr_t)buf[j];
            if (a<b+bytes[j] && b<a+bytes[i]) return -1;
        }
    }
    unsigned char *copy=malloc(total ? total : 1);
    if (!copy) return -1;
    double *saved[NARG]={0};
    size_t pos=0;
    for (int i=0;i<NARG;++i) if (kind[i]==READ || kind[i]==WRITE) {
        saved[i]=(double*)(copy+pos);
        memcpy(saved[i],buf[i],bytes[i]);
        pos+=bytes[i];
    }
    uint64_t flags=g_atft_abft.flagged;
    atft_dmr_take_flag();
    perturb(0,buf);
    if (mode==DUAL) replay(dims,scalar,buf);
    else primary(dims,scalar,buf);
    perturb(1,buf);
    int alarm=atft_dmr_take_flag() || flags!=g_atft_abft.flagged;
    for (int i=0;i<NARG;++i) if (kind[i]==READ)
        alarm |= memcmp(buf[i],saved[i],bytes[i])!=0;
    if (alarm || mode!=LOCAL) {
        /* Independent replay reads only pre-fault values, including the old
         * contents of in-place accumulators. Never replay on a dirty buffer. */
        replay(dims,scalar,saved);
        for (int i=0;i<NARG;++i) if (kind[i]==WRITE)
            alarm |= memcmp(buf[i],saved[i],bytes[i])!=0;
        if (alarm)
            for (int i=0;i<NARG;++i) if (kind[i]==WRITE)
                memcpy(buf[i],saved[i],bytes[i]);
    }
    free(copy);
    return alarm;
}
int GUARDED(SIGNATURE, double tolerance) {
    if (!(tolerance>0 && tolerance<=1)) return -1;
    return execute(DIMS,SCALARS,BUFFERS);
}
void exposed(SIGNATURE) __asm__(ORIGINAL);
void exposed(SIGNATURE) {
    status=GUARDED(ARGUMENTS,TOLERANCE);
    if (status<0) abort();
}
