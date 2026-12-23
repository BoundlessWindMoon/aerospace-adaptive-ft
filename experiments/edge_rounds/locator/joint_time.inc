// Factorial study. Keep the seal, damaged data, timer boundary and
// consumer identical. Change only the numerical test and replay rule.
extern int test_kind;
static uint32_t rng(void) {
    static uint32_t z=41419;
    z^=z<<13; z^=z>>17; z^=z<<5;
    return z;
}
int main(void) {
    atft_abft_set(1,0);
    const char *names[]={"full","once","suffix","suffix_once","line","line_once"};
    puts("kernel,m,n,k,data,trial,bit,address,q,policy,ns,cert,redone,extra_terms");
    for(int w=0;w<4;w++) for(int shape=0;shape<(w==CONV?2:3);shape++) {
        int s=shape?96:32, data=shape==2?2:1;
        if(w==CONV) setup(w,1,s/2,2*s,9*(s/8),2,s);
        else setup(w,data,s,s,s-(data==2),s,s);
        clean();
        memcpy(pristine,target,8L*cells);
        const double *left=op==CONV?b:u,*right=op==TWO?c:v;
        static double zero[CAP];
        int order[]={0,1,2,3,4,5};
        for(int trial=-1;trial<9;trial++) for(bit=0;bit<64;bit++) {
            where=rng()%cells; cut=rng()%(width+1);
            count=fired=0;
            execute(ORIGINAL,.01);
            assert(fired==1 && count==width && !atft_dmr_take_flag());
            for(int j=5;j>0;j--) {
                int t=rng()%(j+1),tmp=order[j];order[j]=order[t];order[t]=tmp;
            }
            for(int j=0;j<6;j++) {
                int idx=order[j], mode=idx%2?ONCE:LOCATOR;
                test_kind=idx/2;
                uint64_t total=0;
                const int reps=7;
                for(int rep=0;rep<reps;rep++) {
                    restore_run(mode);
                    uint64_t start=now();
                    int result=edge_close(op==TWO?1:op==CONV?2:3,y,left,right,m,n,k,n,k,n,
                        op==TWO?beta:op==CONV?1:0,op==TWO?old:op==CONV?zero:NULL,op==TWO || op==CONV);
                    total+=now()-start;
                    assert(result==0?report.action==REPLAY:report.action==CERTIFIED);
                    assert(test_kind || !result);
                }
                if(op==CONV) for(int i=0;i<m*n;i++) if(y[i]<0)y[i]=0;
                if(report.action==REPLAY) {
                    assert(!memcmp(y,ref,8L*m*n) && !memcmp(target,pristine,8L*cells));
                } else {
                    long double err=0;
                    for(int i=0;i<m*n;i++) {
                        long double d=(long double)y[i]-ref[i];err+=d*d;
                    }
                    assert(isfinite(err) && err<=.0001L*norm);
                }
                if(trial>=0)
                    printf("%s,%d,%d,%d,%d,%d,%d,%d,%d,%s,%.3f,%d,%ld,%ld\n",
                        labels[w],m,n,k,data,trial,bit,where,cut,names[idx],total/(double)reps,
                        report.action==CERTIFIED,report.replayed,report.extra_terms);
            }
        }
    }
}
#endif
