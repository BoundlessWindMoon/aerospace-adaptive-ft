// Independent event and scoring harness. Only the FI build has per-use hooks.
#include "edge.h"
#include "atft_runtime.h"
#include "benchmarks.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { TWO, THREE_L, THREE_R, CONV, CAP=512*512 };
static double a[CAP],b[CAP],c[CAP],d[CAP],u[CAP],v[CAP],y[CAP],old[CAP],ref[CAP],temp[CAP];
static int op,side,m,n,k,h,l,width,cells;
static double *target,alpha,beta;
static int where,bit;
static const char *labels[]={"2mm","3mm_L","3mm_R","conv"};
static unsigned seed;
static double next(int data) {
    seed=1664525*seed+1013904223;
    return ((int)(seed>>16)-32768)/(data==0?32768.:32769.25);
}
static void setup(int which,int data,int rows,int cols,int inner,int p,int q) {
    op=which; m=rows; n=cols; k=inner; h=p; l=q;
    side=op>=THREE_R; width=side?m:n; cells=side?k*n:m*k;
    target=side?v:u;
    alpha=data?1.37:1.5; beta=data?0.91:1.25;
    assert(m*n<=CAP && cells<=CAP && h*k<=CAP && m*h<=CAP && k*l<=CAP && l*n<=CAP);
    seed=64921;
    for (int i=0;i<CAP;i++) {
        a[i]=next(data); b[i]=next(data); c[i]=next(data);
        d[i]=next(data); old[i]=next(data);
    }
    if (data==2) {
        assert(op!=CONV);
        alpha=1; beta=.5;
        for (int i=0;i<m*h;i++) a[i]=i%h==0;
        for (int t=0;t<h*k;t++) b[t]=0;
        for (int i=0;i<m*n;i++) old[i]=1;
        if (op==TWO) {
            b[0]=-.5+0x1p-49;
            for (int t=0;t<k*n;t++) c[t]=t<n;
        } else {
            for (int t=0;t<k-1;t++) b[t]=t%2?-.5:.5;
            b[k-1]=(k%2?0:-.5)+0x1p-49;
            for (int t=0;t<k*l;t++) c[t]=t%l==0;
            for (int t=0;t<l*n;t++) d[t]=t<n;
        }
    }
    if (op==CONV) assert(k%9==0 && h*l==n);
}
static void execute(int policy,double rtol) {
    if (op==TWO) memcpy(y,old,8L*m*n);
#ifndef ORIGINAL_BUILD
    edge_begin(policy,op==CONV,rtol);
#else
    (void)policy; (void)rtol;
#endif
    switch (op) {
        case TWO: bench_pb_2mm(m,k,h,n,alpha,beta,u,a,b,c,y); break;
        case THREE_L: case THREE_R: bench_pb_3mm(m,k,h,n,l,u,a,b,v,c,d,y); break;
        case CONV: bench_cnn_conv_gemm(k/9,m,h,l,a,b,y,v); break;
    }
}
static void flip(double *p) {
    uint64_t val;
    memcpy(&val,p,8);
    val^=UINT64_C(1)<<bit;
    memcpy(p,&val,8);
}

#ifdef FI_BUILD
static int count,cut,fired,restore;
void edge_use(int role,double *address) {
    if (role!=side || address!=target+where) return;
    if (count++==cut) { flip(address); fired++; }
}
void edge_last(double *out) {
    assert(out==y && count==width);
    if (cut==width) { flip(target+where); fired++; }
    if (restore) flip(target+where);
}

typedef struct {
    long events,changed,severe,alarm,missed,legacy_repair,still_bad,made_bad;
    long detected,replays,certified,cert_changed,bad,words,regen,redone;
} score_t;
static long double norm;
static int severe(void) {
    long double error=0;
    for (int i=0;i<m*n;i++) {
        long double delta=(long double)y[i]-ref[i];
        error+=delta*delta;
    }
    if (report.action==CERTIFIED)
        assert(error<=ldexpl(1,2*report.bound_exp));
    return !isfinite(error) || error>0.0001L*norm;
}
static void clean(void) {
    where=0; cut=-1; restore=0;
    for (int policy=0;policy<=CODED;policy++) {
        uint64_t flags=g_atft_abft.flagged;
        count=fired=0;
        execute(policy,.01);
        assert(!fired && !atft_dmr_take_flag() && flags==g_atft_abft.flagged);
        assert(report.action==NORMAL);
        if (!policy) {
            memcpy(ref,y,8L*m*n);
            memcpy(temp,target,8L*cells);
            norm=0;
            for (int i=0;i<m*n;i++) norm+=(long double)y[i]*y[i];
            assert(isfinite(norm) && norm>0);
        }
        assert(!memcmp(y,ref,8L*m*n) && !memcmp(temp,target,8L*cells));
    }
}
static const char *policies[]={"base","global","stripe","product","copy","bounded","coded"};
static void sweep(int data,int transient) {
    clean();
    restore=transient;
    for (cut=0;cut<=width;cut++) {
        if (restore && cut!=0) continue;
        score_t r[CODED+1]={0};
        for (where=0;where<cells;where++) for (bit=0;bit<64;bit++) {
            if (transient && bit!=63 && bit!=60) continue;
            int harm=0;
            for (int pass=-1;pass<=CODED;pass++) {
                int policy=pass<0?ORIGINAL:pass;
                if (transient && pass>0 && pass!=STRIPE) continue;
                score_t *s=r+policy;
                uint64_t flags=g_atft_abft.flagged, repairs=g_atft_abft.repaired;
                g_atft_abft_repair=pass>=0;
                count=fired=0;
                execute(policy,.01);
                assert(fired==1 && count==width && !atft_dmr_take_flag());
                int bad=severe(), changed=memcmp(y,ref,8L*m*n)!=0;
                int flag=g_atft_abft.flagged!=flags;
                if (pass<0) {
                    harm=bad;
                    s->events++; s->severe+=bad; s->changed+=changed;
                    s->alarm+=flag; s->missed+=bad && !flag;
                } else if (!policy) {
                    s->legacy_repair+=g_atft_abft.repaired!=repairs;
                    s->still_bad+=bad;
                    s->made_bad+=bad && !harm;
                } else {
                    s->events++; s->words=report.words;
                    s->detected+=report.side>=0;
                    s->replays+=report.action==REPLAY;
                    s->certified+=report.action==CERTIFIED;
                    s->cert_changed+=report.action==CERTIFIED && changed;
                    s->bad+=bad;
                    s->regen+=report.regenerated;
                    s->redone+=report.replayed;
                    if (transient) { assert(report.action==NORMAL); continue; }
                    assert(report.side==side && !flag);
                    int line=side?where%n:where/k;
                    assert(report.stripe==(policy==GLOBAL && op!=CONV?-1:line));
                    assert(!bad && (report.action==REPLAY || report.action==CERTIFIED));
                    if (report.action==REPLAY) {
                        assert(!changed && !memcmp(temp,target,8L*cells));
                        assert(report.replayed==(report.stripe<0?m*n:width));
                    } else assert(policy==BOUNDED);
                }
            }
        }
        for (int i=0;i<=CODED;i++) if (r[i].events) {
            score_t s=r[i];
            printf("%s,%s,%d,%d,%d,%d,%d,%d,%d,%d,%s,%ld,%ld,%ld,%ld,%ld,%ld,"
                   "%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld\n",
                   labels[op],transient?"restored":"persistent",data,m,n,k,h,l,cut,width,
                   policies[i],s.events,s.changed,s.severe,s.alarm,s.missed,s.legacy_repair,
                   s.still_bad,s.made_bad,s.detected,s.replays,s.certified,s.cert_changed,
                   s.bad,s.words,s.regen,s.redone);
        }
    }
}
static void negative(void) {
    // Refuse overlap, incomplete snapshots, failed and missing seals.
    for (int i=0;i<5;i++) {
        edge_begin(STRIPE,0,.01);
        if (i!=3) edge_open(0,u,2,2,i==4?1:2,a,b,2,2,2,1);
        assert(edge_close(1,i==0?u+1:y,u,i==1?b:c,2,2,2,2,2,2,1,NULL,i==2));
        assert(report.action==REJECT && atft_dmr_take_flag());
    }
    // A temporary corruption that vanishes before the second signature.
    // The signed projection also vanishes. Deliberately outside the model.
    setup(TWO,0,1,4,1,1,1);
    alpha=beta=a[0]=b[0]=1;
    for (int j=0;j<n;j++) { old[j]=0; c[j]=j%2?-1:1; }
    clean();
    bit=63; cut=0; restore=1;
    for (int i=0;i<=CODED;i++) {
        fired=count=0;
        uint64_t flags=g_atft_abft.flagged;
        execute(i,.01);
        assert(fired==1 && !atft_dmr_take_flag() && flags==g_atft_abft.flagged);
        assert(report.action==NORMAL && severe());
        for (int j=0;j<n;j++) assert(y[j]==-ref[j]);
    }
    fprintf(stderr,"transient cancellation: reproduced uncaught 200%% error\n");
}

static void tolerance(void) {
    // Same fault events and identical inputs across all tolerance levels.
    const double limits[]={0,1e-12,1e-8,.0001,.01,.1};
    puts("kernel,data,epsilon,events,certified,cert_changed,harmful_before,unsafe_certified");
    for (int t=0;t<4;t++) for (int data=1;data<=(t==CONV?1:2);data++) {
        if (t==CONV) setup(t,data,5,12,9,3,4);
        else setup(t,data,5,6,7,3,4);
        clean();
        int previous=0;
        for (unsigned e=0;e<sizeof(limits)/sizeof(*limits);e++) {
            int cert=0,diff=0,harm=0,unsafe=0;
            cut=0;
            for (where=0;where<cells;where++) for (bit=0;bit<64;bit++) {
                count=fired=0;
                execute(ORIGINAL,limits[e]);
                long double error=0;
                for (int i=0;i<m*n;i++) {
                    long double delta=(long double)y[i]-ref[i];
                    error+=delta*delta;
                }
                int bad=!isfinite(error) || error>(long double)limits[e]*limits[e]*norm;
                harm+=bad;
                count=fired=0;
                execute(BOUNDED,limits[e]);
                assert(fired==1 && !atft_dmr_take_flag());
                if (report.action==CERTIFIED) {
                    assert(error<=ldexpl(1,2*report.bound_exp));
                    cert++;
                    diff+=memcmp(y,ref,8L*m*n)!=0;
                    unsafe+=bad;
                } else assert(report.action==REPLAY && !memcmp(y,ref,8L*m*n));
            }
            assert(cert>=previous && !unsafe && (e || !cert));
            previous=cert;
            printf("%s,%d,%.12g,%d,%d,%d,%d,%d\n",labels[t],data,limits[e],
                   cells*64,cert,diff,harm,unsafe);
        }
    }
}
int main(int argc,char **argv) {
    atft_abft_set(1,0);
    if (argc==2 && !strcmp(argv[1],"--tolerance")) { tolerance(); return 0; }
    negative();
    puts("kernel,model,data,m,n,k,h,l,q,width,policy,events,changed,severe,alarm,missed,"
         "legacy_repair,still_bad,made_bad,detected,replays,certified,cert_changed,bad,words,regen,redone");
    for (int t=0;t<4;t++) for (int data=0;data<=(t==CONV?1:2);data++) {
        if (t==CONV) setup(t,data,5,12,9,3,4);
        else if (t==TWO && data==2) setup(t,data,16,16,4,4,4);
        else setup(t,data,5,6,7,3,4);
        sweep(data,0);
        if (!data) sweep(data,1);
        fprintf(stderr,"verified %s data=%d\n",labels[t],data);
    }
    return 0;
}
#else
// The cold timing binary injects once just after the seal. Both the
// original and the fault-free guard timing binaries omit all FI hooks.
void edge_event(int role) {
    if (bit>=0 && side==role) flip(target+where);
}
static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec+t.tv_nsec*1e-9;
}
int main(int argc,char **argv) {
    assert(argc==5);
    int choice=atoi(argv[1]), size=atoi(argv[2]), policy=atoi(argv[3]);
    bit=atoi(argv[4]);
    if (choice==CONV) setup(choice,1,size/2,size*2,9*(size/8),8,size/4);
    else setup(choice,1,size,size,size,size,size);
    where=cells/2;
    atft_abft_set(1,1);
    int selected=bit;
    bit=-1;
    execute(ORIGINAL,.01);
    memcpy(ref,y,8L*m*n);
    memcpy(temp,target,8L*cells);
    bit=selected;
    for (int i=0;i<3;i++) execute(policy,.01);
    assert(!atft_dmr_take_flag() && !g_atft_abft.flagged);
    if (bit<0) assert(report.action==NORMAL);
    else assert(report.action==REPLAY || report.action==CERTIFIED);
    if (report.action!=CERTIFIED) assert(!memcmp(y,ref,8L*m*n) && !memcmp(temp,target,8L*cells));
    int reps=0;
    double begin=now(),elapsed;
    do {
        for (int i=0;i<4;i++) execute(policy,.01);
        reps+=4;
        elapsed=now()-begin;
    } while (elapsed<.012);
    printf("%s,%d,%d,%d,%.4f,%ld,%d\n",labels[op],m,n,k,1e9*elapsed/reps,report.words,report.action);
    return 0;
}
#endif
