// Ordered GEMM. Benchmarks use the same loop as the injected versions
// but without the event hook. No per-word barriers or forced second loads.
#include "model.hpp"
#include <array>
#include <random>
#include <ctime>
#include <numeric>

constexpr int CAP=256;
enum Mode { Row, RC, Endpoint, CopyUse, Gray, Fold, Moment, Fiber, Count };
static const char *names[Count]={"row","rc","endpoint","copy_use","gray","fold","moment","fiber"};
struct Fault { int line,z,start,end,bit; };
struct Result { int line,start,end; Word mask; };
struct Problem {
    int m,n,k;
    double *a,*b,*out,*copy;
    Word expected[CAP],after[CAP];
};
static inline int odd(Word u) {return __builtin_parityll(u);}

// Independent record made before the first affected load. Retention must
// be trusted. Recomputing from the same damaged read is not a valid seal.
template<bool Right,Mode P>
__attribute__((noinline)) void seal(Problem &g,Word *buf) {
    int count=Right?g.n:g.m;
    if constexpr (P==CopyUse) {
        memcpy(g.copy,Right?g.b:g.a,sizeof(double)*g.k*count);
    } else {
        for (int i=0;i<count;i++) {
            Word code=0;
            for (int z=0;z<g.k;z++) {
                Word u=raw(Right?g.b[z*g.n+i]:g.a[i*g.k+z]);
                if constexpr(P==Fold) code+=fold(u);
                else code^=u;
            }
            buf[i]=P==Moment?odd(code):code;
        }
    }
}

template<bool Right,Mode P,bool Inject>
__attribute__((noinline)) Result gemm(Problem &g,Fault f) {
    int m=g.m,n=g.n,k=g.k;
    int width=Right?m:n,lines=Right?n:m;
    Word acc[CAP],moment[CAP],gray[9][CAP];
    if constexpr (P!=Row && P!=RC) seal<Right,P>(g,g.expected);
    if constexpr (P>=CopyUse && P!=Gray) std::fill_n(acc,lines,0);
    if constexpr (P==Moment) std::fill_n(moment,lines,0);
    if constexpr (P==Gray) for (int j=1;j<=width;j*=2)
        std::fill_n(gray[__builtin_ctz(j)],lines,0);
    for (int i=0;i<m;i++) for (int j=0;j<n;j++) {
        int line=Right?j:i, q=Right?i:j;
        double s=0;
        Word h=0;
        asm volatile("":::"memory"); // do not hoist a repeated logical use across outputs
        for (int z=0;z<k;z++) {
            double a=g.a[i*k+z],b=g.b[z*n+j];
            double &x=Right?b:a;
            if constexpr(Inject)
                if (line==f.line && z==f.z && q>=f.start && q<f.end)
                    x=real(raw(x)^(Word(1)<<f.bit));
            if constexpr (P==CopyUse) h|=raw(x)^raw(g.copy[Right?z*n+j:i*k+z]);
            if constexpr (P==Moment || P==Fiber || P==Gray) h^=raw(x);
            if constexpr (P==Fold) h+=fold(raw(x));
            s+=a*b;
        }
        g.out[i*n+j]=s;
        if constexpr(P==CopyUse) acc[line]|=h;
        if constexpr(P==Fold) acc[line]+=h;
        if constexpr(P==Gray) gray[__builtin_ctz(q+1)][line]^=h;
        if constexpr(P==Moment) {
            Word p=odd(h);
            acc[line]+=p;
            moment[line]+=(q+1)*p;
        }
        if constexpr(P==Fiber) acc[line]|=h^g.expected[line];
    }
    if constexpr(P==Endpoint) seal<Right,P>(g,g.after);
    Result info={-1,0,0,0};
    for (int i=0;i<lines;i++) {
        Word syndrome=0;
        if constexpr(P==Endpoint) syndrome=g.expected[i]^g.after[i];
        if constexpr(P==CopyUse || P==Fiber) syndrome=acc[i];
        if constexpr(P==Fold) syndrome=acc[i]-width*g.expected[i];
        if constexpr(P==Gray) {
            for (int q=1;q<=width;q*=2) {
                auto count=(width/q+1)/2;
                syndrome |= gray[__builtin_ctz(q)][i]^(count%2?g.expected[i]:0);
            }
        }
        if constexpr(P==Moment) {
            Word expected=g.expected[i];
            syndrome=expected ? width-acc[i] : acc[i];
            if (syndrome) {
                Word difference=expected?Word(width)*(width+1)/2-moment[i]:moment[i];
                info.start=int((2*difference/syndrome-syndrome-1)/2);
                info.end=info.start+int(syndrome);
            }
        }
        if (syndrome) { info.line=i; info.mask=syndrome; }
    }
    return info;
}

template<bool R,Mode P,bool FI>
__attribute__((noinline)) Result checked(Problem &g,Fault f) {
    Result r=gemm<R,P,FI>(g,f);
    bool found=check(g.out,g.a,g.b,g.m,g.n,g.k,P==RC);
    if constexpr(!FI) assert(!found && r.line<0);
    return r;
}

using Run=Result (*)(Problem&,Fault);
template<bool Right,bool Inject> static constexpr Run runs[Count]={
    checked<Right,Row,Inject>,checked<Right,RC,Inject>,
    checked<Right,Endpoint,Inject>,checked<Right,CopyUse,Inject>,
    checked<Right,Gray,Inject>,checked<Right,Fold,Inject>,
    checked<Right,Moment,Inject>,checked<Right,Fiber,Inject>};
static double a[CAP*CAP],b[CAP*CAP],y[CAP*CAP],copybuf[CAP*CAP],ref[CAP*CAP];
static Problem init(int m,int n,int k) {
    std::mt19937 rng(4711);
    for (int i=0;i<m*k;i++) a[i]=(int(rng()>>16)-32768)/32769.25;
    for (int i=0;i<n*k;i++) b[i]=(int(rng()>>16)-32768)/32769.25;
    return {m,n,k,a,b,y,copybuf,{},{}};
}

static void sweep(bool right,int w,int k,int kind) {
    auto g=init(right?w:3,right?3:w,k);
    auto fs=right?runs<true,true>:runs<false,true>;
    if (kind) for (int z=0;z<k;z++) for(int q=0;q<w;q++)
        (right?a[q*k+z]:b[z*w+q])=q%2?-1:1;
    long events=0,endpoint=0,intervals=0,bit_masks=0;
    for (int line=0;line<3;line++) for (int z=0;z<k;z++)
    for (int l=0;l<w;l++) for (int r=l+1;r<=w;r++) for (int bit=0;bit<64;bit++) {
        Fault f={line,z,l,r,bit};
        for (int p=0;p<Count;p++) {
            Result res=fs[p](g,f);
            if (p==Row) memcpy(ref,y,g.m*g.n*8);
            else assert(memcmp(ref,y,g.m*g.n*8)==0);
            if (p==Endpoint) endpoint+=res.line<0;
            if (p>=CopyUse) assert(res.line==line);
            if (p==Moment) intervals+=res.start==l && res.end==r;
            if (p==Fiber) bit_masks+=res.mask==(Word(1)<<bit);
        }
        events++;
    }
    assert(intervals==events && bit_masks==events && endpoint==events);
    printf("%c,%s,%d,%d,%d,%ld,%ld,%ld,%ld\n",right?'R':'L',kind?"pairs":"signed",
           g.m,g.n,g.k,events,endpoint,intervals,bit_masks);
}

static double now() {
    timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec+1e-9*t.tv_nsec;
}
static void timing(bool right,int n,int k) {
    auto g=init(n,n,k);
    auto fs=right?runs<true,false>:runs<false,false>;
    fs[Row](g,{});
    memcpy(ref,y,n*n*8);
    for (int p=0;p<Count;p++) {
        fs[p](g,{});
        assert(!memcmp(y,ref,8*n*n));
    }
    std::array<int,Count> order;
    std::iota(order.begin(),order.end(),0);
    std::mt19937 rng(2701);
    for (int trial=0;trial<11;trial++) {
        std::shuffle(order.begin(),order.end(),rng);
        for (auto p:order) {
            auto run=fs[p];
            int it=0;
            double start=now(),duration;
            do {
                run(g,{});
                it++;
                duration=now()-start;
            } while(duration<.006);
            printf("%c,%d,%d,%d,%s,%d,%.6f\n",right?'R':'L',n,k,trial,names[p],it,
                   duration*1e6/it);
        }
    }
}
int main(int argc,char **argv) {
    setup();
    if (argc==2 && !strcmp(argv[1],"time")) {
        puts("side,n,k,trial,mode,iters,us");
        for (bool right:{false,true}) {
            for (int n:{32,96,192}) timing(right,n,n);
            timing(right,96,8);
        }
        return 0;
    }
    puts("side,data,m,n,k,events,endpoint_blind,exact_intervals,exact_bitmasks");
    for (bool right:{false,true}) for(int kind=0;kind<2;kind++) {
        sweep(right,7,5,kind);
        sweep(right,12,4,kind);
        sweep(right,16,9,kind);
    }
}
