// Single persistent bit fluctuation in a recorded operand. All input,
// arithmetic and control outside this event and the signatures are trusted.
#include <assert.h>
#define EQUIV 7
#define LOCAL 8
#define FORCE 9
#define SUFFIX 10
#define LINE_ONLY 11
#include "suffix.h"
int rule;
long double recorded;
static int local_safe(saved_t *src,hit_t hit,int side,int line,const double *y,
                     const double *x,const double *z,int m,int n,int k,
                     long ly,long lx,long lz,double beta,const double *old) {
    rule=0; recorded=0;
    const int idx=side?hit.i:hit.j, w=side?m:n;
    double bad=src->t[hit.i*src->ld+hit.j],good=number(bits(bad)^hit.mask);
    if (mode==SUFFIX || mode==LINE_ONLY) {
        rule=suffix_variant(mode==LINE_ONLY,side,line,idx,bad,good,y,x,z,m,n,k,ly,lx,lz,activation,eps,&recorded);
        return rule;
    }
    if (!isfinite(good) || !isfinite(bad)) return 0;
    int diff=0;
    long double d2=0;
    for (int j=0;j<w;j++) {
        const double coeff=side?x[j*lx+idx]:z[idx*lz+j];
        const double seen=side?y[j*ly+line]:y[line*ly+j];
        const double a=bad*coeff, b=good*coeff;
        if (!isfinite(a) || !isfinite(b) || !isfinite(seen)) return 0;
        if (a==b || (activation && seen<=0 && a>=b)) continue;
        if(mode==EQUIV) return 0;
        long double d=(long double)a-b;
        d2+=d*d;
        diff++;
    }
    if (!diff) { rule=1; return 1; }
    if (!(eps>0 && eps<=1) || (long)m*n>(1L<<26) || k>65536) return 0;
    double a=side?0:fabs(good),b=side?fabs(good):0,d=0;
    for (int i=side?0:line;i<(side?m:line+1);i++)
        for (int t=0;t<k;t++) {
            double v=fabs(x[i*lx+t]);
            if (!isfinite(v)) return 0;
            if (v>a) a=v;
        }
    for (int t=0;t<k;t++)
        for (int j=side?line:0;j<(side?line+1:n);j++) {
            double v=fabs(z[t*lz+j]);
            if (!isfinite(v)) return 0;
            if (v>b) b=v;
        }
    if(old) for (int j=0;j<w;j++) {
        double v=fabs(old[side?(long)j*n+line:(long)line*n+j]);
        if(!isfinite(v)) return 0;
        if(v>d) d=v;
    }
    if (!isfinite(beta)) return 0;
    int v=imax(-1022,peak_exp(a)+peak_exp(b));
    if (old && d && beta) v=imax(v,peak_exp(d)+peak_exp(fabs(beta)));
    int s=ceil_log((unsigned)k+2);
    if (v+s+2>1023) return 0;
    long double rounding=ldexpl(1.L,v+2*s-49);
    // Minkowski and the original two-path rounding envelope.
    long double upper=sqrtl(d2)+rounding*sqrtl(diff);
    long double budget=upper*(1.L+eps)/eps;
    long double threshold=budget*budget*1.000001L;
    double mass=0;
    for (int i=0;i<m;i++) for(int j=0;j<n;j++) {
        double f=y[i*ly+j];
        if (!isfinite(f)) return 0;
        if (!activation || f>0) mass+=f*f;
    }
    if (!isfinite(mass) || mass<DBL_MIN || threshold>mass) return 0;
    recorded=upper*upper*1.0000001L;
    rule=2;
    return 1;
}
