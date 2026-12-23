"""Compare the entire generated call with an independent duplicate execution."""

import argparse
import csv
import os
import re
from statistics import quantiles

from generated import BUILD, HERE, layout, read, run, write
from synthesize import synthesize


def emit(row, p, number, rounds=15, warmup=1, tolerance=0.01):
    k = row["kernel"]
    src, out = row["source"], row["output"]
    checker = f"guard_check_{k}_{src}_{out}"
    args, _, _ = layout(k, 5, 7, 4)
    params = ", ".join("double *" if x == "ptr" else x for x in p.signature)

    def call(second):
        names = []
        for j, t in enumerate(p.signature):
            if t == "ptr":
                obj = "copy" if second and (j in p.written or j in p.backup) else "a"
                names.append(f"{obj}[{j}]")
            else:
                names.append(f"dim[{j}]" if t == "int" else f"scale[{j}]")
        func = ("replay_" if second else "") + "bench_pb_" + k
        return f"{func}({','.join(names)});"

    slots = sorted(p.shapes)

    # Every dimension is n in this cross-program timing sweep.
    def size(i):
        return "n*n" if len(p.shapes[i]) == 2 else "n"

    def move(dest, orig, ids):
        return "\n".join(f"memcpy({dest}[{j}],{orig}[{j}],8L*{size(j)});" for j in ids)

    def compare(dest, orig):
        return "\n".join(
            f"assert(!memcmp({dest}[{j}],{orig}[{j}],8L*{size(j)}));" for j in p.outputs
        )

    restored = sorted(set(p.backup) & p.written)
    copy_slots = sorted(p.written | set(p.backup))
    scalars = [f"[{i}]={x.value:.17g}" for i, x in enumerate(args) if hasattr(x, "value")]
    scalars = ",".join(scalars or ["0"])
    slices = []
    offset = "0"
    for i in copy_slots:
        slices.append(f"copy[{i}]=backup+({offset});")
        offset += f"+{size(i)}"
    return f"""
    extern void bench_pb_{k}({params});
    extern void replay_bench_pb_{k}({params});
    extern int {checker}(const int *,const double *,double **,double);
    static void test{number}(int n) {{
        int dim[16]; for(int i=0;i<16;++i) dim[i]=n;
        double scale[16]={{{scalars}}};
        double *a[16], *copy[16], *init[16], *gold[16];
        for(int i=0;i<16;++i) {{a[i]=store[i]; init[i]=saved[i]; gold[i]=expected[i];}}
        for(int i=0;i<16;++i) for(int j=0;j<n*n;++j) a[i][j]=init[i][j]=random_value();
        {call(False)}
        {move("gold","a",p.outputs)}
        for(int trial=-{warmup};trial<{rounds};++trial) for(int step=0;step<3;++step) {{
            int policy=(step+trial+{warmup})%3, reps=0, retry=0;
            uint64_t start=ns(), duration;
            do {{
                {move("a","init",restored)}
                if(policy==1) {{
                    int ret={checker}(dim,scale,a,{tolerance:.17g});
                    assert(ret>=0);
                    retry+=ret!=0;
                }} else if(policy==2) {{
                    double *backup=malloc(8L*({offset}));
                    assert(backup);
                    {''.join(slices)}
                    {move("copy","a",p.backup)}
                    {call(False)}
                    {call(True)}
                    {compare("a","copy")}
                    free(backup);
                }} else {{
                    {call(False)}
                }}
                duration=ns()-start;
                ++reps;
            }} while(duration<2500000);
            {compare("a","gold")}
            assert(retry==0 || retry==reps);
            if(trial>=0) printf("{k},{src},{out},%d,%d,%s,%.4f,%d\\n",
                                n,trial,names[policy],duration/(double)reps,retry!=0);
        }}
    }}
    """


PREAMBLE = r"""
#include <time.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <assert.h>
#include <stdlib.h>
static const char *names[]={"native","project","duplicate"};
enum { LIMIT=192*192 };
static double store[16][LIMIT],saved[16][LIMIT],expected[16][LIMIT];
static uint64_t ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec*UINT64_C(1000000000)+ts.tv_nsec;
}
static double random_value(void) {
    static uint32_t seed=19872;
    seed=1664525*seed+1013904223;
    return ((int)(seed>>16)-32768)/32769.25;
}
"""


def summarize(raw, rounds=15, expected=48):
    by_task = {}
    for row in raw:
        task = tuple(row[k] for k in ("kernel", "source", "output", "n"))
        key = row["policy"], int(row["trial"])
        series = by_task.setdefault(task, {})
        assert key not in series
        series[key] = row
    assert len(by_task) == expected
    result = []
    for (k, src, out, n), g in by_task.items():
        assert len(g) == 3 * rounds

        def time(mode, i):
            return float(g[mode, i]["ns"])

        retry = {g["project", i]["replay"] for i in range(rounds)}
        assert len(retry) == 1
        vals = [time("project", i) / time("duplicate", i) for i in range(rounds)]
        q = quantiles(vals, n=4, method="inclusive")
        unprotected = quantiles(
            [time("project", i) / time("native", i) for i in range(rounds)], n=4, method="inclusive"
        )[1]
        result.append(
            dict(
                kernel=k,
                source=src,
                output=out,
                n=n,
                replay=retry.pop(),
                vs_native=round(unprotected, 5),
                q1=round(q[0], 5),
                vs_duplicate=round(q[1], 5),
                q3=round(q[2], 5),
            )
        )
    return result


def main(*, sizes=(32, 96, 192), rounds=15, warmup=1, tolerance=0.01, seed=19872, argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--cpu", type=int)
    args = ap.parse_args(argv)
    expected = sum(bool(r["policy"]) for r in read("plans")) * len(sizes)
    if not args.audit:
        os.environ["TMPDIR"] = str(BUILD)
        code = [
            PREAMBLE.replace("192*192", str(max(sizes) ** 2)).replace("seed=19872", f"seed={seed}")
        ]
        calls = []
        for row in read("plans"):
            if not row["policy"]:
                continue
            k = row["kernel"]
            text = run("./access", "ordered.ll", "--expressions", "bench_pb_" + k)
            abi, _, _ = layout(k, 5, 7, 4)
            p = synthesize(
                text, list(map(abi.index, row["source"])), list(map(abi.index, row["output"]))
            )
            assert p.policy == row["policy"]
            code.append(emit(row, p, len(calls), rounds, warmup, tolerance))
            calls.append(f"test{len(calls)}(sizes[j]);")
        code.append(
            'int main(void) { puts("kernel,source,output,n,trial,policy,ns,replay");'
            "int sizes[]={"
            + ",".join(map(str, sizes))
            + "}; for(int j=0;j<"
            + str(len(sizes))
            + ";++j){"
            + "".join(calls)
            + "}}"
        )
        (BUILD / "cost.c").write_text("\n".join(code))
        # The trace front-end labels its IR x86-64. Use the same native ISA
        # for main execution, duplicate, and projection in this comparison.
        native = run("clang-15", "-march=native", "-O1", "-S", "-emit-llvm", "cost.c", "-o", "-")
        attrs = re.compile(r'"(target-cpu|target-features|tune-cpu)"="([^"]+)"')
        target = dict(attrs.findall(native))
        assert "target-cpu" in target and "target-features" in target
        target.setdefault("tune-cpu", target["target-cpu"])
        for name in ("ordered.ll", "ordered_replay.ll"):
            text = attrs.sub(lambda m: f'"{m[1]}"="{target[m[1]]}"', (BUILD / name).read_text())
            (BUILD / ("native_" + name)).write_text(text)
        run(
            "clang-15",
            "-march=native",
            "-O3",
            "-ffp-contract=off",
            "-I",
            HERE,
            "-fPIC",
            "-shared",
            "generated.c",
            "native_ordered.ll",
            "native_ordered_replay.ll",
            "-lm",
            "-Wl,-z,defs",
            "-o",
            "native.so",
        )
        run(
            "clang-15",
            "-O3",
            "-march=native",
            "-ffp-contract=off",
            "cost.c",
            "./native.so",
            "-o",
            "cost",
        )
        if args.cpu is not None:
            os.sched_setaffinity(0, {args.cpu})
        raw = list(csv.DictReader(run("./cost").splitlines()))
        write("cost", summarize(raw, rounds, expected))
        write("cost_raw", raw)
    result = summarize(read("cost_raw"), rounds, expected)
    assert read("cost") == [{k: str(v) for k, v in r.items()} for r in result]
    for kernel in sorted({r["kernel"] for r in result}):
        rows = [r for r in result if r["kernel"] == kernel]
        print(
            kernel,
            len(rows),
            sum(r["vs_duplicate"] < 1 for r in rows),
            min(r["vs_duplicate"] for r in rows),
            max(r["vs_duplicate"] for r in rows),
        )


if __name__ == "__main__":
    main()
