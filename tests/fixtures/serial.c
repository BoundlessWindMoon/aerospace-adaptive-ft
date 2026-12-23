// Three dependent products. All matrices are rectangular, dense and disjoint.
void serial(int m, int k, int p, int r, int n,
            double *A, double *B, double *C, double *D,
            double *P, double *Q, double *Y) {
    for (int i=0; i<m; ++i)
        for (int j=0; j<p; ++j) {
            P[i*p+j] = 0;
            for (int t=0; t<k; ++t)
                P[i*p+j] += A[i*k+t]*B[t*p+j];
        }
    for (int i=0; i<m; ++i)
        for (int j=0; j<r; ++j) {
            Q[i*r+j] = 0;
            for (int t=0; t<p; ++t)
                Q[i*r+j] += P[i*p+t]*C[t*r+j];
        }
    for (int i=0; i<m; ++i)
        for (int j=0; j<n; ++j) {
            Y[i*n+j] = 0;
            for (int t=0; t<r; ++t)
                Y[i*n+j] += Q[i*r+t]*D[t*n+j];
        }
}
