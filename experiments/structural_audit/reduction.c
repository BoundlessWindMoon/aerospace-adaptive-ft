// Same iteration domains and addresses, different arithmetic.
#define REDUCE(name, M, N, K, term)                                           \
void bench_##name(double *restrict c, const double *restrict a,               \
                  const double *restrict b, double alpha, double beta) {       \
    for (int i=0; i<M; ++i) {                                                \
        for (int j=0; j<N; ++j) c[i*N+j]=0;                                  \
        for (int k=0; k<K; ++k)                                              \
            for (int j=0; j<N; ++j)                                          \
                c[i*N+j] += (term);                                          \
    }                                                                         \
}
#define A a[i*K+k]
#define B b[k*N+j]
#define M 8
#define N 8
#define K 8
REDUCE(mul, M,N,K, A*B)
REDUCE(swap,M,N,K, B*A)
REDUCE(scale,M,N,K, alpha*A*B)
REDUCE(add, M,N,K, A+B)
REDUCE(bias,M,N,K, A*B+alpha)
REDUCE(two, M,N,K, alpha*A*beta*B)
#undef M
#undef N
#undef K
#define GEMM(name, m,n,d) REDUCE(name, m,n,d, a[i*(d)+k] * b[k*(n)+j])
GEMM(square,64,64,64)
GEMM(short_m,4,256,256)
GEMM(short_n,256,4,256)
GEMM(short_k,256,256,4)
GEMM(boundary,24,24,24)

void bench_mixed(double *restrict c, const double *restrict a,
                 const double *restrict b, double *restrict d) {
    for (int i=0;i<24;i++) {
        for (int j=0;j<24;j++) c[i*24+j]=0;
        for (int k=0;k<24;k++)
            for (int j=0;j<24;j++) c[i*24+j]+=a[i*24+k]*b[k*24+j];
    }
    for (int i=0;i<8;i++) {
        for (int j=0;j<8;j++) d[i*8+j]=0;
        for (int k=0;k<8;k++)
            for (int j=0;j<8;j++) d[i*8+j]+=a[i*8+k]*b[k*8+j];
    }
}

void bench_dynamic(double *restrict c, const double *restrict a,
                   const double *restrict b, int m) {
    for (int i=0;i<m;i++) {
        for (int j=0;j<64;j++) c[i*64+j]=0;
        for (int k=0;k<64;k++)
            for (int j=0;j<64;j++) c[i*64+j]+=a[i*64+k]*b[k*64+j];
    }
}
