"""Independent tests for transcript lower bounds and the hybrid tradeoff."""

from functools import lru_cache
from itertools import product
from pathlib import Path
import csv
import numpy as np



def write(name, rows):
    output = Path(__file__).resolve().parents[2] / "build/verification_bounds"
    output.mkdir(parents=True, exist_ok=True)
    with (output / (name + ".csv")).open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


# A query tests one of the three bits of the trusted hidden word. The
# certificate checker receives the corrupted three-bit output for free.
WORDS = range(8)
MASKS = tuple(sum(1 << u for u in WORDS if u & (1 << i)) for i in range(3))


@lru_cache(None)
def tree(good, bad):
    if not good or not bad:
        return 0
    assert not good & bad
    return 1 + min(
        max(tree(good & m, bad & m), tree(good & ~m, bad & ~m))
        for m in MASKS
        if (good | bad) & m and (good | bad) & ~m
    )


def pure():
    rows = []
    for cols in product(WORDS, repeat=3):
        y = [
            (cols[0] if u & 1 else 0)
            ^ (cols[1] if u & 2 else 0)
            ^ (cols[2] if u & 4 else 0)
            for u in WORDS
        ]
        for name, directions in [
            ("output", {1, 2, 4}),
            ("hidden", set(cols) - {0}),
            ("both", set(cols) | {1, 2, 4}),
        ]:
            directions.discard(0)
            # Compute the optimum over decision trees independently for every observed word.
            adaptive = 0
            for z in WORDS:
                good = sum(1 << u for u in WORDS if y[u] == z)
                bad = sum(1 << u for u in WORDS if (z ^ y[u]) in directions)
                adaptive = max(adaptive, tree(good, bad))
            # Rank-free enumeration of the image of each unqueried subspace.
            static = min(
                s.bit_count()
                for s in WORDS
                if all(y[u] not in directions for u in WORDS if not s & u)
            )
            assert static == adaptive
            if name != "output":
                assert adaptive == sum(c != 0 for c in cols)
            rows.append(
                dict(
                    wiring="".join(map(str, cols)),
                    fault=name,
                    adaptive=adaptive,
                    static=static,
                )
            )
    write("opaque_table", rows)
    for kind in ("output", "hidden", "both"):
        print(
            kind,
            [
                sum(r["adaptive"] == i and r["fault"] == kind for r in rows)
                for i in range(4)
            ],
        )


def field_rank(w, p):
    # Batch Gaussian elimination modulo p with row pivoting.
    a = w.copy() % p
    size, n, _ = a.shape
    r = np.zeros(size, dtype=int)
    inv = np.array([0] + [pow(i, -1, p) for i in range(1, p)])
    for j in range(n):
        live = (np.arange(n)[None, :] >= r[:, None]) & (a[:, :, j] != 0)
        idx = np.where(live.any(1))[0]
        top = r[idx]
        pivot = live[idx].argmax(1)
        a[idx, top], a[idx, pivot] = a[idx, pivot].copy(), a[idx, top].copy()
        a[idx, top] = a[idx, top] * inv[a[idx, top, j], None] % p
        z = a[idx, :, j].copy()
        z[np.arange(len(idx)), top] = 0
        a[idx] = (a[idx] - z[:, :, None] * a[idx, top, None, :]) % p
        r[idx] += 1
    return r


def hybrid():
    rows = []
    for n in (2, 3):
        for p in (3, 5):
            # Every normalized full-support H over F_p. Finite fields are
            # independent checks on the constructions, not the real proof.
            t = np.ones((n, n), dtype=int) + np.eye(n, dtype=int)
            t[0, 0] = 1
            H = np.ones(((p - 1) ** (n * n - 1), n, n), dtype=int)
            H.reshape(len(H), -1)[:, 1:] = np.array(
                list(product(range(1, p), repeat=n * n - 1))
            )
            queries = (H != t).sum((1, 2))
            rank = field_rank(H, p)
            assert np.all(queries + rank >= n)
            for q in range(n * n):
                feasible = queries <= q
                best = int(rank[feasible].min())
                assert best == max(1, n - q)
                rows.append(
                    dict(
                        n=n,
                        p=p,
                        query_cap=q,
                        min_rank=best,
                        candidates=int(feasible.sum()),
                        witness="".join(
                            map(str, H[np.where(feasible & (rank == best))[0][0]].flat)
                        ),
                    )
                )
            print("F", p, "n", n, "checked", len(H))
    write("hybrid_table", rows)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    pure()
    hybrid()
