// Same reduction expression, different sets of executed stores.
#define KERNEL(name, init_n, init_if, outer_if, inner_if, offset)             \
void bench_##name(double *restrict c, const double *restrict a,               \
                  const double *restrict b) {                                \
    for (int i=0; i<4; ++i) {                                                 \
        for (int j=0; j<(init_n); ++j)                                       \
            if (init_if) c[5*i+j]=0;                                          \
        for (int k=0; k<3; ++k)                                              \
            if (outer_if)                                                     \
                for (int j=0; j<5; ++j)                                      \
                    if (inner_if) c[5*i+j]+=a[3*i+k+(offset)]*b[5*k+j];      \
    }                                                                         \
}
KERNEL(full,      5, 1,    1,    1,    0)
KERNEL(shortinit, 4, 1,    1,    1,    0)
KERNEL(maskinit,  5, i!=j, 1,    1,    0)
KERNEL(skipk,     5, 1,    k!=1, 1,    0)
KERNEL(masked,    5, 1,    1,    i!=j, 0)
KERNEL(shift,     5, 1,    1,    1,    1)

void bench_scaled(double *restrict c, const double *restrict a,
                  const double *restrict b, double beta) {
    for (int i=0; i<4; ++i) {
        for (int j=0; j<5; ++j) c[i*5+j]*=beta;
        for (int k=0; k<3; ++k)
            for (int j=0; j<5; ++j)
                c[i*5+j]+=a[3*i+k]*b[5*k+j];
    }
}
