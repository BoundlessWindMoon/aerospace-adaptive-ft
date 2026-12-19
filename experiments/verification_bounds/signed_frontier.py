"""All 512 targets, each of 130816 pairs, with exact Gram determinants."""
from itertools import product
from fractions import Fraction
import numpy as np
from incidence_search import save


def verify():
    vectors = []
    for zero in range(8):
        for signs in product([-1, 1], repeat=6):
            w = [1, *signs]
            w.insert(zero, 0)
            vectors.append(w)
    p = np.array(vectors, dtype=np.int64).T
    n = p.shape[1]
    assert n == 512 and np.array_equal(p @ p.T, 448*np.eye(8, dtype=int))
    G = p.T @ p
    assert np.all(np.diag(G) == 7)
    # squared distances to a line (hot target) and a plane (cold target)
    D = 49 - G**2
    pair = D[np.triu_indices(n, 1)]
    assert np.all(8*pair > 7*7)
    rows = []
    for a in range(7):
        i, j = np.where(np.triu(abs(G) == a, 1))
        best = 7**3
        for start in range(0, len(i), 256):
            x, y = i[start:start+256], j[start:start+256]
            u, v = G[x], G[y]
            det = 343 + 2*G[x,y,None]*u*v - 7*(a*a + u*u + v*v)
            det[np.arange(len(x)), x] = 343
            det[np.arange(len(y)), y] = 343
            best = min(best, int(det.min()))
        den = 49-a*a
        assert best*72 > den*7  # dist^2 > 7/72, i.e. 1.5*dist > sqrt(7/8)/2
        if len(i):
            rows.append(dict(abs_inner=a, pairs=len(i), cold_targets=len(i)*(n-2),
                             hot_dist_sq=str(Fraction(den,7)),
                             min_cold_dist_sq=str(Fraction(best,den))))
    assert sum(r['pairs'] for r in rows) == n*(n-1)//2
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    rows = verify()
    save('fma_signed', rows)
    print(sum(r['cold_targets'] for r in rows), "cold projections verified")
