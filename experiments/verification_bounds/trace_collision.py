"""Two equal terminal observations, one produced by a faulty FP32 computation."""
import ctypes as ct
from fractions import Fraction as Q
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import numpy as np
from fma_frontier import U, A, P, N, K
from incidence_search import save


def test(fn):
    b = np.ones(K, dtype='f')
    b[0] = A
    target = 3*K*U
    hard = np.zeros((N, K), dtype='f')
    hard[:8, 0] = A/2
    hard[:8, 1:-1] = U/2
    hard[6:8, 1:3] *= -1
    hard[:8, -1] = -P/2
    easy = np.zeros_like(hard)
    easy[0, -1] = target
    obs = []
    rows = []
    for name, x, delta in [('clean',easy,0),('cancel_clean',hard,0),
                           ('cancel_fault',hard,target)]:
        assert np.max(np.sum(abs(x.astype('d')),axis=1)) < 1.25
        ref = sum((Q(float(a))*Q(float(b[j])) for i,j in zip(*np.nonzero(x))
                   for a in [x[i,j]]),Q(0))
        assert ref == target
        prefixes = []
        for t in range(1,K+1):
            local = x[:, :t].copy()
            y = np.zeros(N,dtype='f')
            fn(N,t,local.ctypes.data,b.ctypes.data,y.ctypes.data)
            prefixes.append(y)
        assert np.array_equal(y,easy[:,-1] if name=='clean' else np.zeros_like(y))
        z = y.copy()
        z[0] += np.float32(delta)
        obs.append(z)
        rows.append(dict(case=name, change_in_u=int(delta/U),reference_in_u=int(ref/U),
                         observed_sum_in_u=int(z.sum()/U),residual_in_u=int((z.sum()-float(ref))/U),
                         max_first_prefix=float(max(abs(prefixes[0])))))
    assert np.array_equal(obs[0],obs[2]) and np.count_nonzero(obs[2]-obs[1])==1
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with TemporaryDirectory() as tmp:
        so = Path(tmp)/"trace.so"
        subprocess.run(["cc","-std=c11","-O2","-ffp-contract=off","-fno-fast-math","-shared",
                        "-fPIC",str(Path(__file__).with_name("fma_frontier.c")),"-o",so,"-lm"],check=True)
        col = ct.CDLL(str(so)).column
        col.argtypes = [ct.c_int,ct.c_int]+[ct.c_void_p]*3
        col.restype = None
        save("trace_collision",test(col))
