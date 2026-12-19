"""Same exact checker and gate count, different FP32 factorization and decisions."""
import numpy as np
from incidence_search import save


def scalar_dot(a, b):
    s = np.float32(0)
    for x, y in zip(a, b):
        s = np.float32(s + np.float32(x) * np.float32(y))
    return s


def shear(power):
    # n=3 checker from WITNESS_COST section 2. First layer is identically zero
    # on this input. The second layer emits only Y[1,0]=1.
    c = np.array([[0, -1], [1, 0], [1, -1]], dtype=np.int64)
    v = np.array([[1, 0, 1], [0, 1, 1]], dtype=np.int64)
    a = np.array([0, 1, 0])
    b = np.array([1, 1, 0])
    T = 0 if power == 0 else 2**power
    U = c @ np.array([[1, T], [0, 1]])
    V = np.array([[1, -T], [0, 1]]) @ v
    assert np.array_equal(U @ V, c @ v) and a @ U @ V @ b == 1
    ref = scalar_dot([scalar_dot(a, col) for col in U.T],
                     [scalar_dot(row, b) for row in V])
    assert ref == (1 if power <= 24 else 0)
    H = c @ v + np.diag([-1, 1, -1])
    Y = np.outer(a, b).astype(np.float32)
    np.fill_diagonal(Y, 0)
    clean = scalar_dot(H.flat, Y.flat) - ref
    Y[1, 0] -= np.float32(1)
    faulty = scalar_dot(H.flat, Y.flat) - ref
    assert clean == 1 - ref and faulty == -ref
    return dict(T=T, abs_path_sum=a @ abs(U) @ abs(V) @ b, exact=1,
                fp32_reference=int(ref), clean_residual=int(clean),
                faulty_residual=int(faulty))


def threshold(n, r, k, m, t):
    # Exact integer upper bounds for the two depths. Binary32 unit roundoff.
    height = lambda x: (x - 1).bit_length()
    obs = 2 * m + height(n*n + t) + 2
    ref = 2 * height(n) + height(m * (2*k + 2 + r)) + 3
    D = max(obs, ref)
    gamma = D / (2**24 - D)
    assert 2 * gamma < 0.25
    return dict(n=n, groups=r, bits=k, pairs=m, reads=t, depth=D,
                clean_bound_over_S=6 * gamma,
                sufficient_fault_over_S=12 * gamma / (0.25 - 2 * gamma))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    save("rounding_shear", [shear(p) for p in (0, 10, 20, 23, 24, 25, 26, 30)])
    save("rounding_bound", [threshold(512, 8, 8, m, 32256) for m in (1, 4, 16, 64)])
    print("8 FP32 evaluations and 4 analytic thresholds")
