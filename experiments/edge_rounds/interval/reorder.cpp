// Additional control for repeated loads, reordering and one-to-many uses.
// One changed logical load feeds either one or four output words.
#include "model.hpp"
#include <array>
#include <random>

constexpr int W=16,K=5,H=3;
static constexpr int permutation[4]={0,3,1,2};

struct Log {
    Word count=0,first=0;
    void take(unsigned q,Word parity) {
        count+=parity;
        first+=Word(q+1)*parity;
    }
    bool decode(Word gold,int width,int &l,int &r) const {
        Word h=gold?width-count:count;
        Word u=gold?Word(width)*(width+1)/2-first:first;
        if (!h || 2*u<h*(h+1) || (2*u-h*(h+1))%(2*h)) return false;
        l=(2*u-h*(h+1))/(2*h);
        r=l+int(h);
        return r<=width;
    }
};

static void trial(bool right,bool pairs,bool shuffled,int fanout) {
    int m=right?W:H,n=right?H:W,w=W/fanout;
    std::array<double,W*K> a{},b{};
    std::array<double,W*H> y{},clean{};
    auto slot=[&](int line,int j){return right?j*n+line:line*n+j;};
    auto coeff=[&](int z,int j)->double&{return right?a[j*K+z]:b[z*n+j];};
    auto data=[&](int line,int z)->double&{return right?b[z*n+line]:a[line*K+z];};
    auto order=[=](int q){return shuffled?q/4*4+permutation[q%4]:q;};
    auto replay=[&](int i,int j){
        double v=0;
        for (int z=0;z<K;z++) v+=data(i,z)*coeff(z,j);
        return v;
    };
    std::mt19937 rng(773);
    std::array<Word,H> seal{};
    for (int line=0;line<H;line++) for(int z=0;z<K;z++) {
        data(line,z)=(int(rng()>>16)-32768)/32769.25;
        seal[line]^=__builtin_parityll(raw(data(line,z)));
    }
    for (int z=0;z<K;z++) for(int j=0;j<W;j++)
        coeff(z,j)=pairs?(j%2?1:-1):(int(rng()>>16)-32768)/32769.25;
    long double norm=0;
    for (int i=0;i<H;i++) for (int j=0;j<W;j++) {
        double v=replay(i,j);
        clean[slot(i,j)]=v;
        norm+=(long double)v*v;
    }
    long cases=0,bad=0,decoded=0,recomputed=0,wrong=0,naive_bad=0,naive_hidden=0;
    long broadcast_blind=0,broadcast_row_miss=0;
    for (int fi=0;fi<H;fi++) for (int fk=0;fk<K;fk++) for (int bit=0;bit<64;bit++)
    for (int l=0;l<w;l++) for (int r=l+1;r<=w;r++) {
        std::array<Log,H> valid{},by_index{},broadcast{};
        for (int i=0;i<H;i++) for (int q=0;q<w;q++) {
            double sums[4]={};
            Word sig=0,wide=0;
            for (int z=0;z<K;z++) {
                double x=data(i,z);
                if (i==fi && z==fk && l<=q && q<r) x=real(raw(x)^(Word(1)<<bit));
                sig^=raw(x);
                for (int t=0;t<fanout;t++) {
                    wide^=raw(x); // intentionally wrong, repeats the same value
                    sums[t]+=x*coeff(z,order(q)*fanout+t);
                }
            }
            for (int t=0;t<fanout;t++) y[slot(i,order(q)*fanout+t)]=sums[t];
            valid[i].take(q,__builtin_parityll(sig));
            by_index[i].take(order(q),__builtin_parityll(sig));
            broadcast[i].take(q,__builtin_parityll(wide));
        }
        auto harmful=[&](const std::array<double,W*H>& arr) {
            long double err=0;
            for (int j=0;j<H*W;j++) {
                long double d=(long double)arr[j]-clean[j];
                err+=d*d;
            }
            return !std::isfinite(err) || err>1e-4L*norm;
        };
        bool severe=harmful(y);
        bad+=severe;
        auto wrong_y=y;
        for (int i=0;i<H;i++) {
            int s=0,e=0;
            bool changed=by_index[i].count!=w*seal[i];
            if (!changed) continue;
            if (!by_index[i].decode(seal[i],w,s,e)) {s=0; e=w;}
            for (int j=s*fanout;j<e*fanout;j++) wrong_y[slot(i,j)]=replay(i,j);
        }
        naive_bad+=harmful(wrong_y);
        naive_hidden+=memcmp(wrong_y.data(),clean.data(),sizeof(clean))!=0;
        bool blind=broadcast[fi].count==w*(fanout%2?seal[fi]:0);
        broadcast_blind+=blind;
        if (blind && severe && !check(y.data(),a.data(),b.data(),m,n,K,false))
            broadcast_row_miss++;
        for (int i=0;i<H;i++) {
            int s=0,e=0;
            if (!valid[i].decode(seal[i],w,s,e)) continue;
            assert(i==fi && s==l && e==r);
            decoded++;
            for (int q=s;q<e;q++) for (int t=0;t<fanout;t++) {
                int j=order(q)*fanout+t;
                y[slot(i,j)]=replay(i,j);
                recomputed++;
            }
        }
        wrong+=memcmp(y.data(),clean.data(),sizeof(clean))!=0;
        cases++;
    }
    assert(decoded==cases && !wrong && broadcast_blind==(fanout==1?0:cases));
    if (!shuffled) assert(!naive_hidden);
    printf("%c,%s,%s,%d,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld\n",right?'R':'L',
           pairs?"pairs":"signed",shuffled?"shuffled":"natural",fanout,
           cases,bad,decoded,wrong,recomputed,cases*W,naive_hidden,naive_bad,
           broadcast_blind,broadcast_row_miss);
}
int main() {
    setup();
    puts("side,data,order,fanout,events,harmful,decoded,wrong,replayed,whole,"
         "wrong_index,unsafe_index,blind_broadcast,miss_broadcast_row");
    for (bool side:{false,true}) for (bool pairs:{false,true}) for(bool order:{false,true})
        for (int fanout:{1,4}) trial(side,pairs,order,fanout);
    // Two bursts at 0,3 are indistinguishable from one at 1,2 by count
    // and first moment alone. A wrong localized replay can leave errors.
    Log disjoint;
    disjoint.take(0,1); disjoint.take(3,1);
    int s=0,e=0;
    assert(disjoint.decode(0,4,s,e) && s==1 && e==3);
}
