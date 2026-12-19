"""Sharp FP32 stress tests. See docs/FMA_FRONTIER.md. No BLAS or fast math."""
import ctypes
import itertools
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

import numpy as np
from incidence_search import save

U = 2.0**-24
A = 1 + 2.0**-12
P = 1 + 2.0**-11
N = 512
M = 4
K = 2 * M
E = K * U


def run_fma(n, m, sx, sy):
    """Build one layer at a time, including arbitrary signs on both factors."""
    left = np.array([A] + [U] * (2*m - 1), dtype='f')[:, None] * sx.astype('f')
    right = np.array([A] + [1] * (2*m - 1), dtype='f')[:, None] * sy.astype('f')
    y = np.zeros((n, n), dtype='f')
    fma(n, m, left.ctypes.data, right.ctypes.data, y.ctypes.data)
    signs = np.outer(sx, sy)
    ref = exact_matrix(left, right, m)
    assert np.array_equal(y, signs * P)
    assert np.array_equal(y - ref, -U * m * signs * (2 - np.eye(n)))
    return left.astype('d'), right.astype('d'), y, ref


def exact_matrix(left, right, m):
    # Exact on this dyadic family only, all integer numerators < 2**53.
    ref = np.zeros((left.shape[1], right.shape[1]))
    for k, (a, b) in enumerate(zip(left, right)):
        z = np.outer(a.astype('d'), b.astype('d'))
        if k >= m:
            np.fill_diagonal(z, 0)
        ref += z
    return ref


def pairwise(x):
    z = np.ascontiguousarray(x, dtype=np.float64)
    while z.shape[-1] > 1:
        assert z.shape[-1] % 2 == 0
        z = z[..., 0::2] + z[..., 1::2]
    return z[..., 0]


def stripe_check(left, right, y, width):
    # m*(n + 2q) gate upper bound, with q=n/width. The diagonal
    # correction for the C layers is grouped together AFTER multiplication.
    q = N // width
    obs = pairwise(y.reshape(q, -1))
    sums = pairwise(left.reshape(K, q, width)) * pairwise(right)[:, None]
    diag = pairwise((left[M:] * right[M:]).reshape(M, q, width))
    return obs - (pairwise(sums.T) - pairwise(diag.T))


def frontier():
    x = np.ones(N)
    left, right, y, ref = run_fma(N, M, x, x)
    rows = []
    for width in 2**np.arange(10):
        w = int(width)
        q = N // w
        T = E * w * (N - 0.5)
        c = 2 * E * w * N
        r = stripe_check(left, right, y, w)
        assert np.array_equal(r, np.full(q, -T))
        # Lower bound via total mass, including diagonal coordinates.
        mass = Fraction(2*N*N - N, 2*w*N)
        assert mass.numerator // mass.denominator + 1 == q
        # Actual FP32 store and complete FP64 recomputation for both target signs
        # and the positive equality endpoint (hidden). Test two locations.
        for i, j in [(0, 0), (N-1, 0)]:
            for delta in [2*T, c, -c]:
                z = y.copy()
                z[i, j] = np.float32(float(y[i, j]) + delta)
                assert float(z[i, j]) - float(y[i, j]) == delta
                got = stripe_check(left, right, z, w)
                assert got[i//w] == -T + delta
                assert (np.abs(got).max() > T) == (abs(delta) >= c)
        # Supplementary FP64 allowance. D<=40 for the specified trees.
        gamma = Fraction(40, 2**53 - 40)
        B = w * N
        eta = gamma * 7 * B
        assert c * (1-gamma) > 2*T + 2*eta
        rows.append(dict(n=N, pairs=M, rows=w, target=c, min_nonnegative_checks=q,
                         reference_gate_upper=M*(N+2*q), clean_max=T,
                         largest_hidden=2*T, positive_at_target=c-T,
                         negative_at_target=-c-T, fp64_allowance=float(eta)))
    save("fma_frontier", rows)
    return rows


def vertices():
    # Exhaustively realize every vertex in one column, not an arbitrary
    # independent sign per entry of the whole matrix.
    rows = []
    for n in (4, 8, 12):
        m = M
        d = np.full(n, 2*m)
        d[0] = m
        found = set()
        for signs in itertools.product((-1, 1), repeat=n):
            sx, sy = np.array(signs), np.ones(n)
            left, right, y, ref = run_fma(n, m, sx, sy)
            found.add(tuple(((y[:, 0] - ref[:, 0]) / (d*U)).astype(int)))
        assert len(found) == 2**n
        rows.append(dict(n=n, pairs=m, actual_vertices=len(found),
                         box_vertices=2**n, matrix_vertices_in_sign_family=2**(2*n-1)))
    save("fma_vertices", rows)
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with TemporaryDirectory() as tmp:
        so = Path(tmp) / "fma.so"
        subprocess.run(["cc", "-std=c11", "-O2", "-fno-fast-math", "-ffp-contract=off",
                        "-fPIC", "-shared", str(Path(__file__).with_suffix(".c")),
                        "-lm", "-o", str(so)], check=True)
        fma = ctypes.CDLL(str(so)).run
        fma.argtypes = [ctypes.c_int, ctypes.c_int] + [ctypes.c_void_p]*3
        fma.restype = None
        print(frontier()[3])
        print(vertices())
