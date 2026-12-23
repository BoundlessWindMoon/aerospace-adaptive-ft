// Counterexample: ULP-sized product change amplified by the next add.
static void danger(void) {
    setup(TWO,1,1,1,4,1,1);
    beta=alpha=a[0]=1;old[0]=0;
    b[0]=1;b[1]=0x1p53;b[2]=-0x1p53;b[3]=1;
    for(int i=0;i<4;i++) c[i]=1;
    clean();
    cut=where=bit=count=fired=0;
    execute(ORIGINAL,.01);
    assert(ref[0]==1 && y[0]==3 && fired==1);
    printf("clean,raw,product_delta,policy,action,output\n");
    for(int j=1;j<6;j++){
        count=fired=0;
        execute(policies2[j],.01);
        assert(report.action==REPLAY && y[0]==1);
        printf("1,3,%.17g,%s,replay,%.0f\n",0x1p-52,names[j],y[0]);
    }
}

static void holdout(void) {
    // All coefficients nonzero. Two huge terms cancel exactly. Moving this
    // pair from the start to the end changes only FP evaluation order.
    for(int data=3;data<=4;data++){
        setup(TWO,1,3,7,17,1,1);
        beta=alpha=1;
        for(int i=0;i<m;i++) a[i]=1;
        for(int i=0;i<m*n;i++) old[i]=0;
        for(int t=0;t<k;t++) b[t]=1;
        for(int j=0;j<n;j++) {
            for(int t=0;t<k;t++) c[t*n+j]=(double)(j+1)/16;
            const int r=data==3?0:k-3;
            c[r*n+j]=0x1p70;
            c[(r+1)*n+j]=-0x1p70;
        }
        sweep2(data,.01);
        sweep2(data,1e-10);
    }
    for(int t=0;t<=3;t++){
        if(t==CONV) setup(t,1,3,15,18,3,5);
        else setup(t,1,3,9,12,5,7);
        for(int i=0;i<CAP;i++) {
            a[i]*=ldexp(1.,(i%7)-3);
            b[i]*=ldexp(1.,(i%5)-2);
            c[i]*=ldexp(1.,(i%11)-5);
            d[i]*=ldexp(1.,(i%9)-4);
        }
        sweep2(5,.01);
        sweep2(5,1e-10);
    }
}
