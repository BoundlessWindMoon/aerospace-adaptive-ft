"""Exact calculation for an additive linear sketch of the old C.

Given row and column sums, compare e_i v^T and e_j v^T for v of sum
zero. Their difference is invisible to both. Injectivity on this (n-1)
dimensional space is necessary for correction: choose AB=0, beta=1,
C_old=-E, observed C=0 in each world. Transposition gives m-1. This
lower bound assumes m,n >= 2 and arbitrary real C_old and line errors.

Pad to d=max(m,n), w=(0,...,d-1). Keep the first d-1 coordinates of
H(X)=Xw+X^T w. For a candidate difference X=u v^T with u=e_i-e_j,
H(X)=(w^T u)v+(w^T v)u sums to zero, so the omitted entry is implied.
If H(X)=0, taking its inner product with w gives 2(w^T u)(w^T v)=0.
Thus w^T v=0 and v=0. Transposition leaves H unchanged. Noncancelling
lines are determined by ordinary sums (the two orientations can coincide
only on the very same singleton). This is an exact-real storage bound,
not a floating-point conditioning or bit-complexity result.
"""
from itertools import product


def lines(m, n):
    for axis, count, length in [('row', m, n), ('col', n, m)]:
        for index in range(count):
            for v in product((-1, 0, 1), repeat=length):
                if any(v):
                    yield axis, index, v


def verify(m, n):
    d = max(m, n)
    plain, extra = {}, {}
    for axis, index, v in lines(m, n):
        e = [[0]*n for _ in range(m)]
        for t, a in enumerate(v):
            i, j = (index, t) if axis == 'row' else (t, index)
            e[i][j] = a
        key = tuple(map(sum, e)) + tuple(map(sum, zip(*e)))
        h = [0]*d
        for i, row in enumerate(e):
            for j, x in enumerate(row):
                h[i] += j*x
                h[j] += i*x
        val = tuple(map(tuple, e))
        plain.setdefault(key, set()).add(val)
        assert extra.setdefault((key, *h[:-1]), val) == val
    assert any(len(group)>1 for group in plain.values())
    print(f'{m}x{n}: {len(extra)} distinct errors, '
          f'{sum(len(g)>1 for g in plain.values())} ambiguous ordinary observations, '
          f'0 ambiguous with {d-1} extra scalars')


if __name__ == '__main__':
    for m, n in [(2, 2), (2, 6), (6, 2), (4, 5), (5, 4), (5, 5)]:
        verify(m, n)
