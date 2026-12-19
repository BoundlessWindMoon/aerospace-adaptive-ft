"""Two high-scale rows. Exact subset coverage and a floating-point replay."""
import ctypes
from fractions import Fraction
from itertools import combinations
from math import comb
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import numpy as np
from fma_frontier import A, U, P, K, E, pairwise
from incidence_search import save


def masks(n):
    q = 1
    while comb(q, q//2) < n:
        q += 1
    words = [sum(1 << j for j in z) for z in combinations(range(q), q//2)][:n]
    return q, words


def cover(n):
    q, words = masks(n)
    # A row is not covered iff every 1 in its word lies in the intersection.
    # Mark every superset of each word. This checks all triples at once.
    bad = [False] * (1 << q)
    for w in words:
        bad[w] = True
    for j in range(q):
        for i in range(1 << q):
            if i & (1 << j):
                bad[i] |= bad[i ^ (1 << j)]
    count = 0
    for u, v in combinations(words, 2):
        assert not bad[u & v]
        count += 1
    assert count == comb(n, 2)
    # Exact check of the signed, convex-test lower bound via ball packing.
    # n^(1/d) <= (1+1/d)*(1+2*d*(n+1)/n) is necessary.
    d = 1
    while n * (d*n)**d > ((d+1)*(n+2*d*(n+1)))**d:
        d += 1
    return dict(n=n, contexts=count, binary_fixed=q, adaptive=2,
                fixed_signed_rank_lower=max(d, 2),
                binary_gate_upper=K*q, adaptive_gates=K*2,
                rank_gate_lower=K*max(d, 2))


def replay(column, n, x, y):
    q, words = masks(n)
    scale = np.full(n, 1/(2*n), dtype='f')
    scale[[x,y]] = 1
    a = np.full((n, K), U, dtype='f')
    a[:, 0] = A
    a *= scale[:, None]
    b = np.ones(K, dtype='f')
    b[0] = A
    out = np.empty(n, dtype='f')
    column(n, K, a.ctypes.data, b.ctypes.data, out.ctypes.data)
    ref = np.sum(a.astype('d') * b, axis=1)
    assert np.array_equal(out, scale * P)
    assert np.array_equal(out - ref, -E * scale)
    fixed = np.array([[(w >> j) & 1 for w in words] for j in range(q)])
    adaptive = np.zeros((2, n), dtype=int)
    adaptive[0, x] = 1
    adaptive[1] = 1 - adaptive[0]
    broken = np.array([np.arange(n) % 2 == j for j in range(2)])
    rows = []
    for name, tests in [('fixed',fixed),('adaptive',adaptive),('parity',broken)]:
        # Independent reference: K products per channel after row projection.
        r = pairwise(pairwise(tests[:, None, :] * a.T) * b)
        t = E * pairwise(tests * scale)
        assert np.array_equal(pairwise(tests*out) - r, -t)
        # The largest useful subset has at most one high-scale row. The
        # proof uses the clean mass bound on ALL subsets, also the unused ones.
        gamma = Fraction(32, 2**53 - 32)
        pad = Fraction(1, 2**42)
        assert gamma * 9 < pad
        assert 2 * pad + gamma * 3 * Fraction(E) < 2 * Fraction(E) / n
        threshold = t + float(pad)
        assert np.array_equal(threshold - t, np.full(len(t), float(pad)))
        counts = []
        for delta in (3*E, -3*E):
            misses = 0
            for i in range(n):
                z = out.copy()
                z[i] = np.float32(float(out[i])+delta)
                assert float(z[i])-float(out[i]) == delta
                misses += int(np.all(abs(pairwise(tests*z)-r) <= threshold))
            counts.append(misses)
        if name != "parity":
            assert counts == [0, 0]
        elif x % 2 == y % 2:
            assert counts[0] == n//2
        rows.append(dict(n=n, first=x, second=y, scheme=name,
                         channels=len(tests), fp64_pad=float(pad), target=3*E, trials_each_sign=n,
                         missed_positive=counts[0], missed_negative=counts[1]))
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    data = [cover(2**k) for k in range(3, 11)]
    save("fma_adaptive", data)
    print(data[-2])
    with TemporaryDirectory() as tmp:
        so = Path(tmp) / "fma.so"
        subprocess.run(["cc", "-std=c11", "-O2", "-fno-fast-math", "-ffp-contract=off",
                        "-fPIC", "-shared", str(Path(__file__).with_name("fma_frontier.c")),
                        "-lm", "-o", str(so)], check=True)
        column = ctypes.CDLL(str(so)).column
        column.argtypes = [ctypes.c_int, ctypes.c_int] + [ctypes.c_void_p]*3
        column.restype = None
        trials = []
        for x, y in [(0, 2), (0, 1), (174, 510), (333, 478)]:
            trials.extend(replay(column, 512, x, y))
        save("fma_adaptive_replay", trials)
        print(sum(t["trials_each_sign"] * 2 for t in trials), "replayed decisions")
