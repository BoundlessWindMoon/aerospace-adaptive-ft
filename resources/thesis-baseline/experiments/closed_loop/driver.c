// Serial benchmark. Each .so owns its runtime, working set and FI state.
#include "benchmarks.h"
#include "atft_runtime.h"
#include <float.h>
#include <stdlib.h>
#include <string.h>
#define CLS_FLAT 512
#define CLS_NCLS 10
#include "checks.h"

enum { MM2, MM3, CNN };
enum { NATIVE, REPEAT, DMR, LOCAL, GEN, HYBRID, LEGACY, PROJECTED, TASK, ABFT };
enum { MAX_N=64, MAX_WORDS=MAX_N*MAX_N, TILE=256, PIXELS=2048, PATCH=2304 };
#define KERNELS(name) \
    extern __typeof__(bench_pb_2mm) name##_pb_2mm; \
    extern __typeof__(bench_pb_3mm) name##_pb_3mm; \
    extern __typeof__(bench_cnn_conv_gemm) name##_cnn_conv_gemm
KERNELS(base);
KERNELS(dmr);
KERNELS(local);
KERNELS(gen);
KERNELS(hy);
#if PROTOCOL
KERNELS(abft);
#define ABFT_CASE(which,...) case ABFT: abft_##which(__VA_ARGS__); break;
#else
#define ABFT_CASE(which,...)
#endif
extern __typeof__(bench_cnn_readout) base_cnn_readout, dmr_cnn_readout;
extern __typeof__(bench_cnn_conv) base_cnn_conv;

typedef struct { int sample, site, word, bit; } Event;
typedef struct { int raw_bad, bad, retry, third, changed, numeric, margin, vote; } Report;
static double *data, *cw, *fw;
static int task, n, words, count;
static double *gold;
static double u[MAX_WORDS], v[MAX_WORDS], y[MAX_WORDS], backup[MAX_WORDS], first[MAX_WORDS];
static double patch[PATCH], pristine[PATCH], pool[CLS_FLAT], radius;
static int numeric;
static class_bound_t bound;
static const double *before;
#if PROTOCOL
static double alpha=1.37, beta0=0.91, tol=0.01;
void parameters(double a, double b, double r) { alpha=a; beta0=b; tol=r; }
#else
static const double alpha=1.37, beta0=0.91, tol=0.01;
#endif

#if FI
static Event event;
static int hits, predicates;
void fault(double *ptr, int site) {
    if (site != event.site) return;
    uint64_t b;
    memcpy(&b,ptr+event.word,sizeof b);
    b ^= UINT64_C(1)<<event.bit;
    memcpy(ptr+event.word,&b,sizeof b);
    ++hits;
}
_Bool gate(_Bool pred) {
    int pos = predicates++;
    if (event.site==4 && event.word==pos) {
        ++hits;
        return !pred;
    }
    return pred;
}
#endif

const double *save_y(const double *ptr,int rows,int cols,long ld,double *unused,double *dst) {
    (void)unused;
    if (!dst || rows!=n || cols!=n || ld!=n) abort();
    before = memcpy(dst,ptr,(size_t)rows*cols*sizeof(double));
    return before;
}

void save_patch(double *p) {
    memcpy(pristine,p,sizeof pristine);
}

void check_patch(double *weights, double *conv) {
    int dims[] = {8,256,9};
    const double *inputs[] = {[3]=weights,[4]=pristine};
    const double *outputs[] = {[5]=conv};
    numeric = score_c(dims,NULL,inputs,outputs,tol,&radius);
}

#define CALL(which,...) do { \
    switch (action) { \
    case NATIVE: case REPEAT: base_##which(__VA_ARGS__); break; \
    case DMR: dmr_##which(__VA_ARGS__); break; \
    ABFT_CASE(which,__VA_ARGS__) \
    case LOCAL: case LEGACY: local_##which(__VA_ARGS__); break; \
    case GEN: if (PILOT || task==CNN) gen_##which(__VA_ARGS__); \
              else base_##which(__VA_ARGS__); break; \
    default: hy_##which(__VA_ARGS__); break; \
    } \
} while (0)

// Return a request for replay. No access to gold or to the fault location.
static int execute(int action, int sample, Report *r) {
    uint64_t flags = g_atft_abft.flagged;
    numeric=0;
    radius=INFINITY;
    int margin=0, check=0;
    if (task==CNN) {
        if (action==LEGACY) atft_abft_relu_begin(u,8,TILE,tol);
        CALL(cnn_conv_gemm,1,8,16,16,data+sample*TILE,cw,u,patch);
        if (action==DMR) dmr_cnn_readout(8,16,16,10,fw,u,pool,y);
        else base_cnn_readout(8,16,16,10,fw,u,pool,y);
#if FI
        fault(y,3);
#endif
        suite_workspace_t ws={fw,pool,y,&bound};
        if (action==LEGACY) {
            check = atft_abft_relu_end_bound(&radius)!=ATFT_RELU_SINGLE;
            margin = !check && !class_stable(&ws,radius);
        } else if (action==TASK || action==PROJECTED) {
            // One patch word changes at most one column (8 channels).
            // ReLU + disjoint max pooling contract l2. The original decision
            // check consumes an l1 bound: sqrt(8) <= 3. PROJECTED keeps
            // the fixed numeric threshold and only guards the last scores.
            margin = !class_stable(&ws,action==TASK ? 3*radius : 0.);
            check = action==PROJECTED && numeric!=PASS;
        } else {
            check = numeric!=PASS;
        }
    } else {
        int size=n*n;
        double *a=data+(size_t)sample*size*5, *b=a+size, *c=b+size, *d=c+size;
        int dim[]={n,n,n,n,n};
        int generated=action==GEN || action==HYBRID;
        if (task==MM2) {
            memcpy(y,d+size,size*sizeof(double));
            before=NULL;
            if (action==GEN) before=memcpy(backup,y,size*sizeof(double));
            CALL(pb_2mm,n,n,n,n,alpha,beta0,u,a,b,c,y);
            if (generated) {
                if (!before) abort();
                double scalars[]={[4]=alpha,[5]=beta0};
                const double *inputs[]={[7]=a,[8]=b,[9]=c,[10]=before};
                const double *outputs[]={[10]=y};
                numeric=score2(dim,scalars,inputs,outputs,tol);
            }
        } else {
            CALL(pb_3mm,n,n,n,n,n,u,a,b,v,c,d,y);
            if (generated) {
                const double *inputs[]={[6]=a,[7]=b,[9]=c,[10]=d};
                const double *outputs[]={[11]=y};
                numeric=score3(dim,NULL,inputs,outputs,tol);
            }
        }
        check=numeric!=PASS;
    }
    int vote = action!=NATIVE && action!=REPEAT && action!=GEN && atft_dmr_take_flag();
    check |= g_atft_abft.flagged!=flags;
    if (r) {
        r->numeric=numeric!=PASS;
        r->margin=margin;
        r->vote=vote;
    }
    return check || vote || margin;
}

static int bad(const double *ref) {
    if (task==CNN) {
        double pred, expected;
        for (int i=0;i<10;i++) if (!isfinite(y[i])) return 1;
        cnn_argmax(10,y,&pred);
        cnn_argmax(10,ref,&expected);
        return pred!=expected;
    }
    double norm=0, err=0;
    for (int i=0;i<words;i++) {
        double d=y[i]-ref[i];
        err+=d*d;
        norm+=ref[i]*ref[i];
    }
    return !(err<=tol*tol*norm);
}

static int disagree(const double *ref) {
    if (task!=CNN) return memcmp(ref,y,words*sizeof(double))!=0;
    for (int i=0;i<10;i++) if (!isfinite(ref[i])) return 1;
    return bad(ref);
}

// data, weights and gold stay alive in the caller. Direct convolution
// independently checks the im2col lowering on every tile.
int setup(int kind,int width,int samples,double *x,double *w,double *fc,double *reference) {
    if (width<1 || width>MAX_N || samples<1 || kind<0 || kind>CNN) return -1;
    data=x; cw=w; fw=fc; task=kind; n=width; count=samples;
    words=task==CNN?10:n*n;
    gold=reference;
    atft_abft_set(1,0);
    atft_dmr_take_flag();
    if (task==CNN) prepare_class_bound(&bound,fw,1);
#if FI
    event.site=-1;
#endif
    for (int i=0;i<count;i++) {
        execute(NATIVE,i,NULL);
        memcpy(gold+i*words,y,words*sizeof(double));
        if (task==CNN) {
            base_cnn_conv(1,8,16,16,data+i*TILE,cw,u);
            base_cnn_readout(8,16,16,10,fw,u,pool,y);
            if (memcmp(gold+i*words,y,words*sizeof(double))) return i+1;
        }
    }
    return 0;
}

int batch(int len,const int *actions,const Event *events,Report *reports,double *raw) {
    size_t bytes=words*sizeof(double);
    for (int i=0;i<len;i++) {
        int a=actions[i], s=events[i].sample;
        if (a<0 || (a>(task==CNN?TASK:HYBRID) && !(PROTOCOL && a==ABFT)) ||
            s<0 || s>=count) return -1;
#if PROTOCOL && FI
        int site=events[i].site;
        int limit=task==CNN ? (site==1?PATCH:site==3?10:PIXELS) : words;
        if (site<-1 || (site>=0 && (site>(task==CNN?4:2) ||
            (task==CNN && site==0) || (task==MM2 && site==1) ||
            events[i].word<0 || events[i].word>=limit || events[i].bit<0 ||
            events[i].bit>=(site==4?1:64)))) return -1;
#endif
        const double *ref=gold+s*words;
        Report *r=reports?reports+i:NULL;
#if FI
        event=events[i]; predicates=hits=0;
#endif
        int retry=execute(a,s,r);
#if FI
        if (hits!=(event.site>=0) || (task==CNN && predicates!=PIXELS)) return -(i+2);
        event.site=-1;
#endif
        if (raw) memcpy(raw+i*words,y,bytes);
        if (r) {
            r->changed=memcmp(y,ref,bytes)!=0;
            r->raw_bad=bad(ref);
            r->retry=retry || a==REPEAT;
            r->third=0;
        }
        if (a==REPEAT || (retry && a==LEGACY)) {
            memcpy(first,y,bytes);
            execute(NATIVE,s,NULL);
            if (disagree(first)) {
                execute(NATIVE,s,NULL);
                if (r) r->third=1;
            }
        } else if (retry) {
            // In this campaign the only injection is on the initial pass.
            execute(NATIVE,s,NULL);
        }
        if (a==LEGACY) atft_abft_relu_finish(r && r->third);
        if (r) r->bad=bad(ref);
        else if (!PROTOCOL && memcmp(y,ref,bytes)) return i+1;
    }
    return 0;
}
