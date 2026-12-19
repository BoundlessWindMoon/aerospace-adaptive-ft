"""Symbolic verification of the concrete constructions. No sampled input values."""

from pathlib import Path
import csv
import sympy as s


def cost(H, *masks):
    return sum(H.multiply_elementwise(m).rank() for m in masks)


def verify(n):
    J = s.ones(n)
    crown = J - s.eye(n)
    rectangle = J.copy()
    rectangle[:2, : n // 2] = s.zeros(2, n // 2)
    assert sum(rectangle) == sum(crown)
    skew = s.Matrix(n, n, lambda i, j: i - j)
    upper = skew + s.eye(n)
    assert all(upper) and cost(upper, crown) == 2
    assert cost(J, J, rectangle) == 3 and cost(J, J, crown) == n + 1
    T = J + s.diag(0, *([1] * (n - 1)))
    for size in range(1, n + 1):
        # By symmetry, test one principal minor per class.
        assert T[:size, :size].det() == 1
        if size < n:
            assert T[1 : size + 1, 1 : size + 1].det() == size + 1
    for q in range(n):
        H = T.copy()
        for i in range(1, q + 1):
            H[i, i] = 1
        assert H.rank() == n - q
        assert all(H) and sum(h != H[0, 0] * t for h, t in zip(H, T)) == q
    a = s.Matrix([1] + [3] * (n - 1))
    H = a * a.T
    assert H.rank() == 1 and all(H)
    assert sum(h != H[0, 0] * t for h, t in zip(H, T)) == n * n - 1
    return dict(
        n=n,
        terms_per_pair=2 * n * n - n,
        solo=3,
        rectangle=3,
        crown=n + 1,
        singular_lower=n + 1,
        no_query_rank=T.rank(),
        all_hidden_queries=n * n - 1,
    )


def example():
    n = 3
    k = 2
    A = s.Matrix(n, k, s.symbols("a:6"))
    B = s.Matrix(k, n, s.symbols("b:6"))
    T = s.ones(n) + s.diag(0, 1, 1)
    U = s.Matrix(n, n, [0] + list(s.symbols("u:8")))
    D = U.copy()
    D[0, 0] = -sum(t * u for t, u in zip(T, U))
    correct = A * B + D
    for q in range(n):
        H = T.copy()
        for i in range(1, q + 1):
            H[i, i] = 1
        X, Y = H.rank_decomposition()
        ref = sum(
            (A[:, i].T * X)[0, j] * (Y * B[i, :].T)[j, 0]
            for i in range(k)
            for j in range(n - q)
        ) - sum(U[i, i] for i in range(1, q + 1))
        residual = sum(h * z for h, z in zip(H, correct)) - ref
        assert s.expand(residual) == 0
        assert all(H)
        # Nonlinear regular checks can share all products.
        p = s.symbols("p")
        for h in H:
            assert (
                s.expand((residual + h * p) * (1 + (residual + h * p) ** 2))
                .diff(p)
                .subs(p, 0)
                == h
            )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    example()
    rows = [verify(n) for n in (4, 6, 8, 12, 16)]
    output = Path(__file__).resolve().parents[2] / "build/verification_bounds"
    output.mkdir(parents=True, exist_ok=True)
    with (output / "families.csv").open("w") as f:
        wr = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        wr.writeheader()
        wr.writerows(rows)
    print(rows[-1])
