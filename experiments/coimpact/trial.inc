extern int axes,decision;
extern __typeof__(bench_pb_2mm) merged_pb_2mm;
extern __typeof__(bench_pb_3mm) merged_pb_3mm;
#ifdef SYNTHESIZED
extern const double *snapshot;
extern __typeof__(bench_pb_2mm) replay_pb_2mm;
extern __typeof__(bench_pb_3mm) replay_pb_3mm;
static void replay(void) {
    if(op==TWO) {
        assert(snapshot && snapshot!=y);
        memcpy(y,snapshot,8L*m*n);
        replay_pb_2mm(m,k,h,n,alpha,beta,u,a,b,c,y);
    } else {
        replay_pb_3mm(m,k,h,n,l,u,a,b,v,c,d,y);
    }
}
#endif
static void work(int policy) {
    axes=policy;
    decision=-1;
    if(op==TWO) {
        memcpy(y,old,8L*m*n);
        if(policy) merged_pb_2mm(m,k,h,n,alpha,beta,u,a,b,c,y);
        else bench_pb_2mm(m,k,h,n,alpha,beta,u,a,b,c,y);
    } else {
        if(policy) merged_pb_3mm(m,k,h,n,l,u,a,b,v,c,d,y);
        else bench_pb_3mm(m,k,h,n,l,u,a,b,v,c,d,y);
    }
}

static int plan(void) {
    return op==TWO?PLAN2:PLAN3;
}

#ifdef FI_BUILD
static int seen,start,end,temporary,flips;
void edge_use(int role,double *p) {
    if(role!=side || p!=target+where) return;
    if(seen==start || (temporary && seen==end)) {flip(p);flips++;}
    seen++;
}
void edge_last(double *out) {
    assert(out==y && seen==width);
    if(start==width || (temporary && end==width)) {flip(target+where);flips++;}
}
static int play(int p) {
    uint64_t before=g_atft_abft.flagged;
    seen=flips=0;
    work(p);
    assert(!atft_dmr_take_flag() && (start<0 || flips==1+temporary));
    assert(p==0 || (decision>=0 && decision<=2));
    return p==0?(g_atft_abft.flagged!=before):decision;
}
static int bad(long double clean) {
    long double e=0;
    for(int i=0;i<m*n;i++) {
        long double diff=(long double)y[i]-ref[i];
        e+=diff*diff;
    }
    return !isfinite(e) || e>0.0001L*clean;
}

#ifdef SYNTHESIZED
int main(int argc,char **argv) {
    extern int norm_only;
    norm_only=argc==2 && !strcmp(argv[1],"max");
#else
int main(void) {
#endif
    atft_abft_set(1,0);
    puts("kernel,data,m,n,k,model,policy,clean,events,harmful,missed,alarm,uncertain,harmful_uncertain");
    for(int w=0;w<3;w++) for(int data=0;data<=3;data++) {
        if(data==3) {
            // Balanced signs but no zero entries in the downstream factor.
            setup(w,1,8,8,4,1,1);
            alpha=beta=1;
            for(int i=0;i<m;i++) a[i]=i%2?1:-1;
            for(int i=0;i<m*n;i++) old[i]=0;
            for(int i=0;i<k;i++) b[i]=1;
            if(op==TWO) {for(int j=0;j<k*n;j++) c[j]=j%2?1:-1;}
            else {
                for(int t=0;t<k;t++) c[t]=1;
                for(int j=0;j<n;j++) d[j]=j%2?1:-1;
            }
        } else if(w==TWO && data==2) setup(w,data,16,16,4,4,4);
        else setup(w,data,5,6,7,3,4);
        start=-1; temporary=0; where=bit=0;
        assert(play(0)==0);
        memcpy(ref,y,m*n*8L);
        long double clean=0;
        for(int i=0;i<m*n;i++) clean+=(long double)y[i]*y[i];
        assert(clean>0);
        const char *names[]={"local","columns","rows","both"};
        for(int p=0;p<=3;p++) {
#ifdef SYNTHESIZED
            if(p!=plan()) continue;
#endif
            int normal=play(p);
            assert(normal!=1 && !memcmp(y,ref,8L*m*n));
            for(temporary=0;temporary<2;temporary++) {
                long events=0,harmful=0,missed=0,alarm=0,unsure=0,harm_unsure=0;
                for(start=0;start<=width;start++)
                    for(end=temporary?start+1:width;end<=width;end++)
                        for(where=0;where<cells;where++) for(bit=0;bit<64;bit++) {
                            int code=play(p), fail=bad(clean);
                            events++;
                            harmful+=fail; missed+=fail && code==0;
                            alarm+=code==1; unsure+=code==2; harm_unsure+=fail&&code==2;
#ifdef SYNTHESIZED
                            if(code) {
                                replay();
                                assert(!memcmp(y,ref,8L*m*n));
                            } else assert(!fail);
#endif
                        }
                if(p==plan()) assert(!missed);
                printf("%s,%d,%d,%d,%d,%s,%s,%d,%ld,%ld,%ld,%ld,%ld,%ld\n",
                       labels[w],data,m,n,k,temporary?"temporary":"persistent",names[p],
                       normal,events,harmful,missed,alarm,unsure,harm_unsure);
            }
            start=-1; temporary=0; where=bit=0;
        }
    }
}
#else
static uint64_t ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec*UINT64_C(1000000000)+ts.tv_nsec;
}
#ifdef SYNTHESIZED
#include "delivery.inc"
#else
int main(void) {
    atft_abft_set(1,0);
    puts("kernel,m,n,k,h,l,policy,trial,ns");
    for(int w=0;w<2;w++) for(int dim=0;dim<5;dim++) {
        const int dims[][5]={{32,32,32,32,32},{96,96,96,96,96},{53,77,16,44,31},
            {128,128,128,128,128},{96,96,8,8,8}};
        const int *s=dims[dim];
        setup(w,1,s[0],s[1],s[2],s[3],s[4]);
        work(0);
        memcpy(ref,y,m*n*8L);
        int variants=plan()==3?2:3;
        for(int trial=-1;trial<15;trial++) for(int step=0;step<variants;step++) {
            int which=(step+trial+1)%variants;
            int p=which==0?0:which==1?plan():3;
            work(p);
            assert(!memcmp(ref,y,8L*m*n));
            int reps=0;
            uint64_t before=ns(),duration;
            do { work(p); ++reps; duration=ns()-before; } while(duration<4000000);
            assert(!atft_dmr_take_flag() && !g_atft_abft.flagged && (!p||decision==0));
            if(trial>=0) printf("%s,%d,%d,%d,%d,%d,%s,%d,%.4f\n",w?"3mm":"2mm",m,n,k,h,l,
                                 which==2?"both":p?"merged":"local",trial,duration/(double)reps);
        }
    }
}
#endif
#endif
