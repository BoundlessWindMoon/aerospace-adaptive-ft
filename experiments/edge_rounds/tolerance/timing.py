import csv
from collections import defaultdict
from statistics import median, quantiles
from run import BUILD, OUT, make, compile_one, run


def timed_runtime():
    make()
    p = BUILD / "derived.c"
    src = p.read_text()
    # Measure decision and replay on a matched binary after the same two
    # signatures. Outside this interval the end-to-end timer includes all checks.
    src = (
        """#include <stdint.h>
#include <time.h>
uint64_t start_ns=0,elapsed_ns=0;
static inline uint64_t wall_ns(void){
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}
"""
        + src
    )
    src = src.replace("    report.stripe=line;", "    report.stripe=line; start_ns=wall_ns();")
    src = src.replace(
        "report.action=CERTIFIED;", "elapsed_ns+=wall_ns()-start_ns; report.action=CERTIFIED;"
    )
    src = src.replace(
        "report.action=REPLAY;", "elapsed_ns+=wall_ns()-start_ns; report.action=REPLAY;"
    )
    p.write_text(src)
    compile_one("time", "cold")
    compile_one("mixed", "cold")
    make()


def summary():
    data = defaultdict(dict)
    keys = ["kernel", "m", "n", "k", "data", "index", "bit"]
    for row in csv.DictReader(open(OUT / "trials.csv")):
        key = tuple(row[c] for c in keys)
        data[key][row["policy"], int(row["trial"])] = row
    with (OUT / "timing.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            keys
            + [
                "policy",
                "action",
                "whole_ns",
                "decision_ns",
                "whole_vs_force",
                "q1",
                "q3",
                "decision_vs_force",
            ]
        )
        for key, rows in data.items():
            for name in ["product", "force", "bounded", "local", "suffix"]:

                def col(policy, k):
                    return [float(rows[policy, i][k]) for i in range(11)]

                def ratios(k):
                    return [x / y for x, y in zip(col(name, k), col("force", k)) if y]

                q = quantiles(ratios("whole_ns"), n=4, method="inclusive")
                dr = ratios("decision_ns")
                w.writerow(
                    [
                        *key,
                        name,
                        rows[name, 0]["action"],
                        round(median(col(name, "whole_ns")), 1),
                        round(median(col(name, "decision_ns")), 1),
                        round(q[1], 5),
                        round(q[0], 5),
                        round(q[2], 5),
                        round(median(dr), 5) if dr else 0,
                    ]
                )


if __name__ == "__main__":
    timed_runtime()
    (OUT / "trials.csv").write_text(run("taskset", "-c", "36", "./time"))
    summary()
    (OUT / "mixed.csv").write_text(run("taskset", "-c", "36", "./mixed"))
