// 真假保护复现实验：表达式级标量影链的折叠与存活（SURVIVAL_CONDITIONS §8 机理复现）。
// 三构建：
//   native      单链（基线，预期 fmadd 系计数 N）
//   shadow      影链与原链共享全部叶子（同 SSA 值），无防折叠构造
//               —— 预期被 -O3 GVN/CSE 表达式级折叠（假保护：计数≈N）
//   launder     影链叶子经带副作用的空内联汇编（与 pass 的存活构造同一机理）
//               —— 预期存活（真保护：计数≈2N）
// 用法：clang-15 -O3 -march=native -S fake_protection_demo.c -o out.s -DBUILD_<X>
#include <stddef.h>

#ifdef BUILD_LAUNDER
#define LAUNDER(v) __asm__ volatile("" : "+x"(v) :: "memory")
#else
#define LAUNDER(v) ((void)0)
#endif

#define KN 24

__attribute__((noinline))
double kern(const double *x, double a, double b) {
    double s0 = 0.0, s1 = 0.0;
#pragma clang loop unroll(full)
    for (int i = 0; i < KN; i++) {
        double v0 = a * x[i] + b;          // 原计算链
        s0 += v0;
#ifndef BUILD_NATIVE
        double xi = x[i], ai = a, bi = b;  // 影链叶子：默认与原链同值
        LAUNDER(xi); LAUNDER(ai); LAUNDER(bi);
        double v1 = ai * xi + bi;          // 影链（无构造时与 v0 逐位相同）
        s1 += v1;
#endif
    }
#ifndef BUILD_NATIVE
    s0 += (s1 != s0) ? 1.0 : 0.0;          // 比对结果计入返回，防影链被判死
#endif
    return s0;
}

int main(void) {
    static double x[256];
    for (int i = 0; i < 256; i++) x[i] = 1.0 / (i + 1);
    double s = kern(x, 1.0000001, 1e-9);
    return (int)s;
}
