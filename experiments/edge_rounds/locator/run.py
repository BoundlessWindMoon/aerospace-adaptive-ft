"""Build additional policies from guard sources in a private build directory."""

import argparse
import csv
import io
import os
from pathlib import Path
import statistics
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ORIG = ROOT / "experiments/edge_guard"
OUT = ROOT / "results/edge_rounds/locator"
BUILD = ROOT / "build/rounds_locator"
sys.path.insert(0, str(ORIG))
# Avoid importing this script itself when invoked as run.py.
import importlib.util

spec = importlib.util.spec_from_file_location("guard_run", ORIG / "run.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
guard.BUILD = BUILD
guard.OUT = BUILD


def command(*args):
    p = subprocess.run(args, cwd=BUILD, text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError(f"{args}\n{p.stderr[-3000:]}")
    return p.stdout


def change(body, old, new):
    assert body.count(old) == 1, old
    return body.replace(old, new)


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def build(stage):
    kinds = ["LOCATOR"]
    fun = ["flat_location"]
    include = (HERE / "location.inc").read_text()
    if stage >= 2:
        kinds.extend(["REVERSE", "ONCE"])
        fun.extend(["flat_location"] * 2)
    header = (ORIG / "edge.h").read_text()
    policy = ", ".join(kinds + ["EQUAL_STOP"])
    header = change(
        header,
        "long words, regenerated, replayed;",
        "long words, regenerated, replayed, extra_terms;",
    )
    (BUILD / "edge.h").write_text(
        change(header, "BOUNDED, CODED };", "BOUNDED, CODED, " + policy + " };")
    )
    c = (ORIG / "edge.c").read_text()
    hit = "typedef struct { int i,j; uint64_t mask; } hit_t;"
    c = change(c, hit, "")
    start = "static void scan(saved_t *s,int side) {"
    lines = "\n".join(
        "    if (s->kind==" + kind + ") { s->buf[0]^=" + fn + "(s); return; }"
        for kind, fn in zip(kinds, fun)
    )
    lines += "\n    if (s->kind==EQUAL_STOP) { s->buf[0]^=flat_location(s); return; }"
    c = change(c, start, hit + "\n" + include + "\n" + start + "\n" + lines)
    c = change(c, "if (!a && kind!=COPY)", "if (!a && kind!=COPY && kind<LOCATOR)")
    c = change(
        c,
        "opened|=1<<side;",
        """if (mode>=LOCATOR && (uint64_t)r*c > (UINT64_C(1)<<57)) {
        failed=1; return;
    }
    opened|=1<<side;""",
    )
    c = change(c, "kind==GLOBAL || kind==CODED", "kind==GLOBAL || kind>=CODED")
    c = change(
        c,
        "        scan(s,side);\n        if (s->kind==CODED)",
        """        scan(s,side);
        if (s->kind>=LOCATOR) return decode_location(s,s->buf[0],hit);
        if (s->kind==CODED)""",
    )
    c = change(
        c,
        "s->kind==COPY || s->kind==PRODUCT",
        "s->kind==COPY || s->kind==PRODUCT || s->kind>=LOCATOR",
    )
    if stage >= 2:
        c = change(
            c,
            "static int reject(void)",
            (HERE / "reverse.inc").read_text() + "\nstatic int reject(void)",
        )
        hook = "    for (int i=!side && line>=0?line:0;i<(!side && line>=0?line+1:m);i++)"
        c = change(
            c,
            hook,
            """    if (mode==REVERSE || mode==ONCE || mode==EQUAL_STOP) {
        reverse_repair(mode,side,line,side?hit.i:hit.j,hit.mask,y,x,z,m,n,k,ly,lx,lz,beta,old,initial);
        report.action=REPLAY;
        return 0;
    }
"""
            + hook,
        )
    (BUILD / "variants.c").write_text(c)
    probe = (ORIG / "probe.c").read_text()
    extra = ",".join('"' + s.lower() + '"' for s in kinds)
    fi = change(
        probe.replace("CODED", kinds[-1]), '"bounded","coded"}', '"bounded","coded",' + extra + "}"
    )
    if stage >= 2:
        fi = change(
            fi,
            "assert(report.replayed==(report.stripe<0?m*n:width));",
            """if (policy==ONCE || policy==REVERSE) {
                            assert(report.replayed<=width);
                            assert(policy!=ONCE || report.extra_terms<=k);
                        } else assert(report.replayed==(report.stripe<0?m*n:width));""",
        )
        # Verify increasing output-use order against the actual pointer
        # sequence, without exposing addresses or FI times to the guard.
        fi = change(
            fi,
            "void edge_use(int role,double *address) {",
            """static long reads;
void edge_use(int role,double *address) {
    if(role==side) {
        long i=reads/(k*n), j=(reads/k)%n, t=reads%k;
        assert(address==target+(role?t*n+j:i*k+t)); ++reads;
    }""",
        )
        fi = change(
            fi,
            "assert(out==y && count==width);",
            "assert(out==y && count==width && reads==m*n*k); reads=0;",
        )
        focus = fi.split("static void tolerance(void)")[0]
        focus = change(
            focus,
            "void edge_last(double *out) {",
            """static double damaged[CAP];
void edge_last(double *out) {
    memcpy(damaged,out,8L*m*n);""",
        )
        focus += (HERE / "focus.inc").read_text().replace(
            "damaged[CAP], pristine", "pristine"
        ) + "\n#endif\n"
        (BUILD / "focus.c").write_text(focus)
        command(
            "clang-15",
            *guard.CFLAGS,
            "-Wno-unused-function",
            "-DFI_BUILD",
            "fi.ll",
            "variants.c",
            "focus.c",
            "libatft_rt.a",
            "-lm",
            "-o",
            "focus",
        )
    (BUILD / "sweep.c").write_text(fi)
    common = probe.split("#ifdef FI_BUILD")[0]
    bench = (
        (HERE / "bench.inc")
        .read_text()
        .replace("EXTRA_MODES", ",".join(kinds[1:]))
        .replace("EXTRA_NAMES", ",".join('"' + s.lower() + '"' for s in kinds[1:]))
    )
    (BUILD / "time.c").write_text(common + bench)
    for tag in ("guard", "cold", "fi"):
        command(
            "clang-15",
            *guard.CFLAGS,
            "-D" + tag.upper() + "_BUILD",
            "-DSHAPES=" + str(2 if stage == 1 else 6),
            tag + ".ll",
            "variants.c",
            "sweep.c" if tag == "fi" else "time.c",
            "libatft_rt.a",
            "-lm",
            "-o",
            tag + "_variants",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cpu", type=int)
    p.add_argument("--stage", type=int, choices=(1, 2), default=1)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--check-only", action="store_true")
    args = p.parse_args()
    for d in (BUILD, OUT):
        d.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(BUILD)
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    if not args.reuse:
        guard.build()
    build(args.stage)
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    data = list(csv.DictReader(io.StringIO(command("./fi_variants"))))
    legacy = list(csv.DictReader((ROOT / "results/edge_guard/events.csv").open()))
    old = {r["policy"] for r in legacy}
    assert [r for r in data if r["policy"] in old] == legacy
    new = [r for r in data if r["policy"] not in old]
    for r in new:
        assert int(r["events"]) == int(r["detected"]) == int(r["replays"])
        assert not int(r["bad"]) and not int(r["regen"])
        assert int(r["words"]) == (2 if "3mm" in r["kernel"] else 1)
    save(f"fi{args.stage}.csv", new)
    print("Paired FI", len(new), sum(int(r["events"]) for r in new), flush=True)
    if args.stage >= 2:
        (OUT / "controls.csv").write_text(command("./focus", "controls"))
        if not args.check_only:
            (OUT / "positions.csv").write_text(command("./focus"))
    if args.check_only:
        return
    raw = []
    summary = []
    for tag in ("guard", "cold"):
        text = command("./" + tag + "_variants", "11", "3000000")
        groups = {}
        for r in csv.DictReader(io.StringIO(text)):
            raw.append(dict(binary=tag, **r))
            key = (r["kernel"], r["shape"], r["policy"])
            groups.setdefault(key, []).append(r)
        for key, rows in groups.items():

            def ratios(policy):
                ref = groups[key[:2] + (policy,)]
                assert all(s["trial"] == b["trial"] for s, b in zip(rows, ref))
                return [float(s["ns"]) / float(b["ns"]) for s, b in zip(rows, ref)]

            q = statistics.quantiles(ratios("bypass"), n=4, method="inclusive")
            r = rows[0]
            summary.append(
                dict(
                    binary=tag,
                    **{k: r[k] for k in ("kernel", "shape", "m", "n", "k", "h", "policy", "words")},
                    ns=round(statistics.median(float(s["ns"]) for s in rows), 3),
                    ratio=round(q[1], 5),
                    q1=round(q[0], 5),
                    q3=round(q[2], 5),
                    vs_product=round(statistics.median(ratios("product")), 5),
                    vs_coded=round(statistics.median(ratios("coded")), 5),
                )
            )
        print(tag, "measured", flush=True)
    save(f"raw{args.stage}.csv", raw)
    save(f"time{args.stage}.csv", summary)


if __name__ == "__main__":
    main()
