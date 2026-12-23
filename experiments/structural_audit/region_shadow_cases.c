// Extra stores or a call during initialization may invalidate the saved value.
// Deliberately use different names and strides from the benchmark wrappers.
extern void touch(double *);
#define TEST(name, pitch, end, extra)                                            \
void bench_##name(double *c, const double *a, const double *b, double beta,       \
                  double *log) {                                                 \
    for (int i=0; i<4; ++i) {                                                    \
        for (int j=0; j<end; ++j) {                                              \
            extra;                                                               \
            c[i*pitch+j] *= beta;                                                \
        }                                                                        \
        for (int k=0; k<3; ++k)                                                  \
            for (int j=0; j<5; ++j)                                              \
                c[i*pitch+j] += a[i*3+k]*b[k*5+j];                               \
    }                                                                            \
}
TEST(dense, 5, 5, (void)0)
TEST(padded, 7, 5, (void)0)
TEST(shorter, 5, 4, (void)0)
TEST(exposed, 5, 5, log[i*5+j] = c[i*5+j])
TEST(called, 5, 5, touch(c+i*5+j))
