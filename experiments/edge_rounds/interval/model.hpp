#pragma once
#include "atft_runtime.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <vector>

using Word=uint64_t;
static inline Word raw(double x) {
    Word u;
    memcpy(&u,&x,8);
    return u;
}
static inline double real(Word u) {
    double x;
    memcpy(&x,&u,8);
    return x;
}
static inline Word fold(Word u) { return u+(u>>32); }
static void setup() {
    unsetenv("ATFT_ABFT_COLCHECK");
    unsetenv("ATFT_ABFT_KAPPA");
    atft_abft_set(1,0);
}
static bool check(double *y,const double *a,const double *b,int m,int n,int k,bool rc) {
    auto before=g_atft_abft.flagged;
    auto fn=rc?atft_abft_check_matrix_const_rc:atft_abft_check_matrix_const;
    fn(y,a,b,m,n,k,n,k,n,1.,0.);
    return g_atft_abft.flagged!=before;
}
