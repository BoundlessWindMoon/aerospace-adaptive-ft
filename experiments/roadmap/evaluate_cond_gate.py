#!/usr/bin/env python3
"""Evaluate Higham Machine-Precision Tight Bound + Condition-Number Gated
Dual-Version Dispatch (-atft-cond-gate + ATFT_COND_GATE=1) across:
  1. Matrix condition number kappa(A) in [1e1, 1e13] on pb_ludcmp & pb_cholesky
     (300 paired binary FI trials/cell), comparing 5 policies:
       - native
       - abft_legacy_tol (heuristic 1e-8/1e-7)
       - abft_higham_tight (Higham u_fp64 backward bound, no cond-gate)
       - cond_gated_dual (-atft-cond-gate: O(N^2) ABFT when well-conditioned,
                          auto-escalating to Exact-TMR when kappa(A)*4*tau > 1e-4)
       - always_tmr (always-on Exact-TMR)
  2. Pinned-core pure -O3 wall-clock overhead at N=256 (well-conditioned kappa=1e2
     vs ill-conditioned kappa=1e11).
  3. Zero-hardcoding generalization check on unseen held-out external solver
     ho_od_normal_eq (verifying ATFT_COND_GATE_EMITTED automatically fires).

Outputs:
  results/opt/roadmap/cond_gate_fi_sweep.csv
  results/opt/roadmap/cond_gate_perf.csv
"""
import csv
import os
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
DRV_C = ROOT / "experiments" / "roadmap" / "cond_gate_driver.c"
HO_C = ROOT / "experiments" / "roadmap" / "heldout_unseen_kernels.c"


def build_bin(tag: str, mode: str, pass_flags: list, with_fi: bool) -> Path:
    sut_ll = BUILD / f"cg_{tag}.ll"
    p = subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         f"-atft-mode={mode}", *pass_flags, "-S", str(SSA_LL), "-o", str(sut_ll)],
        check=True, capture_output=True, text=True
    )
    for ln in p.stderr.splitlines():
        if ln.startswith("ATFT_COND_GATE_EMITTED,") or ln.startswith("ATFT_COND_SAFE_"):
            print(f"  [Pass:{tag}] {ln}")

    src_ll = sut_ll
    if with_fi:
        fi_ll = BUILD / f"cg_{tag}_fi.ll"
        subprocess.run(
            ["opt-15", f"-load-pass-plugin={FI_SO}", "-passes=standalone-fi,verify",
             "-fi-target-type=fp64", "-fi-origin-only", "-S", str(sut_ll), "-o", str(fi_ll)],
            check=True, stderr=subprocess.DEVNULL
        )
        src_ll = fi_ll

    bin_p = BUILD / f"bin_cg_{tag}_{'fi' if with_fi else 'perf'}"
    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Ibenchmarks", "-Iharness",
         str(DRV_C), str(src_ll), str(LIB_ATFT), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True
    )
    return bin_p


def run_csv(bin_p: Path, args: list, env_extra: dict, pin: bool = False) -> list:
    env = dict(os.environ)
    env.update(env_extra)
    cmd = (["taskset", "-c", "2"] if pin else []) + [str(bin_p), *args]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True, env=env).stdout
    return list(csv.DictReader([ln.strip() for ln in out.strip().splitlines() if ln.strip()]))


def verify_heldout_cond_gate():
    raw_ll = BUILD / "cg_ho_raw.ll"
    ssa_ll = BUILD / "cg_ho_ssa.ll"
    sut_ll = BUILD / "cg_ho_sut.ll"
    subprocess.run(
        ["clang-15", "-O0", "-Xclang", "-disable-O0-optnone", "-S", "-emit-llvm",
         str(HO_C), "-o", str(raw_ll)], check=True
    )
    subprocess.run(
        ["opt-15", "-passes=always-inline,sroa,mem2reg,loop-simplify",
         "-S", str(raw_ll), "-o", str(ssa_ll)], check=True
    )
    p = subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         "-atft-mode=approx-simd", "-atft-isa-avx512", "-atft-abft-insert",
         "-atft-abft-ext", "-atft-layer-exclusive", "-atft-dmr-generic",
         "-atft-cond-gate", "-S", str(ssa_ll), "-o", str(sut_ll)],
        check=True, capture_output=True, text=True
    )
    emitted = [ln for ln in p.stderr.splitlines() if "ATFT_COND_GATE_EMITTED" in ln]
    print("\n[Held-Out Unseen Generalization Check for -atft-cond-gate]")
    for ln in emitted:
        print(f"  {ln}")
    assert any("bench_ho_od_normal_eq" in ln for ln in emitted), "Expected ho_od_normal_eq to be cond-gated!"


def main():
    print("=== [1/3] Building FI & Vectorized Perf Binaries ===")
    abft_flags = ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext"]
    cg_fi_flags = ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext", "-atft-cond-gate"]
    cg_perf_flags = ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext",
                     "-atft-layer-exclusive", "-atft-dmr-generic", "-atft-cond-gate"]
    fair_base_flags = ["-atft-isa-avx512", "-atft-dmr-generic", "-atft-dmr-no-inject"]
    vec_tmr_flags = ["-atft-isa-avx512", "-atft-dmr-generic", "-atft-tmr-generic"]

    # FI binaries
    b_nat_fi = build_bin("nat", "native", ["-atft-isa-avx512"], True)
    b_abft_fi = build_bin("abft", "native", abft_flags, True)
    b_cg_fi = build_bin("condgate", "native", cg_fi_flags, True)
    b_tmr_fi = build_bin("tmr", "exact-tmr", ["-atft-isa-avx512"], True)

    # Pure -O3 AVX-512 perf binaries (fair apples-to-apples)
    b_nat_p = build_bin("nat_fair", "approx-simd", fair_base_flags, False)
    b_cg_p = build_bin("condgate_vec", "approx-simd", cg_perf_flags, False)
    b_vtmr_p = build_bin("vtmr_vec", "approx-simd", vec_tmr_flags, False)

    print("\n=== [2/3] Running Condition-Number FI Sweep (kappa=1e1..1e13, 300 trials/cell) ===")
    fi_all = []
    fi_all += run_csv(b_nat_fi, ["fi", "300"], {"CG_POLICY_TAG": "native"})
    fi_all += run_csv(b_abft_fi, ["fi", "300"], {
        "CG_POLICY_TAG": "abft_legacy_tol", "ATFT_ABFT": "1", "ATFT_ABFT_FACT_LEGACY_TOL": "1"
    })
    fi_all += run_csv(b_abft_fi, ["fi", "300"], {
        "CG_POLICY_TAG": "abft_higham_tight", "ATFT_ABFT": "1"
    })
    fi_all += run_csv(b_cg_fi, ["fi", "300"], {
        "CG_POLICY_TAG": "cond_gated_dual", "ATFT_ABFT": "1",
        "ATFT_COND_GATE": "1", "ATFT_FWD_TOL": "1e-4"
    })
    fi_all += run_csv(b_tmr_fi, ["fi", "300"], {"CG_POLICY_TAG": "always_tmr"})

    out_fi = OUT_DIR / "cond_gate_fi_sweep.csv"
    with out_fi.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(fi_all[0].keys()))
        w.writeheader()
        w.writerows(fi_all)

    # Print clean side-by-side table for pb_ludcmp
    by_pk = {(r["policy"], r["kernel"], r["kappa_true"]): r for r in fi_all}
    print("\n  [pb_ludcmp: Forward SDC@1e-4 (%) & SDC@1e-8 (%) across kappa(A) = 1e1 .. 1e13]")
    print(f"  {'kappa':>6s} | {'k_est':>8s} | {'Esc':>3s} | {'Native':>7s} | {'Old1e-8':>7s} | "
          f"{'Higham':>7s} | {'CondGate@1e-4':>13s} | {'CondGate@1e-8':>13s} | {'AlwaysTMR':>9s}")
    for kap in ["1e+01", "1e+03", "1e+05", "1e+07", "1e+08", "1e+09", "1e+11", "1e+13"]:
        rn = by_pk[("native", "pb_ludcmp", kap)]
        rl = by_pk[("abft_legacy_tol", "pb_ludcmp", kap)]
        rh = by_pk[("abft_higham_tight", "pb_ludcmp", kap)]
        rc = by_pk[("cond_gated_dual", "pb_ludcmp", kap)]
        rt = by_pk[("always_tmr", "pb_ludcmp", kap)]
        print(f"  {kap:>6s} | {rc['kappa_est']:>8s} | {rc['escalated']:>3s} | "
              f"{rn['sdc_1e4_pct']:>6s}% | {rl['sdc_1e4_pct']:>6s}% | {rh['sdc_1e4_pct']:>6s}% | "
              f"{rc['sdc_1e4_pct']:>12s}% | {rc['sdc_1e8_pct']:>12s}% | {rt['sdc_1e4_pct']:>8s}%")

    print("\n=== [3/3] Running Pinned-Core Wall-Clock Performance (N=256: kappa=1e2 vs 1e11) ===")
    p_nat = run_csv(b_nat_p, ["perf", "256"], {"CG_POLICY_TAG": "native_avx512"}, pin=True)
    p_cg  = run_csv(b_cg_p, ["perf", "256"], {
        "CG_POLICY_TAG": "cond_gated_dual", "ATFT_ABFT": "1",
        "ATFT_COND_GATE": "1", "ATFT_FWD_TOL": "1e-4"
    }, pin=True)
    p_tmr = run_csv(b_vtmr_p, ["perf", "256"], {"CG_POLICY_TAG": "always_vec_tmr"}, pin=True)

    nat_map = {(r["kernel"], r["kappa_true"]): float(r["median_us"]) for r in p_nat}
    perf_rows = []
    for r in p_nat + p_cg + p_tmr:
        base = nat_map[(r["kernel"], r["kappa_true"])]
        ov = round(float(r["median_us"]) / max(1e-6, base), 3)
        perf_rows.append({**r, "ov_x": ov})
        print(f"  {r['policy']:16s} | {r['kernel']:11s} | kappa={r['kappa_true']:>5s} | "
              f"esc={r['escalated']} | {float(r['median_us']):8.1f} us ({ov:.3f}x)")

    out_p = OUT_DIR / "cond_gate_perf.csv"
    with out_p.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(perf_rows[0].keys()))
        w.writeheader()
        w.writerows(perf_rows)

    verify_heldout_cond_gate()
    print(f"\n-> Saved {out_fi.name} and {out_p.name}")


if __name__ == "__main__":
    main()
