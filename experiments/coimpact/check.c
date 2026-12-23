// Experimental detector only. The checker is never passed a computed intermediate.
// Linear chains on dense distinct FP64 buffers. 0 = pass, 1 = residual or range
// alarm, 2 = insufficient precision (needs independent verification).
#include <math.h>
#include <stdint.h>
#include <string.h>
enum { N=1024 };
int axes, decision;
static uint64_t magnitude(double x) {
    uint64_t u;
    memcpy(&u,&x,8);
    return u & (UINT64_MAX>>1);
}
static double peak(const double *x,int len,int input) {
    uint64_t hi=0;
    unsigned bad=0;
    for(int t=0;t<len;t++) {
        uint64_t w=magnitude(x[t]);
        bad |= (w!=0) & (w<magnitude(0x1p-64));
        hi=w>hi?w:hi;
    }
    double v;
    memcpy(&v,&hi,8);
    return (input && bad) || !isfinite(v) ? INFINITY : v;
}
static void columns(double *restrict v,const double *restrict x,int m,int n,
                    const double *restrict weight) {
    memset(v,0,n*sizeof(double));
    for(int i=0;i<m;i++) {
        double w=weight?weight[i]:1;
        for(int j=0;j<n;j++) v[j]+=w*x[i*n+j];
    }
}
static void rows(double *restrict v,const double *restrict x,int m,int n,
                 const double *restrict weight) {
    for(int i=0;i<m;i++) {
        double sum=0;
        for(int j=0;j<n;j++) sum+=x[i*n+j]*(weight?weight[j]:1);
        v[i]=sum;
    }
}

void judge(int m,int k,int h,int n,int l,double alpha,double beta,
           const double *a,const double *b,const double *c,const double *d,
           const double *old,const double *y) {
    decision=2;
    // The driver passes the contracted 2MM or 3MM regions with unit strides.
    int dims[]={m,h,k,d?l:n,n};
    const double *x[]={a,b,c,d};
    int count=d?4:3;
    double s=2, maxval=1;
    if(!d) {
        if(!old) return;
        maxval=fmax(1, fmax(peak(&alpha,1,1),peak(&beta,1,1)));
    }
    for(int t=0;t<=count;t++) {
        if(dims[t]<=0 || dims[t]>N) return;
        s=fmax(s,dims[t]);
    }
    const double L=peak(y,m*n,0);
    if(L>0x1p512) { decision=1; return; }
    if(L<0x1p-128) return;
    if(!d) maxval=fmax(maxval,peak(old,m*n,1));
    for(int t=0;t<count;t++) maxval=fmax(maxval,peak(x[t],dims[t]*dims[t+1],1));
    if (maxval>0x1p64) return;
    // Allow uncertainty in the projected clean output, the independently
    // propagated checksum, and summing the actual output (see README).
    const double mm=maxval*maxval, ss=s*s;
    double err=0x1p-53*(64*ss*ss*s*mm*mm+8*ss*L);
    double threshold=L/(256*sqrt(s));
    if(err>threshold) return;

    double p[N],q[N],actual[N],initial[N];
    for(int axis=1;axis<=2;axis*=2) if(axes&axis) {
        const int col=(axis==1), width=col?n:m;
        double *src=NULL,*dst=p;
        for(int j=0;j<count;j++) {
            int t=col?j:count-j-1;
            if(col) columns(dst,x[t],dims[t],dims[t+1],src);
            else rows(dst,x[t],dims[t],dims[t+1],src);
            src=dst;
            dst=dst==p?q:p;
        }
        if(col) {
            columns(actual,y,m,n,NULL);
            if(!d) columns(initial,old,m,n,NULL);
        } else {
            rows(actual,y,m,n,NULL);
            if(!d) rows(initial,old,m,n,NULL);
        }
        for(int i=0;i<width;i++) {
            double predict=d?src[i]:alpha*src[i]+beta*initial[i];
            if(!(fabs(actual[i]-predict)<=threshold)) {decision=1; return;}
        }
    }
    decision=0;
}
