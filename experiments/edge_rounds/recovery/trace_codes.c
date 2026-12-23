// Reuse the established FI callback. Record each word immediately before
// the optional fault, when its final version is written (or at entry).
#define memory_event original_event
#define start_trace original_start
#include "../../edge_guard/trace.c"
#undef memory_event
#undef start_trace

static const int *positions;
static uint64_t code;

static inline uint64_t contribution(uint64_t x, uint64_t i) {
    uint64_t result=__builtin_parityll(x)?((i<<7)|64):0;
    result^=__builtin_parityll(x&UINT64_C(0xaaaaaaaaaaaaaaaa));
    result^=__builtin_parityll(x&UINT64_C(0xcccccccccccccccc))<<1;
    result^=__builtin_parityll(x&UINT64_C(0xf0f0f0f0f0f0f0f0))<<2;
    result^=__builtin_parityll(x&UINT64_C(0xff00ff00ff00ff00))<<3;
    result^=__builtin_parityll(x&UINT64_C(0xffff0000ffff0000))<<4;
    result^=__builtin_parityll(x&UINT64_C(0xffffffff00000000))<<5;
    return result;
}

void start_trace(capture handler,int index,int bit,const int *codes) {
    positions=NULL;
    original_start(handler,index,bit,codes);
}

void record(int *ordinals,int *at_entry,double *values,int n) {
    positions=ordinals;
    code=0;
    for (int i=0;i<n;i++) if (at_entry[i]) {
        uint64_t u;
        memcpy(&u,values+i,8);
        code^=contribution(u,i);
    }
}

void memory_event(int op,double *p,double value) {
    if (op==4 && positions && positions[current+1]) {
        uint64_t u;
        memcpy(&u,p,8);
        code^=contribution(u,positions[current+1]-1);
    }
    original_event(op,p,value);
}

// No access to clean values, site IDs, number of elapsed events or FI masks.
int correct(double *p,int n) {
    uint64_t diff=code;
    for (int i=0;i<n;i++) {
        uint64_t u;
        memcpy(&u,p+i,8);
        diff^=contribution(u,i);
    }
    if (!diff) return -1;
    if (!(diff&64) || diff>>7>=(unsigned)n) return -2;
    int index=(int)(diff>>7);
    uint64_t u;
    memcpy(&u,p+index,8);
    u^=UINT64_C(1)<<(diff&63);
    memcpy(p+index,&u,8);
    return index;
}
