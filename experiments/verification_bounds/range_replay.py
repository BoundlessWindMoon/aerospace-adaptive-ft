"""Direct FP32 FMA replays for a certificate inferred from trusted inputs."""
import ctypes
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import numpy as np
from fma_frontier import A, E, K, N, P, U, pairwise
from incidence_search import save

RHO = 1/(2*N)
PAD = 2**-42


def replay(column, name, hot, query_limit, alternate=False, certify=False):
    # Scale classifier: bound max |b_j| globally, then certify ||X_i||_1.
    scale = np.full(N, RHO, dtype='f')
    scale[list(hot)] = 1
    a = np.full((N, K), U, dtype='f')
    a[:, 0] = A
    a *= scale[:, None]
    if alternate:
        # All rows except hot[0] get zero residual. Same absolute inputs.
        a[:, K//2:] *= -1
        a[hot[0], K//2:] *= -1
    b = np.ones(K, dtype='f')
    b[0] = A
    assert abs(b).max() <= 1 + 2**-10
    # These sums are exact for this dyadic replay. General inputs need a
    # conservative upper bound for classification.
    row_abs = pairwise(abs(a))
    flags = np.flatnonzero(row_abs > 1.25 * RHO)
    assert row_abs.max() <= 1.25 and sorted(hot) == flags.tolist()
    if certify:
        # A negative flag is the only way to exclude this row. All positives
        # and all unexamined rows must be in different groups.
        candidates = np.flatnonzero((np.arange(N) >= query_limit) | (row_abs > 1.25 * RHO))
        colors = np.zeros(N, dtype=int)
        colors[candidates] = np.arange(len(candidates))
        tests = colors == np.arange(max(1, len(candidates)))[:, None]
        digit = None
    else:
        state = 0
        for i in flags[:query_limit]:
            state ^= int(i)
        assert state
        split = state & -state
        mask = np.arange(N) & split != 0
        tests = np.array([~mask, mask])
        digit = split.bit_length()-1
    out = np.empty(N, dtype='f')
    column(N, K, a.ctypes.data, b.ctypes.data, out.ctypes.data)
    assert np.array_equal(out, scale * P)
    exact = pairwise(a.astype('d') * b)
    if alternate:
        assert np.count_nonzero(out-exact) == 1 and (out-exact)[hot[0]] == -E
    else:
        assert np.array_equal(out-exact, -scale*E)
    ref = pairwise(pairwise(tests[:, None, :] * a.T) * b)
    # No hot row indices are passed to the checker, only the split.
    bound = E*(1 + (tests.sum(axis=1)-1)*RHO) + PAD
    residual = pairwise(tests*out) - ref
    clean_alarm = bool(np.any(abs(residual) > bound))
    missed = []
    for change in (3*E, -3*E):
        count = 0
        for i in range(N):
            z = out.copy()
            z[i] = np.float32(float(z[i])+change)
            assert float(z[i])-float(out[i]) == change
            count += int(np.all(abs(pairwise(tests*z)-ref) <= bound))
        missed.append(count)
    if len(hot) <= 2 or certify:
        assert not clean_alarm and missed == [0, 0]
    else:
        assert clean_alarm and missed == [N//2, 0]
    return dict(case=name, high=str(hot), flag_reads_if_certified=query_limit if certify else None,
                flags_used_in_xor=None if certify else query_limit, groups=len(tests),
                digit=digit, clean_alarm=int(clean_alarm),
                residual_over_E=str((residual/E).tolist()), trials_each_sign=N,
                missed_positive=missed[0], missed_negative=missed[1])


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with TemporaryDirectory() as tmp:
        so = Path(tmp) / "fma.so"
        subprocess.run(["cc", "-std=c11", "-O2", "-fno-fast-math", "-ffp-contract=off",
                        "-fPIC", "-shared", str(Path(__file__).with_name("fma_frontier.c")),
                        "-lm", "-o", str(so)], check=True)
        column = ctypes.CDLL(str(so)).column
        column.argtypes = [ctypes.c_int, ctypes.c_int] + [ctypes.c_void_p]*3
        column.restype = None
        rows = [replay(column, "aligned", (0, 1 << bit), 2) for bit in range(9)]
        rows.append(replay(column, "single_bias", (0, 8), 2, True))
        rows.append(replay(column, "unverified_promise", (0, 1, 2), 2))
        for reads in (508, 512):
            rows.append(replay(column, "certified", (0, 1, 2), reads, certify=True))
        save("range_replay", rows)
        print(rows[-2:])
