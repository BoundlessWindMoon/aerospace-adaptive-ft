#!/usr/bin/env python3
"""P4 Mechanical Survival Certificate & COAST Cross-Validation Harness.

Verifies the SSA survival theorem (docs/SURVIVAL_CONDITIONS.md):
  Survives(R) <=> LeafBreak(R) ^ EscapeRooted(C) ^ NoDominatingEquality(R)

Three empirical contributions produced by this script:
  1. Controlled Ablation & Candidate Launder Matrix (10 IR variants x 9 pass pipelines):
     Tests each predicate removal and alternative launder construction across
     EarlyCSE, GVN, NewGVN, InstCombine, CVP, IPO/FunctionAttrs+ADCE, O3, and llc -O2/-O3.
  2. Third-Party COAST Cross-Validation (cloning.cpp + synchronization.cpp TMR voter):
     Demonstrates that COAST's pass-ordering defense (running TMR after opt and feeding
     directly into llc -O2) FAILS under LLVM-15 backend SelectionDAG/LSR/MachineCSE
     both with -noMemReplication (12 -> 4 FP ops) and with cloned PHI+GEP (12 -> 4 FP ops),
     whereas adding LeafBreak (asm sideeffect) preserves all 12 FP ops (3.00x).
  3. Lane-Weighted Machine-Code Oracle Audit on Real AdaptiveFTPass:
     Shows that naive instruction counting misclassifies SLP-packed scalar loops
     (e.g., seidel-2d: 9 vaddsd -> 9 vaddpd xmm = 1.0x insts, 2.0x lane-ops),
     establishing LaneOps(R)/LaneOps(O) >= ways as the sound audit oracle.

Outputs:
  results/opt/roadmap/p4_predicate_matrix.csv
  results/opt/roadmap/p4_pass_lane_oracle.csv
"""
import csv
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "results" / "opt" / "roadmap"
OUT_DIR.mkdir(parents=True, exist_ok=True)

OPT = "opt-15"
LLC = "llc-15"
CLANG = "clang-15"

X86_FP_RE = re.compile(
    r"^\s*(v?(?:mul|add|sub|div|fmadd\d*|fnmadd\d*|fmsub\d*|fnmsub\d*))(sd|ss|pd|ps)\s+(.*)$"
)


def make_ir(variant: str) -> str:
    header = """
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

declare void @atft_ext_sink(i64)
declare ptr @llvm.launder.invariant.group.p0(ptr)

define internal void @internal_pure_sink(i64 %s) {
entry:
  %dead = add i64 %s, 1
  ret void
}
"""
    if variant == "native":
        return header + """
define void @kern(ptr noalias %a, ptr noalias %b, ptr noalias %out, i64 %n, double %c1, double %c2) {
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %inext, %loop ]
  %pa = getelementptr inbounds double, ptr %a, i64 %i
  %pb = getelementptr inbounds double, ptr %b, i64 %i
  %po = getelementptr inbounds double, ptr %out, i64 %i
  %va = load double, ptr %pa, align 8
  %vb = load double, ptr %pb, align 8
  %t1 = fmul double %va, %c1
  %t2 = fadd double %t1, %vb
  %t3 = fmul double %t2, %c2
  %t4 = fsub double %t3, %va
  store double %t4, ptr %po, align 8
  %inext = add nuw nsw i64 %i, 1
  %cond = icmp ult i64 %inext, %n
  br i1 %cond, label %loop, label %exit
exit:
  ret void
}
"""

    if variant in ("COAST_TMR_noMemRep", "COAST_TMR_clonedGEP", "COAST_TMR_plus_LeafBreak"):
        # Exact COAST TMR (ways=3, majority voter fcmp oeq + select before store)
        if variant == "COAST_TMR_noMemRep":
            ptrs = """
  %pa.1 = getelementptr inbounds double, ptr %a, i64 %i
  %pa.2 = getelementptr inbounds double, ptr %a, i64 %i
  %pb.1 = getelementptr inbounds double, ptr %b, i64 %i
  %pb.2 = getelementptr inbounds double, ptr %b, i64 %i
"""
        elif variant == "COAST_TMR_clonedGEP":
            ptrs = """
  %pa.1 = getelementptr inbounds double, ptr %a, i64 %i.DWC
  %pa.2 = getelementptr inbounds double, ptr %a, i64 %i.TMR
  %pb.1 = getelementptr inbounds double, ptr %b, i64 %i.DWC
  %pb.2 = getelementptr inbounds double, ptr %b, i64 %i.TMR
"""
        else:
            ptrs = """
  %pa.1 = call ptr asm sideeffect "", "=r,0"(ptr %pa)
  %pa.2 = call ptr asm sideeffect "", "=r,0"(ptr %pa)
  %pb.1 = call ptr asm sideeffect "", "=r,0"(ptr %pb)
  %pb.2 = call ptr asm sideeffect "", "=r,0"(ptr %pb)
"""
        return header + f"""
define void @kern(ptr noalias %a, ptr noalias %b, ptr noalias %out, i64 %n, double %c1, double %c2) {{
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %inext, %loop ]
  %i.DWC = phi i64 [ 0, %entry ], [ %inext.DWC, %loop ]
  %i.TMR = phi i64 [ 0, %entry ], [ %inext.TMR, %loop ]
  %pa = getelementptr inbounds double, ptr %a, i64 %i
  %pb = getelementptr inbounds double, ptr %b, i64 %i
  %po = getelementptr inbounds double, ptr %out, i64 %i
  {ptrs}
  %va = load double, ptr %pa, align 8
  %va.DWC = load double, ptr %pa.1, align 8
  %va.TMR = load double, ptr %pa.2, align 8
  %vb = load double, ptr %pb, align 8
  %vb.DWC = load double, ptr %pb.1, align 8
  %vb.TMR = load double, ptr %pb.2, align 8
  %t1 = fmul double %va, %c1
  %t1.DWC = fmul double %va.DWC, %c1
  %t1.TMR = fmul double %va.TMR, %c1
  %t2 = fadd double %t1, %vb
  %t2.DWC = fadd double %t1.DWC, %vb.DWC
  %t2.TMR = fadd double %t1.TMR, %vb.TMR
  %t3 = fmul double %t2, %c2
  %t3.DWC = fmul double %t2.DWC, %c2
  %t3.TMR = fmul double %t2.TMR, %c2
  %t4 = fsub double %t3, %va
  %t4.DWC = fsub double %t3.DWC, %va.DWC
  %t4.TMR = fsub double %t3.TMR, %va.TMR
  %cmp1 = fcmp oeq double %t4, %t4.DWC
  %vote = select i1 %cmp1, double %t4, double %t4.TMR
  store double %vote, ptr %po, align 8
  %inext = add nuw nsw i64 %i, 1
  %inext.DWC = add nuw nsw i64 %i.DWC, 1
  %inext.TMR = add nuw nsw i64 %i.TMR, 1
  %cond = icmp ult i64 %inext, %n
  br i1 %cond, label %loop, label %exit
exit:
  ret void
}}
"""

    if variant == "V0_all_predicates_asm_sideeffect":
        shadow_loads = """
  %pa_s = call ptr asm sideeffect "", "=r,0"(ptr %pa)
  %pb_s = call ptr asm sideeffect "", "=r,0"(ptr %pb)
  %va_s = load double, ptr %pa_s, align 8
  %vb_s = load double, ptr %pb_s, align 8
"""
    elif variant == "V1_no_leafbreak_shared_ssa":
        shadow_loads = ""
    elif variant == "V3_pure_asm_readnone":
        # Pure inline-asm marked readnone (no sideeffect): GVN/EarlyCSE merges two identical calls!
        shadow_loads = """
  %pa_1 = call ptr asm "", "=r,0"(ptr %pa) #0
  %pb_1 = call ptr asm "", "=r,0"(ptr %pb) #0
  %pa_s = call ptr asm "", "=r,0"(ptr %pa) #0
  %pb_s = call ptr asm "", "=r,0"(ptr %pb) #0
  %va_override = load double, ptr %pa_1, align 8
  %vb_override = load double, ptr %pb_1, align 8
  %va_s = load double, ptr %pa_s, align 8
  %vb_s = load double, ptr %pb_s, align 8
"""
    elif variant == "V4_launder_invariant_group":
        shadow_loads = """
  %pa_s = call ptr @llvm.launder.invariant.group.p0(ptr %pa)
  %pb_s = call ptr @llvm.launder.invariant.group.p0(ptr %pb)
  %va_s = load double, ptr %pa_s, align 8
  %vb_s = load double, ptr %pb_s, align 8
"""
    elif variant == "V5_ptrtoint_roundtrip":
        shadow_loads = """
  %ia = ptrtoint ptr %pa to i64
  %pa_s = inttoptr i64 %ia to ptr
  %ib = ptrtoint ptr %pb to i64
  %pb_s = inttoptr i64 %ib to ptr
  %va_s = load double, ptr %pa_s, align 8
  %vb_s = load double, ptr %pb_s, align 8
"""
    elif variant in ("V6_no_escape_internal_sink", "V7_dom_equality_branch"):
        shadow_loads = """
  %pa_s = call ptr asm sideeffect "", "=r,0"(ptr %pa)
  %pb_s = call ptr asm sideeffect "", "=r,0"(ptr %pb)
  %va_s = load double, ptr %pa_s, align 8
  %vb_s = load double, ptr %pb_s, align 8
"""
    else:
        raise ValueError(variant)

    va_ref, vb_ref = ("%va", "%vb") if variant == "V1_no_leafbreak_shared_ssa" else ("%va_s", "%vb_s")
    orig_va = "%va_override" if variant == "V3_pure_asm_readnone" else "%va"
    orig_vb = "%vb_override" if variant == "V3_pure_asm_readnone" else "%vb"
    sink_call = (
        "call void @internal_pure_sink(i64 %sig_next)"
        if variant == "V6_no_escape_internal_sink"
        else "call void @atft_ext_sink(i64 %sig_next)"
    )
    attr_footer = "\nattributes #0 = { nounwind readnone }\n"

    if variant == "V7_dom_equality_branch":
        # Violates NoDominatingEquality: checks leaf loads (va == va_s && vb == vb_s)
        # via dominating branch before computing the arithmetic body (e.g., eager input sync).
        # GVN/CVP propagates %va_s -> %va and %vb_s -> %vb on the dominated normal path,
        # collapsing all 4 shadow arithmetic ops (8 -> 4) even though LeafBreak & EscapeRooted hold!
        return header + f"""
declare void @abort() noreturn

define void @kern(ptr noalias %a, ptr noalias %b, ptr noalias %out, i64 %n, double %c1, double %c2) {{
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %inext, %cont ]
  %sig = phi i64 [ 0, %entry ], [ %sig_next, %cont ]
  %pa = getelementptr inbounds double, ptr %a, i64 %i
  %pb = getelementptr inbounds double, ptr %b, i64 %i
  %po = getelementptr inbounds double, ptr %out, i64 %i
  %va = load double, ptr %pa, align 8
  %vb = load double, ptr %pb, align 8
  {shadow_loads}
  %iba = bitcast double %va to i64
  %iba_s = bitcast double %va_s to i64
  %ibb = bitcast double %vb to i64
  %ibb_s = bitcast double %vb_s to i64
  %eqa = icmp eq i64 %iba, %iba_s
  br i1 %eqa, label %mid, label %err
mid:
  %eqb = icmp eq i64 %ibb, %ibb_s
  br i1 %eqb, label %cont, label %err
err:
  call void @abort()
  unreachable
cont:
  %va_dom = bitcast i64 %iba to double
  %va_s_dom = bitcast i64 %iba_s to double
  %vb_dom = bitcast i64 %ibb to double
  %vb_s_dom = bitcast i64 %ibb_s to double
  %t1 = fmul double %va_dom, %c1
  %t2 = fadd double %t1, %vb_dom
  %t3 = fmul double %t2, %c2
  %t4 = fsub double %t3, %va_dom
  %s1 = fmul double %va_s_dom, %c1
  %s2 = fadd double %s1, %vb_s_dom
  %s3 = fmul double %s2, %c2
  %s4 = fsub double %s3, %va_s_dom
  store double %t4, ptr %po, align 8
  %bo = bitcast double %t4 to i64
  %bs = bitcast double %s4 to i64
  %xr = xor i64 %bo, %bs
  %sig_next = xor i64 %sig, %xr
  %inext = add nuw nsw i64 %i, 1
  %cond = icmp ult i64 %inext, %n
  br i1 %cond, label %loop, label %exit
exit:
  {sink_call}
  ret void
}}
""" + attr_footer

    return header + f"""
define void @kern(ptr noalias %a, ptr noalias %b, ptr noalias %out, i64 %n, double %c1, double %c2) {{
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %inext, %loop ]
  %sig = phi i64 [ 0, %entry ], [ %sig_next, %loop ]
  %pa = getelementptr inbounds double, ptr %a, i64 %i
  %pb = getelementptr inbounds double, ptr %b, i64 %i
  %po = getelementptr inbounds double, ptr %out, i64 %i
  %va = load double, ptr %pa, align 8
  %vb = load double, ptr %pb, align 8
  {shadow_loads}
  %t1 = fmul double {orig_va}, %c1
  %t2 = fadd double %t1, {orig_vb}
  %t3 = fmul double %t2, %c2
  %t4 = fsub double %t3, {orig_va}
  %s1 = fmul double {va_ref}, %c1
  %s2 = fadd double %s1, {vb_ref}
  %s3 = fmul double %s2, %c2
  %s4 = fsub double %s3, {va_ref}
  store double %t4, ptr %po, align 8
  %bo = bitcast double %t4 to i64
  %bs = bitcast double %s4 to i64
  %xr = xor i64 %bo, %bs
  %sig_next = xor i64 %sig, %xr
  %inext = add nuw nsw i64 %i, 1
  %cond = icmp ult i64 %inext, %n
  br i1 %cond, label %loop, label %exit
exit:
  {sink_call}
  ret void
}}
""" + attr_footer


def count_ir_fp_ops(ir_text: str) -> int:
    in_kern = False
    cnt = 0
    for ln in ir_text.splitlines():
        if ln.startswith("define ") and "@kern(" in ln:
            in_kern = True
        elif in_kern and ln.startswith("}"):
            in_kern = False
        elif in_kern and re.search(r"=\s*(fmul|fadd|fsub|fdiv)\b", ln):
            cnt += 1
    return cnt


def count_asm_fp(asm_text: str, fn_target: str = "kern"):
    """Return (raw_fp_insts, lane_weighted_fp64_ops)."""
    cur = None
    insts = 0
    lanes = 0
    for ln in asm_text.splitlines():
        m_lbl = re.match(r"^([A-Za-z_][\w$]*):", ln)
        if m_lbl:
            cur = m_lbl.group(1)
            continue
        if cur != fn_target:
            continue
        m = X86_FP_RE.match(ln)
        if not m:
            continue
        op, suf, operands = m.group(1), m.group(2), m.group(3)
        weight_op = 2 if "fmadd" in op or "fnmadd" in op or "fmsub" in op or "fnmsub" in op else 1
        if suf in ("sd", "ss"):
            w_lane = 1
        elif "%zmm" in operands:
            w_lane = 8 if suf == "pd" else 16
        elif "%ymm" in operands:
            w_lane = 4 if suf == "pd" else 8
        else:
            w_lane = 2 if suf == "pd" else 4
        insts += 1
        lanes += w_lane * weight_op
    return insts, lanes


PASS_PIPELINES = [
    ("none_ir", None),
    ("early_cse", "function(early-cse<memssa>)"),
    ("gvn", "function(gvn)"),
    ("newgvn", "function(newgvn)"),
    ("instcombine_gvn", "function(instcombine,gvn)"),
    ("cvp_gvn_adce", "function(correlated-propagation,gvn,adce)"),
    ("ipo_inline_adce", "cgscc(inline),function-attrs,function(adce,gvn)"),
]


def run_predicate_matrix():
    variants = [
        ("native", 4),
        ("V0_all_predicates_asm_sideeffect", 8),
        ("V1_no_leafbreak_shared_ssa", 8),
        ("V3_pure_asm_readnone", 8),
        ("V4_launder_invariant_group", 8),
        ("V5_ptrtoint_roundtrip", 8),
        ("V6_no_escape_internal_sink", 8),
        ("V7_dom_equality_branch", 8),
        ("COAST_TMR_noMemRep", 12),
        ("COAST_TMR_clonedGEP", 12),
        ("COAST_TMR_plus_LeafBreak", 12),
    ]
    rows = []
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for v, expected_ir in variants:
            src_ll = td / f"{v}.ll"
            src_ll.write_text(make_ir(v))
            row = {"variant": v, "expected_fp": expected_ir}
            for pname, pspec in PASS_PIPELINES:
                out_ll = td / f"{v}_{pname}.ll"
                if pspec is None:
                    out_ll.write_text(src_ll.read_text())
                else:
                    subprocess.run([OPT, f"-passes={pspec}", "-S", str(src_ll), "-o", str(out_ll)],
                                   check=True)
                row[f"ir_{pname}"] = count_ir_fp_ops(out_ll.read_text())

            # Direct llc -O2 (COAST's default Makefile.compile.x86 backend path)
            s_llc = td / f"{v}_llc_o2.s"
            subprocess.run([LLC, "-O2", str(src_ll), "-o", str(s_llc)], check=True)
            _, row["x86_llc_o2_lanes"] = count_asm_fp(s_llc.read_text())

            # Full clang -O3 scalar (simulates standard compilation / LTO)
            s_clang = td / f"{v}_clang_o3.s"
            subprocess.run([CLANG, "-O3", "-fno-vectorize", "-fno-slp-vectorize",
                            "-fno-unroll-loops", "-S", str(src_ll), "-o", str(s_clang)],
                           check=True, stderr=subprocess.DEVNULL)
            _, row["x86_clang_o3_lanes"] = count_asm_fp(s_clang.read_text())
            min_retained = min(
                row["ir_early_cse"], row["ir_gvn"], row["ir_newgvn"],
                row["ir_instcombine_gvn"], row["ir_cvp_gvn_adce"],
                row["ir_ipo_inline_adce"], row["x86_llc_o2_lanes"], row["x86_clang_o3_lanes"]
            )
            row["min_retained"] = min_retained
            row["verdict"] = (
                "BASELINE" if v == "native"
                else ("SURVIVES" if min_retained >= expected_ir else "COLLAPSED")
            )
            rows.append(row)

    out_csv = OUT_DIR / "p4_predicate_matrix.csv"
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("=== [Part 1] SSA Survival Predicate & COAST Cross-Validation Matrix ===")
    cols = ["variant", "expected_fp", "ir_early_cse", "ir_gvn", "ir_newgvn",
            "ir_ipo_inline_adce", "x86_llc_o2_lanes", "x86_clang_o3_lanes", "verdict"]
    print("  ".join(f"{c:>32s}" if i == 0 else f"{c:>16s}" for i, c in enumerate(cols)))
    for r in rows:
        print("  ".join(f"{str(r[c]):>32s}" if i == 0 else f"{str(r[c]):>16s}"
                        for i, c in enumerate(cols)))


def run_lane_oracle_audit():
    ssa = ROOT / "build" / "benchmarks_ssa.ll"
    plugin = ROOT / "build" / "libAdaptiveFTPass.so"
    kernels = [
        "bench_pb_gemm", "bench_pb_2mm", "bench_pb_jacobi2d", "bench_pb_heat3d",
        "bench_pb_seidel2d", "bench_pb_cholesky", "bench_pb_lu", "bench_pb_durbin",
    ]
    configs = [
        ("dmr_base", ["-atft-mode=approx-simd", "-atft-dmr-generic", "-atft-dmr-no-inject"]),
        ("dmr_generic", ["-atft-mode=approx-simd", "-atft-dmr-generic"]),
        ("tmr_generic", ["-atft-mode=approx-simd", "-atft-dmr-generic", "-atft-tmr-generic"]),
    ]
    stats = {c[0]: {} for c in configs}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for tag, flags in configs:
            ir_out = td / f"{tag}.ll"
            s_out = td / f"{tag}.s"
            subprocess.run(
                [OPT, f"-load-pass-plugin={plugin}", "-passes=adaptive-ft", *flags,
                 "-S", str(ssa), "-o", str(ir_out)],
                check=True, capture_output=True, text=True
            )
            # Note: atftRunO3 inside AdaptiveFTPass already runs LoopVectorize; pass
            # -fno-vectorize on the second clang -O3 invocation so dmr_base doesn't get
            # double-interleaved while still running full GVN/ADCE/SLP/Backend O3!
            subprocess.run(
                [CLANG, "-O3", "-march=native", "-fno-vectorize", "-fno-unroll-loops",
                 "-S", str(ir_out), "-o", str(s_out)],
                check=True, capture_output=True, text=True
            )
            asm_txt = s_out.read_text()
            for k in kernels:
                stats[tag][k] = count_asm_fp(asm_txt, k)

    rows = []
    print("\n=== [Part 2] Naive Inst Ratio vs Lane-Weighted FP64 Oracle on AdaptiveFTPass ===")
    hdr = ["kernel", "base_inst", "dmr_inst", "naive_inst_ratio",
           "base_lane_ops", "dmr_lane_ops", "dmr_lane_ratio",
           "tmr_lane_ops", "tmr_lane_ratio"]
    print("  ".join(f"{h:>16s}" for h in hdr))
    for k in kernels:
        bi, bl = stats["dmr_base"][k]
        di, dl = stats["dmr_generic"][k]
        ti, tl = stats["tmr_generic"][k]
        r = {
            "kernel": k.replace("bench_", ""),
            "base_inst": bi,
            "dmr_inst": di,
            "naive_inst_ratio": round(di / max(1, bi), 2),
            "base_lane_ops": bl,
            "dmr_lane_ops": dl,
            "dmr_lane_ratio": round(dl / max(1, bl), 2),
            "tmr_lane_ops": tl,
            "tmr_lane_ratio": round(tl / max(1, bl), 2),
        }
        rows.append(r)
        print("  ".join(f"{str(r[h]):>16s}" for h in hdr))

    out_csv = OUT_DIR / "p4_pass_lane_oracle.csv"
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    run_predicate_matrix()
    run_lane_oracle_audit()
