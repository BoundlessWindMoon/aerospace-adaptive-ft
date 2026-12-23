// A single persistent fault in one cell: the affected uses form a suffix.
// At an output where GOOD equals OBSERVED but BAD would differ, all preceding
// uses must have read a good cell. Equality alone is insufficient (masking).
// The original scalar kernel uses increasing k with no contraction.
static void reverse_repair(int policy, int side, int line, int pivot, uint64_t mask,
                           double *y, const double *x, const double *z,
                           int m,int n,int k,long ly,long lx,long lz,double beta,
                           const double *old,int initial) {
    int can_probe=1;
    for (int pos=(side?m:n)-1;pos>=0;pos--) {
        int i=side?pos:line,j=side?line:pos;
        const double *row=x+i*lx,*col=z+j;
        double acc=initial?beta*old[(long)i*n+j]:0;
        double good=side?col[pivot*lz]:row[pivot];
        double bad=number(bits(good)^mask);
        double other=side?row[pivot]:col[pivot*lz];
        double ga=good*other, ba=bad*other;
        if (bits(ga)==bits(ba)) continue;
        for (int t=0;t<pivot;t++) acc+=row[t]*col[t*lz];
        double prefix=acc;
        acc+=ga;
        for (int t=pivot+1;t<k;t++) acc+=row[t]*col[t*lz];
        report.replayed++;
        if (bits(y[i*ly+j])!=bits(acc)) {
            y[i*ly+j]=acc;
            continue;
        }
        if (policy==EQUAL_STOP) break; // unsound control, exercised separately
        if (!can_probe) continue;
        double alt=prefix+ba;
        for (int t=pivot+1;t<k;t++) alt+=row[t]*col[t*lz];
        report.extra_terms+=k-pivot;
        if (bits(alt)!=bits(acc)) break;
        if (policy==ONCE) can_probe=0;
    }
}
