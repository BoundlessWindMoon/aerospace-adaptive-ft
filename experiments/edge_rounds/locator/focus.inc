// Keep all original pass/fail checks in sweep.c. This independent run
// quantifies a tempting but unsafe shortcut and measures the cold path.
static double damaged[CAP], pristine[CAP];
static uint64_t now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec*UINT64_C(1000000000)+ts.tv_nsec;
}
static void quick_control(void) {
    negative();
    // The second output masks the perturbation when the sum is rounded;
    // the first was already corrupted. No zero coefficient is involved.
    setup(TWO,0,1,2,1,1,1);
    alpha=beta=a[0]=b[0]=1;
    old[0]=0;old[1]=1;c[0]=1;c[1]=0x1p-60;
    clean();
    cut=0;where=0;bit=63;
    for(int i=0;i<3;i++) {
        int mode=i==0?EQUAL_STOP:i==1?REVERSE:ONCE;
        count=fired=0;
        execute(mode,.01);
        assert(report.action==REPLAY && !atft_dmr_take_flag());
        assert(y[0]==(i==0?-1:1) && y[1]==ref[1]);
        assert(severe()==(i==0));
    }
}
static void controls(void) {
    quick_control();
    puts("kernel,data,cut,width,bit,events,naive_wrong,naive_severe,reverse_wrong,once_wrong");
    for(int w=0;w<4;w++) for(int data=1;data<=(w==CONV?1:2);data++) {
        if(w==CONV) setup(w,data,5,12,9,3,4);
        else setup(w,data,5,6,7,3,4);
        clean();
        for (cut=0;cut<=width;cut++) for(bit=0;bit<64;bit++) {
            int wrong=0,bad=0;
            for (where=0;where<cells;where++) {
                count=fired=0;
                execute(EQUAL_STOP,.01);
                assert(report.action==REPLAY && !atft_dmr_take_flag());
                wrong+=memcmp(y,ref,8L*m*n)!=0;
                bad+=severe();
                for(int i=0;i<2;i++) {
                    count=fired=0;
                    execute(i?ONCE:REVERSE,.01);
                    assert(report.action==REPLAY && !atft_dmr_take_flag());
                    assert(!memcmp(y,ref,8L*m*n));
                }
            }
            printf("%s,%d,%d,%d,%d,%d,%d,%d,0,0\n",labels[op],data,cut,width,bit,cells,wrong,bad);
        }
    }
}

static void restore_run(int policy) {
    // Use the real guard and its sealed operands, with the exact state as
    // observed before edge_close. The hook timer excludes all FI callbacks.
    target[where]=pristine[where];
    edge_begin(policy,op==CONV,.01);
    if(op==TWO || op==THREE_L || op==THREE_R)
        edge_open(0,u,m,k,k,a,b,h,h,k,op==TWO?alpha:1);
    if(op==THREE_L || op==THREE_R)
        edge_open(1,v,k,n,n,c,d,l,l,n,1);
    if(op==CONV) edge_open(1,v,k,n,n,NULL,NULL,0,0,0,1);
    flip(target+where);
    memcpy(y,damaged,8L*m*n);
}

static void cold(void) {
    const int modes[]={LOCATOR,REVERSE,ONCE};
    const char *names[]={"locator","reverse","once"};
    puts("kernel,data,m,n,k,q,width,bit,policy,trial,ns,replayed,extra_terms");
    for(int w=0;w<4;w++) for(int data=1;data<=(w==CONV?1:2);data++) {
        if (w==CONV) setup(w,data,48,96,90,8,12);
        else setup(w,data,64,64,64,64,64);
        clean();
        memcpy(pristine,target,8L*cells);
        for(int step=0;step<3;step++) for(int bidx=0;bidx<2;bidx++) {
            bit=bidx?10:63; cut=step*width/2;
            for (int trial=0;trial<15;trial++) {
                where=(trial*1879+31)%cells;
                // Split role: attach faults with the compiler-generated
                // use hooks. Capture the damaged input to the post check.
                count=fired=0;
                execute(ORIGINAL,.01);
                assert(fired==1 && count==width && !atft_dmr_take_flag());
                const double *left=op==CONV?b:u,*right=op==TWO?c:v;
                for (int j=0;j<3;j++) {
                    int idx=(j+trial)%3, mode=modes[idx];
                    static double zero[CAP];
                    long total=0;
                    int reps=72;
                    for(int rep=0;rep<reps;rep++) {
                        restore_run(mode);
                        uint64_t start=now();
                        int result=edge_close(op==TWO?1:op==CONV?2:3,y,left,right,m,n,k,n,k,n,
                            op==TWO?beta:op==CONV?1:0,op==TWO?old:op==CONV?zero:NULL,op==TWO || op==CONV);
                        total+=now()-start;
                        assert(!result && report.action==REPLAY);
                        if(op==CONV) for (int t=0;t<m*n;t++) if(y[t]<0) y[t]=0;
                        assert(!memcmp(y,ref,8L*m*n) && !memcmp(target,pristine,8L*cells));
                    }
                    printf("%s,%d,%d,%d,%d,%d,%d,%d,%s,%d,%.3f,%ld,%ld\n",
                           labels[op],data,m,n,k,cut,width,bit,names[idx],trial,total/(double)reps,
                           report.replayed,report.extra_terms);
                }
            }
        }
    }
}
int main(int argc,char **argv) {
    atft_abft_set(1,0);
    if(argc==2 && !strcmp(argv[1],"controls")) controls();
    else cold();
    return 0;
}
