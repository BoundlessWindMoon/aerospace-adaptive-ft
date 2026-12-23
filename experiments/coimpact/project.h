// Numerical primitives for synthesized, independent FP64 projections.
// Assume nearest rounding, gradual underflow, finite original inputs in range.
#include <math.h>
#include <stdint.h>
#include <string.h>
enum { PASS=0, ALARM=1, REVIEW=2, CAPACITY=1024, LANES=8 };

static int valid_input(double x) {
    return x==0 || (x>=0x1p-64 && x<=0x1p64);
}

static uint64_t bits_abs(double x) {
    uint64_t b;
    memcpy(&b,&x,sizeof b);
    return b & (UINT64_MAX>>1);
}

static double upper(const double *a,int len) {
    uint64_t hi=0;
    unsigned bad=0;
    for(int i=0;i<len;++i) {
        uint64_t w=bits_abs(a[i]);
        hi=w>hi?w:hi;
        bad |= (w!=0) & (w<bits_abs(0x1p-64));
    }
    double v;
    memcpy(&v,&hi,sizeof v);
    return bad || !(v<=0x1p64) ? INFINITY : v;
}

// Dot products over independent lanes allow SIMD without fast-math.
static inline double dot(const double *a,const double *w,int n) {
    double lanes[LANES]={0};
    int j=0;
    for(;j+LANES<=n;j+=LANES)
        for(int k=0;k<LANES;++k) lanes[k]+=a[j+k]*(w?w[j+k]:1);
    for(;j<n;++j) lanes[0]+=a[j]*(w?w[j]:1);
    double total=0;
    for(int k=0;k<LANES;++k) total+=lanes[k];
    return total;
}

static inline void project(double *restrict out,const double *restrict a,
                           int m,int n,int trans,const double *restrict w) {
    if(trans) {
        for(int i=0;i<m;++i) out[i]=dot(a+i*n,w,n);
    } else if(n==1) {
        out[0]=dot(a,w,m);
    } else {
        memset(out,0,n*sizeof(double));
        for(int i=0;i<m;++i) {
            double v=w?w[i]:1;
            for(int j=0;j<n;++j) out[j]+=v*a[i*n+j];
        }
    }
}

static double energy(const double *y,int len,double *total) {
    uint64_t hi=0;
    for(int i=0;i<len;++i) {
        uint64_t w=bits_abs(y[i]);
        hi=w>hi?w:hi;
    }
    double peak;
    memcpy(&peak,&hi,sizeof peak);
    if(!isfinite(peak)) return INFINITY;
    *total+=dot(y,y,len);
    return peak;
}

typedef struct {
    double d[CAPACITY], norm, noise;
    int visible, index;
} Line;

static void accumulate(const double *obs,const double *ref,int width,int height,
                       double peak,double mass,double span,int ops,double *r2,double *e2,
                       Line *line) {
    // Per-path depth of the clean region and the independent reference.
    // Each term has <=7 leaves, <=32 terms per output. mass majorizes the
    // expanded absolute sum within each group, including scalar factors.
    const double depth=(7*ops+16)*span+96;
    double err=4*0x1p-53*(depth*mass+(height+8.)*height*peak);
    *e2+=width*err*err;
    int visible=0, index=-1;
    for(int j=0;j<width;++j) {
        double d=obs[j]-ref[j];
        *r2+=d*d;
        if(line) {
            line->d[j]=d;
            if(fabs(d)>err+0x1p-450) { ++visible; index=j; }
        }
    }
    if(!isfinite(*r2)) *r2=INFINITY;
    if(!isfinite(*e2)) *e2=INFINITY;
    if(line) {
        line->visible=visible; line->index=index;
        line->norm=sqrt(*r2); line->noise=sqrt(*e2);
    }
}

static int classify(double residual,double noise,double ynorm2,double tol) {
    // If the observed y has norm Y and ||error|| <= tol/(1+tol) Y,
    // then ||error|| <= tol ||y_clean|| by the reverse triangle inequality.
    // Extra slack for norm reductions, subnormals and final rounding.
    if(!isfinite(ynorm2) || !isfinite(noise)) return REVIEW;
    double limit=(tol/(1+tol))*sqrt(ynorm2);
    if(!(limit>0x1p-350)) return REVIEW;
    if(residual+noise <= (1-0x1p-29)*limit) return PASS;
    // A triggered check is a request to replay, not proof of a violation.
    return residual>limit+noise ? ALARM : REVIEW;
}

// If this direction separates the error, d approximates the entire bad
// line. Bound the clean norm over ALL its possible placements. The other
// direction may locate that line, even though it does not preserve its norm.
static inline int check_line(const Line *r,const Line *other,const double *y,int m,int n,
                             int trans,double y2,double tol,int refine) {
    if(other->visible>1) return PASS; // this hypothesis was excluded
    int code=classify(r->norm,r->noise,y2,tol);
    double upper=r->norm+r->noise;
    if(!refine || !code || !(y2>0x1p-700 && y2<0x1p960) ||
       !(upper<=0.1*sqrt(y2)) || tol*sqrt(y2)<=0x1p-345) return code;
    const int width=trans?m:n, height=trans?n:m;
    int begin=other->index>=0?other->index:0;
    int end=other->index>=0?begin+1:height;
    double maxdot=-INFINITY;
    for(int i=begin;i<end;++i) {
        double sum=0;
        for(int j=0;j<width;++j) sum+=r->d[j]*y[trans?j*n+i:i*n+j];
        maxdot=fmax(maxdot,sum);
    }
    double lower2=(1-0x1p-28)*(y2+r->norm*r->norm)-2*maxdot;
    if(lower2>0 && upper<=(1-0x1p-28)*tol*(sqrt(lower2)-r->noise)) return PASS;
    return code;
}

static inline int check_both(const Line *col,const Line *row,const double *y,int m,int n,
                             double y2,double tol,int refine) {
    if(col->visible>1 && row->visible>1) return REVIEW;
    int a=check_line(col,row,y,m,n,0,y2,tol,refine);
    int b=check_line(row,col,y,m,n,1,y2,tol,refine);
    return a>b?a:b;
}
