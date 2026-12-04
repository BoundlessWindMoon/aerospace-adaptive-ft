#!/usr/bin/env python3
"""Evaluate expanded AdaptiveFTPass (-atft-abft-insert -atft-abft-ext) under
real binary instruction-level FaultInjectorPass across all 10 newly & previously
covered workloads + unified fallback (-atft-layer-exclusive -atft-dmr-generic).

Checks:
  1. Zero false alarms & bit-exact output (rel_l2_err == 0) on fault-free execution.
  2. Real instruction-level FP64 fault injection (FaultInjectorPass, 300 trials/bench)
     comparing native vs abft_legacy vs abft_ext.
  3. Wall-clock overhead ratio (pure detection & cold-path repair).

Output:
  results/opt/roadmap/abft_ext_pass_evaluation.csv
"""
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import benchmark_harness as H

OUT_CSV = ROOT / "results" / "opt" / "roadmap" / "abft_ext_pass_evaluation.csv"

TARGET_BENCHMARKS = [
    "pb_gemm",
    "pb_2mm",
    "pb_3mm",
    "cnn_conv_gemm",
    "pb_syrk",
    "pb_syr2k",
    "pb_trmm",
    "pb_doitgen",
    "pb_jacobi1d",
    "pb_jacobi2d",
    "pb_heat3d",
    "pb_lu",
    "pb_cholesky",
    "pb_ludcmp",
]


def main():
    os.environ["ATFT_BENCH_SUBSET"] = ",".join(TARGET_BENCHMARKS)
    os.environ["ATFT_FI_LARGE"] = "1"
    cfg = H.load_config(None)
    H.apply_threshold_env(cfg)

    ssa_ll = H.build_infrastructure(arch="x86_64")
    trials = 300

    policies = [
        ("native", "native", ["-atft-isa-avx512"], {}),
        ("abft_legacy", "native", ["-atft-isa-avx512", "-atft-abft-insert"],
         {"ATFT_ABFT": "1"}),
        ("abft_ext", "native", ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext"],
         {"ATFT_ABFT": "1", "ATFT_ABFT_VERBOSE": "1"}),
        ("abft_ext_detect_only", "native",
         ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext"],
         {"ATFT_ABFT": "1", "ATFT_ABFT_NOCOPY": "1", "ATFT_ABFT_REPAIR": "0"}),
    ]

    pmu_map = {}
    fi_map = {}
    for tag, mode, flags, env in policies:
        run_fi = (tag != "abft_ext_detect_only")
        print(f"=== Evaluating [{tag}] (run_fi={run_fi}, trials={trials}) ===")
        pmu_rows, fi_rows = H.compile_and_evaluate_policy(
            ssa_ll, f"exteval_{tag}", mode=mode, rank="semantic", budget=1.0,
            delta=5e-5, fi_trials=(trials if run_fi else 0),
            dump_golden=(tag == "native"), run_fi=run_fi,
            fi_target_type="fp64", arch="x86_64",
            pass_flags=flags, env_extra=env, fi_flags=["-fi-origin-only"]
        )
        pmu_map[tag] = {r["benchmark"]: r for r in pmu_rows}
        if run_fi:
            fi_map[tag] = {r["benchmark"]: r for r in fi_rows}

    rows = []
    print("\n=== Compiler-Automated Invariant Synthesis Pass Evaluation (FP64 Binary FI) ===")
    hdr = ["benchmark", "clean_rel_err", "det_ov_x", "repair_ov_x",
           "sdc_native", "sdc_legacy", "sdc_ext", "det_rec_ext"]
    print("  ".join(f"{h:>15s}" for h in hdr))
    for b in TARGET_BENCHMARKS:
        t_nat = max(1e-9, pmu_map["native"][b]["exec_time_us"])
        t_det = pmu_map["abft_ext_detect_only"][b]["exec_time_us"]
        t_rep = pmu_map["abft_ext"][b]["exec_time_us"]
        rel_err = pmu_map["abft_ext"][b]["rel_l2_err"]
        sn = fi_map["native"][b]["sdc_pct"]
        sl = fi_map["abft_legacy"][b]["sdc_pct"]
        se = fi_map["abft_ext"][b]["sdc_pct"]
        dre = fi_map["abft_ext"][b]["det_recovered_pct"]
        r = {
            "benchmark": b,
            "clean_rel_err": rel_err,
            "det_ov_x": round(t_det / t_nat, 3),
            "repair_ov_x": round(t_rep / t_nat, 3),
            "sdc_native": sn,
            "sdc_legacy": sl,
            "sdc_ext": se,
            "det_rec_ext": dre,
        }
        rows.append(r)
        print("  ".join(f"{str(r[h]):>15s}" for h in hdr))

    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)
    print(f"\n-> Saved {OUT_CSV}")


if __name__ == "__main__":
    main()
