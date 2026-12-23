// Scalar reductions of the verified matrix shapes. Sticky array per side,
// serial and reused across invocations, like the existing ABFT scratch.
typedef struct { int i,j; } point_t;
static point_t *dirty;
static uint64_t *expected[2];
static int lines[2],dirty_len,dirty_cap,watch_failed,active;
static void observe_open(const saved_t *s,int side) {
    int n=side?s->cols:s->rows;
    active|=1<<side;
    if(lines[side]<n) {
        uint64_t *p=realloc(expected[side],8L*n);
        if(!p) { watch_failed=1; return; }
        expected[side]=p; lines[side]=n;
    }
    memset(expected[side],0,8L*n);
    fold(s->t,s->rows,s->cols,s->ld,side?NULL:expected[0],side?expected[1]:NULL,NULL);
    report.words+=n;
}
static __attribute__((cold,noinline)) void note(int i,int j) {
    if (dirty_len==dirty_cap) {
        if (dirty_cap>=(1<<29)) { watch_failed=1; return; }
        int n=dirty_cap?2*dirty_cap:16;
        void *p=realloc(dirty,n*sizeof(point_t));
        if(!p) { watch_failed=1; return; }
        dirty=p; dirty_cap=n;
    }
    dirty[dirty_len++]=(point_t){i,j};
}
__attribute__((always_inline))
void check_output_use(long i,long j,uint64_t observed) {
    if (watch_failed || !active) return;
    uint64_t good=0;
    if (active&1) good^=expected[0][i];
    if (active&2) good^=expected[1][j];
    if (__builtin_expect(good!=observed,0)) note(i,j);
}
