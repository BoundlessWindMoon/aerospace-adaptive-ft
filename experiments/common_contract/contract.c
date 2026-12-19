/* Reuse the exact same operand arrays, tile ABI and integer oracle. */
#include "../sharing_bound/bench.c"

static inline double sum8(const double *p) {
    return _mm512_reduce_add_pd(_mm512_load_pd(p));
}
static inline double rowsum(const double *p) {
    __m512d a=_mm512_setzero_pd();
    for(int j=0;j<N;j+=8) a=_mm512_add_pd(a,_mm512_load_pd(p+j));
    return _mm512_reduce_add_pd(a);
}
static __attribute__((noinline)) int global_sum(void) {
    _Alignas(64) double a[K]={0};
    double predicted=0,observed=0;
    for(int i=0;i<M;i++){
        for(int k=0;k<K;k++) a[k]+=A[i][k];
        observed+=rowsum(C[i]);
    }
    for(int k=0;k<K;k++) predicted+=a[k]*rowsum(B[k]);
    return predicted!=observed;
}
static __attribute__((noinline)) int rows(void) {
    _Alignas(64) double b[K];
    for(int k=0;k<K;k++) b[k]=rowsum(B[k]);
    for(int i=0;i<M;i++){
        __m512d s=_mm512_setzero_pd();
        for(int k=0;k<K;k+=8)
            s=_mm512_fmadd_pd(_mm512_load_pd(A[i]+k),_mm512_load_pd(b+k),s);
        if(rowsum(C[i])!=_mm512_reduce_add_pd(s)) return 1;
    }
    return 0;
}
static __attribute__((noinline)) int columns(void) {
    _Alignas(64) double a[K]={0},ref[N]={0},obs[N]={0};
    for(int i=0;i<M;i++){
        for(int k=0;k<K;k++) a[k]+=A[i][k];
        for(int j=0;j<N;j++) obs[j]+=C[i][j];
    }
    for(int k=0;k<K;k++)
        for(int j=0;j<N;j++) ref[j]+=a[k]*B[k][j];
    for(int j=0;j<N;j++) if(obs[j]!=ref[j]) return 1;
    return 0;
}

/* Independent equal-weight sums, using the residue of each row and the
   column within the 16-column tile. All intermediates are exact integers. */
static inline void fold(const double *p, double *out) {
    __m512d a=_mm512_setzero_pd(),b=a;
    for(int j=0;j<N;j+=16){
        a=_mm512_add_pd(a,_mm512_load_pd(p+j));
        b=_mm512_add_pd(b,_mm512_load_pd(p+j+8));
    }
    _mm512_store_pd(out,a);
    _mm512_store_pd(out+8,b);
}
static inline int grouped(int size) {
    _Alignas(64) double ar[4][K]={{0}},ref[16]={0},obs[16]={0},v[16];
    for(int i=0;i<M;i++){
        int u=i%4;
        for(int k=0;k<K;k++) ar[u][k]+=A[i][k];
        fold(C[i],v);
        if(size==4) {
            obs[u]+=sum8(v);
            obs[u^1]+=sum8(v+8);
        } else {
            for(int j=0;j<16;j++) obs[j]+=v[j^u];
        }
    }
    for(int k=0;k<K;k++){
        fold(B[k],v);
        if(size==4){
            double a=sum8(v),b=sum8(v+8);
            for(int u=0;u<4;u++){
                ref[u]+=ar[u][k]*a;
                ref[u^1]+=ar[u][k]*b;
            }
        } else {
            for(int u=0;u<4;u++)
                for(int j=0;j<16;j++) ref[j]+=ar[u][k]*v[j^u];
        }
    }
    for(int j=0;j<size;j++) if(obs[j]!=ref[j]) return 1;
    return 0;
}
static __attribute__((noinline)) int verify_group4(void){return grouped(4);}
static __attribute__((noinline)) int verify_group16(void){return grouped(16);}
static int execute(tile fn,int check,int id,int rem) {
    for(int i=0;i<M;i+=4) for(int j=0;j<N;j+=16)
        if(fn(&C[i][j],A[i],&B[0][j],NULL,(i==0 && j==0)?id:-1,rem,mask)) return 1;
    switch(check){
        case 1:return rows();
        case 2:return verify_group4();
        case 3:return verify_group16();
        case 4:return rows() || columns();
        case 5:return global_sum();
        default:return 0;
    }
}

/* Put opposite coefficients in a single row of B or column of A. */
void opposed(int on_a,int p,int q) {
    for(int i=0;i<M;i++) for(int k=0;k<K;k++) A[i][k]=0;
    for(int k=0;k<K;k++) for(int j=0;j<N;j++) B[k][j]=0;
    if(on_a){
        A[0][0]=1;
        B[0][p]=1; B[0][q]=-1;
    } else {
        B[0][0]=1;
        A[p][0]=1; A[q][0]=-1;
    }
    for(int i=0;i<M;i++) for(int j=0;j<N;j++) Y[i][j]=A[i][0]*B[0][j];
}

/* -1 = alarm. Otherwise return the number of wrong outputs released. */
int test_case(tile fn,int check,int id,int rem,int lane) {
    for(int l=0;l<8;l++) mask[l]=(lane<0 || lane==l)?UINT64_C(1)<<63:0;
    if(execute(fn,check,id,rem)) return -1;
    int errors=0;
    for(int i=0;i<M;i++) for(int j=0;j<N;j++) errors+=C[i][j]!=Y[i][j];
    return errors;
}
double elapsed(tile fn,int check,int count) {
    uint64_t start=now();
    for(int rep=0;rep<count;rep++)
        if(execute(fn,check,-1,0)) return -1.;
    uint64_t dt=now()-start;
    for(int i=0;i<M;i++) for(int j=0;j<N;j++) if(C[i][j]!=Y[i][j]) return -2.;
    return (double)dt/(1000.*count);
}
