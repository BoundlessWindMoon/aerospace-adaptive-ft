#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <time.h>
#include <immintrin.h>
#include "atft_runtime.h"
#include "dims.h"

typedef int (*kernel)(double *,const double *,const double *);
#if ROW_MAJOR
static _Alignas(64) double A[M][K];
#define E(i,k) A[i][k]
#else
static _Alignas(64) double A[K][M];
#define E(i,k) A[k][i]
#endif
static _Alignas(64) double B[K][N], C[M][N], Y[M][N];
static uint32_t next(uint32_t *x) {
    *x=*x*1664525u+1013904223u;
    return *x;
}
void initialize(unsigned seed) {
    atft_abft_set(1,0);
    for(int k=0;k<K;k++) {
        for(int i=0;i<M;i++) E(i,k)=(int)(next(&seed)>>28)-8;
        for(int j=0;j<N;j++) B[k][j]=(int)(next(&seed)>>28)-8;
    }
    for(int i=0;i<M;i++)
        for(int j=0;j<N;j++){
            long s=0;
            for(int k=0;k<K;k++) s+=(long)E(i,k)*(long)B[k][j];
            Y[i][j]=s;
        }
}
static inline double rowsum(const double *x) {
    __m512d s=_mm512_setzero_pd();
    for(int j=0;j<N;j+=8) s=_mm512_add_pd(s,_mm512_load_pd(x+j));
    return _mm512_reduce_add_pd(s);
}
static __attribute__((noinline)) int verify(void) {
#if ROW_MAJOR
    _Alignas(64) double sums[K];
    for(int k=0;k<K;k++) sums[k]=rowsum(B[k]);
    for(int i=0;i<M;i++) {
        __m512d s=_mm512_setzero_pd();
        for(int k=0;k<K;k+=8)
            s=_mm512_fmadd_pd(_mm512_load_pd(A[i]+k),_mm512_load_pd(sums+k),s);
        if(rowsum(C[i])!=_mm512_reduce_add_pd(s)) return 1;
    }
#else
    _Alignas(64) double ref[M]={0};
    for(int k=0;k<K;k++) {
        double x=rowsum(B[k]);
        for(int i=0;i<M;i++) ref[i]+=A[k][i]*x;
    }
    for(int i=0;i<M;i++)
        if(rowsum(C[i])!=ref[i]) return 1;
#endif
    return 0;
}
static int runtime_verify(void) {
    uint64_t before=g_atft_abft.flagged, n=g_atft_abft.checks;
    atft_abft_check_matrix_const(&C[0][0], &A[0][0], &B[0][0], M,N,K,N,K,N,1.,0.);
    if(g_atft_abft.checks-n!=M) __builtin_trap();
    return g_atft_abft.flagged!=before;
}
static uint64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC_RAW,&t);
    return t.tv_sec*1000000000ull + t.tv_nsec;
}
int check(kernel f,int abft,int changed) {
    int bad=f(&C[0][0],&A[0][0],&B[0][0]);
    if(abft) bad|=abft==1 ? verify() : runtime_verify();
    if(!bad || abft)
        for(int i=0;i<M;i++) for(int j=0;j<N;j++)
            if(C[i][j]!=Y[i][j]+(changed && !i && !j)) return -1;
    return bad;
}
double measure(kernel f,int mode,int count) {
    int bad=0;
    uint64_t t=now();
    for(int i=0;i<count;i++) {
        if(mode!=2 && mode!=4) bad|=f(&C[0][0],&A[0][0],&B[0][0]);
        __asm__ volatile("" ::: "memory");
        if(mode) bad|=mode<=2 ? verify() : runtime_verify();
    }
    return bad ? -1.0 : (double)(now()-t)/count;
}
double probe(void (*f)(int),int n) {
    uint64_t t=now();
    f(n);
    return (double)(now()-t)/(8*n);
}
