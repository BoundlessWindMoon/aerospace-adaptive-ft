"""Can a one-word location code replace the dual XOR of the tolerance study?"""

import csv
import io
import os
import sys
from collections import defaultdict
from statistics import quantiles
from run import BUILD, OUT, ORIG, HERE, change, command, guard, save, build


TOL = HERE.parent / "tolerance"


def setup():
    # Reuse the same FI vectors, scoring and numerical bounds. In this
    # private build, LOCATOR = suffix + full stripe on fallback, ONCE =
    # line + one counterfactual on fallback. Only the output is delivered.
    c = (BUILD / "variants.c").read_text()
    c = change(
        c,
        "static int reject(void)",
        """#include "suffix.h"
int rule;
int test_kind=-1;
long double recorded;
static int reject(void)""",
    )
    c = change(
        c,
        "    report.stripe=line;",
        """    report.stripe=line;
    if((mode==LOCATOR || mode==ONCE) && test_kind!=0) {
        double bad=s->t[hit.i*s->ld+hit.j], good=number(bits(bad)^hit.mask);
        rule=suffix_variant(test_kind<0?mode==ONCE:test_kind==2,side,line,side?hit.i:hit.j,bad,good,
                            y,x,z,m,n,k,ly,lx,lz,activation,eps,&recorded);
        if(rule) { report.action=CERTIFIED; return 1; }
    }""",
    )
    (BUILD / "joint.c").write_text(c)
    (BUILD / "probe.c").write_text((ORIG / "probe.c").read_text())
    t = (TOL / "fi.c").read_text()
    t = change(t, "PRODUCT,BOUNDED,7,8,10,11", "LOCATOR,ONCE")
    t = change(t, '"exact","bounded","equal","local","suffix","line"', '"suffix","line"')
    t = change(t, "if(p==1) assert(e<=ldexpl(1,2*report.bound_exp));", "")
    t = t.replace("<6;", "<2;")
    t = change(t, "long trials,", "long redone,trials,")
    t = change(
        t,
        "s->trials++;",
        """s->trials++;
                    assert(report.words==(op==THREE_L || op==THREE_R?2:1));
                    s->redone+=report.replayed;""",
    )
    t = change(t, "s.changed,s.unsafe,s.wrong);", "s.changed,s.unsafe,s.wrong,s.redone);")
    t = change(t, r'%ld\n",', r'%ld,%ld\n",')
    t = change(t, "unsafe,bad_replay", "unsafe,bad_replay,redone")
    t = change(t, '#include "extra.h"', '#include "joint_extra.h"')
    extra = change((TOL / "extra.h").read_text(), "int j=1;j<6;", "int j=0;j<2;")
    (BUILD / "joint_extra.h").write_text(extra)
    (BUILD / "joint_test.c").write_text(t)
    command(
        "clang-15",
        *guard.CFLAGS,
        "-I" + str(TOL),
        "fi.ll",
        "joint.c",
        "joint_test.c",
        "libatft_rt.a",
        "-lm",
        "-o",
        "joint"
    )


def timing():
    test = (BUILD / "focus.c").read_text().split("static void cold(void)")[0]
    (BUILD / "joint_time.c").write_text(test + (HERE / "joint_time.inc").read_text())
    command(
        "clang-15",
        *guard.CFLAGS,
        "-I" + str(TOL),
        "-DFI_BUILD",
        "-Wno-unused-function",
        "fi.ll",
        "joint.c",
        "joint_time.c",
        "libatft_rt.a",
        "-lm",
        "-o",
        "joint_time"
    )
    raw = list(csv.DictReader(io.StringIO(command("./joint_time"))))
    save("joint_raw.csv", raw)
    save("joint_time.csv", summarize(raw))


def summarize(raw):
    group = defaultdict(list)
    keys = ("kernel", "m", "n", "k", "data")
    for r in raw:
        group[tuple(r[k] for k in keys) + (r["policy"],)].append(r)
    out = []
    for key, rows in sorted(group.items()):
        base = group[key[:-1] + ("full",)]
        assert len(rows) == len(base) == 9 * 64
        assert all(
            all(a[k] == b[k] for k in ("trial", "bit", "address", "q")) for a, b in zip(rows, base)
        )

        def total(g, field):
            return sum(int(r[field]) for r in g)

        def means(g):
            return [sum(float(r["ns"]) for r in g if int(r["trial"]) == i) / 64 for i in range(9)]

        q = quantiles([a / b for a, b in zip(means(rows), means(base))], n=4, method="inclusive")
        out.append(
            dict(
                **dict(zip(keys + ("policy",), key)),
                cert=total(rows, "cert"),
                redone=total(rows, "redone"),
                terms=total(rows, "extra_terms"),
                ratio=round(q[1], 5),
                q1=round(q[0], 5),
                q3=round(q[2], 5)
            )
        )
    return out


def main():
    for d in (BUILD, OUT):
        d.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(BUILD)
    for key in list(os.environ):
        if key.startswith("ATFT_"):
            del os.environ[key]
    if "--reuse" not in sys.argv:
        guard.build()
    build(2)
    setup()
    command("./joint", "--danger")
    for name, args in [("fi", ()), ("holdout", ("--holdout",))]:
        rows = list(csv.DictReader(io.StringIO(command("./joint", *args))))
        with (OUT.parent / "tolerance" / (name + ".csv")).open() as f:
            expected = [r for r in csv.DictReader(f) if r["policy"] in ("suffix", "line")]
        assert [{k: v for k, v in r.items() if k != "redone"} for r in rows] == expected
        save("joint_" + name + ".csv", rows)
        for policy in ("suffix", "line"):
            group = [r for r in rows if r["policy"] == policy]
            print(
                name,
                policy,
                {
                    k: sum(int(r[k]) for r in group)
                    for k in ("trials", "cert", "unsafe", "bad_replay", "redone")
                },
            )

    if "--timing" in sys.argv:
        timing()


if __name__ == "__main__":
    main()
