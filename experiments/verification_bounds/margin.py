"""Exact checks of the coefficient spread for one F-C boundary, NOT FP errors."""
from random import Random
from fractions import Fraction
from math import ceil, log, pi, sin
from incidence_search import save


def code(s):
    # Build a binary linear code. All nonzero distances occur as weights.
    if s == 1:
        return [0], 1
    rng = Random(s)
    size = 1 << (s - 1).bit_length()
    k = 4
    while k <= 2 * (16 * log(size) + 8):
        for trial in range(100):
            basis = [rng.getrandbits(k) for i in range((size - 1).bit_length())]
            words = [0]
            for v in basis:
                words += [w ^ v for w in words]
            if min(w.bit_count() for w in words[1:]) * 4 >= k:
                return words[:s], k
        k *= 2
    raise AssertionError("No code found")


def verify(n, r):
    a, b = divmod(n, r)
    labels, k = code(ceil(n / r))
    indices = [(i, w) for i in range(r) for w in labels[:a + (i < b)]]
    assert len(indices) == n
    gains = {2 * k}  # coefficients scaled by 2k, including a scalar register error
    reads = 0
    for i, (u, w) in enumerate(indices):
        for j, (v, z) in enumerate(indices):
            d = (w ^ z).bit_count()
            G = 2 * (k + d)
            M = 2 * k * (u == v)
            B = G - M
            H = B + 2 * k * (i == j)
            L = G - H
            assert (B == 0) == (i == j)
            assert L == 2 * k * (u == v and i != j)
            assert G == 3 * k - (k - 2 * d)  # signed bit Gram form
            gains.update((G, H))
            if L:
                gains.add(L)
                reads += 1
    mu = Fraction(min(gains), max(gains))
    assert mu >= Fraction(1, 8) and reads == r * a * (a - 1) + 2 * a * b
    return dict(n=n, groups=r, reads=reads, code_bits=k, margin=str(mu),
                gate_upper=2 * (k + 1) + r, baseline_gates=n + 1,
                rank2_margin_upper=round(2 * sin(pi / n), 9))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    rows = [verify(n, r) for n in (16, 32, 64, 128, 256, 512) for r in (1, 3, 8, 16)]
    save("margin", rows)
    print(len(rows), "coefficient checks passed")
