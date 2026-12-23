// Reference, sampling, watchdog and timing code are outside the injected module.
#define _GNU_SOURCE
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <ucontext.h>
#include <unistd.h>

extern void initialize(double *,double *,double *,int,double,double,double);
extern int work(int,int);
extern const double *delivery(void);
enum { MAX_WORDS=4096, MAX_SITES=8192, N=81, STACK=1024*1024 };
static int words, cnn, first, last, native;
static double *gold;
#if PROBE
static int phase, profiling, selected, target_phase, target_bit, target_visit;
static unsigned ticks, limit, visits, loads;
typedef struct { uint64_t hash; unsigned n; } Count;
static Count counts[3][MAX_SITES];
typedef struct { volatile int hits; int flags; double raw[MAX_WORDS], final[MAX_WORDS]; } Result;
static Result *result;

void fi_value(int id, int width, unsigned char *p, int anchor) {
    if (!profiling && !selected) return;
    if (++ticks>limit) _exit(72);
    if (profiling) {
        assert(id>0 && id<MAX_SITES);
        Count *c=&counts[phase][id];
        ++c->n;
        uint64_t h=c->hash ^ 0xcbf29ce484222325ULL;
        if (anchor==1) loads++;
        if (anchor==2) h=(h^loads)*1099511628211ULL;
        for (int i=0;i<width;i+=8) {
            unsigned byte=p[i/8];
            if (width-i<8) byte&=(1u<<(width-i))-1;
            h=(h^byte)*1099511628211ULL;
        }
        c->hash=h;
    } else if (id==selected && phase==target_phase && ++visits==(unsigned)target_visit) {
        if (target_bit<0 || target_bit>=width) _exit(73);
        p[target_bit/8]^=1u<<(target_bit%8);
        result->hits++;
    }
}
void observe(int stage,const double *out) {
    if (stage==1) memcpy(result->raw,out,words*sizeof(double));
    phase=stage;
}
static int bad(const double *y, const double *ref, double tol) {
    if (cnn) {
        int a=0,b=0;
        for (int j=0;j<words;j++) {
            if (!isfinite(y[j])) return 1;
            if (y[j]>y[a]) a=j;
            if (ref[j]>ref[b]) b=j;
        }
        return a!=b;
    }
    double norm=0,err=0;
    for (int j=0;j<words;j++) {
        double d=y[j]-ref[j];
        err+=d*d; norm+=ref[j]*ref[j];
    }
    return !(err<=tol*tol*norm);
}
static void profile(void) {
    printf("sample,force,phase,site,n,signature\n");
    for (int force=0;force<=!native;force++) for (int s=first;s<last;s++) {
        work(s,force); // prime retained scratch, just as in the parent before fork
        memset(counts,0,sizeof counts);
        phase=0; profiling=1; ticks=loads=0; limit=UINT32_MAX;
        int flags=work(s,force);
        profiling=0;
        if (memcmp(gold+s*words,delivery(),words*8) ||
            memcmp(gold+s*words,result->raw,words*8) || (!!(flags&1) && !force) ||
            (force && !(flags&2))) {
            fprintf(stderr,"fault-free profile mismatch sample=%d force=%d flags=%d\n",s,force,flags);
            exit(4);
        }
        for(int q=0;q<3;q++) for(int id=1;id<MAX_SITES;id++) {
            Count c=counts[q][id];
            if (c.n) printf("%d,%d,%d,%d,%u,%016lx\n",s,force,q,id,c.n,(unsigned long)c.hash);
        }
    }
}

static void campaign(int ms,double tau) {
    int id,s,force,status;
    struct itimerval timer={.it_value={ms/1000,(ms%1000)*1000}};
    struct rlimit as={512*1024*1024,512*1024*1024};
    assert(!setrlimit(RLIMIT_AS,&as));
    int site;
    printf("id,hits,status,raw_bad,bad,alarm,retry,third\n");
    while (scanf("%d%d%d%d%d%d%d%u",&id,&s,&force,&target_phase,&site,&target_visit,&target_bit,&limit)==8) {
        assert(s>=first && s<last && site>0 && site<MAX_SITES && target_visit>0);
        work(s,force);
        result->hits=0;
        pid_t child=fork();
        assert(child>=0);
        if (!child) {
            if (setitimer(ITIMER_REAL,&timer,NULL)) _exit(74);
            phase=0; visits=ticks=0; selected=site;
            result->flags=work(s,force);
            memcpy(result->final,delivery(),words*8);
            _exit(0);
        }
        assert(waitpid(child,&status,0)==child);
        if (result->hits!=1) {
            fprintf(stderr,"injection miss id=%d hits=%d status=%d\n",id,result->hits,status);
            exit(6);
        }
        if (WIFSIGNALED(status)) {
            printf("%d,1,signal%d,-1,-1,-1,-1,-1\n",id,WTERMSIG(status));
        } else if (WEXITSTATUS(status)==72) {
            printf("%d,1,step_limit,-1,-1,-1,-1,-1\n",id);
        } else {
            assert(WIFEXITED(status) && WEXITSTATUS(status)==0);
            int f=result->flags;
            printf("%d,1,ok,%d,%d,%d,%d,%d\n",id,bad(result->raw,gold+s*words,tau),
                   bad(result->final,gold+s*words,tau),f&1,!!(f&2),!!(f&4));
        }
    }
}
#else
void observe(int stage,const double *out) { (void)stage; (void)out; }
#if SPACE
// Track requested bytes, excluding allocator-internal overhead and the caller.
extern void *__real_malloc(size_t);
extern void *__real_calloc(size_t,size_t);
extern void *__real_realloc(void*,size_t);
extern void __real_free(void*);
static void *ptrs[256];
static size_t sizes[256],live,peak;
static int tracking;
static void update(void *old,void *p,size_t n) {
    if (!tracking) return;
    for(int i=0;i<256;i++) if(ptrs[i]==old) {
        live=live-sizes[i]+n;
        sizes[i]=n; ptrs[i]=p;
        if(live>peak) peak=live;
        return;
    }
    abort();
}
void *__wrap_malloc(size_t n) {
    void *p=__real_malloc(n); assert(p); update(NULL,p,n); return p;
}
void *__wrap_calloc(size_t a,size_t b) {
    void *p=__real_calloc(a,b); assert(p); update(NULL,p,a*b); return p;
}
void *__wrap_realloc(void *old,size_t n) {
    void *p=__real_realloc(old,n); assert(p); update(old,p,n); return p;
}
void __wrap_free(void *p) { if(p) update(p,NULL,0); __real_free(p); }

static unsigned char stack[STACK] __attribute__((aligned(64)));
static ucontext_t here, there;
static int mode;
static void calls(void) {
    if(mode<0) return;
    for(int s=first;s<last;s++) work(s,mode);
}
static size_t water(int force) {
    mode=force;
    memset(stack,0xa5,STACK);
    assert(getcontext(&there)==0);
    there.uc_link=&here;
    there.uc_stack.ss_sp=stack; there.uc_stack.ss_size=STACK;
    makecontext(&there,calls,0);
    assert(!swapcontext(&here,&there));
    int i=0;
    while(i<STACK && stack[i]==0xa5) i++;
    assert(i>0);
    return STACK-i;
}
#else
static uint64_t now(void) {
    struct timespec t;
    assert(clock_gettime(CLOCK_MONOTONIC_RAW,&t)==0);
    return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;
}
static void timing(void) {
    int force, reps, start;
    while(scanf("%d%d%d",&force,&reps,&start)==3) {
        for(int i=0;i<reps;i++) {
            int s=first+(i+start)%(last-first);
            uint64_t t=now();
            int f=work(s,force);
            uint64_t dt=now()-t;
            if(memcmp(delivery(),gold+s*words,words*8) || (force && !(f&2))) exit(7);
            printf("%d %lu %d\n",s,(unsigned long)dt,f);
        }
        fflush(stdout);
    }
}
#endif
#endif

int main(int argc,char **argv) {
    assert(argc==11 && sizeof(double)==8);
    struct rlimit core={0,0};
    assert(!setrlimit(RLIMIT_CORE,&core));
    cnn=atoi(argv[1]); int n=atoi(argv[2]);
    first=atoi(argv[3]); last=atoi(argv[4]); native=atoi(argv[5]);
    double tau=atof(argv[8]);
    assert(first>=0 && last<=N && first<last && n>=1 && n<=64);
    words=cnn?10:n*n;
    size_t nx=cnn?N*256:N*5*n*n, nw=cnn?72:0, nf=cnn?5120:0;
    double *x=aligned_alloc(64,((nx+nw+nf+N*words)*8+63)&~(size_t)63);
    FILE *file=fopen("../input.bin","rb");
    assert(file && x && fread(x,8,nx+nw+nf+N*words,file)==nx+nw+nf+N*words && fgetc(file)==EOF);
    fclose(file);
    gold=x+nx+nw+nf;
#if PROBE
    result=mmap(NULL,sizeof(Result),PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS,-1,0);
    assert(result!=MAP_FAILED);
#elif SPACE
    tracking=1;
#endif
    initialize(x,x+nx,x+nx+nw,n,atof(argv[6]),atof(argv[7]),tau);
    for (int s=0;s<N;s++) {
        int f=work(s,0);
        if ((f&1) || memcmp(delivery(),gold+s*words,words*8)) {
            fprintf(stderr,"clean output mismatch at %d flags=%d\n",s,f);
            return 3;
        }
    }
#if PROBE
    if(!strcmp(argv[9],"profile")) profile();
    else campaign(atoi(argv[10]),tau);
#elif SPACE
    size_t base=water(-1);
    printf("force,heap_peak,stack_water,empty_water\n");
    for (int i=0;i<=!native;i++) {
        peak=live;
        size_t stack_peak=water(i);
        printf("%d,%zu,%zu,%zu\n",i,peak,stack_peak,base);
    }
#else
    timing();
#endif
    return 0;
}

