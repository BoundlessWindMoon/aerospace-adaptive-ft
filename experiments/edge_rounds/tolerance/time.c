#define main old_main
#include "probe.c"
#undef main

extern int rule;
extern uint64_t start_ns,elapsed_ns;
static unsigned rng=7122;

static void time_one(int choice,int size,int data,int steps,int pos) {
    if (choice==CONV) setup(choice,1,size/2,size*2,9*(size/8),8,size/4);
    else setup(choice,data,size,size,size,size,size);
    int idx=pos==0?0:pos==1?k/2:k-1;
    where=side?idx*n+n/2:m/2*k+idx;
    atft_abft_set(1,1);
    bit=-1;
    execute(ORIGINAL,.01);
    memcpy(ref,y,8L*m*n);
    memcpy(temp,target,8L*cells);
    bit=steps;
    const int modes[]={PRODUCT,BOUNDED,8,9,10};
    const char *variants[]={"product","bounded","local","force","suffix"};
    int order[]={0,1,2,3,4};
    int reps=size<=32?75:4;
    for(int i=0;i<5;i++) {
        execute(modes[i],.01);
        assert(!atft_dmr_take_flag());
        if(bit<0) assert(report.action==NORMAL);
        else assert(report.action==CERTIFIED || report.action==REPLAY);
        if(report.action==CERTIFIED) {
            long double norm=0,err=0;
            for(int j=0;j<m*n;j++){
                long double diff=(long double)y[j]-ref[j];
                norm+=(long double)ref[j]*ref[j];
                err+=diff*diff;
            }
            assert(err<=.0001L*norm);
        } else assert(!memcmp(ref,y,8L*m*n));
    }
    for(int trial=0;trial<11;trial++) {
        for(int i=4;i>0;i--) {
            rng=rng*1664525+1013904223;
            int j=rng%(i+1),v=order[j]; order[j]=order[i]; order[i]=v;
        }
        for(int i=0;i<5;i++) {
            int z=order[i];
            rule=0;
            execute(modes[z],.01);
            elapsed_ns=0;
            double begin=now();
            for(int j=0;j<reps;j++) execute(modes[z],.01);
            double end=now();
            printf("%s,%d,%d,%d,%d,%d,%d,%d,%s,%d,%d,%.4f,%.4f\n",labels[choice],m,n,k,
                   data,idx,bit,trial,variants[z],report.action,rule,(end-begin)*1e9/reps,
                   (double)elapsed_ns/reps);
        }
    }
}

int main(void) {
    puts("kernel,m,n,k,data,index,bit,trial,policy,action,cert,whole_ns,decision_ns");
    for(int t=0;t<4;t++) {
        for(int size=32;size<=96;size+=64){
            time_one(t,size,1,-1,1);
            time_one(t,size,1,10,0);
            time_one(t,size,1,10,1);
            time_one(t,size,1,10,2);
            time_one(t,size,1,63,1);
            if(t!=CONV) {
                time_one(t,size,2,10,1);
                time_one(t,size,2,10,2);
            }
        }
    }
    return 0;
}
