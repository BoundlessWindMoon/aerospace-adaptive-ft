#!/usr/bin/env python3
"""指令分类归因：exact-tmr 相对 native 多出的机器码指令按类别分解。

类别（x86-64 助记符规则）：
  arith_fp  冗余浮点算术（mul/add/sub/div/fmadd 系，sd/ss/pd/ps）
  lane      向量数据组装（unpck/shuf/perm/broadcast/movddup/insertf/extractf/movhlps/movlhps）
  data_mov  标量数据搬运（mov/movaps/movsd/load/store/lea/push/pop）
  vote      表决与比较（cmp 系/ucomis/comis/ptest/blend + call 到 atft 表决/校验符号）
  other     其他（整数算术、分支等）

输出 results/opt/instr_mix_exact_tmr.csv:
  category,native,exact_tmr,added,added_share_pct
另输出 results/opt/instr_mix_exact_tmr_bybench.csv（同一测量的逐函数粒度，供图4.4分解）:
  bench,category,native,exact_tmr,added
"""
import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
SSA = BUILD / "benchmarks_ssa.ll"
PASS_SO = BUILD / "libAdaptiveFTPass.so"
OPT, CLANG = "opt-15", "clang-15"
OUT = ROOT / "results" / "opt" / "instr_mix_exact_tmr.csv"

RE_FP = re.compile(
    r"\bv?(mul|add|sub|div|fmadd\d*|fnmadd\d*|fmsub\d*|fnmsub\d*|max|min|sqrt)(sd|ss|pd|ps)\b")
RE_LANE = re.compile(
    r"\bv?(unpck\w*|shuf\w*|perm\w*|broadcast\w*|movddup|insertf\w*|extractf\w*|"
    r"movhlps|movlhps|gather\w*|scatter\w*|expand|compress)\b")
RE_VOTE = re.compile(r"\bv?(cmpp\w*|ucomis\w*|comis\w*|ptest\w*|blend\w*|kand\w*|kortest\w*)\b")
RE_CALL_VOTE = re.compile(r"\bcall\w*\s+.*(vote|voter|check|atft)", re.I)
RE_DATAMOV = re.compile(
    r"\bv?(mov\w*|lea\w*|push\w*|pop\w*|xchg\w*|nop\w*|prefetch\w*)\b")
RE_INSTR = re.compile(r"^\s+\w+:?\t?([a-z][\w.]*)\s")


def build(tag, mode, flags):
    sut_ll = BUILD / f"sut_mix_{tag}.ll"
    sut_s = BUILD / f"sut_mix_{tag}.s"
    r = subprocess.run([OPT, f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
                        f"-atft-mode={mode}", *flags, "-S", str(SSA), "-o", str(sut_ll)],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"opt FAIL {tag}\n{r.stderr[-2000:]}")
    r = subprocess.run([CLANG, "-O3", "-march=native", "-S", str(sut_ll), "-o", str(sut_s)],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"clang FAIL {tag}\n{r.stderr[-2000:]}")
    return sut_s


def count_categories(asm_path):
    cnt = {"arith_fp": 0, "lane": 0, "data_mov": 0, "vote": 0, "other": 0}
    per_fn = {}
    cur_fn = None
    for line in asm_path.read_text().splitlines():
        m = re.match(r"^([A-Za-z_][\w$]*):", line)
        if m:
            cur_fn = m.group(1)
            continue
        if cur_fn is None or not cur_fn.startswith("bench_"):
            continue
        if RE_FP.search(line):
            cat = "arith_fp"
        elif RE_LANE.search(line):
            cat = "lane"
        elif RE_VOTE.search(line) or RE_CALL_VOTE.search(line):
            cat = "vote"
        elif RE_DATAMOV.search(line):
            cat = "data_mov"
        elif RE_INSTR.match(line):
            cat = "other"
        else:
            continue
        cnt[cat] += 1
        per_fn.setdefault(cur_fn, dict.fromkeys(cnt, 0))
        per_fn[cur_fn][cat] += 1
    return cnt, per_fn


def main():
    nat, nat_fn = count_categories(build("native", "native", []))
    pro, pro_fn = count_categories(build("exact_tmr", "exact-tmr", []))
    added = {k: max(0, pro[k] - nat[k]) for k in nat}
    tot = sum(added.values())
    with open(OUT, "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["category", "native", "exact_tmr", "added", "added_share_pct"])
        for k in ["arith_fp", "lane", "data_mov", "vote", "other"]:
            w.writerow([k, nat[k], pro[k], added[k], round(100 * added[k] / tot, 1)])
    print(f"{'category':10} {'native':>8} {'exact_tmr':>10} {'added':>7} {'share%':>7}")
    for k in ["arith_fp", "lane", "data_mov", "vote", "other"]:
        print(f"{k:10} {nat[k]:8} {pro[k]:10} {added[k]:7} {100 * added[k] / tot:6.1f}")
    print("CSV ->", OUT)
    # 逐函数粒度（同一测量，不新增实验）；added 不截断（允许负值——编译器重排会使个别
    # 内核的 lane/other 类反降），保证逐函数之和恰等于聚合口径 11353。
    out2 = OUT.with_name("instr_mix_exact_tmr_bybench.csv")
    with open(out2, "w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["bench", "category", "native", "exact_tmr", "added"])
        for fn in sorted(pro_fn):
            for k in ["arith_fp", "lane", "data_mov", "vote", "other"]:
                n = nat_fn.get(fn, dict.fromkeys(nat, 0))[k]
                p = pro_fn[fn][k]
                w.writerow([fn, k, n, p, p - n])
    print("CSV ->", out2)


if __name__ == "__main__":
    main()
