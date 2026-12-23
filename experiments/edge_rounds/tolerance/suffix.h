#pragma once
#include <math.h>
#include <float.h>
#include <stdint.h>
#include <string.h>

#if LDBL_MANT_DIG < 64 || LDBL_MAX_EXP < 8192
#error "This experimental implementation uses extended-precision intermediates."
#endif

// Compare absolute values as non-negative IEEE binary64 bit patterns.
// This also propagates Inf/NaN, rejected after the vector reduction.
static inline uint64_t sx_magnitude(double x) {
    uint64_t u;
    memcpy(&u,&x,8);
    return u&UINT64_C(0x7fffffffffffffff);
}
static inline int sx_max(int a,int b) { return a>b?a:b; }
static inline int sx_exp(uint64_t u) { return sx_max(-1022,(int)(u>>52)-1022); }

// For a single located bit flip, bad and good are the changed and restored
// double. idx is its reduction coordinate. The affected output is row line
// when side == 0, column line otherwise. No use index is needed.
// Requires ordered, unfused binary64 multiply and add, RN with subnormals,
// finite clean outputs and trusted arithmetic. The input buffer is dead.
// 0 = inconclusive, 1 = no numerical change, 2 = bounded within eps.
static inline int suffix_variant(
    int line_only,int side,int line,int idx,double bad,double good,
    const double *y,const double *x,const double *z,
    int m,int n,int k,long ly,long lx,long lz,
    int activation,double eps,long double *bound2) {
    *bound2=0;
    if (!(eps>0 && eps<=1) || (long)m*n>(1L<<26) || k>65536 ||
        !isfinite(good) || !isfinite(bad)) return 0;
    const int w=side?m:n;
    int diff=0;
    long double d2=0;
    double mass=0;
    uint64_t peak=0;
    for (int j=0;j<w;j++) {
        const double coeff=side?x[j*lx+idx]:z[idx*lz+j];
        const double seen=side?y[j*ly+line]:y[line*ly+j];
        const double a=bad*coeff,b=good*coeff;
        if (!isfinite(a) || !isfinite(b) || !isfinite(seen)) return 0;
        if (line_only && (!activation || seen>0)) mass+=seen*seen;
        if (a==b || (activation && seen<=0 && a>=b)) continue;
        double delta=a-b;
        if(!isfinite(delta)) return 0;
        uint64_t p=sx_magnitude(seen),q=sx_magnitude(delta);
        peak=peak>p?peak:p;
        peak=peak>q?peak:q;
        d2+=(long double)delta*delta;
        diff++;
    }
    if (!diff) return 1;
    // Output + product delta + the suffix bound all intermediate scales
    // that enter the two divergent chains. Prefix rounding is shared.
    uint64_t a=0,b=0;
    for (int i=side?0:line;i<(side?m:line+1);i++)
        for (int t=idx+1;t<k;t++) {
            uint64_t v=sx_magnitude(x[i*lx+t]);
            a=a>v?a:v;
        }
    for (int t=idx+1;t<k;t++)
        for (int j=side?line:0;j<(side?line+1:n);j++) {
            uint64_t v=sx_magnitude(z[t*lz+j]);
            b=b>v?b:v;
        }
    if ((a>>52)==2047 || (b>>52)==2047) return 0;
    int v=sx_exp(peak);
    if(a&&b) v=sx_max(v,sx_exp(a)+sx_exp(b));
    int s=32-__builtin_clz((unsigned)(k-idx+1));
    if (v+s+3>1023) return 0;
    long double rounding=ldexpl(1.L,v+2*s-49);
    long double upper=sqrtl(d2)+rounding*sqrtl(diff);
    long double budget=upper*(1.L+eps)/eps;
    long double threshold=budget*budget*1.000001L;
    // A partial output energy is a lower bound; stop when sufficient.
    if (line_only) {
        if (!isfinite(mass) || mass<DBL_MIN || mass<threshold) return 0;
        *bound2=upper*upper*1.0000001L;
        return 2;
    }
    for (int i=0;i<m;i++) {
        for(int j=0;j<n;j++) {
            double f=y[i*ly+j];
            if (!activation || f>0) mass+=f*f;
        }
        if (!isfinite(mass)) return 0;
        if(mass>=DBL_MIN && mass>=threshold) {
            *bound2=upper*upper*1.0000001L;
            return 2;
        }
    }
    return 0;
}

static inline int suffix_safe(
    int side,int line,int idx,double bad,double good,
    const double *y,const double *x,const double *z,
    int m,int n,int k,long ly,long lx,long lz,
    int activation,double eps,long double *bound2) {
    return suffix_variant(0,side,line,idx,bad,good,y,x,z,m,n,k,ly,lx,lz,activation,eps,bound2);
}
