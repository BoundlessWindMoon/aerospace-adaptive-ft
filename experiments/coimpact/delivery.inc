// Same protected main computation, no fault hooks in this executable.
// Mode 4 uses the previous, handwritten projected checker. All projected
// variants include a complete independent replay on either non-pass status.
static void deliver(int mode) {
    work(mode);
    if(mode && decision) replay();
}
int main(void) {
    atft_abft_set(1,0);
    const char *names[]={"local","legacy","generated","dual"};
    puts("kernel,m,n,k,h,l,data,policy,trial,ns,replay");
    const int dims[][5]={{32,32,32,32,32},{96,96,96,96,96},{53,77,16,44,31},
        {128,128,128,128,128},{96,96,8,8,8},{64,64,64,64,64},{96,96,8,8,8}};
    for(int w=0;w<2;++w) for(int dim=0;dim<7;++dim) {
        const int *s=dims[dim];
        int data=dim<5?1:dim==5?2:4;
        setup(w,data,s[0],s[1],s[2],s[3],s[4]);
        // Change units on consecutive factors, preserving their product.
        if(data==4) {
            for(int i=0;i<m*h;++i) a[i]*=0x1p18;
            for(int i=0;i<h*k;++i) b[i]*=0x1p-18;
        }
        int modes[]={0,4,plan(),3};
        int variants=plan()==3?3:4;
        work(0);
        memcpy(ref,y,8L*m*n);
        for(int trial=-1;trial<15;++trial) for(int step=0;step<variants;++step) {
            int which=(trial+1+step)%variants, mode=modes[which];
            deliver(mode);
            assert(!memcmp(y,ref,8L*m*n));
            int retry=mode && decision!=0;
            int reps=0;
            uint64_t start=ns(),duration;
            do { deliver(mode); ++reps; duration=ns()-start; } while(duration<4000000);
            assert(!atft_dmr_take_flag() && !memcmp(y,ref,8L*m*n));
            assert(retry==(mode && decision!=0));
            if(trial>=0) printf("%s,%d,%d,%d,%d,%d,%d,%s,%d,%.4f,%d\n",
                           w?"3mm":"2mm",m,n,k,h,l,data,names[which],trial,duration/(double)reps,retry);
        }
    }
}
