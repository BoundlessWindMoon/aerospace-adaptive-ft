#ifdef FI_BUILD
static int start,end,temporary,seen,entered,exited;
void edge_use(int role,double *address) {
    if(role!=side || address!=target+where) return;
    if(seen==start){flip(address);entered++;}
    if(temporary && seen==end){flip(address);exited++;}
    if(temporary==2 && seen==3){flip(address);entered++;}
    if(temporary==2 && seen==4){flip(address);exited++;}
    seen++;
}
void edge_last(double *out) {
    assert(out==y && seen==width);
    if(start==width){flip(target+where);entered++;}
    if(temporary && end==width){flip(target+where);exited++;}
}
static int play(int mode) {
    seen=entered=exited=0;
    uint64_t flags=g_atft_abft.flagged;
    execute(mode,.01);
    assert(seen==width && entered==(start>=0)+(temporary==2) && exited==temporary);
    assert(!atft_dmr_take_flag());
    return g_atft_abft.flagged!=flags;
}
static long double mass;
static int harmful(void) {
    long double d=0;
    for(int i=0;i<m*n;i++) {
        long double diff=(long double)y[i]-ref[i];
        d+=diff*diff;
    }
    return !isfinite(d) || d>.0001L*mass;
}
int main(void) {
    atft_abft_set(1,0);
    // The altered terms sum to zero over the row while every output flips.
    setup(TWO,0,1,4,1,1,1);
    alpha=beta=a[0]=b[0]=1;
    for(int j=0;j<4;j++){old[j]=0;c[j]=j%2?-1:1;}
    where=start=0; bit=63; end=4; temporary=1;
    assert(!play(ORIGINAL));
    for(int j=0;j<4;j++) assert(y[j]==-c[j]);
    assert(!play(LOCATOR) && report.replayed==4);
    for(int j=0;j<4;j++) assert(y[j]==c[j]);
    puts("kernel,data,m,n,k,model,events,harmful,missed,wrong,redone,full");
    for(int w=0;w<4;w++) for(int data=0;data<=(w==CONV?1:2);data++) {
        if(w==CONV) setup(w,data,5,12,9,3,4);
        else if (w==TWO && data==2) setup(w,data,16,16,4,4,4);
        else setup(w,data,5,6,7,3,4);
        start=-1; where=0; temporary=0;
        assert(!play(ORIGINAL));
        memcpy(ref,y,8L*m*n);
        memcpy(temp,target,8L*cells);
        mass=0;
        for(int i=0;i<m*n;i++) mass+=(long double)y[i]*y[i];
        assert(!play(LOCATOR) && report.action==NORMAL);
        assert(!memcmp(y,ref,8L*m*n));
        // For the third test, pulses at uses 0 and 3 have the same count
        // and moment as one contiguous pulse at uses 1 and 2.
        assert(width>=5);
        for(temporary=0;temporary<3;temporary++) {
            long events=0,harm=0,missed=0,wrong=0,redone=0;
            for(start=0;start<=(temporary==2?0:width);start++)
                for(end=temporary?start+1:width;end<=(temporary==2?1:width);end++)
                for(where=0;where<cells;where++) for(bit=0;bit<64;bit++) {
                    int flag=play(ORIGINAL);
                    int bad=harmful();
                    harm+=bad; missed+=bad && !flag;
                    assert(!play(LOCATOR));
                    assert(report.action==REPLAY && report.replayed==(temporary==2?2:end-start));
                    wrong+=memcmp(y,ref,8L*m*n)!=0;
                    assert(!memcmp(temp,target,8L*cells));
                    redone+=report.replayed;
                    events++;
                }
            assert(!wrong);
            printf("%s,%d,%d,%d,%d,%s,%ld,%ld,%ld,%ld,%ld,%ld\n",labels[op],data,m,n,k,
                   temporary==2?"pulses":temporary?"temporary":"persistent",
                   events,harm,missed,wrong,redone,events*width);
        }
    }
}
#else
extern __typeof__(bench_pb_2mm) baseline_pb_2mm;
extern __typeof__(bench_pb_3mm) baseline_pb_3mm;
extern __typeof__(bench_cnn_conv_gemm) baseline_cnn_conv_gemm;
static void baseline(int mode) {
    if (op==TWO) memcpy(y,old,8L*m*n);
    edge_begin(mode,op==CONV,.01);
    switch(op) {
        case TWO: baseline_pb_2mm(m,k,h,n,alpha,beta,u,a,b,c,y);break;
        case THREE_L: baseline_pb_3mm(m,k,h,n,l,u,a,b,v,c,d,y);break;
        case CONV: baseline_cnn_conv_gemm(k/9,m,h,l,a,b,y,v);break;
    }
}
static uint64_t ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}
static void run_mode(int idx) {
    if(idx<2) baseline(idx?ONCE:ORIGINAL);
    else execute(LOCATOR,.01);
}
int main(void) {
    (void)flip;(void)where;(void)bit;
    const char *names[]={"bypass","locator","observed"};
    atft_abft_set(1,0);
    puts("kernel,shape,m,n,k,policy,trial,ns,words");
    for(int w=0;w<=CONV;w++) if(w!=THREE_R) for (int shape=0;shape<5;shape++) {
        int size=(int[]){32,96,192,96,73}[shape];
        int reduce=shape==3?8:shape==4?21:size;
        if(w==CONV) setup(w,1,size/2,2*size,9*((reduce+7)/8),2,size);
        else setup(w,1,size,size,reduce,size,size);
        baseline(ORIGINAL);
        memcpy(ref,y,8L*m*n);
        memcpy(temp,target,8L*cells);
        for(int trial=-1;trial<15;trial++) for(int s=0;s<3;s++) {
            int idx=(s+trial+1)%3;
            run_mode(idx);
            assert(!memcmp(y,ref,8L*m*n) && !memcmp(temp,target,8L*cells));
            int reps=0;
            uint64_t before=ns(),dur;
            do {run_mode(idx); reps++; dur=ns()-before;} while(dur<4000000);
            assert(!atft_dmr_take_flag() && !g_atft_abft.flagged && report.action==NORMAL);
            if(trial>=0) printf("%s,%d,%d,%d,%d,%s,%d,%.4f,%ld\n",
                w==THREE_L?"3mm":labels[w],shape,m,n,k,names[idx],trial,dur/(double)reps,report.words);
        }
    }
}
#endif
