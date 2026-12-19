"""Two 3x3 slices, all ordered support pairs. Exact integers, no floating SVD."""

from itertools import product, permutations
import csv
import sympy as sp
from functools import lru_cache
from pathlib import Path
import numpy as np

masks = ((np.arange(512)[:, None] >> np.arange(9)) & 1).reshape(512, 3, 3)
indices = range(3)


def ranks(a):
    # All 1x1, 2x2 and 3x3 minors over the integers.
    u = a[..., 0, 0] * (a[..., 1, 1] * a[..., 2, 2] - a[..., 1, 2] * a[..., 2, 1])
    v = a[..., 0, 1] * (a[..., 1, 0] * a[..., 2, 2] - a[..., 1, 2] * a[..., 2, 0])
    w = a[..., 0, 2] * (a[..., 1, 0] * a[..., 2, 1] - a[..., 1, 1] * a[..., 2, 0])
    minors = np.zeros(a.shape[:-2], dtype=bool)
    for i, j in [(0, 1), (0, 2), (1, 2)]:
        for s, t in [(0, 1), (0, 2), (1, 2)]:
            minors |= a[..., i, s] * a[..., j, t] != a[..., i, t] * a[..., j, s]
    return (a != 0).any(axis=(-1, -2)).astype("int8") + minors + ((u - v + w) != 0)


def triangle():
    low = np.zeros(512, dtype="int8")
    for n in (1, 2, 3):
        for r in permutations(indices, n):
            for c in permutations(indices, n):
                t = masks[:, r, :][:, :, c]
                valid = (t.diagonal(axis1=1, axis2=2) == 1).all(1) & (
                    np.tril(t, -1) == 0
                ).all(axis=(1, 2))
                low[valid] = n
    return low


a, b, c, d, t = sp.symbols("a b c d t")


@lru_cache(None)
def equations(i, rank):
    u = sp.Matrix([[1, 1, 1], [1, a, b], [1, c, d]]).multiply_elementwise(
        sp.Matrix(masks[i].tolist())
    )
    if rank == 2:
        return [u.det()]
    return [
        u.extract([s, h], [j, k]).det()
        for s in range(3)
        for h in range(s)
        for j in range(3)
        for k in range(j)
    ]


def main():
    H = np.ones((256, 3, 3), dtype=int)
    H[:, 1:, 1:] = np.array(list(product((1, -1, 2, -2), repeat=4))).reshape(-1, 2, 2)
    r = ranks(H[:, None] * masks)
    low = triangle()
    assert np.array_equal(low, r.min(0))
    solo = low[:, None] + low
    joint = solo * 0 + 7
    # Since nonzero row and column scalings preserve all masked ranks, we
    # normalize row 0 and column 0. The finite palette is only an upper bound.
    for rr in r:
        joint = np.minimum(joint, rr[:, None] + rr)
    lower = solo.copy()
    active = solo > 0
    active[0, :] = False
    active[:, 0] = False
    full = 511
    crown = 511 - (1 + 16 + 256)
    todo = np.argwhere(np.triu(active & (lower < joint)))
    proved = 0
    for i, j in todo:
        assert lower[i, j] == solo[i, j]
        gens = equations(i, low[i]) + equations(j, low[j]) + [a * b * c * d * t - 1]
        if list(sp.groebner(gens, t, a, b, c, d, domain=sp.QQ)) == [1]:
            lower[i, j] += 1
            lower[j, i] += 1
            proved += 1
    # The larger palette is scaled by twelve so every minor remains integral.
    # Work only on masks with a still open bound.
    rest = np.argwhere(np.triu(active & (lower < joint)))
    wide = (3, -3, 4, -4, 6, -6, 8, -8, 12, -12, 18, -18, 24, -24, 36, -36, 48, -48)
    G = np.full((len(wide) ** 4, 3, 3), 12, dtype=np.int64)
    G[:, 1:, 1:] = np.array(list(product(wide, repeat=4))).reshape(-1, 2, 2)
    tab = {i: ranks(G * masks[i]) for i in np.unique(rest)}
    for i, j in rest:
        u = min(tab[i] + tab[j])
        joint[i, j] = joint[j, i] = min(u, joint[i, j])
    assert np.array_equal(lower[active], joint[active])
    assert (solo[full, crown], lower[full, crown], joint[full, crown]) == (3, 4, 4)
    print("enlarged palette, unordered", len(rest))
    print("inconsistent unordered pairs", proved)
    print(
        "joint unresolved",
        np.sum(active & (joint != lower)),
        "strict gap proved",
        np.sum(active & (lower > solo)),
        "pairs",
        np.sum(active),
    )
    print("full + crown:", solo[full, crown], lower[full, crown], joint[full, crown])
    print("unweighted not optimal:", np.sum(active & ((r[0, :, None] + r[0]) > joint)))
    print("single slice rank reduced:", np.sum(r[0] > low))
    output = Path(__file__).resolve().parents[2] / "build/verification_bounds"
    output.mkdir(parents=True, exist_ok=True)
    with (output / "mask_summary.csv").open("w") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(["solo_sum", "lower", "upper", "ordered_pairs", "mask_1", "mask_2"])
        for s, l, u in sorted(set(zip(solo[active], lower[active], joint[active]))):
            keep = (solo == s) & (lower == l) & (joint == u) & active
            i, j = np.argwhere(keep)[0]
            wr.writerow([s, l, u, keep.sum(), i, j])
            if l != u:
                print(s, l, u, keep.sum(), i, j)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main()
