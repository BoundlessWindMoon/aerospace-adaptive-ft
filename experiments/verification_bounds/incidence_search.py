"""For a three-product checker, how many off-diagonal entries can remain unread?"""

import csv
from itertools import combinations, permutations
from pathlib import Path

import sympy as sp


def graphs(n, bound):
    # Each column j can match at least one i after selecting its own scale.
    available = [
        [
            (sum(1 << i for i in t), k)
            for k in range(n - 1, 0, -1)
            for t in combinations([i for i in range(n) if i != j], k)
        ]
        for j in range(n)
    ]

    def visit(graph, size):
        j = len(graph)
        if j == n:
            yield tuple(graph)
            return
        for col, k in available[j]:
            if size + k + (n - 1) * (n - 1 - j) < bound:
                break
            if any((c & col).bit_count() > 1 for c in graph):
                continue
            yield from visit(graph + [col], size + k)

    return visit([], 0)


def relabel(g, p):
    return tuple(sum(1 << i for i, r in enumerate(p) if g[s] >> r & 1) for s in p)


def canonical(g):
    return min(relabel(g, p) for p in permutations(range(len(g))))


x, y, t = sp.symbols("x y t")


def constraints(g):
    n = len(g)
    p = [(1, 0), (0, 1), (1, 1), (1, x), (1, y)][:n]

    def det(i, j):
        return p[i][0] * p[j][1] - p[i][1] * p[j][0]

    nz = sp.prod(det(i, j) for i, j in combinations(range(n), 2))
    edges = [
        (i, n + j, det(i, j)) for j, c in enumerate(g) for i in range(n) if c >> i & 1
    ]
    # Vertex scalings for det(i,j) = u_i v_j. One arbitrary root per component.
    scales = {}
    eqs = []
    while edges:
        index = next(
            (e for e, (i, j, d) in enumerate(edges) if i in scales or j in scales), None
        )
        if index is None:
            scales[edges[0][0]] = sp.S.One
            continue
        i, j, d = edges.pop(index)
        if i in scales and j in scales:
            eqs.append(
                sp.factor(sp.cancel(scales[i] * scales[j] - d).as_numer_denom()[0])
            )
        elif i in scales:
            scales[j] = sp.S(d) / scales[i]
        else:
            scales[i] = sp.S(d) / scales[j]
    return p, scales, eqs, nz


def save(name, rows):
    output = Path(__file__).resolve().parents[2] / "build/verification_bounds"
    output.mkdir(parents=True, exist_ok=True)
    with (output / (name + ".csv")).open("w") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def checker(g, sub):
    p, scales, eqs, nz = constraints(g)
    ev = lambda f: sp.simplify(sp.sympify(f).subs(sub))
    assert ev(nz) != 0 and all(ev(e) == 0 for e in eqs)
    n = len(g)
    u = [ev(scales[i]) for i in range(n)]
    v = [ev(scales[n + j]) for j in range(n)]
    assert all(u) and all(v)
    G = sp.Matrix(n, n, lambda i, j: u[i])
    B = sp.Matrix(n, n, lambda i, j: ev((p[i][0] * p[j][1] - p[i][1] * p[j][0]) / v[j]))
    H = B + sp.diag(*u)
    L = (G - H).applyfunc(sp.simplify)
    assert all(G) and all(H) and B.rank() == 2 and G.rank() == 1
    assert all(
        (L[i, j] == 0) == (i == j or bool(g[j] >> i & 1))
        for i in range(n)
        for j in range(n)
    )
    return G, B, H, L


def exact():
    rows = []
    # Witnesses supply a lower bound on the optimum unread count, so
    # only graphs with strictly MORE edges need a proof of impossibility.
    for g0, sub in [
        ((2, 5, 3), {}),
        ((2, 12, 9, 7), {x: -1}),
        ((6, 5, 9, 19, 10), {x: -1, y: -3}),
    ]:
        n = len(g0)
        G, B, H, L = checker(g0, sub)
        count = sum(c.bit_count() for c in g0)
        stronger = list(graphs(n, count + 1))
        cases = {canonical(g) for g in stronger}
        for g in cases:
            _, _, e, m = constraints(g)
            assert list(sp.groebner(e + [t * m - 1], t, x, y, domain=sp.QQ)) == [1]
        rows.append(
            dict(
                n=n,
                offdiag=n * (n - 1),
                max_unread=count,
                min_reads=n * (n - 1) - count,
                larger_labeled=len(stronger),
                larger_orbits=len(cases),
                unread_column_masks=str(g0),
                final_weights=str(H.tolist()),
                tap_weights=str(L.tolist()),
            )
        )
    save("incidence_small", rows)
    g = (6, 9, 10, 5)
    assert constraints(g)[2] == [-(x**2) + 3 * x - 1]
    assert sp.Poly(x**2 - 3 * x + 1, x).is_irreducible
    for root in [(3 + sp.sqrt(5)) / 2, (3 - sp.sqrt(5)) / 2]:
        checker(g, {x: root})
    print(
        "Optimal tap counts",
        [r["min_reads"] for r in rows],
        "and irrational layout verified",
    )


def grid(k):
    # Each point is (p_x,p_y)/u. Projective transformation followed by translation.
    D = 2 * k**3 + 1
    points = [
        (D * i, D * j, D + j) for i in range(1, k + 1) for j in range(1, 2 * k * k + 1)
    ]
    lines = [(D + b, m * D, 1) for m in range(1, k + 1) for b in range(1, k * k + 1)]
    h = 1
    while True:
        q = [(a + h * u, b + h * h * u, u) for a, b, u in points] + lines
        if len({sp.Rational(a, b) for a, b, u in q}) == len(q):
            break
        h += 1
    unread = 0
    for j, (a, b, _) in enumerate(q):
        # The target line is det(point, (a,b))=v; v is nonzero.
        if j >= len(points):
            v = h * b - h * h * a - D * (a - D)
        else:
            i = (j + 1) % len(points)
            c, d, u = q[i]
            v = sp.Rational(c * b - d * a, u)
        assert v != 0
        cnt = sum(c * b - d * a == v * u for c, d, u in q)
        if j >= len(points):
            assert sum(c * b - d * a == v * u for c, d, u in q[: len(points)]) == k
        unread += cnt
    n = len(q)
    assert n == 3 * k**3 and unread >= k**4
    return dict(
        k=k,
        n=n,
        translation=h,
        guaranteed=k**4,
        unread=unread,
        reads=n * (n - 1) - unread,
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    exact()
    save("incidence_grid", [grid(k) for k in range(2, 6)])
