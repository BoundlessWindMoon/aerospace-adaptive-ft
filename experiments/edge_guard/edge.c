// Serial experimental runtime for two adjacent, checked FP64 regions.
// No reference outputs, fault positions, or FI callbacks are visible here.
#include "edge.h"
#include "atft_runtime.h"
#include <float.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    double *t;
    const double *a,*b;
    int rows,cols,h,kind;
    long ld,lda,ldb;
    double alpha;
    uint64_t *buf;
    size_t cap;
} saved_t;
static saved_t saved[2];
static int mode, activation, opened, failed;
static double eps;
report_t report;

void edge_begin(int policy, int relu, double tolerance) {
    mode=policy;
    activation=relu;
    eps=tolerance;
    opened=failed=0;
    report=(report_t){.side=-1,.stripe=-1};
}

static inline uint64_t bits(double x) {
    uint64_t u;
    memcpy(&u,&x,8);
    return u;
}
static inline double number(uint64_t u) {
    double x;
    memcpy(&x,&u,8);
    return x;
}

// Accumulate twice into the same workspace. In the one-word model the
// mismatch mask is exact, regardless of the arithmetic of the consumer.
static void fold(const double *restrict t, int r, int c, long ld,
                 uint64_t *restrict rows, uint64_t *restrict cols, uint64_t *all) {
    uint64_t total=0;
    for (int i=0;i<r;i++) {
        uint64_t sum=0;
        const double *row=t+i*ld;
        if (cols && rows) {
            for (int j=0;j<c;j++) {
                uint64_t u=bits(row[j]);
                sum^=u;
                cols[j]^=u;
            }
        } else if (cols) {
            for (int j=0;j<c;j++) cols[j]^=bits(row[j]);
        } else {
            for (int j=0;j<c;j++) sum^=bits(row[j]);
        }
        if (rows) rows[i]^=sum;
        total^=sum;
    }
    if (all) *all^=total;
}
static void scan(saved_t *s,int side) {
    // Compact synthesis for a replayable contraction. The label is the
    // free index plus one, independent of the reduction index and bit.
    if (s->kind==CODED) {
        uint64_t label=0;
        for (int i=0;i<s->rows;i++) {
            const double *row=s->t+i*s->ld;
            if (!side) {
                uint64_t u=0;
                for (int j=0;j<s->cols;j++) u^=bits(row[j]);
                label^=__builtin_parityll(u)?i+1:0;
            } else {
                for (int j=0;j<s->cols;j++)
                    label^=__builtin_parityll(bits(row[j]))?j+1:0;
            }
        }
        s->buf[0]^=label;
        return;
    }
    int dual=s->kind==PRODUCT, stripe=s->kind==STRIPE;
    fold(s->t,s->rows,s->cols,s->ld,
         dual || (stripe && !side) ? s->buf : NULL,
         dual ? s->buf+s->rows : stripe && side ? s->buf : NULL,
         s->kind==GLOBAL ? s->buf : NULL);
}

typedef struct { uintptr_t begin,end; } range_t;
static int range(range_t *v,const double *x,int r,int c,long ld) {
    if (!x || r<1 || c<1 || ld<c || (uint64_t)ld>PTRDIFF_MAX/8/(unsigned)r) return 0;
    v->begin=(uintptr_t)x;
    v->end=v->begin+((r-1)*ld+c)*8;
    return v->end>v->begin;
}

void edge_open(int side,double *t,int r,int c,long ld,const double *a,const double *b,
               int h,long lda,long ldb,double alpha) {
    if (mode==ORIGINAL) return;
    range_t tmp;
    if (failed || (opened & (1<<side)) || !range(&tmp,t,r,c,ld)) { failed=1; return; }
    opened|=1<<side;
    saved_t *s=&saved[side];
    int kind=mode==BOUNDED?STRIPE:mode;
    if (!a && kind!=COPY) kind=PRODUCT;
    *s=(saved_t){t,a,b,r,c,h,kind,ld,lda,ldb,alpha,s->buf,s->cap};
    size_t words=kind==COPY?(size_t)r*c:(kind==GLOBAL || kind==CODED)?1:
                 kind==PRODUCT?(size_t)r+c:side?c:r;
    if (words>s->cap) {
        void *ptr=realloc(s->buf,words*8);
        if (!ptr) { failed=1; return; }
        s->cap=words;
        s->buf=ptr;
    }
    report.words+=words;
    if (kind==COPY) {
        for (int i=0;i<r;i++) memcpy(s->buf+(long)i*c,t+i*ld,c*8L);
    } else {
        memset(s->buf,0,words*8);
        scan(s,side);
    }
}

typedef struct { int i,j; uint64_t mask; } hit_t;
static int mismatch(saved_t *s,int side,hit_t *hit) {
    *hit=(hit_t){-1,-1,0};
    if (s->kind==COPY) {
        if (s->ld==s->cols && !memcmp(s->buf,s->t,8L*s->rows*s->cols)) return 0;
        for (int i=0;i<s->rows;i++)
            for (int j=0;j<s->cols;j++) {
                uint64_t d=s->buf[(long)i*s->cols+j]^bits(s->t[i*s->ld+j]);
                if (!d) continue;
                if (hit->mask) return -1;
                *hit=(hit_t){i,j,d};
            }
    } else {
        scan(s,side);
        if (s->kind==CODED) {
            uint64_t code=s->buf[0];
            if (!code) return 0;
            if (code>(unsigned)(side?s->cols:s->rows)) return -1;
            if (side) hit->j=(int)code-1;
            else hit->i=(int)code-1;
            return 1;
        }
        if (s->kind==GLOBAL) hit->mask=s->buf[0];
        else {
            uint64_t *p=s->buf;
            if (!side || s->kind==PRODUCT) {
                for (int i=0;i<s->rows;i++) if (p[i]) {
                    if (hit->i>=0) return -1;
                    hit->i=i; hit->mask=p[i];
                }
                p+=s->rows;
            }
            if (side || s->kind==PRODUCT)
                for (int j=0;j<s->cols;j++) if (p[j]) {
                    if (hit->j>=0 || (hit->mask && hit->mask!=p[j])) return -1;
                    hit->j=j; hit->mask=p[j];
                }
            if (s->kind==PRODUCT && (hit->i<0)!=(hit->j<0)) return -1;
        }
    }
    if (hit->mask & (hit->mask-1)) return -1;
    return hit->mask!=0;
}

static int imax(int x,int y) { return x>y?x:y; }
static int ceil_log(unsigned x) { return x<=1?0:32-__builtin_clz(x-1); }
static int peak_exp(double x) { return x<DBL_MIN?-1022:ilogb(x)+1; }

// Upper bounds for both FP paths in integer powers of two. No estimate of
// when the upset happened or which reduction term was changed is needed.
static int certified(int side,int line,uint64_t mask,const double *y,
                     const double *x,const double *z,int m,int n,int k,
                     long ly,long lx,long lz,double beta,const double *old) {
    if (!(eps>0 && eps<=1) || mask>=(UINT64_C(1)<<52)) return 0;
    double a=0,b=0,d=0,L=0;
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
    for (int i=0;i<m;i++) for (int j=0;j<n;j++) {
        double v=y[i*ly+j];
        if (!isfinite(v)) return 0;
        if (!activation) v=fabs(v);
        if (v>L) L=v;
        if (old && (side?j:i)==line) {
            double u=fabs(old[(long)i*n+j]);
            if (!isfinite(u)) return 0;
            if (u>d) d=u;
        }
    }
    if (!L || !isfinite(beta)) return 0;
    int v=imax(-1022,peak_exp(a)+peak_exp(b));
    if (old && d && beta) v=imax(v,peak_exp(d)+peak_exp(fabs(beta)));
    int s=ceil_log((unsigned)k+2);
    if (v+s+2>1023) return 0;
    int bit=__builtin_ctzll(mask);
    int e=1+imax(v+bit-52,v+2*s-49)+(ceil_log(side?m:n)+1)/2;
    if (e>ilogb(L)+ilogb(eps)-1) return 0;
    report.bound_exp=e;
    return 1;
}

static int reject(void) {
    report.action=REJECT;
    atft_loop_vote_commit(0);
    return 1;
}

int edge_close(int sides,double *y,const double *x,const double *z,int m,int n,int k,
               long ly,long lx,long lz,double beta,const double *old,int initial) {
    if (mode==ORIGINAL) return 0;
    if (failed || opened!=sides || !g_atft_abft_enabled ||
        (initial && (!old || getenv("ATFT_ABFT_NOCOPY")))) return reject();
    range_t v[8];
    int p=0;
    if (!range(&v[p++],y,m,n,ly) || !range(&v[p++],x,m,k,lx) ||
        !range(&v[p++],z,k,n,lz) || (initial && !range(&v[p++],old,m,n,n))) return reject();
    for (int side=0;side<2;side++) if (sides & (1<<side)) {
        saved_t *s=&saved[side];
        if (s->t!=(side?z:x) || s->rows!=(side?k:m) || s->cols!=(side?n:k) ||
            s->ld!=(side?lz:lx)) return reject();
        if (s->a && (!range(&v[p++],s->a,s->rows,s->h,s->lda) ||
                     !range(&v[p++],s->b,s->h,s->cols,s->ldb))) return reject();
    }
    for (int i=0;i<p;i++) for (int j=0;j<i;j++)
        if (v[i].begin<v[j].end && v[j].begin<v[i].end) return reject();

    int side=-1;
    hit_t hit={0};
    for (int t=0;t<2;t++) if (sides & (1<<t)) {
        hit_t h;
        int status=mismatch(&saved[t],t,&h);
        if (status<0 || (status && side>=0)) return reject();
        if (status) { side=t; hit=h; }
    }
    if (side<0) return 0;
    saved_t *s=&saved[side];
    int line=side?hit.j:hit.i;
    report.side=side;
    report.stripe=line;
    // Only the final output is live in this mode. The scratch buffer is dead.
    if (mode==BOUNDED && certified(side,line,hit.mask,y,x,z,m,n,k,ly,lx,lz,beta,old)) {
        report.action=CERTIFIED;
        return 1;
    }
    if (s->kind==COPY || s->kind==PRODUCT) {
        double *cell=s->t+hit.i*s->ld+hit.j;
        *cell=number(bits(*cell)^hit.mask);
    } else {
        // Match the normalized producer's ((alpha*a)*b) and increasing-k order.
        for (int i=!side && line>=0?line:0;i<(!side && line>=0?line+1:s->rows);i++)
            for (int j=side && line>=0?line:0;j<(side && line>=0?line+1:s->cols);j++) {
                double acc=0;
                for (int t=0;t<s->h;t++)
                    acc+=(s->alpha*s->a[i*s->lda+t])*s->b[t*s->ldb+j];
                s->t[i*s->ld+j]=acc;
                report.regenerated++;
            }
    }
    for (int i=!side && line>=0?line:0;i<(!side && line>=0?line+1:m);i++)
        for (int j=side && line>=0?line:0;j<(side && line>=0?line+1:n);j++) {
            double acc=initial?beta*old[(long)i*n+j]:0;
            for (int t=0;t<k;t++) acc+=x[i*lx+t]*z[t*lz+j];
            y[i*ly+j]=acc;
            report.replayed++;
        }
    report.action=REPLAY;
    return 0;
}
