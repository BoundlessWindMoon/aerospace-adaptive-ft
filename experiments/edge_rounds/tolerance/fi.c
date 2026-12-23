#define main old_main
#define FI_BUILD
#include "probe.c"
#undef main
extern int rule;
extern long double recorded;
static const int policies2[]={PRODUCT,BOUNDED,7,8,10,11};
static const char *names[]={"exact","bounded","equal","local","suffix","line"};
typedef struct { long trials,harmless,cert,exact,approx,unsafe,wrong,changed; } stat_t;
static long double squared(void) {
    long double sum=0;
    for(int i=0;i<m*n;i++){
        long double q=(long double)y[i]-ref[i];
        sum+=q*q;
    }
    return sum;
}
static void sweep2(int data,double tol) {
    clean();
    g_atft_abft_repair=0;
    stat_t stats[6]={};
    for(cut=0;cut<=width;cut++)
        for(where=0;where<cells;where++)
            for(bit=0;bit<64;bit++) {
                count=fired=0;
                execute(ORIGINAL,tol);
                long double e=squared();
                int bad=!isfinite(e) || e>norm*(long double)tol*tol;
                for(int p=0;p<6;p++){
                    count=fired=0;
                    rule=0;
                    execute(policies2[p],tol);
                    stat_t *s=stats+p;
                    s->trials++;
                    s->harmless+=!bad;
                    assert(count==width && fired==1);
                    if(report.action==CERTIFIED){
                        s->cert++;
                        s->exact+=rule==1;
                        s->approx+=rule==2;
                        s->unsafe+=bad;
                        s->changed+=e!=0;
                        assert(squared()==e);
                        if(rule==1) assert(e==0);
                        if(rule==2) assert(e<=recorded);
                        if(p==1) assert(e<=ldexpl(1,2*report.bound_exp));
                    } else {
                        assert(report.action==REPLAY);
                        s->wrong+=memcmp(y,ref,m*n*8L)!=0;
                    }
                }
            }
    for(int j=0;j<6;j++){
        stat_t s=stats[j];
        assert(!s.unsafe && !s.wrong);
        printf("%s,%d,%d,%d,%d,%.12g,%s,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld\n",
               labels[op],data,m,n,k,tol,names[j],s.trials,s.harmless,s.cert,
               s.exact,s.approx,s.changed,s.unsafe,s.wrong);
    }
}
#include "extra.h"
int main(int argc,char **argv){
    atft_abft_set(1,0);
    if(argc==2 && !strcmp(argv[1],"--danger")) {danger();return 0;}
    puts("kernel,data,m,n,k,tol,policy,trials,acceptable,cert,equal,local,changed,unsafe,bad_replay");
    if(argc==2 && !strcmp(argv[1],"--holdout")) {holdout();return 0;}
    for(int t=0;t<4;t++) for(int data=0;data<=(t==CONV?1:2);data++) {
        if (t==CONV) setup(t,data,5,12,9,3,4);
        else if (t==TWO && data==2) setup(t,data,16,16,4,4,4);
        else setup(t,data,5,6,7,3,4);
        sweep2(data,.01);
    }
}
