#define _POSIX_C_SOURCE 200809L
#include <time.h>
#include <stdint.h>
#include <immintrin.h>
#include "dims.h"

typedef int (*tile)(double *,const double *,const double *,uint64_t *,int,int,const uint64_t *);
static _Alignas(64) double A[M][K],B[K][N],C[M][N],Y[M][N];
static _Alignas(64) uint64_t mask[8];

static int rand_int(unsigned *x) {
    *x=*x*1664525u+1013904223u;
    return (int)(*x>>28)-8;
}
void init(int seed) {
    unsigned x=seed;
    for(int i=0;i<M;i++)
        for(int k=0;k<K;k++) A[i][k]=seed ? rand_int(&x) : 1;
    for(int k=0;k<K;k++)
        for(int j=0;j<N;j++) B[k][j]=seed ? rand_int(&x) : 1;
    for(int i=0;i<M;i++) for(int j=0;j<N;j++) {
        long s=0;
        for(int k=0;k<K;k++) s+=(long)A[i][k]*(long)B[k][j];
        Y[i][j]=s;
    }
}
enum { UNSAFE, PRIVATE, PAIR_ROWS, PAIR_COLS, SQUARE };

// Same traversal for a given ordering. Signatures are local to one release window.
// 1: different replicas. 2: nonzero signature. 4: silent wrong output.
static inline __attribute__((always_inline))
int group(tile fn,int i,int j,int r,int t,int w,int mode,int column_first,
          int pos,int id,int rem) {
#ifdef INTERVAL
    int banks=mode>=SQUARE ? 1+mode-SQUARE : 0;
    _Alignas(64) uint64_t sig[24];
    for(int l=0;l<banks;l++) _mm512_store_si512(sig+8*l,_mm512_setzero_si512());
#else
    _Alignas(64) uint64_t sig[8]={0};
#endif
    for(int s=0;s<4;s++) {
        int y=i+r*(column_first ? s%2 : s/2);
        int x=j+w*t*(column_first ? s/2 : s%2);
        if(fn(&C[y][x],&A[y][0],&B[0][x],sig,s==pos?id:-1,rem,mask)) return 1;
#ifndef INTERVAL
        if(mode>=PAIR_ROWS && (s==3 || (mode!=SQUARE && s==1))) {
            __m512i q=_mm512_load_si512(sig);
            if(_mm512_test_epi64_mask(q,q)) return 2;
            _mm512_store_si512(sig,_mm512_setzero_si512());
        }
#endif
    }
#ifdef INTERVAL
    for(int l=0;l<banks;l++) {
        __m512i q=_mm512_load_si512(sig+8*l);
        if(_mm512_test_epi64_mask(q,q)) return 2;
    }
#endif
    return 0;
}

int fault(tile fn,int r,int t,int w,int mode,int pos,int id,int rem) {
    for(int l=0;l<8;l++)
        mask[l]=(id<0 || (mode<0 ? 1 : l==0)) ? (UINT64_C(1)<<63) : 0;
    if(mode<0) mode=-mode-1;
    int code=group(fn,0,0,r,t,w,mode,mode==PAIR_ROWS,pos,id,rem);
    if(code) return code;
    for(int i=0;i<2*r;i++) for(int j=0;j<2*t*w;j++)
        if(C[i][j]!=Y[i][j]) return 4;
    return 0;
}
static uint64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW,&t);
    return t.tv_sec*1000000000ull+t.tv_nsec;
}
double timing(tile fn,int r,int t,int w,int mode,int column_first,int n) {
    if((mode==PAIR_ROWS && !column_first)||(mode==PAIR_COLS && column_first)) return -1;
    uint64_t start=now();
    for(int rep=0;rep<n;rep++)
        for(int i=0;i<M;i+=2*r) for(int j=0;j<N;j+=2*w*t)
            if(group(fn,i,j,r,t,w,mode,column_first,-1,-1,0)) return -2;
    uint64_t elapsed=now()-start;
    for(int i=0;i<M;i++) for(int j=0;j<N;j++)
        if(C[i][j]!=Y[i][j]) return -3;
    return (double)elapsed/(n*1000.);
}
