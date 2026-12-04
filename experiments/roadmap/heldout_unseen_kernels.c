// heldout_unseen_kernels.c — 冻结编译器盲测集（Held-out Unseen Suite）
// 包含 12 个在 AdaptiveFTPass 开发期从未出现过的外部空天/星上AI/科学计算算子：
//   - 8 个理论可降阶正例（横跨双线性、链式、前缀同态、三角算子、批量张量、2D/3D Stencil、耦合求解）
//   - 4 个理论不可降阶反例（横跨半环无逆元、原位非对称递推、间接寻址稀疏访存、一阶矩阵向量无裕度）
#include <stdint.h>

// [Pos 1] 星上 ViT 自注意力分数缩并：S[M x N] = scale * Q[M x D] * K[N x D]^T（转置右操作数）
__attribute__((noinline))
void bench_ho_vit_qkt(int M, int N, int D, double scale,
                      const double *Q, const double *K, double *S) {
    for (int i = 0; i < M; ++i)
        for (int j = 0; j < N; ++j)
            S[i * N + j] = 0.0;
    for (int i = 0; i < M; ++i)
        for (int j = 0; j < N; ++j)
            for (int d = 0; d < D; ++d)
                S[i * N + j] += scale * Q[i * D + d] * K[j * D + d];
}

// [Pos 2] GNC 协方差双级状态转移：Tmp = F * P, P_out = Tmp * F^T
__attribute__((noinline))
void bench_ho_kalman_fpft(int n, const double *F, const double *P,
                          double *Tmp, double *P_out) {
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j) {
            Tmp[i * n + j] = 0.0;
            for (int k = 0; k < n; ++k)
                Tmp[i * n + j] += F[i * n + k] * P[k * n + j];
        }
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j) {
            P_out[i * n + j] = 0.0;
            for (int k = 0; k < n; ++k)
                P_out[i * n + j] += Tmp[i * n + k] * F[j * n + k];
        }
}

// [Pos 3] 相控阵/星敏经验协方差下三角更新：G[r,c] = beta*G[r,c] + alpha*sum_t X[r,t]*X[c,t] (c <= r)
__attribute__((noinline))
void bench_ho_array_gram(int m, int len, double alpha, double beta,
                         const double *X, double *G) {
    for (int r = 0; r < m; ++r) {
        for (int c = 0; c <= r; ++c)
            G[r * m + c] *= beta;
        for (int t = 0; t < len; ++t)
            for (int c = 0; c <= r; ++c)
                G[r * m + c] += alpha * X[r * len + t] * X[c * len + t];
    }
}

// [Pos 4] 姿态控制上三角增益原位更新：U[i,j] = gamma * (U[i,j] + sum_{k>i} R[k,i]*U[k,j])
__attribute__((noinline))
void bench_ho_tri_gain(int m, int n, double gamma, const double *R, double *U) {
    for (int i = 0; i < m; ++i) {
        for (int j = 0; j < n; ++j) {
            for (int k = i + 1; k < m; ++k)
                U[i * n + j] += R[k * m + i] * U[k * n + j];
            U[i * n + j] = gamma * U[i * n + j];
        }
    }
}

// [Pos 5] 多头注意力批量输出投影：O[b, h, p] = sum_d Ctx[b, h, d] * W[d, p]
__attribute__((noinline))
void bench_ho_mha_outproj(int B, int H, int D, const double *Ctx,
                          const double *W, double *O, double *slice) {
    double (*ctx3)[H][D] = (double (*)[H][D])Ctx;
    double (*w2)[D] = (double (*)[D])W;
    double (*out3)[H][D] = (double (*)[H][D])O;
    for (int b = 0; b < B; ++b) {
        for (int h = 0; h < H; ++h) {
            for (int p = 0; p < D; ++p) {
                slice[p] = 0.0;
                for (int d = 0; d < D; ++d)
                    slice[p] += ctx3[b][h][d] * w2[d][p];
            }
            for (int p = 0; p < D; ++p)
                out3[b][h][p] = slice[p];
        }
    }
}

// [Pos 6] 星载散热板二维耗散拉普拉斯乒乓演化（新系数 c0=0.12, c1=0.22，非方阵 nx x ny）
__attribute__((noinline))
void bench_ho_plate_diff2d(int steps, int nx, int ny, double *uA, double *uB) {
    double (*A)[ny] = (double (*)[ny])uA;
    double (*B)[ny] = (double (*)[ny])uB;
    for (int t = 0; t < steps; ++t) {
        for (int i = 1; i < nx - 1; ++i)
            for (int j = 1; j < ny - 1; ++j)
                B[i][j] = 0.12 * A[i][j] +
                          0.22 * (A[i - 1][j] + A[i + 1][j] + A[i][j - 1] + A[i][j + 1]);
        for (int i = 1; i < nx - 1; ++i)
            for (int j = 1; j < ny - 1; ++j)
                A[i][j] = 0.12 * B[i][j] +
                          0.22 * (B[i - 1][j] + B[i + 1][j] + B[i][j - 1] + B[i][j + 1]);
    }
}

// [Pos 7] 三维阻尼波导腔体乒乓 Stencil（新系数 c0=0.34, c1=0.10）
__attribute__((noinline))
void bench_ho_waveguide3d(int steps, int n, double *fA, double *fB) {
    double (*A)[n][n] = (double (*)[n][n])fA;
    double (*B)[n][n] = (double (*)[n][n])fB;
    for (int t = 0; t < steps; ++t) {
        for (int i = 1; i < n - 1; ++i)
            for (int j = 1; j < n - 1; ++j)
                for (int k = 1; k < n - 1; ++k)
                    B[i][j][k] = 0.34 * A[i][j][k] +
                                 0.10 * (A[i - 1][j][k] + A[i + 1][j][k] +
                                         A[i][j - 1][k] + A[i][j + 1][k] +
                                         A[i][j][k - 1] + A[i][j][k + 1]);
        for (int i = 1; i < n - 1; ++i)
            for (int j = 1; j < n - 1; ++j)
                for (int k = 1; k < n - 1; ++k)
                    A[i][j][k] = 0.34 * B[i][j][k] +
                                 0.10 * (B[i - 1][j][k] + B[i + 1][j][k] +
                                         B[i][j - 1][k] + B[i][j + 1][k] +
                                         B[i][j][k - 1] + B[i][j][k + 1]);
    }
}

// [Pos 8] 精密定轨法方程原位 LU 分解与前后回代求解：N_mat * dx = rhs
__attribute__((noinline))
void bench_ho_od_normal_eq(int n, double *N_mat, const double *rhs,
                           double *dx, double *y_tmp) {
    double (*A)[n] = (double (*)[n])N_mat;
    for (int i = 0; i < n; ++i) {
        for (int j = 0; j < i; ++j) {
            double w = A[i][j];
            for (int k = 0; k < j; ++k)
                w -= A[i][k] * A[k][j];
            A[i][j] = w / A[j][j];
        }
        for (int j = i; j < n; ++j) {
            double w = A[i][j];
            for (int k = 0; k < i; ++k)
                w -= A[i][k] * A[k][j];
            A[i][j] = w;
        }
    }
    for (int i = 0; i < n; ++i) {
        double w = rhs[i];
        for (int j = 0; j < i; ++j)
            w -= A[i][j] * y_tmp[j];
        y_tmp[i] = w;
    }
    for (int i = n - 1; i >= 0; --i) {
        double w = y_tmp[i];
        for (int j = i + 1; j < n; ++j)
            w -= A[i][j] * dx[j];
        dx[i] = w / A[i][i];
    }
}

// ---------------- 4 个理论不可降阶边界反例（验证 0% 误报与自动通用冗余兜底） ----------------

// [Neg 9 - 半环无加法逆元] 热带代数 min-plus 最短路松弛：D[i,j] = min_k (A[i,k] + B[k,j])
__attribute__((noinline))
void bench_ho_minplus_tropical(int n, const double *A, const double *B, double *D) {
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j) {
            double best = 1e30;
            for (int k = 0; k < n; ++k) {
                double cand = A[i * n + k] + B[k * n + j];
                if (cand < best) best = cand;
            }
            D[i * n + j] = best;
        }
}

// [Neg 10 - 原位非对称递归耦合] 单网格 Gauss-Seidel 逐点原位覆盖松弛
__attribute__((noinline))
void bench_ho_gauss_seidel_sor(int steps, int n, double *u) {
    double (*U)[n] = (double (*)[n])u;
    for (int t = 0; t < steps; ++t)
        for (int i = 1; i < n - 1; ++i)
            for (int j = 1; j < n - 1; ++j)
                U[i][j] = 0.20 * (U[i][j] + U[i - 1][j] + U[i + 1][j] +
                                  U[i][j - 1] + U[i][j + 1]);
}

// [Neg 11 - 间接寻址稀疏访存] CSR 稀疏矩阵向量乘：y[i] = sum_{p} val[p] * x[col[p]]
__attribute__((noinline))
void bench_ho_csr_spmv(int nrows, const int *row_ptr, const int *col_idx,
                       const double *val, const double *x, double *y) {
    for (int i = 0; i < nrows; ++i) {
        double s = 0.0;
        for (int p = row_ptr[i]; p < row_ptr[i + 1]; ++p)
            s += val[p] * x[col_idx[p]];
        y[i] = s;
    }
}

// [Neg 12 - 一阶访存无降阶裕度] 独立稠密矩阵-向量乘：y[i] = sum_j A[i,j] * x[j] (O(N^2) vs O(N^2))
__attribute__((noinline))
void bench_ho_dense_gemv(int m, int n, const double *A, const double *x, double *y) {
    for (int i = 0; i < m; ++i) {
        double s = 0.0;
        for (int j = 0; j < n; ++j)
            s += A[i * n + j] * x[j];
        y[i] = s;
    }
}
