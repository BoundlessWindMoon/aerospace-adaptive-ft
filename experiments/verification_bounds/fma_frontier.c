#include <math.h>
#include <float.h>
#include <fenv.h>
#include <assert.h>

_Static_assert(FLT_RADIX == 2 && FLT_MANT_DIG == 24 && FLT_MAX_EXP == 128,
               "Requires binary32 float");

void run(int n, int m, const float *a, const float *b, float *y) {
    assert(fegetround() == FE_TONEAREST);
    for (int k = 0; k < 2*m; ++k)
        for (int i = 0; i < n; ++i)
            for (int j = 0; j < n; ++j)
                if (k < m || i != j)
                    y[i*n+j] = fmaf(a[k*n+i], b[k*n+j], y[i*n+j]);
}

void column(int n, int k, const float *a, const float *b, float *y) {
    assert(fegetround() == FE_TONEAREST);
    for (int i = 0; i < n; ++i) {
        float acc = 0;
        for (int j = 0; j < k; ++j) acc = fmaf(a[i*k+j], b[j], acc);
        y[i] = acc;
    }
}
