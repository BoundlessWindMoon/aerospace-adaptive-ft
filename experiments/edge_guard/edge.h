#pragma once
#include <stdint.h>

enum policy { ORIGINAL, GLOBAL, STRIPE, PRODUCT, COPY, BOUNDED, CODED };
enum action { NORMAL, REPLAY, CERTIFIED, REJECT };
typedef struct {
    int action, side, stripe;
    long words, regenerated, replayed;
    int bound_exp;  // if certified, ||Y'-Y||_F <= 2^bound_exp
} report_t;
extern report_t report;

// One serial invocation. ReLU and tolerance are task declarations, never inferred.
void edge_begin(int policy, int relu, double tolerance);
void edge_open(int side, double *t, int rows, int cols, long ld,
               const double *a, const double *b, int inner, long lda, long ldb, double alpha);
int edge_close(int sides, double *y, const double *x, const double *z,
               int m, int n, int k, long ldy, long ldx, long ldz,
               double beta, const double *old, int has_initial);
