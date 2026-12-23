#define main old_main
#include "probe.c"
#undef main

extern int rule;
extern uint64_t start_ns,elapsed_ns;
static unsigned rng=651344;
static void batch(int choice,int size,int data) {
    if(choice==CONV) setup(choice,1,size/2,size*2,9*(size/8),8,size/4);
    else setup(choice,data,size,size,size-(data==2),size,size);
    atft_abft_set(1,1);
    bit=-1;
    execute(ORIGINAL,.01);
    memcpy(ref,y,8L*m*n);
    const int modes[]={PRODUCT,BOUNDED,9,10,11};
    const char *variants[]={"product","bounded","force","suffix","line"};
    int order[]={0,1,2,3,4};
    int trials=9;
    // Each paired block has all 64 bits, each applied to a different cell.
    for(int trial=0;trial<trials;trial++) {
        int locations[64];
        for(int i=0;i<64;i++){
            rng=rng*1664525+1013904223;
            locations[i]=rng%cells;
        }
        for(int i=4;i>0;i--) {
            rng=rng*1664525+1013904223;
            int j=rng%(i+1),v=order[j]; order[j]=order[i]; order[i]=v;
        }
        for(int i=0;i<5;i++) {
            int z=order[i];
            bit=-1;
            execute(modes[z],.01);
            elapsed_ns=0;
            int cert=0;
            double begin=now();
            for(bit=0;bit<64;bit++) {
                where=locations[bit];
                execute(modes[z],.01);
                cert+=report.action==CERTIFIED;
                assert(report.action==CERTIFIED || report.action==REPLAY);
            }
            double end=now();
            printf("%s,%d,%d,%d,%d,%d,%s,%d,%.4f,%.4f\n",labels[choice],m,n,k,
                   data,trial,variants[z],cert,(end-begin)*1e9/64,(double)elapsed_ns/64);
        }
    }
}
int main(void) {
    puts("kernel,m,n,k,data,trial,policy,cert,whole_ns,decision_ns");
    for(int t=0;t<4;t++) {
        batch(t,32,1);
        batch(t,96,1);
        if(t!=CONV) batch(t,96,2);
    }
    return 0;
}
