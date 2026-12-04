#!/usr/bin/env python3
"""Task 11A: End-to-End Evaluation on All 8 Real Aerospace Workloads in Repository
under Real Binary Instruction-Level Fault Injection (FaultInjectorPass).

Workloads:
  - On-Board AI Inference: cnn_conv_gemm, cnn_cls_logit (numerical), cnn_cls_decision (Critical SDC = class flip)
  - ESA OBPMark v0.3 Satellite Imager Calibration: obpmark_image_prep, obpmark_image_proc
  - Spacecraft GNC & AOCS: gnc_kalman (closed-loop filter), aocs_pid (closed-loop control), orbit_rk4 (open-loop propagation)

Policies:
  - native: Unprotected baseline (-atft-isa-avx512)
  - unified_low: Compiler-automated invariant check (-atft-abft-insert -atft-abft-ext) +
                 exclusive generic vectorized FP DMR (-atft-layer-exclusive -atft-dmr-generic)
  - unified_high: unified_low + integer/address/branch TMR (-atft-int-tmr-wire -atft-int-tmr-i64 -atft-cmp-tmr)

Output:
  results/opt/roadmap/aerospace_workloads_e2e.csv
"""
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import benchmark_harness as H

OUT_CSV = ROOT / "results" / "opt" / "roadmap" / "aerospace_workloads_e2e.csv"

AERO_BENCHMARKS = [
    "cnn_conv_gemm",
    "cnn_cls_logit",
    "cnn_cls_decision",
    "obpmark_image_prep",
    "obpmark_image_proc",
    "gnc_kalman",
    "orbit_rk4",
    "aocs_pid",
]


def main():
    os.environ["ATFT_BENCH_SUBSET"] = ",".join(AERO_BENCHMARKS)
    os.environ["ATFT_FI_LARGE"] = "1"
    cfg = H.load_config(None)
    H.apply_threshold_env(cfg)

    ssa_ll = H.build_infrastructure(arch="x86_64")
    trials = 400
    categories = ["fp64", "int_arith", "cmp_branch"]

    policies = [
        ("native", "native", ["-atft-isa-avx512"], {}),
        ("unified_low", "approx-simd",
         ["-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive", "-atft-dmr-generic"],
         {"ATFT_ABFT": "1", "ATFT_ABFT_NOCOPY": "1", "ATFT_RETRY_ON_DETECT": "1"}),
        ("unified_high", "approx-simd",
         ["-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive", "-atft-dmr-generic",
          "-atft-int-tmr-wire", "-atft-int-tmr-i64", "-atft-cmp-tmr"],
         {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}),
    ]

    pmu_map = {}
    fi_map = {}
    for tag, mode, flags, env in policies:
        pmu_map[tag] = {}
        fi_map[tag] = {}
        first = True
        for cat in categories:
            print(f"=== [{tag} / {cat}] trials={trials} ===")
            pmu_rows, fi_rows = H.compile_and_evaluate_policy(
                ssa_ll, f"aero_{tag}", mode=mode, rank="semantic", budget=1.0,
                delta=5e-5, fi_trials=trials,
                dump_golden=(tag == "native" and first), run_fi=True,
                fi_target_type=cat, arch="x86_64",
                pass_flags=flags, env_extra=env, fi_flags=["-fi-origin-only"]
            )
            if first:
                for r in pmu_rows:
                    pmu_map[tag][r["benchmark"]] = r
                first = False
            for r in fi_rows:
                fi_map[tag][(r["benchmark"], cat)] = r

    rows = []
    print("\n=== Real Aerospace Workloads End-to-End Evaluation (400 Paired Binary FI Trials/Cell) ===")
    hdr = [
        "benchmark", "low_ov_x", "high_ov_x",
        "nat_fp64_sdc", "low_fp64_sdc", "high_fp64_sdc",
        "nat_int_sdc", "low_int_sdc", "high_int_sdc",
        "nat_br_sdc", "low_br_sdc", "high_br_sdc",
    ]
    print("  ".join(f"{h:>16s}" for h in hdr))
    for b in AERO_BENCHMARKS:
        tn = max(1e-9, pmu_map["native"][b]["exec_time_us"])
        tl = pmu_map["unified_low"][b]["exec_time_us"]
        th = pmu_map["unified_high"][b]["exec_time_us"]
        def sdc(pol, cat):
            rec = fi_map[pol].get((b, cat))
            return rec["sdc_pct"] if rec else 0.0
        r = {
            "benchmark": b,
            "low_ov_x": round(tl / tn, 3),
            "high_ov_x": round(th / tn, 3),
            "nat_fp64_sdc": sdc("native", "fp64"),
            "low_fp64_sdc": sdc("unified_low", "fp64"),
            "high_fp64_sdc": sdc("unified_high", "fp64"),
            "nat_int_sdc": sdc("native", "int_arith"),
            "low_int_sdc": sdc("unified_low", "int_arith"),
            "high_int_sdc": sdc("unified_high", "int_arith"),
            "nat_br_sdc": sdc("native", "cmp_branch"),
            "low_br_sdc": sdc("unified_low", "cmp_branch"),
            "high_br_sdc": sdc("unified_high", "cmp_branch"),
        }
        rows.append(r)
        print("  ".join(f"{str(r[h]):>16s}" for h in hdr))

    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)
    print(f"\n-> Saved {OUT_CSV}")


if __name__ == "__main__":
    main()
