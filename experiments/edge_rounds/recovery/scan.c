// Compare two streaming signatures on already materialized contiguous data.
// Same parity primitive and same two passes. Direct uses one word XOR fold,
// then computes the low 7 bits of the syndrome once for the entire array.
#include <stdint.h>
#include <time.h>
static uint64_t stamp(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000000000ULL+t.tv_nsec;
}
static inline int low(uint64_t x) {
    return ((__builtin_parityll(x))<<6)
        ^__builtin_parityll(x&UINT64_C(0xaaaaaaaaaaaaaaaa))
        ^(__builtin_parityll(x&UINT64_C(0xcccccccccccccccc))<<1)
        ^(__builtin_parityll(x&UINT64_C(0xf0f0f0f0f0f0f0f0))<<2)
        ^(__builtin_parityll(x&UINT64_C(0xff00ff00ff00ff00))<<3)
        ^(__builtin_parityll(x&UINT64_C(0xffff0000ffff0000))<<4)
        ^(__builtin_parityll(x&UINT64_C(0xffffffff00000000))<<5);
}
__attribute__((noinline))
uint64_t fold(int mode,int n,const uint64_t *p,const uint8_t *labels) {
    uint64_t signal=0;
    if (mode==0) {
        for (int i=0;i<n;i++)
            signal^=__builtin_parityll(p[i])?labels[i]:0;
        return signal;
    }
    uint64_t x=0;
    for (int i=0;i<n;i++) {
        signal^=__builtin_parityll(p[i])?i:0;
        x^=p[i];
    }
    return (signal<<7)|low(x);
}
static volatile uint64_t sink;
double trials(int mode,int n,const uint64_t *p,const uint8_t *labels) {
    uint64_t start=stamp(),elapsed=0;
    unsigned loops=0;
    do {
        for (int i=0;i<256;i++) {
            uint64_t first=fold(mode,n,p,labels);
            __asm__ volatile ("" ::: "memory");
            uint64_t second=fold(mode,n,p,labels);
            sink=first^second;
        }
        loops+=256;
        elapsed=stamp()-start;
    } while (elapsed<1500000);
    return (double)elapsed/loops;
}
