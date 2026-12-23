"""Round 3: protect the values that actually entered a generated reduction."""

import argparse
import csv
import io
import os
import shlex
from statistics import median, quantiles
from run import BUILD, HERE, ROOT, OUT, command, change, guard, save, build


def setup():
    command(
        "clang++-15",
        *shlex.split(command("llvm-config-15", "--cxxflags")),
        "-std=c++17",
        "-shared",
        "-fPIC",
        "-fno-rtti",
        "-O1",
        HERE / "Observe.cpp",
        "-o",
        "observe.so"
    )
    c = (BUILD / "variants.c").read_text()
    chunk = (HERE / "observe.inc").read_text()
    first = chunk.index("static void observe_open")
    c = change(c, "static int mode,", chunk[:first] + "\nstatic int mode,")
    c = change(c, "static void scan(saved_t", chunk[first:] + "\nstatic void scan(saved_t")
    c = change(c, "    mode=policy;", "    dirty_len=active=watch_failed=0;\n    mode=policy;")
    c = change(
        c,
        "    report.words+=words;",
        """    report.words+=words;
    if (mode==LOCATOR) observe_open(s,side);""",
    )
    c = change(
        c,
        "    if (side<0) return 0;",
        """    if (mode==LOCATOR) {
        if (watch_failed || active!=sides) return reject();
        if (side>=0) {
            saved_t *src=&saved[side];
            double *cell=src->t+hit.i*src->ld+hit.j;
            *cell=number(bits(*cell)^hit.mask);
            report.side=side;
        }
        if (side<0 && !dirty_len) return 0;
        for (int pos=0;pos<dirty_len;pos++) {
            int i=dirty[pos].i, j=dirty[pos].j;
            double sum=initial?beta*old[(long)i*n+j]:0;
            for(int t=0;t<k;t++) sum+=x[i*lx+t]*z[t*lz+j];
            y[i*ly+j]=sum;
        }
        report.action=REPLAY;
        report.replayed=dirty_len;
        return 0;
    }
    if (side<0) return 0;""",
    )
    (BUILD / "watched.c").write_text(c)
    command("clang-15", *guard.CFLAGS, "-emit-llvm", "-S", "watched.c", "-o", "watch.ll")
    for fi in (True, False):
        name = "watch_fi" if fi else "watch_clean"
        step = "observe-fi" if fi else "observe"
        command(
            "opt-15",
            "-load-pass-plugin=./observe.so",
            "-passes=function(" + step + "),verify",
            "-S",
            "fi.ll",
            "-o",
            "tagged.ll",
        )
        command("llvm-link-15", "tagged.ll", "watch.ll", "-o", "watch.bc")
        command("opt-15", "-passes=always-inline,verify", "-S", "watch.bc", "-o", name + ".ll")
        body = (BUILD / (name + ".ll")).read_text()
        assert body.count(" = phi i64 [ 0,") >= 3
        assert "call void @check_output_use(" not in body
        assert ("call void @edge_use(" in body) == fi
    common = (BUILD / "sweep.c").read_text().split("#ifdef FI_BUILD")[0]
    body = common + (HERE / "observe_test.inc").read_text()
    (BUILD / "watch_test.c").write_text(body)
    command(
        "clang-15",
        *guard.CFLAGS,
        "-DFI_BUILD",
        "watch_fi.ll",
        "watch_test.c",
        "libatft_rt.a",
        "-lm",
        "-o",
        "watch_fi"
    )
    # Keep the original baseline kernels and the observed kernels in one
    # executable. Use one common runtime to control all three variants.
    rename = (BUILD / "guard.ll").read_text().replace("@bench_", "@baseline_")
    (BUILD / "baseline.ll").write_text(rename)
    command(
        "clang-15",
        *guard.CFLAGS,
        "watch_clean.ll",
        "baseline.ll",
        "watch_test.c",
        "libatft_rt.a",
        "-lm",
        "-o",
        "watch_clean"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cpu", type=int)
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args()
    for d in (BUILD, OUT):
        d.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(BUILD)
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    if not args.reuse:
        guard.build()
    build(2)
    setup()
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    raw = list(csv.DictReader(io.StringIO(command("./watch_fi"))))
    save("observe.csv", raw)
    for model in ("persistent", "temporary", "pulses"):
        print(
            model,
            {
                k: sum(int(r[k]) for r in raw if r["model"] == model)
                for k in ("events", "harmful", "missed", "wrong", "redone", "full")
            },
            flush=True,
        )
    if args.check_only:
        return
    timing = list(csv.DictReader(io.StringIO(command("./watch_clean"))))
    save("observe_raw.csv", timing)
    summary = []
    for r in timing:
        if r["trial"] != "0" or r["policy"] != "observed":
            continue
        group = [s for s in timing if all(s[k] == r[k] for k in ("kernel", "shape"))]

        def vector(policy):
            return [float(s["ns"]) for s in group if s["policy"] == policy]

        base = vector("bypass")
        obs = vector("observed")
        loc = vector("locator")
        q = quantiles([o / b for o, b in zip(obs, base)], n=4, method="inclusive")
        summary.append(
            dict(
                **{key: r[key] for key in ("kernel", "shape", "m", "n", "k", "words")},
                ratio=round(q[1], 5),
                q1=round(q[0], 5),
                q3=round(q[2], 5),
                endpoint=round(median(l / b for l, b in zip(loc, base)), 5),
                vs_endpoint=round(median(o / l for o, l in zip(obs, loc)), 5)
            )
        )
    save("observe_time.csv", summary)


if __name__ == "__main__":
    main()
