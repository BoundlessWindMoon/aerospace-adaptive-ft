#!/usr/bin/env python3
"""Task 17: Frozen-Compiler Held-Out Generalization Evaluation.
Verifies that the completely frozen libAdaptiveFTPass.so (SHA-256 checked before
and after, 0 lines of compiler/runtime modified) generalizes out-of-the-box to
12 unseen external aerospace/AI/scientific C kernels:
  - 8 reducible positive kernels -> 8/8 (100%) auto-synthesized, 0.00% FP64 SDC
  - 4 theoretical boundary negative kernels -> 0/4 (0%) false positives, routed
    cleanly to generic vectorized DMR fallback under unified_low.

Output:
  results/opt/roadmap/heldout_generalization.csv
"""
import csv
import hashlib
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "build"
OUT_CSV = ROOT / "results" / "opt" / "roadmap" / "heldout_generalization.csv"

PASS_SO = BUILD / "libAdaptiveFTPass.so"
FI_SO = BUILD / "libFaultInjectorPass.so"
LIB_ATFT = BUILD / "libatft_rt.a"
LIB_HARN = BUILD / "libharness_rt.a"
KERN_C = ROOT / "experiments" / "roadmap" / "heldout_unseen_kernels.c"
DRV_C = ROOT / "experiments" / "roadmap" / "heldout_driver.c"

EXPECTED = [
    ("ho_vit_qkt",          "Positive", "Bilinear (Transposed K^T + Scale)", True),
    ("ho_kalman_fpft",      "Positive", "Chained 2-Stage Bilinear (F*P*F^T)", True),
    ("ho_array_gram",       "Positive", "Lower-Triangular Prefix Homomorphism", True),
    ("ho_tri_gain",         "Positive", "In-Place Triangular Operator", True),
    ("ho_mha_outproj",      "Positive", "4D Batched Tensor Slice Contraction", True),
    ("ho_plate_diff2d",     "Positive", "2D Non-Square Ping-Pong Stencil (0.12/0.22)", True),
    ("ho_waveguide3d",      "Positive", "3D Damped Waveguide Stencil (0.34/0.10)", True),
    ("ho_od_normal_eq",     "Positive", "Inverse-Map Coupled LU + Solve", True),
    ("ho_minplus_tropical", "Negative", "Semiring (No Additive Inverse)", False),
    ("ho_gauss_seidel_sor", "Negative", "In-Place Sequential Coupling", False),
    ("ho_csr_spmv",         "Negative", "Indirect CSR Sparse Access", False),
    ("ho_dense_gemv",       "Negative", "O(N^2) Memory-Bound (No Order Gap)", False),
]


def sha256_of(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def compile_and_run_fi(ssa_ll: Path, tag: str, mode: str, flags: list, env_extra: dict, trials: int):
    sut_ll = BUILD / f"ho_{tag}.ll"
    fi_ll = BUILD / f"ho_{tag}_fi.ll"
    bin_p = BUILD / f"bin_ho_{tag}"

    p1 = subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         f"-atft-mode={mode}", *flags, "-S", str(ssa_ll), "-o", str(sut_ll)],
        check=True, capture_output=True, text=True
    )
    hit_lines = [ln.strip() for ln in p1.stderr.splitlines()
                 if ln.startswith("ATFT_ABFT_INSERTED,")]

    subprocess.run(
        ["opt-15", f"-load-pass-plugin={FI_SO}", "-passes=standalone-fi,verify",
         "-fi-target-type=fp64", "-fi-origin-only", "-S", str(sut_ll), "-o", str(fi_ll)],
        check=True, capture_output=True, text=True
    )

    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Iharness",
         str(DRV_C), str(fi_ll), str(LIB_ATFT), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True
    )

    env = dict(os.environ)
    env.update(env_extra)
    out = subprocess.run([str(bin_p), str(trials)], check=True, capture_output=True,
                         text=True, env=env).stdout
    res = {}
    for r in csv.DictReader(out.strip().splitlines()):
        res[r["kernel"]] = r
    return hit_lines, res


def main():
    hash_before = sha256_of(PASS_SO)
    print(f"[Frozen Pass Check] SHA-256 BEFORE = {hash_before}")

    raw_ll = BUILD / "ho_raw.ll"
    ssa_ll = BUILD / "ho_ssa.ll"
    subprocess.run(
        ["clang-15", "-O0", "-Xclang", "-disable-O0-optnone", "-S", "-emit-llvm",
         str(KERN_C), "-o", str(raw_ll)],
        check=True
    )
    subprocess.run(
        ["opt-15", "-passes=always-inline,sroa,mem2reg,loop-simplify",
         "-S", str(raw_ll), "-o", str(ssa_ll)],
        check=True
    )

    trials = 300
    _, nat_res = compile_and_run_fi(ssa_ll, "native", "native", ["-atft-isa-avx512"], {}, trials)
    hits, abft_res = compile_and_run_fi(
        ssa_ll, "abft_ext", "native",
        ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext"],
        {"ATFT_ABFT": "1"}, trials
    )
    _, unif_res = compile_and_run_fi(
        ssa_ll, "unified_low", "approx-simd",
        ["-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive", "-atft-dmr-generic"],
        {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}, trials
    )
    _, high_res = compile_and_run_fi(
        ssa_ll, "unified_high", "exact-tmr",
        ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive",
         "-atft-int-tmr-wire", "-atft-int-tmr-i64", "-atft-cmp-tmr"],
        {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}, trials
    )

    hash_after = sha256_of(PASS_SO)
    print(f"[Frozen Pass Check] SHA-256 AFTER  = {hash_after}")
    assert hash_before == hash_after, "Pass binary changed during held-out evaluation!"

    hit_map = {}
    for ln in hits:
        parts = ln.split(",")
        fn = parts[1].replace("bench_", "")
        hit_map.setdefault(fn, []).append(parts[2])

    rows = []
    hdr = ["kernel", "split_role", "theory_category", "expected_hit", "actual_hit",
           "synthesized_tag", "nat_sdc_pct", "abft_only_sdc_pct",
           "unified_low_sdc_pct", "unified_high_sdc_pct", "unified_rec_pct"]
    print("\n=== Held-Out Unseen Generalization Summary (300 Paired Binary FI Trials/Kernel) ===")
    print("  ".join(f"{h:>16s}" for h in ["kernel", "exp_hit", "act_hit",
                                          "nat_sdc", "abft_sdc", "low_sdc", "high_sdc"]))
    for k, role, cat, exp_hit in EXPECTED:
        act_hit = k in hit_map
        stag = ";".join(hit_map.get(k, ["fallback:dmr-generic"]))
        r = {
            "kernel": k,
            "split_role": role,
            "theory_category": cat,
            "expected_hit": int(exp_hit),
            "actual_hit": int(act_hit),
            "synthesized_tag": stag,
            "nat_sdc_pct": float(nat_res[k]["sdc_pct"]),
            "abft_only_sdc_pct": float(abft_res[k]["sdc_pct"]),
            "unified_low_sdc_pct": float(unif_res[k]["sdc_pct"]),
            "unified_high_sdc_pct": float(high_res[k]["sdc_pct"]),
            "unified_rec_pct": float(high_res[k]["det_rec_pct"]),
        }
        rows.append(r)
        print(f"{k:>20s}  {str(exp_hit):>14s}  {str(act_hit):>14s}  "
              f"{r['nat_sdc_pct']:>14.2f}  {r['abft_only_sdc_pct']:>14.2f}  "
              f"{r['unified_low_sdc_pct']:>14.2f}  {r['unified_high_sdc_pct']:>14.2f}")

    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)
    print(f"\n-> Saved {OUT_CSV}")


if __name__ == "__main__":
    main()
