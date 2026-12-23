// Linked with the same normalized AdaptiveFT IR. One fixed-address
// post-seal hook in cold.ll. guard.ll has no FI hooks whatsoever.
static const int choices[]={ORIGINAL,GLOBAL,CODED,STRIPE,PRODUCT,COPY,LOCATOR,EXTRA_MODES};
static const char *names[]={"bypass","global","coded","stripe","product","copy","locator",EXTRA_NAMES};
#define NC ((int)(sizeof(choices)/sizeof(int)))
static int inject;
void edge_event(int role) {
    if (inject && side==role) flip(target+where);
}
static uint64_t ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec*UINT64_C(1000000000)+ts.tv_nsec;
}
static uint32_t random_u32(void) {
    static uint32_t x=84651;
    x^=x<<13; x^=x>>17; x^=x<<5;
    return x;
}
static void bench(int shape,int trials,int timed_ns) {
    int order[NC];
    inject=0;
    bit=63;
    execute(ORIGINAL,.01);
    memcpy(ref,y,8L*m*n);
    memcpy(temp,target,8L*cells);
    for (int i=0;i<NC;i++) order[i]=i;
    for (int t=-1;t<trials;t++) {
        for (int j=NC-1;j>0;j--) {
            int d=random_u32()%(j+1);
            int saved=order[d];order[d]=order[j];order[j]=saved;
        }
        where=random_u32()%cells;
        for (int j=0;j<NC;j++) {
            int idx=order[j], policy=choices[idx];
#ifdef COLD_BUILD
            inject=policy!=ORIGINAL;
#endif
            execute(policy,.01);
            assert(!memcmp(ref,y,8L*m*n) && !memcmp(temp,target,8L*cells));
            assert(report.action==(inject?REPLAY:NORMAL));
            int reps=0;
            uint64_t start=ns(), elapsed;
            do {
                execute(policy,.01);
                ++reps;
                elapsed=ns()-start;
            } while (elapsed<(uint64_t)timed_ns);
            assert(!atft_dmr_take_flag() && !g_atft_abft.flagged);
            assert(!memcmp(ref,y,8L*m*n) && !memcmp(temp,target,8L*cells));
            if (t<0) continue;
            printf("%s,%d,%d,%d,%d,%d,%s,%d,%d,%.3f,%ld,%ld,%ld\n",
                   labels[op],shape,m,n,k,h,names[idx],t,reps,elapsed/(double)reps,
                   report.words,report.regenerated,report.replayed);
        }
    }
}

int main(int argc, char **argv) {
    assert(argc==3);
    atft_abft_set(1,1);
    puts("kernel,shape,m,n,k,h,policy,trial,reps,ns,words,regen,redone");
    for (int w=0;w<=CONV;w++) {
        for (int shape=0;shape<SHAPES;shape++) {
            static const int dims[][5]={
                {32,32,32,32,32},{96,96,96,96,96},{64,7,192,7,7},
                {7,96,80,7,7},{80,65,9,12,12},{97,61,37,113,113}};
            static const int conv[][5]={
                {16,64,36,8,8},{48,192,108,8,24},{5,256,144,16,16},
                {3,117,36,9,13},{24,64,9,8,8},{32,195,45,15,13}};
            const int *d=w==CONV?conv[shape]:dims[shape];
            setup(w,1,d[0],d[1],d[2],d[3],d[4]);
            bench(shape,atoi(argv[1]),atoi(argv[2]));
        }
    }
    return 0;
}
