#!/usr/bin/env python3
"""真假保护：表达式级标量影链在 -O3 下的折叠与存活（SURVIVAL_CONDITIONS §8 机理复现）。

实验：experiments/fake_protection_demo.c，kern 内 24 次 a*x[i]+b 迭代完全展开。
  native   单链（BUILD_NATIVE）
  fake     影链与原链共享全部叶子、无构造（BUILD_SHADOW）——预期被 GVN 折叠
  true     影链叶子经带副作用空内联汇编（BUILD_LAUNDER）——预期存活 ≈2×
编译：clang-15 -O3 -fno-vectorize -fno-slp-vectorize（标量口径，与文档"标量影链"一致）。

输出 results/opt/fake_protection_counts.csv:
  config,kern_fp_arith
"""
import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "opt" / "fake_protection_counts.csv"
FP = re.compile(
    r"\bv?(mul|add|sub|div|fmadd\d*|fnmadd\d*|fmsub\d*|fnmsub\d*|max|min|sqrt)(sd|ss|pd|ps)\b")

BUILDS = [("native", "BUILD_NATIVE"), ("fake_folded", "BUILD_SHADOW"),
          ("true_laundered", "BUILD_LAUNDER")]


def main():
    rows = []
    for tag, macro in BUILDS:
        s_path = ROOT / "build" / f"fpd_{tag}.s"
        r = subprocess.run(
            ["clang-15", "-O3", "-fno-vectorize", "-fno-slp-vectorize",
             "-S", "experiments/fake_protection_demo.c", "-o", str(s_path), f"-D{macro}"],
            cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(r.stderr[-2000:])
        cur, cnt = None, 0
        for line in s_path.read_text().splitlines():
            m = re.match(r"^([A-Za-z_][\w$]*):", line)
            if m:
                cur = m.group(1)
            elif cur == "kern" and FP.search(line):
                cnt += 1
        rows.append((tag, cnt))
        print(f"{tag:16} kern FP arith = {cnt}")
    with open(OUT, "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["config", "kern_fp_arith"])
        w.writerows(rows)
    print("CSV ->", OUT)


if __name__ == "__main__":
    main()
