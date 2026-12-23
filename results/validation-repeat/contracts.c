void covariance_flat(int m, int k, double *A, double *P, double *T, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<k; ++j) {
        T[i*k+j] = 0;
        for (int t=0; t<k; ++t) T[i*k+j] += A[i*k+t] * P[t*k+j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<m; ++j) {
        Y[i*m+j] = 0;
        for (int t=0; t<k; ++t) Y[i*m+j] += T[i*k+t] * A[j*k+t];
    }
}

void covariance_interchange(int m, int k, double *A, double *P, double *T, double *Y) {
    for (int j=0; j<k; ++j) for (int i=0; i<m; ++i) {
        T[i*k+j] = 0;
        for (int t=0; t<k; ++t) T[i*k+j] += A[i*k+t] * P[t*k+j];
    }
    for (int j=0; j<m; ++j) for (int i=0; i<m; ++i) {
        Y[i*m+j] = 0;
        for (int t=0; t<k; ++t) Y[i*m+j] += T[i*k+t] * A[j*k+t];
    }
}

void covariance_split(int m, int k, double *A, double *P, double *T, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<k; ++j) T[i*k+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<k; ++j) for (int t=0; t<k; ++t) T[i*k+j] += A[i*k+t] * P[t*k+j];
    for (int i=0; i<m; ++i) for (int j=0; j<m; ++j) Y[i*m+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<m; ++j) for (int t=0; t<k; ++t) Y[i*m+j] += T[i*k+t] * A[j*k+t];
}

void covariance_reorder(int m, int k, double *A, double *P, double *T, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<k; ++j) T[i*k+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<k; ++t) for (int j=0; j<k; ++j) T[i*k+j] += A[i*k+t] * P[t*k+j];
    for (int i=0; i<m; ++i) for (int j=0; j<m; ++j) Y[i*m+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<k; ++t) for (int j=0; j<m; ++j) Y[i*m+j] += T[i*k+t] * A[j*k+t];
}

void covariance_vla(int m, int k, double A[m][k], double P[k][k], double T[m][k], double Y[m][m]) {
    for (int i=0; i<m; ++i) for (int j=0; j<k; ++j) {
        T[i][j] = 0;
        for (int t=0; t<k; ++t) T[i][j] += A[i][t] * P[t][j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<m; ++j) {
        Y[i][j] = 0;
        for (int t=0; t<k; ++t) Y[i][j] += T[i][t] * A[j][t];
    }
}

void covariance_tiled(int m, int k, double *A, double *P, double *T, double *Y) {
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<k; ++j) {
        T[i*k+j] = 0;
        for (int t=0; t<k; ++t) T[i*k+j] += A[i*k+t] * P[t*k+j];
    }
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<m; ++j) {
        Y[i*m+j] = 0;
        for (int t=0; t<k; ++t) Y[i*m+j] += T[i*k+t] * A[j*k+t];
    }
}

void normal_flat(int m, int k, int n, double *A, double *X, double *T, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        T[i*n+j] = 0;
        for (int t=0; t<k; ++t) T[i*n+j] += A[i*k+t] * X[t*n+j];
    }
    for (int i=0; i<k; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += A[t*k+i] * T[t*n+j];
    }
}

void normal_interchange(int m, int k, int n, double *A, double *X, double *T, double *Y) {
    for (int j=0; j<n; ++j) for (int i=0; i<m; ++i) {
        T[i*n+j] = 0;
        for (int t=0; t<k; ++t) T[i*n+j] += A[i*k+t] * X[t*n+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<k; ++i) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += A[t*k+i] * T[t*n+j];
    }
}

void normal_split(int m, int k, int n, double *A, double *X, double *T, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) T[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) for (int t=0; t<k; ++t) T[i*n+j] += A[i*k+t] * X[t*n+j];
    for (int i=0; i<k; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<k; ++i) for (int j=0; j<n; ++j) for (int t=0; t<m; ++t) Y[i*n+j] += A[t*k+i] * T[t*n+j];
}

void normal_reorder(int m, int k, int n, double *A, double *X, double *T, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) T[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<k; ++t) for (int j=0; j<n; ++j) T[i*n+j] += A[i*k+t] * X[t*n+j];
    for (int i=0; i<k; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<k; ++i) for (int t=0; t<m; ++t) for (int j=0; j<n; ++j) Y[i*n+j] += A[t*k+i] * T[t*n+j];
}

void normal_vla(int m, int k, int n, double A[m][k], double X[k][n], double T[m][n], double Y[k][n]) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        T[i][j] = 0;
        for (int t=0; t<k; ++t) T[i][j] += A[i][t] * X[t][j];
    }
    for (int i=0; i<k; ++i) for (int j=0; j<n; ++j) {
        Y[i][j] = 0;
        for (int t=0; t<m; ++t) Y[i][j] += A[t][i] * T[t][j];
    }
}

void normal_tiled(int m, int k, int n, double *A, double *X, double *T, double *Y) {
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<n; ++j) {
        T[i*n+j] = 0;
        for (int t=0; t<k; ++t) T[i*n+j] += A[i*k+t] * X[t*n+j];
    }
    for (int b=0; b<k; b+=2) for (int i=b; i<k && i<b+2; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += A[t*k+i] * T[t*n+j];
    }
}

void right_chain_flat(int m, int p, int q, int k, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) {
        P[i*n+j] = 0;
        for (int t=0; t<k; ++t) P[i*n+j] += C[i*k+t] * D[t*n+j];
    }
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) {
        Q[i*n+j] = 0;
        for (int t=0; t<q; ++t) Q[i*n+j] += B[i*q+t] * P[t*n+j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<p; ++t) Y[i*n+j] += A[i*p+t] * Q[t*n+j];
    }
}

void right_chain_interchange(int m, int p, int q, int k, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int j=0; j<n; ++j) for (int i=0; i<q; ++i) {
        P[i*n+j] = 0;
        for (int t=0; t<k; ++t) P[i*n+j] += C[i*k+t] * D[t*n+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<p; ++i) {
        Q[i*n+j] = 0;
        for (int t=0; t<q; ++t) Q[i*n+j] += B[i*q+t] * P[t*n+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<m; ++i) {
        Y[i*n+j] = 0;
        for (int t=0; t<p; ++t) Y[i*n+j] += A[i*p+t] * Q[t*n+j];
    }
}

void right_chain_split(int m, int p, int q, int k, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) P[i*n+j] = 0;
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) for (int t=0; t<k; ++t) P[i*n+j] += C[i*k+t] * D[t*n+j];
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) Q[i*n+j] = 0;
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) for (int t=0; t<q; ++t) Q[i*n+j] += B[i*q+t] * P[t*n+j];
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) for (int t=0; t<p; ++t) Y[i*n+j] += A[i*p+t] * Q[t*n+j];
}

void right_chain_reorder(int m, int p, int q, int k, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) P[i*n+j] = 0;
    for (int i=0; i<q; ++i) for (int t=0; t<k; ++t) for (int j=0; j<n; ++j) P[i*n+j] += C[i*k+t] * D[t*n+j];
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) Q[i*n+j] = 0;
    for (int i=0; i<p; ++i) for (int t=0; t<q; ++t) for (int j=0; j<n; ++j) Q[i*n+j] += B[i*q+t] * P[t*n+j];
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<p; ++t) for (int j=0; j<n; ++j) Y[i*n+j] += A[i*p+t] * Q[t*n+j];
}

void right_chain_vla(int m, int p, int q, int k, int n, double A[m][p], double B[p][q], double C[q][k], double D[k][n], double P[q][n], double Q[p][n], double Y[m][n]) {
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) {
        P[i][j] = 0;
        for (int t=0; t<k; ++t) P[i][j] += C[i][t] * D[t][j];
    }
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) {
        Q[i][j] = 0;
        for (int t=0; t<q; ++t) Q[i][j] += B[i][t] * P[t][j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        Y[i][j] = 0;
        for (int t=0; t<p; ++t) Y[i][j] += A[i][t] * Q[t][j];
    }
}

void right_chain_tiled(int m, int p, int q, int k, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int b=0; b<q; b+=2) for (int i=b; i<q && i<b+2; ++i) for (int j=0; j<n; ++j) {
        P[i*n+j] = 0;
        for (int t=0; t<k; ++t) P[i*n+j] += C[i*k+t] * D[t*n+j];
    }
    for (int b=0; b<p; b+=2) for (int i=b; i<p && i<b+2; ++i) for (int j=0; j<n; ++j) {
        Q[i*n+j] = 0;
        for (int t=0; t<q; ++t) Q[i*n+j] += B[i*q+t] * P[t*n+j];
    }
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<p; ++t) Y[i*n+j] += A[i*p+t] * Q[t*n+j];
    }
}

void fork_flat(int m, int k, int p, int q, int r, int n, double *A, double *B, double *C, double *D, double *V, double *T, double *E, double *F, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) {
        T[i*p+j] = 0;
        for (int t=0; t<k; ++t) T[i*p+j] += A[i*k+t] * B[t*p+j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<q; ++j) {
        E[i*q+j] = 0;
        for (int t=0; t<p; ++t) E[i*q+j] += T[i*p+t] * C[t*q+j];
    }
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) {
        F[i*n+j] = 0;
        for (int t=0; t<r; ++t) F[i*n+j] += D[i*r+t] * V[t*n+j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<q; ++t) Y[i*n+j] += E[i*q+t] * F[t*n+j];
    }
}

void fork_interchange(int m, int k, int p, int q, int r, int n, double *A, double *B, double *C, double *D, double *V, double *T, double *E, double *F, double *Y) {
    for (int j=0; j<p; ++j) for (int i=0; i<m; ++i) {
        T[i*p+j] = 0;
        for (int t=0; t<k; ++t) T[i*p+j] += A[i*k+t] * B[t*p+j];
    }
    for (int j=0; j<q; ++j) for (int i=0; i<m; ++i) {
        E[i*q+j] = 0;
        for (int t=0; t<p; ++t) E[i*q+j] += T[i*p+t] * C[t*q+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<q; ++i) {
        F[i*n+j] = 0;
        for (int t=0; t<r; ++t) F[i*n+j] += D[i*r+t] * V[t*n+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<m; ++i) {
        Y[i*n+j] = 0;
        for (int t=0; t<q; ++t) Y[i*n+j] += E[i*q+t] * F[t*n+j];
    }
}

void fork_split(int m, int k, int p, int q, int r, int n, double *A, double *B, double *C, double *D, double *V, double *T, double *E, double *F, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) T[i*p+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) for (int t=0; t<k; ++t) T[i*p+j] += A[i*k+t] * B[t*p+j];
    for (int i=0; i<m; ++i) for (int j=0; j<q; ++j) E[i*q+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<q; ++j) for (int t=0; t<p; ++t) E[i*q+j] += T[i*p+t] * C[t*q+j];
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) F[i*n+j] = 0;
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) for (int t=0; t<r; ++t) F[i*n+j] += D[i*r+t] * V[t*n+j];
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) for (int t=0; t<q; ++t) Y[i*n+j] += E[i*q+t] * F[t*n+j];
}

void fork_reorder(int m, int k, int p, int q, int r, int n, double *A, double *B, double *C, double *D, double *V, double *T, double *E, double *F, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) T[i*p+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<k; ++t) for (int j=0; j<p; ++j) T[i*p+j] += A[i*k+t] * B[t*p+j];
    for (int i=0; i<m; ++i) for (int j=0; j<q; ++j) E[i*q+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<p; ++t) for (int j=0; j<q; ++j) E[i*q+j] += T[i*p+t] * C[t*q+j];
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) F[i*n+j] = 0;
    for (int i=0; i<q; ++i) for (int t=0; t<r; ++t) for (int j=0; j<n; ++j) F[i*n+j] += D[i*r+t] * V[t*n+j];
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<q; ++t) for (int j=0; j<n; ++j) Y[i*n+j] += E[i*q+t] * F[t*n+j];
}

void fork_vla(int m, int k, int p, int q, int r, int n, double A[m][k], double B[k][p], double C[p][q], double D[q][r], double V[r][n], double T[m][p], double E[m][q], double F[q][n], double Y[m][n]) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) {
        T[i][j] = 0;
        for (int t=0; t<k; ++t) T[i][j] += A[i][t] * B[t][j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<q; ++j) {
        E[i][j] = 0;
        for (int t=0; t<p; ++t) E[i][j] += T[i][t] * C[t][j];
    }
    for (int i=0; i<q; ++i) for (int j=0; j<n; ++j) {
        F[i][j] = 0;
        for (int t=0; t<r; ++t) F[i][j] += D[i][t] * V[t][j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        Y[i][j] = 0;
        for (int t=0; t<q; ++t) Y[i][j] += E[i][t] * F[t][j];
    }
}

void fork_tiled(int m, int k, int p, int q, int r, int n, double *A, double *B, double *C, double *D, double *V, double *T, double *E, double *F, double *Y) {
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<p; ++j) {
        T[i*p+j] = 0;
        for (int t=0; t<k; ++t) T[i*p+j] += A[i*k+t] * B[t*p+j];
    }
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<q; ++j) {
        E[i*q+j] = 0;
        for (int t=0; t<p; ++t) E[i*q+j] += T[i*p+t] * C[t*q+j];
    }
    for (int b=0; b<q; b+=2) for (int i=b; i<q && i<b+2; ++i) for (int j=0; j<n; ++j) {
        F[i*n+j] = 0;
        for (int t=0; t<r; ++t) F[i*n+j] += D[i*r+t] * V[t*n+j];
    }
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<q; ++t) Y[i*n+j] += E[i*q+t] * F[t*n+j];
    }
}

void cross_flat(int m, int k, int p, int q, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) {
        P[i*p+j] = 0;
        for (int t=0; t<k; ++t) P[i*p+j] += A[i*k+t] * B[t*p+j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        Q[i*n+j] = 0;
        for (int t=0; t<q; ++t) Q[i*n+j] += C[i*q+t] * D[t*n+j];
    }
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += P[t*p+i] * Q[t*n+j];
    }
}

void cross_interchange(int m, int k, int p, int q, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int j=0; j<p; ++j) for (int i=0; i<m; ++i) {
        P[i*p+j] = 0;
        for (int t=0; t<k; ++t) P[i*p+j] += A[i*k+t] * B[t*p+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<m; ++i) {
        Q[i*n+j] = 0;
        for (int t=0; t<q; ++t) Q[i*n+j] += C[i*q+t] * D[t*n+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<p; ++i) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += P[t*p+i] * Q[t*n+j];
    }
}

void cross_split(int m, int k, int p, int q, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) P[i*p+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) for (int t=0; t<k; ++t) P[i*p+j] += A[i*k+t] * B[t*p+j];
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) Q[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) for (int t=0; t<q; ++t) Q[i*n+j] += C[i*q+t] * D[t*n+j];
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) for (int t=0; t<m; ++t) Y[i*n+j] += P[t*p+i] * Q[t*n+j];
}

void cross_reorder(int m, int k, int p, int q, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) P[i*p+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<k; ++t) for (int j=0; j<p; ++j) P[i*p+j] += A[i*k+t] * B[t*p+j];
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) Q[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<q; ++t) for (int j=0; j<n; ++j) Q[i*n+j] += C[i*q+t] * D[t*n+j];
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<p; ++i) for (int t=0; t<m; ++t) for (int j=0; j<n; ++j) Y[i*n+j] += P[t*p+i] * Q[t*n+j];
}

void cross_vla(int m, int k, int p, int q, int n, double A[m][k], double B[k][p], double C[m][q], double D[q][n], double P[m][p], double Q[m][n], double Y[p][n]) {
    for (int i=0; i<m; ++i) for (int j=0; j<p; ++j) {
        P[i][j] = 0;
        for (int t=0; t<k; ++t) P[i][j] += A[i][t] * B[t][j];
    }
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        Q[i][j] = 0;
        for (int t=0; t<q; ++t) Q[i][j] += C[i][t] * D[t][j];
    }
    for (int i=0; i<p; ++i) for (int j=0; j<n; ++j) {
        Y[i][j] = 0;
        for (int t=0; t<m; ++t) Y[i][j] += P[t][i] * Q[t][j];
    }
}

void cross_tiled(int m, int k, int p, int q, int n, double *A, double *B, double *C, double *D, double *P, double *Q, double *Y) {
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<p; ++j) {
        P[i*p+j] = 0;
        for (int t=0; t<k; ++t) P[i*p+j] += A[i*k+t] * B[t*p+j];
    }
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<n; ++j) {
        Q[i*n+j] = 0;
        for (int t=0; t<q; ++t) Q[i*n+j] += C[i*q+t] * D[t*n+j];
    }
    for (int b=0; b<p; b+=2) for (int i=b; i<p && i<b+2; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += P[t*p+i] * Q[t*n+j];
    }
}

void shared_gram_flat(int m, int k, int n, double *A, double *B, double *P, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        P[i*n+j] = 0;
        for (int t=0; t<k; ++t) P[i*n+j] += A[i*k+t] * B[t*n+j];
    }
    for (int i=0; i<n; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += P[t*n+i] * P[t*n+j];
    }
}

void shared_gram_interchange(int m, int k, int n, double *A, double *B, double *P, double *Y) {
    for (int j=0; j<n; ++j) for (int i=0; i<m; ++i) {
        P[i*n+j] = 0;
        for (int t=0; t<k; ++t) P[i*n+j] += A[i*k+t] * B[t*n+j];
    }
    for (int j=0; j<n; ++j) for (int i=0; i<n; ++i) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += P[t*n+i] * P[t*n+j];
    }
}

void shared_gram_split(int m, int k, int n, double *A, double *B, double *P, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) P[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) for (int t=0; t<k; ++t) P[i*n+j] += A[i*k+t] * B[t*n+j];
    for (int i=0; i<n; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<n; ++i) for (int j=0; j<n; ++j) for (int t=0; t<m; ++t) Y[i*n+j] += P[t*n+i] * P[t*n+j];
}

void shared_gram_reorder(int m, int k, int n, double *A, double *B, double *P, double *Y) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) P[i*n+j] = 0;
    for (int i=0; i<m; ++i) for (int t=0; t<k; ++t) for (int j=0; j<n; ++j) P[i*n+j] += A[i*k+t] * B[t*n+j];
    for (int i=0; i<n; ++i) for (int j=0; j<n; ++j) Y[i*n+j] = 0;
    for (int i=0; i<n; ++i) for (int t=0; t<m; ++t) for (int j=0; j<n; ++j) Y[i*n+j] += P[t*n+i] * P[t*n+j];
}

void shared_gram_vla(int m, int k, int n, double A[m][k], double B[k][n], double P[m][n], double Y[n][n]) {
    for (int i=0; i<m; ++i) for (int j=0; j<n; ++j) {
        P[i][j] = 0;
        for (int t=0; t<k; ++t) P[i][j] += A[i][t] * B[t][j];
    }
    for (int i=0; i<n; ++i) for (int j=0; j<n; ++j) {
        Y[i][j] = 0;
        for (int t=0; t<m; ++t) Y[i][j] += P[t][i] * P[t][j];
    }
}

void shared_gram_tiled(int m, int k, int n, double *A, double *B, double *P, double *Y) {
    for (int b=0; b<m; b+=2) for (int i=b; i<m && i<b+2; ++i) for (int j=0; j<n; ++j) {
        P[i*n+j] = 0;
        for (int t=0; t<k; ++t) P[i*n+j] += A[i*k+t] * B[t*n+j];
    }
    for (int b=0; b<n; b+=2) for (int i=b; i<n && i<b+2; ++i) for (int j=0; j<n; ++j) {
        Y[i*n+j] = 0;
        for (int t=0; t<m; ++t) Y[i*n+j] += P[t*n+i] * P[t*n+j];
    }
}
