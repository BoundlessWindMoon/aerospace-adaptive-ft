"""Test a new contraction, unfavorable signs and errors close to a task boundary.

These are synthetic perturbations of delivered outputs, not bit injections.
The check never sees the clean output. Magnitudes span both sides of tol.
"""

import ctypes as ct
import os
import subprocess
import numpy as np

from generated import BUILD, HERE, POINTER, run, write
from synthesize import synthesize, Unsupported


FIXTURE = """
void rotated(int m,int n,int k,double scale,double left[k][m],double right[n][k],double dest[m][n]) {
    for(int i=0;i<m;i++) for(int j=0;j<n;j++) {
        dest[i][j]=0.;
        for(int t=0;t<k;t++) dest[i][j]+=scale*left[t][i]*right[j][t];
    }
}
void alias_time(int n,double *src,double *out) {
    for(int i=0;i<n;i++) {
        out[i]=src[i];
        src[i]=0.;
    }
}
void nonlinear(int n,double *a,double *b,double *y) {
    for(int i=0;i<n;i++) y[i]=a[i]/b[i];
}
"""


def compile_test():
    (BUILD / "challenge.c").write_text(FIXTURE)
    for mode in ("strict", "relaxed"):
        run(
            "clang-15",
            "-O1",
            "-Xclang",
            "-disable-llvm-passes",
            "-S",
            "-emit-llvm",
            "-ffast-math" if mode == "relaxed" else "-ffp-contract=off",
            "challenge.c",
            "-o",
            "ch.ll",
        )
        run(
            "opt-15", "-passes=sroa,mem2reg,loop-simplify,verify", "-S", "ch.ll", "-o", mode + ".ll"
        )
    failed = subprocess.run(
        ["./access", "relaxed.ll", "--expressions", "rotated"],
        cwd=BUILD,
        capture_output=True,
        text=True,
    )
    assert failed.returncode == 2 and "relaxed floating-point" in failed.stderr
    for func, target in [("alias_time", 2), ("nonlinear", 3)]:
        text = run("./access", "strict.ll", "--expressions", func)
        try:
            synthesize(text, [1], [target])
        except Unsupported:
            continue
        raise AssertionError(func)
    text = run("./access", "strict.ll", "--expressions", "rotated")
    plan = synthesize(text, [4, 5], [6])
    assert plan.single_line and plan.policy == "both" and plan.backup == [4, 5]
    (BUILD / "challenge_check.c").write_text(
        '#include "project.h"\n'
        + plan.c_code("verify")
        + "\n"
        + plan.c_code("coarse", refine=False)
    )
    run(
        "clang-15",
        "-O3",
        "-ffp-contract=off",
        "-march=native",
        "-fPIC",
        "-shared",
        "-I",
        HERE,
        "challenge_check.c",
        "strict.ll",
        "-lm",
        "-o",
        "challenge.so",
    )
    return ct.CDLL(str(BUILD / "challenge.so"))


def ptr(a):
    return a.ctypes.data_as(POINTER)


def main():
    os.environ["TMPDIR"] = str(BUILD)
    lib = compile_test()
    lib.rotated.restype = None
    lib.verify.restype = ct.c_int
    rng = np.random.default_rng(46302)
    rows = []
    for m, n, k in [(2, 3, 1), (7, 19, 5), (29, 13, 41), (48, 31, 7)]:
        a = rng.uniform(-1.0, 1.0, (k, m))
        b = rng.uniform(-1.0, 1.0, (n, k))
        for power in (-18, 0, 18):
            x, y = np.ldexp(a, power), np.ldexp(b, -power)
            obs = np.empty((m, n))
            dims = (ct.c_int * 3)(m, n, k)
            scale = (ct.c_double * 4)(0, 0, 0, 1.18)
            inputs = (POINTER * 7)()
            outputs = (POINTER * 7)()
            inputs[4], inputs[5], outputs[6] = ptr(x), ptr(y), ptr(obs)

            def check(tol):
                return lib.verify(dims, scale, inputs, outputs, ct.c_double(tol))

            lib.rotated(m, n, k, ct.c_double(scale[3]), ptr(x), ptr(y), ptr(obs))
            clean = obs.copy()
            norm = np.linalg.norm(clean)
            for tol in (0.01, 0.001, 0.0001):
                assert check(tol) == 0
                for ratio in (0.8, 0.98, 0.999, 1.001, 1.02, 1.2):
                    retry = bad = count = coarse = 0
                    for coord in (obs, obs.T):
                        width = coord.shape[1]
                        signs = np.zeros(width)
                        signs[:2] = [1, -1]
                        for i in range(len(coord)):
                            for delta in (
                                signs,
                                np.ones(width),
                                rng.normal(size=width),
                                np.eye(1, width)[0],
                            ):
                                obs[:] = clean
                                coord[i] += delta * (norm * ratio * tol / np.linalg.norm(delta))
                                violation = np.linalg.norm(obs - clean) > tol * norm
                                assert violation == (ratio > 1)
                                code = check(tol)
                                prior = lib.coarse(dims, scale, inputs, outputs, ct.c_double(tol))
                                assert not violation or prior
                                assert not code or prior
                                coarse += int(prior != 0)
                                count += 1
                                retry += int(code != 0)
                                bad += int(violation and code == 0)
                    assert bad == 0
                    obs[:] = clean
                    rows.append(
                        dict(
                            shape=f"{m}x{n}x{k}",
                            scale=power,
                            tol=tol,
                            ratio=ratio,
                            samples=count,
                            before_refinement=coarse,
                            nonpass=retry,
                            missed=bad,
                        )
                    )
            # Contradictory support (two rows AND two columns): no pass.
            obs[0, 0] += 0.00001 * norm
            obs[1, 1] += 0.00001 * norm
            assert check(0.01) != 0
            obs[:] = clean
            x[0, 0] = 2.0**-100
            assert check(0.01) == 2
    write("boundary", rows)
    for ratio in sorted({r["ratio"] for r in rows}):
        print(
            ratio,
            {
                k: sum(r[k] for r in rows if r["ratio"] == ratio)
                for k in ("samples", "before_refinement", "nonpass", "missed")
            },
        )


if __name__ == "__main__":
    main()
