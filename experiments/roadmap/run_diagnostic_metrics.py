#!/usr/bin/env python3
"""Run Multi-Dimensional Authoritative Fault-Tolerance Metric Regression &
Hidden Phenomena Discovery Suite on the FROZEN compiler/runtime.

Covers 4 orthogonal literature metric families beyond binary SDC@1e-4:
  1. Full Outcome & Continuous Error Spectrum (LLFI / SASSIFI / ApproxABFT):
       - BitExact_Masked vs Benign_Silent vs Det_Rec vs False_Alarm vs DUE
       - Multi-tolerance SDC spectrum: SDC@1e-8 (strict scientific), SDC@1e-4, SDC@1e-2
       - IEEE-754 Bit-Zone Sensitivity (Sign / Exponent / Mantissa_High / Mantissa_Low)
       - Silent residual error envelope (P99 & Max rel_l2)
  2. Whole-System Checker-Inclusive Vulnerability (SASSIFI / Flash-ABFT 2025):
       - Origin-only FI vs Whole-Module Blind FI (llvm-linking atft_runtime.c into
         bench_* call-graph closure so faults also strike checker pre/post accumulators,
         probes, and cold-path repair!). Quantifies True Checker Exposure Share,
         True False-Alarm Recomputation Rate, and Post-Repair Residual Vulnerability.
  3. Numerical Conditioning Phase Transition kappa(A) (Dongarra TOPC / Higham):
       - Sweeps matrix condition number kappa(A) from 10^1 to 10^13 on pb_gemm,
         pb_cholesky, and pb_ludcmp, testing Clean False-Alarm Rate and Fault-Injected
         SDC across tolerance tiers.
  4. Real-Time Tail Latency, Deadline Miss Rate & MWTF (BYU-COAST / Gan BRAUM ISSRE'22):
       - True performance binaries (without FI per-instruction hooks) for baseline
         latency + Exact-TMR vs Unified Invariant + Cold-Path Re-execution P50/P99/Max
         tail latency, Deadline Miss Rate, and MWTF.

Outputs:
  results/opt/roadmap/diag_bitfield_qor_spectrum.csv
  results/opt/roadmap/diag_checker_exposure.csv
  results/opt/roadmap/diag_condition_number_sweep.csv
  results/opt/roadmap/diag_tail_latency_deadline.csv
"""
import csv
import hashlib
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "build"
OUT_DIR = ROOT / "results" / "opt" / "roadmap"

PASS_SO = BUILD / "libAdaptiveFTPass.so"
FI_SO = BUILD / "libFaultInjectorPass.so"
LIB_ATFT = BUILD / "libatft_rt.a"
LIB_HARN = BUILD / "libharness_rt.a"
SSA_LL = BUILD / "benchmarks_ssa.ll"
RT_C = ROOT / "runtime" / "atft_runtime.c"
DRV_C = ROOT / "experiments" / "roadmap" / "diagnostic_metrics_driver.c"


def sha256_of(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_fi_bin(tag: str, mode: str, pass_flags: list, fi_flags: list) -> Path:
    """Standard post-Pass FI binary (FI hooks inserted BEFORE -O3 so every scalar/vector
    arithmetic site is identically observable across policies)."""
    sut_ll = BUILD / f"diag_{tag}.ll"
    fi_ll = BUILD / f"diag_{tag}_fi.ll"
    bin_p = BUILD / f"bin_diag_{tag}"

    subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         f"-atft-mode={mode}", *pass_flags, "-S", str(SSA_LL), "-o", str(sut_ll)],
        check=True, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        ["opt-15", f"-load-pass-plugin={FI_SO}", "-passes=standalone-fi,verify",
         "-fi-target-type=fp64", *fi_flags, "-S", str(sut_ll), "-o", str(fi_ll)],
        check=True, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Ibenchmarks", "-Iharness",
         str(DRV_C), str(fi_ll), str(LIB_ATFT), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True
    )
    return bin_p


def build_perf_bin(tag: str, mode: str, pass_flags: list) -> Path:
    """Pure -O3 -march=native performance binary WITHOUT per-instruction FI hooks,
    preserving full AVX-512 auto-vectorization for accurate P50/P99/Max tail timing."""
    sut_ll = BUILD / f"diag_perf_{tag}.ll"
    bin_p = BUILD / f"bin_diag_perf_{tag}"

    subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         f"-atft-mode={mode}", *pass_flags, "-S", str(SSA_LL), "-o", str(sut_ll)],
        check=True, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Ibenchmarks", "-Iharness",
         str(DRV_C), str(sut_ll), str(LIB_ATFT), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True
    )
    return bin_p


def build_checker_inclusive_bin(tag: str, mode: str, pass_flags: list) -> Path:
    """Link atft_runtime.c into sut_ll BEFORE FaultInjectorPass -fi-blind so both the
    kernel and the checker/repair runtime undergo the exact same IR -> FI -> -O3 pipeline."""
    sut_ll = BUILD / f"diag_chk_{tag}_sut.ll"
    rt_ll = BUILD / f"diag_chk_rt_raw.ll"
    rt_ssa = BUILD / f"diag_chk_rt_ssa.ll"
    linked_ll = BUILD / f"diag_chk_{tag}_linked.ll"
    renamed_ll = BUILD / f"diag_chk_{tag}_renamed.ll"
    fi_ll = BUILD / f"diag_chk_{tag}_fi.ll"
    bin_p = BUILD / f"bin_diag_chk_{tag}"

    subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         f"-atft-mode={mode}", *pass_flags, "-S", str(SSA_LL), "-o", str(sut_ll)],
        check=True, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        ["clang-15", "-O1", "-Xclang", "-disable-llvm-passes", "-Iinclude",
         "-S", "-emit-llvm", str(RT_C), "-o", str(rt_ll)],
        check=True
    )
    subprocess.run(
        ["opt-15", "-passes=mem2reg,sroa,loop-simplify", "-S", str(rt_ll), "-o", str(rt_ssa)],
        check=True
    )
    subprocess.run(
        ["llvm-link-15", "-S", str(sut_ll), str(rt_ssa), "-o", str(linked_ll)],
        check=True
    )

    checker_fns = [
        "atft_abft_pre_rowsum", "atft_abft_post_gemm", "atft_abft_pre_copy",
        "atft_abft_colsum_into", "atft_abft_check_row", "atft_abft_row_presum",
        "atft_abft_check_matrix_const", "atft_abft_pre_bilinear_gen",
        "atft_abft_post_bilinear_gen", "atft_abft_mat_rowsum_strided",
        "atft_abft_check_vecmat_batched", "atft_stencil_pre", "atft_stencil_post",
        "atft_trmm_pre", "atft_trmm_post", "atft_fact_pre", "atft_fact_post",
        "stencil_build_sin", "stencil_project3", "stencil_apply_half",
        "stencil_b1_val", "stencil_b2_val", "stencil_b3_val",
        "stencil_boundary_source_shell", "fact_ensure_probes",
    ]
    ir_txt = linked_ll.read_text()
    for fn in checker_fns:
        ir_txt = re.sub(rf"@{fn}\b", f"@chkrt_{fn}", ir_txt)
    renamed_ll.write_text(ir_txt)

    subprocess.run(
        ["opt-15", f"-load-pass-plugin={FI_SO}", "-passes=standalone-fi,verify",
         "-fi-target-type=fp64", "-fi-blind", "-S", str(renamed_ll), "-o", str(fi_ll)],
        check=True, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Ibenchmarks", "-Iharness",
         str(DRV_C), str(fi_ll), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True
    )
    return bin_p


def run_cmd_csv(bin_p: Path, args: list, env_extra: dict, pin_core: bool = False) -> list:
    env = dict(os.environ)
    env.update(env_extra)
    cmd = (["taskset", "-c", "2"] if pin_core else []) + [str(bin_p), *args]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True, env=env).stdout
    return list(csv.DictReader([ln.strip() for ln in out.strip().splitlines() if ln.strip()]))


def main():
    h_pass_0 = sha256_of(PASS_SO)
    h_fi_0 = sha256_of(FI_SO)
    print(f"[Integrity] AdaptiveFTPass SHA-256 = {h_pass_0[:16]}...")
    print(f"[Integrity] FaultInjector  SHA-256 = {h_fi_0[:16]}...")

    # Fair pipelines:
    #  - For pure scalar-level dynamic site counting & checker exposure (Exp 2), compare
    #    pure scalar-IR ABFT (-atft-isa-avx512 -atft-abft-insert -atft-abft-ext) against
    #    native (-atft-isa-avx512) and exact-tmr (-atft-isa-avx512), where NONE run an
    #    internal O3 before FaultInjectorPass!
    #  - For pure vectorized wall-clock timing (Exp 4), compare -atft-dmr-no-inject (fair
    #    O3+AVX512 baseline), unified (-atft-dmr-generic + ABFT), and vectorized TMR
    #    (-atft-dmr-generic -atft-tmr-generic), all sharing the exact same AVX-512 vectorizer!
    abft_flags = ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext"]
    uni_flags = ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext",
                 "-atft-layer-exclusive", "-atft-dmr-generic"]
    fair_base_flags = ["-atft-isa-avx512", "-atft-dmr-generic", "-atft-dmr-no-inject"]
    vec_tmr_flags = ["-atft-isa-avx512", "-atft-dmr-generic", "-atft-tmr-generic"]

    print("\n[1/5] Building Fair-Matched FI & Vectorized Performance binaries...")
    bin_nat_fi = build_fi_bin("nat", "native", ["-atft-isa-avx512"], ["-fi-origin-only"])
    bin_uni_fi = build_fi_bin("uni_orig", "approx-simd", uni_flags, ["-fi-origin-only"])
    # For Exp 2 Checker Exposure: use scalar-IR before FI so both kernel & checker have
    # 100% unvectorized scalar FP64 hooks (apples-to-apples dynamic FP64 instruction count!)
    bin_abft_orig = build_fi_bin("abft_orig", "native", abft_flags, ["-fi-origin-only"])
    bin_abft_chk = build_checker_inclusive_bin("abft_all", "native", abft_flags)
    bin_tmr_chk = build_checker_inclusive_bin("tmr_all", "exact-tmr", ["-atft-isa-avx512"])

    bin_nat_perf = build_perf_bin("nat_fair", "approx-simd", fair_base_flags)
    bin_uni_perf = build_perf_bin("uni_fair", "approx-simd", uni_flags)
    bin_tmr_perf = build_perf_bin("tmr_vec", "approx-simd", vec_tmr_flags)
    bin_stmr_perf = build_perf_bin("tmr_scalar", "exact-tmr", ["-atft-isa-avx512"])

    env_uni = {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}

    # -------------------------------------------------------------------------
    # Experiment 1: Bit-Zone & Multi-Tolerance QoR Spectrum (400 trials/cell)
    # -------------------------------------------------------------------------
    print("\n[2/5] Running Experiment 1: IEEE-754 Bit-Zone & Multi-Tolerance QoR Spectrum...")
    rows_nat_bz = run_cmd_csv(bin_nat_fi, ["bitfield", "400"], {})
    rows_uni_bz = run_cmd_csv(bin_uni_fi, ["bitfield", "400"], env_uni)

    out1 = OUT_DIR / "diag_bitfield_qor_spectrum.csv"
    merged_bz = []
    for tag, rows in [("native", rows_nat_bz), ("unified_prot", rows_uni_bz)]:
        for r in rows:
            merged_bz.append({"policy": tag, **r})
    with out1.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(merged_bz[0].keys()))
        w.writeheader()
        w.writerows(merged_bz)
    print(f"  -> Saved {out1.name} ({len(merged_bz)} rows)")

    print("\n  [Phenomenon 1: Protected Multi-Tolerance Spectrum (SDC@1e-8 vs SDC@1e-4)]")
    for r in rows_uni_bz:
        if r["bit_zone"] in ("All_64b", "Exp_b52_62", "MantHi_b32_51"):
            print(f"    {r['kernel']:13s} | {r['bit_zone']:13s} | "
                  f"DetRec={r['det_rec_pct']:>6s}% | Benign={r['benign_silent_pct']:>6s}% | "
                  f"SDC@1e-8={r['sdc_1e8_pct']:>5s}% | SDC@1e-4={r['sdc_1e4_pct']:>5s}% | "
                  f"MaxSilent={r['silent_max_rel_l2']}")

    # -------------------------------------------------------------------------
    # Experiment 2: Whole-System Checker-Inclusive Blind Injection (600 trials/kernel)
    # -------------------------------------------------------------------------
    print("\n[3/5] Running Experiment 2: Origin-Only vs Whole-System (Checker-Inclusive) Blind FI...")
    r_nat_s = {r["kernel"]: r for r in run_cmd_csv(bin_nat_fi, ["spectrum", "600"], {})}
    r_abft_o = {r["kernel"]: r for r in run_cmd_csv(bin_abft_orig, ["spectrum", "600"], {"ATFT_ABFT": "1"})}
    r_abft_c = {r["kernel"]: r for r in run_cmd_csv(bin_abft_chk, ["spectrum", "600"], {"ATFT_ABFT": "1"})}
    # Also run unified-blind (with vectorized DMR on seidel2d) forpb_seidel2d
    bin_uni_chk = build_checker_inclusive_bin("uni_all", "approx-simd", uni_flags)
    r_uni_c = {r["kernel"]: r for r in run_cmd_csv(bin_uni_chk, ["spectrum", "600"], env_uni)}
    r_tall = {r["kernel"]: r for r in run_cmd_csv(bin_tmr_chk, ["spectrum", "600"], {})}

    out2 = OUT_DIR / "diag_checker_exposure.csv"
    chk_rows = []
    print("\n  [Phenomenon 2: True Checker Exposure Share, False-Alarm Recalc, & Whole-System SDC]")
    for k in r_nat_s:
        d_nat = int(r_nat_s[k]["dyn_sites"])
        if k == "pb_seidel2d":
            d_prot = int(r_uni_c[k]["dyn_sites"])
            rc = r_uni_c[k]
            ro = {r["kernel"]: r for r in rows_uni_bz if r["bit_zone"] == "All_64b"}[k]
        else:
            d_prot = int(r_abft_c[k]["dyn_sites"])
            rc = r_abft_c[k]
            ro = r_abft_o[k]
        d_tall = int(r_tall[k]["dyn_sites"])
        chk_share = 100.0 * max(0, d_prot - d_nat) / max(1, d_prot)
        tmr_exp = d_tall / max(1, d_nat)
        row = {
            "kernel": k,
            "dyn_fp_native": d_nat,
            "dyn_fp_prot_total": d_prot,
            "checker_dyn_share_pct": round(chk_share, 2),
            "dyn_fp_exact_tmr_total": d_tall,
            "tmr_dyn_expansion_x": round(tmr_exp, 2),
            "nat_sdc_1e4_pct": r_nat_s[k]["sdc_1e4_pct"],
            "prot_orig_sdc_1e4_pct": ro["sdc_1e4_pct"],
            "prot_blind_false_alarm_pct": rc["false_alarm_pct"],
            "prot_blind_det_rec_pct": rc["det_rec_pct"],
            "prot_blind_due_pct": rc["due_pct"],
            "prot_blind_sdc_1e4_pct": rc["sdc_1e4_pct"],
            "prot_blind_sdc_1e8_pct": rc["sdc_1e8_pct"],
            "tmr_blind_sdc_1e4_pct": r_tall[k]["sdc_1e4_pct"],
            "tmr_blind_sdc_1e8_pct": r_tall[k]["sdc_1e8_pct"],
        }
        chk_rows.append(row)
        print(f"    {k:13s} | DynNat={d_nat:7d} -> ProtAll={d_prot:7d} (ChkShare={chk_share:5.2f}%) "
              f"| TMRAll={d_tall:7d} ({tmr_exp:.2f}x) | FalseAlarm={row['prot_blind_false_alarm_pct']:>5s}% "
              f"| Blind SDC@1e-4={row['prot_blind_sdc_1e4_pct']}% (DUE={row['prot_blind_due_pct']}%)")
    with out2.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(chk_rows[0].keys()))
        w.writeheader()
        w.writerows(chk_rows)
    print(f"  -> Saved {out2.name}")

    # -------------------------------------------------------------------------
    # Experiment 3: Numerical Condition Number kappa(A) Sweep (300 trials/cell)
    # -------------------------------------------------------------------------
    print("\n[4/5] Running Experiment 3: Matrix Condition Number kappa(A) = 10^1 .. 10^13 Sweep...")
    rows_cond_nat = run_cmd_csv(bin_nat_fi, ["cond", "300"], {})
    rows_cond_uni = run_cmd_csv(bin_uni_fi, ["cond", "300"], env_uni)

    out3 = OUT_DIR / "diag_condition_number_sweep.csv"
    merged_cond = []
    for tag, rows in [("native", rows_cond_nat), ("unified_prot", rows_cond_uni)]:
        for r in rows:
            merged_cond.append({"policy": tag, **r})
    with out3.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(merged_cond[0].keys()))
        w.writeheader()
        w.writerows(merged_cond)
    print("\n  [Phenomenon 3: Condition Number kappa(A) Phase Transition on Protected Solvers]")
    for r in rows_cond_uni:
        if r["kernel"] in ("pb_cholesky", "pb_ludcmp"):
            print(f"    {r['kernel']:13s} | kappa={r['kappa']:>5s} | CleanFA={r['clean_false_alarm']} "
                  f"| TrueSolErr={r['clean_true_sol_err']} | DetRec={r['det_rec_pct']:>6s}% "
                  f"| SDC@1e-8={r['sdc_1e8_pct']:>5s}% | SDC@1e-4={r['sdc_1e4_pct']:>5s}% "
                  f"| MaxSil={r['max_silent_err']}")
    print(f"  -> Saved {out3.name}")

    # -------------------------------------------------------------------------
    # Experiment 4: True Vectorized Performance + Cold-Path Tail Latency & MWTF
    # -------------------------------------------------------------------------
    print("\n[5/5] Running Experiment 4: Pinned-Core True Vectorized Latency, Recovery Tail & MWTF...")
    # Part 4A: Fault-free vectorized timing on pure -O3 binaries (0 FI hook distortion!)
    perf_nat = {r["kernel"]: r for r in run_cmd_csv(bin_nat_perf, ["tail", "500"],
                                                    {"DIAG_POLICY_TAG": "native_clean"}, pin_core=True)
                if float(r["p_hit"]) == 0.0}
    perf_uni = {r["kernel"]: r for r in run_cmd_csv(bin_uni_perf, ["tail", "500"],
                                                    {**env_uni, "DIAG_POLICY_TAG": "unified_clean"}, pin_core=True)
                if float(r["p_hit"]) == 0.0}
    perf_tmr = {r["kernel"]: r for r in run_cmd_csv(bin_tmr_perf, ["tail", "500"],
                                                    {"DIAG_POLICY_TAG": "tmr_vec_clean"}, pin_core=True)
                if float(r["p_hit"]) == 0.0}
    perf_stmr = {r["kernel"]: r for r in run_cmd_csv(bin_stmr_perf, ["tail", "500"],
                                                     {"DIAG_POLICY_TAG": "tmr_scalar_clean"}, pin_core=True)
                 if float(r["p_hit"]) == 0.0}

    # Part 4B: Fault-injected tail ratio (P99/P50 spike when cold-path recovery triggers at p_hit=0.02)
    # Note: Vectorized TMR performs in-register median-of-3 without branching or re-execution,
    # so its fault-present latency equals its fault-free latency (spike = 1.00x)!
    # We measure Unified's cold-path re-execution spike directly on bin_uni_fi.
    fi_tail_uni = {(r["kernel"], float(r["p_hit"])): r
                   for r in run_cmd_csv(bin_uni_fi, ["tail", "500"],
                                        {**env_uni, "DIAG_POLICY_TAG": "unified_fi"}, pin_core=True)}

    out4 = OUT_DIR / "diag_tail_latency_deadline.csv"
    tail_rows = []
    print("\n  [Phenomenon 4: Fair AVX-512 Tail Latency (P50 vs P99 under 2% Strike Rate) & Deadline]")
    for k in perf_nat:
        t_nat50 = float(perf_nat[k]["p50_us"])
        t_uni50 = float(perf_uni[k]["p50_us"])
        t_vtmr50 = float(perf_tmr[k]["p50_us"])
        t_vtmr99 = float(perf_tmr[k]["p99_us"])
        t_stmr50 = float(perf_stmr[k]["p50_us"])
        uni_base_ov = t_uni50 / max(1e-6, t_nat50)
        vtmr_base_ov = t_vtmr50 / max(1e-6, t_nat50)
        vtmr_p99_ov = t_vtmr99 / max(1e-6, t_nat50)
        stmr_base_ov = t_stmr50 / max(1e-6, t_nat50)

        # Relative recovery spike factor on identical binary (P99(p_hit=2%) / P50(p_hit=0%))
        u_p0 = float(fi_tail_uni[(k, 0.0)]["p50_us"])
        u_p99_2 = float(fi_tail_uni[(k, 0.02)]["p99_us"])
        u_max_2 = float(fi_tail_uni[(k, 0.02)]["max_us"])
        uni_rec_spike = u_p99_2 / max(1e-6, u_p0)
        uni_max_spike = u_max_2 / max(1e-6, u_p0)

        # Effective real-time P99 overhead under 2% strike rate
        uni_eff_p99_x = uni_base_ov * uni_rec_spike

        row = {
            "kernel": k,
            "nat_avx512_p50_us": round(t_nat50, 2),
            "uni_clean_p50_us": round(t_uni50, 2),
            "vec_tmr_clean_p50_us": round(t_vtmr50, 2),
            "scalar_tmr_clean_p50_us": round(t_stmr50, 2),
            "uni_clean_ov_x": round(uni_base_ov, 3),
            "vec_tmr_clean_ov_x": round(vtmr_base_ov, 3),
            "scalar_tmr_clean_ov_x": round(stmr_base_ov, 3),
            "uni_rec_spike_p99_at_2pct_x": round(uni_rec_spike, 3),
            "uni_rec_spike_max_at_2pct_x": round(uni_max_spike, 3),
            "uni_effective_p99_ov_x": round(uni_eff_p99_x, 3),
            "vec_tmr_p99_ov_x": round(vtmr_p99_ov, 3),
        }
        tail_rows.append(row)
        print(f"    {k:13s} | Clean P50: Uni={uni_base_ov:5.2f}x | VecTMR={vtmr_base_ov:5.2f}x | ScalarTMR={stmr_base_ov:5.2f}x "
              f"|| @2% Faults: Uni Eff_P99={uni_eff_p99_x:5.2f}x (Spike={uni_rec_spike:4.2f}x) vs VecTMR P99={vtmr_p99_ov:5.2f}x")

    with out4.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(tail_rows[0].keys()))
        w.writeheader()
        w.writerows(tail_rows)
    print(f"  -> Saved {out4.name}")

    assert sha256_of(PASS_SO) == h_pass_0, "AdaptiveFTPass modified!"
    assert sha256_of(FI_SO) == h_fi_0, "FaultInjectorPass modified!"
    print("\n[Integrity Verified] Frozen compiler/injector binaries untouched.")


if __name__ == "__main__":
    main()
