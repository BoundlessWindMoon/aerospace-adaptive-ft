from pathlib import Path
import os, subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "results/edge_rounds/tolerance"
BUILD = ROOT / "build/rounds_tolerance"
EDGE = ROOT / "experiments/edge_guard"
LIB = ROOT / "build/edge"
OUT.mkdir(exist_ok=True, parents=True)
BUILD.mkdir(exist_ok=True, parents=True)
os.environ["TMPDIR"] = str(BUILD)
for k in list(os.environ):
    if k.startswith("ATFT_"):
        del os.environ[k]


def run(*args):
    return subprocess.run(args, cwd=BUILD, check=True, text=True, stdout=subprocess.PIPE).stdout


def make():
    if not (LIB / "fi.ll").exists():
        raise RuntimeError("First build the original experiments/edge_guard runtime (see README).")
    t = (EDGE / "edge.c").read_text()
    for old, new in [
        ("static int reject(void)", '#include "cert.h"\nstatic int reject(void)'),
        ("mode==BOUNDED?STRIPE:mode;", "mode==BOUNDED?STRIPE:mode>=7?PRODUCT:mode;"),
        (
            "if (mode==BOUNDED && certified",
            """if((mode==EQUIV || mode==LOCAL || mode==SUFFIX || mode==LINE_ONLY) && local_safe(s,hit,side,line,y,x,z,m,n,k,ly,lx,lz,beta,old)){
        report.action=CERTIFIED;
        return 1;
    }
    if (mode==BOUNDED && certified""",
        ),
        ("report.action=REPLAY;\n    return 0;", "report.action=REPLAY;\n    return mode>=7;"),
    ]:
        assert t.count(old) == 1, old
        t = t.replace(old, new)
    (BUILD / "derived.c").write_text(t)


def compile_one(name, ll):
    run(
        "clang-15",
        "-O3",
        "-march=native",
        "-ffp-contract=off",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-I" + str(EDGE),
        "-I" + str(HERE),
        "-I" + str(ROOT / "include"),
        "-I" + str(ROOT / "benchmarks"),
        LIB / (ll + ".ll"),
        HERE / (name + ".c"),
        BUILD / "derived.c",
        LIB / "libatft_rt.a",
        "-lm",
        "-o",
        name,
    )


if __name__ == "__main__":
    make()
    compile_one("fi", "fi")
    (OUT / "fi.csv").write_text(run("./fi"))

    (OUT / "danger.csv").write_text(run("./fi", "--danger"))
    (OUT / "holdout.csv").write_text(run("./fi", "--holdout"))
