"""Exact arithmetic checks for intermediate visibility, order, and failures before fan-out."""

from itertools import combinations
import sympy as sp
from incidence_search import x, y, checker, save


def budgets(n):
    # Two independently computed integer optima, with n vertices and r groups.
    # The first is an exact DP over all ordered partitions.
    dp = {(0, 0): 0}
    for r in range(1, n + 1):
        for size in range(r, n + 1):
            dp[r, size] = min(
                s * (s - 1) + dp[r - 1, size - s]
                for s in range(1, size - r + 2)
                if (r - 1, size - s) in dp
            )
        a, b = divmod(n, r)
        assert dp[r, n] == r * a * (a - 1) + 2 * a * b
        yield dp[r, n]


def partition(n, r):
    a, b = divmod(n, r)
    M = sp.diag(*(sp.ones(a + (i < b)) for i in range(r)))
    v = sp.Matrix(range(1, n + 1))
    G = v * v.applyfunc(lambda z: 1 / z).T
    B = G - M
    assert all(G) and all(B + sp.eye(n))
    assert B.rank() <= r + 1 and M.rank() == r
    return G, B, B + sp.eye(n), M - sp.eye(n)


def weight_tests():
    out = []
    for n in range(3, 13):
        for r, reads in enumerate(budgets(n), 1):
            G, B, H, L = partition(n, r)
            assert G == H + L
            assert sum(v != 0 for v in L) == reads
            out.append(dict(n=n, r=r, reads=reads, products=G.rank() + B.rank()))
        J = sp.ones(n)
        I = sp.eye(n)
        for i, j in [(0, 1), (n - 1, 1)]:
            F = J - I - (n - 1) * sp.eye(n)[:, i] * sp.eye(n)[j, :]
            assert F.rank() == n - 1 and all(F + I)
        # Only separately damaged channels: a rank-two skew weight on both layers.
        B = sp.Matrix(n, n, lambda i, j: i - j)
        H = B + I
        L = -I
        assert all(H) and B.rank() == 2 and H + L == B
        assert all(H[i, i] + L[i, i] == 0 for i in range(n))
    for n in (16, 32, 64):
        list(budgets(n))
    save("tap_budget", out)


def direct(n, m, order, weights):
    G, B, H, L = weights
    w = [G if k == "F" else H for k in order]
    shifts = [u - v for u, v in zip(w, w[1:])]
    accesses = sum(c != 0 for f in shifts for c in f)
    reference = 0
    reads = 0
    # At a given position, the checker uses two linear forms per rank-one term.
    # Compare an actual sequence of scalar-product updates and a streamed sum
    # to the separate factorized checks on the trusted inputs.
    Y = sp.zeros(n)
    witness = 0
    for k, s in enumerate(order):
        a = sp.Matrix([2 * k - 3 * i + 1 for i in range(n)])
        b = sp.Matrix([3 * k + i * i - 7 for i in range(n)])
        term = a * b.T
        if s == "C":
            term -= sp.diag(*term.diagonal())
        Y += term
        if k < len(shifts):
            for i, j in shifts[k].todok():
                witness += shifts[k][i, j] * Y[i, j]
                reads += 1
        U, V = (G if s == "F" else B).rank_decomposition()
        reference += sum((a.T * U)[0, i] * (V * b)[i] for i in range(U.cols))
    assert (
        reads == accesses
        and sum(a * b for a, b in zip(w[-1], Y)) + witness == reference
    )
    # Affine error response: with a nonzero unit response ALL nonzero
    # amplitudes at that site are detected over the reals.
    propagated = 0
    for k in range(len(order)):
        for i in range(n):
            for j in range(n):
                effect = w[-1][i, j] + sum(T[i, j] for T in shifts[k:])
                assert effect == w[k][i, j] and effect != 0
                propagated += 1
    # Private reads are the nonzero shifts. One fault in the scalar accumulator
    # adds a nonzero amount to the final residual, independently of position.
    assert all(w[-1])
    transitions = sum(a != b for a, b in zip(order, order[1:]))
    return dict(
        n=n,
        m=m,
        order=order,
        transitions=transitions,
        reads=reads,
        products=m * (G.rank() + B.rank()),
        prefix_faults=propagated,
        private_tap_faults=accesses,
        final_faults=n * n,
    )


def orders():
    rows = []
    for g, sub in [
        ((2, 5, 3), {}),
        ((2, 12, 9, 7), {x: -1}),
        ((6, 5, 9, 19, 10), {x: -1, y: -3}),
    ]:
        n = len(g)
        weights = checker(g, sub)
        budget = n * (n - 1) - sum(e.bit_count() for e in g)
        for m in range(1, 5):
            for full in combinations(range(2 * m), m):
                order = "".join("F" if i in full else "C" for i in range(2 * m))
                r = direct(n, m, order, weights)
                assert (
                    r["reads"] == budget * r["transitions"] and r["products"] == 3 * m
                )
                rows.append(r)
    save("prefix_orders", rows)
    print(
        len(rows),
        {
            k: sum(r[k] for r in rows)
            for k in ("prefix_faults", "private_tap_faults", "final_faults")
        },
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    weight_tests()
    orders()
