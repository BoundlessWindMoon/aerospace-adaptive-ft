"""Independent finite-field check of the kernel projection lemma for a pair of layers."""

from pathlib import Path
from itertools import product
import csv
import numpy as np


def check(n, p):
    # For a putative n-dimensional subspace (a,b), t=a-b must be injective:
    # if a=b!=0 the missing diagonal isolates any nonzero entry.
    # Thus a=A t, b=(A-I)t. We test all such A, without using determinants.
    # At t=e_j, full minus masked column j isolates A_jj. Remove nonzero diagonals.
    nz = np.where(~np.eye(n, dtype=bool))
    candidates = np.zeros((p ** (n * n - n), n, n), dtype=np.int64)
    candidates[:, nz[0], nz[1]] = np.array(list(product(range(p), repeat=n * n - n)))
    remaining = len(candidates)
    # c,d are the two free right-input entries in output column j.
    # It suffices to check (0,1) and (1,d) up to a nonzero scale.
    for t in product(range(p), repeat=n):
        if not any(t):
            continue
        a = candidates @ np.array(t)
        b = a - np.array(t)
        hit = np.zeros(len(candidates), dtype=bool)
        for j in range(n):
            v = b.copy()
            v[:, j] = 0
            hit |= np.count_nonzero(v % p, axis=1) == 1
            for d in range(p):
                hit |= np.count_nonzero((a + d * v) % p, axis=1) == 1
        candidates = candidates[~hit]
        if not len(candidates):
            break
    assert len(candidates) == 0
    # Sharp n-1 subspace: b=0, sum(a)=0.
    for x in product(range(p), repeat=n - 1):
        assert np.count_nonzero(np.array([*x, -sum(x)]) % p) != 1
    return dict(
        n=n,
        prime=p,
        normalized=p ** (n * n),
        zero_diagonal=remaining,
        survivors=len(candidates),
        sharp_dimension=n - 1,
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    rows = [check(n, p) for n, p in [(2, 5), (3, 5), (3, 7)]]
    output = Path(__file__).resolve().parents[2] / "build/verification_bounds"
    output.mkdir(parents=True, exist_ok=True)
    with (output / "kernels.csv").open("w") as f:
        wr = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        wr.writeheader()
        wr.writerows(rows)
    print(rows)
