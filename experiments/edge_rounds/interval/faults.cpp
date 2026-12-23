// FI of one fixed FP64 bit during one nonempty interval of a source's uses.
// The source has recovered by the time the projected check is executed.
#include "model.hpp"

const char *sets[]={"signed","pairs","triples","tiny","positive"};
struct Scores {
    long total=0,harm=0,changed=0,row=0,rc=0,per_use=0,xor_harm=0,
         xor_all=0,gray=0,folded=0,taps=0,taps_rc=0,singletons=0,
         sign_taps=0,sign_missed=0,uncertain=0,accepted=0,unsafe=0,rc_uncertain=0;
};
struct Samples {
    Word gold=0,exact=0,parity=0,sum=0,gray[8]={};
    void take(double x,int use) {
        auto u=raw(x);
        exact|=u^gold;
        parity^=u^gold;
        sum+=fold(u);
        gray[__builtin_ctz(unsigned(use+1))]^=u^gold;
    }
    void verdict(int w,bool bad,bool row,Scores &s) const {
        Word flags=0;
        for (auto x:gray) flags|=x;
        s.per_use+=!exact;
        s.xor_all+=!parity;
        s.xor_harm+=bad && !row && !parity;
        s.gray+=!flags;
        s.folded+=sum==w*fold(gold);
    }
};

struct Matrix {
    int w,m,n,k=4,side;
    std::vector<double> a,b,y,ref;
    std::vector<int> order;
    long double norm=0;
    double& t(int stripe,int z) {return side?b[z*n+stripe]:a[stripe*k+z];}
    double& coeff(int z,int j) {return side?a[j*k+z]:b[z*n+j];}
    Matrix(int width,int right,int group,bool permute) :
        w(width),m(right?w:3),n(right?3:w),side(right),
        a(m*k),b(k*n),y(m*n),ref(m*n),order(w) {
        unsigned state=1703+group;
        auto rand=[](unsigned &x) {
            x=x*1664525u+1013904223u;
            return (int(x>>16)-32768)/32769.25;
        };
        for (int i=0;i<3;i++) for (int z=0;z<k;z++) {
            double x=rand(state);
            if (group==1 || group==2) x=.25*(z+1);
            if (group==3) x=z==0?.5:z==1?-.5+0x1p-48:0;
            if (group==4) x=fabs(x);
            t(i,z)=x;
        }
        for (int z=0;z<k;z++) for (int j=0;j<w;j++) {
            double v=rand(state);
            if (group==1) v=j%2?-1:1;
            if (group==2) v=j%3==1?-2:1;
            if (group==3) v=1;
            if (group==4) v=fabs(v);
            coeff(z,j)=v;
        }
        int p=0;
        for (int g=0;g<1+permute;g++) for (int j=g;j<w;j+=1+permute) order[p++]=j;
        for (int i=0;i<m;i++) for (int j=0;j<n;j++) {
            double &v=ref[i*n+j];
            for (int z=0;z<k;z++) v+=a[i*k+z]*b[z*n+j];
            norm+=(long double)v*v;
        }
        assert(norm>0 && !alarm(ref,false) && !alarm(ref,true));
    }
    bool alarm(std::vector<double>& out,bool rc) {
        return check(out.data(),a.data(),b.data(),m,n,k,rc);
    }
    // One common set of sample indices for every line and reduction term.
    // A right operand already contributes to distinct row checks.
    std::vector<int> boundary() {
        std::vector<int> taps(w),prev(k,-1);
        int last=-1;
        if (!side) for (int j=0;j<w;j++) for (int z=0;z<k;z++) {
            double now=coeff(z,order[j]);
            if (!now) continue;
            if (prev[z]>last && std::signbit(now)!=std::signbit(coeff(z,order[prev[z]]))) {
                last=j;
                taps[j]=1;
            }
            prev[z]=j;
        }
        return taps;
    }
    // Conservative error allowance for the project's FP64 row and RC
    // checkers with default threshold, independent of the clean output.
    static double peak(const std::vector<double>& v) {
        double p=0;
        for (double x:v) {
            if (!std::isfinite(x)) return INFINITY;
            p=std::max(p,std::abs(x));
        }
        return p;
    }
    static int exp_bound(double x) {return x<1?0:1+std::ilogb(x);}
    bool cert(bool both,int product_exp,long double diff) {
        double L=peak(y);
        if (!L || !std::isfinite(L)) return false;
        int s=32-__builtin_clz(unsigned(std::max({m,n,k})+1));
        int q=std::max(product_exp+2*s,exp_bound(L)+s);
        if (q+s+3>1023) return false;
        int bound=q+s-40 + ((both || side)?(s+1)/2:0);
        assert(diff<=std::ldexp(1.L,2*bound));
        return bound<=std::ilogb(L)-8;
    }
    Scores sweep() {
        Scores res;
        auto signs=boundary();
        int product_exp=exp_bound(peak(a))+exp_bound(peak(b));
        for (int tap:signs) res.sign_taps+=12*tap;
        for (int i=0;i<3;i++) for (int z=0;z<k;z++) {
            // Earliest-finish greedy interval stabbing. Uses measured outcomes,
            // so this is an oracle bound, not a deployable sampling strategy.
            int tap=-1,tap_rc=-1;
            for (int r=1;r<=w;r++) for (int l=0;l<r;l++) {
                bool uncovered=false,uncovered_rc=false;
                for (int bit=0;bit<64;bit++) {
                    Samples samples;
                    samples.gold=raw(t(i,z));
                    Word source_diff=0;
                    y=ref; // only the affected output stripe needs reevaluation
                    long double diff=0;
                    for (int q=0;q<w;q++) {
                        int j=order[q];
                        double val=0;
                        for (int h=0;h<k;h++) {
                            double x=t(i,h);
                            if (h==z) {
                                if (l<=q && q<r) x=real(raw(x)^(Word(1)<<bit));
                                samples.take(x,q);
                                if (signs[q]) source_diff|=raw(x)^samples.gold;
                            }
                            val+=x*coeff(h,j);
                        }
                        int slot=side?j*n+i:i*n+j;
                        y[slot]=val;
                        long double d=(long double)val-ref[slot];
                        diff+=d*d;
                    }
                    bool bad=!std::isfinite(diff) || diff>1e-4L*norm;
                    bool row=alarm(y,false),rc=alarm(y,true);
                    samples.verdict(w,bad,row,res);
                    res.total++;
                    res.harm+=bad;
                    res.changed+=diff!=0;
                    res.row+=bad && !row;
                    res.rc+=bad && !rc;
                    if (!row && !source_diff) {
                        res.sign_missed+=bad;
                        bool ok=cert(false,product_exp,diff);
                        res.uncertain+=!ok;
                        res.accepted+=ok;
                        res.unsafe+=bad && ok;
                    }
                    if (!rc) {
                        bool ok=cert(true,product_exp,diff);
                        assert(!ok || !bad);
                        res.rc_uncertain+=!ok;
                    }
                    uncovered|=bad && !row;
                    uncovered_rc|=bad && !rc;
                }
                res.singletons+=uncovered && r==l+1;
                if (uncovered && tap<l) { tap=r-1; res.taps++; }
                if (uncovered_rc && tap_rc<l) { tap_rc=r-1; res.taps_rc++; }
            }
        }
        return res;
    }
};

int main() {
    setup();
    puts("side,data,order,width,events,harmful,changed,miss_row,miss_rc,miss_xor_row,"
         "miss_exact_all,miss_xor_all,miss_gray_all,miss_fold_all,uses,min_row,min_rc,one_row,"
         "sign_taps,sign_missed,uncertain,accepted,unsafe,rc_uncertain");
    for (int side=0;side<=1;side++) for (int group=0;group<5;group++)
        for (int width:{4,7,8,12,16}) for (int perm=0;perm<2;perm++) {
            Matrix mx(width,side,group,perm);
            Scores s=mx.sweep();
            assert(!s.per_use && !s.gray && !s.folded);
            assert(s.total==12*64*width*(width+1)/2);
            assert(!s.unsafe);
            printf("%s,%s,%s,%d,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%d,%ld,%ld,%ld,"
                   "%ld,%ld,%ld,%ld,%ld,%ld\n",
                   side?"R":"L",sets[group],perm?"evens":"natural",width,s.total,s.harm,
                   s.changed,s.row,s.rc,s.xor_harm,s.per_use,s.xor_all,s.gray,s.folded,
                   width*12,s.taps,s.taps_rc,s.singletons,s.sign_taps,s.sign_missed,
                   s.uncertain,s.accepted,s.unsafe,s.rc_uncertain);
        }
}
