#!/usr/bin/env python3
"""Task 18: Spatial Multi-Bit Upset (MBU: 1/2/4/8-bit adjacent clusters) and
Temporal Multi-Fault Burst (2x / 4x independent strikes per kernel invocation)
Evaluation on Frozen AdaptiveFTPass + FaultInjectorPass.

Compares:
  - native: unprotected -O3 -march=native
  - unified_prot: -atft-abft-insert -atft-abft-ext -atft-layer-exclusive -atft-dmr-generic
                  (with ATFT_ABFT=1, ATFT_RETRY_ON_DETECT=1)

Output:
  results/opt/roadmap/mbu_burst_robustness.csv
"""
import csv
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "build"
OUT_CSV = ROOT / "results" / "opt" / "roadmap" / "mbu_burst_robustness.csv"

PASS_SO = BUILD / "libAdaptiveFTPass.so"
FI_SO = BUILD / "libFaultInjectorPass.so"
LIB_ATFT = BUILD / "libatft_rt.a"
LIB_HARN = BUILD / "libharness_rt.a"
SSA_LL = BUILD / "benchmarks_ssa.ll"
DRV_C = ROOT / "experiments" / "roadmap" / "mbu_burst_driver.c"


def build_and_run(tag: str, mode: str, flags: list, env_extra: dict, trials: int):
    sut_ll = BUILD / f"mbu_{tag}.ll"
    fi_ll = BUILD / f"mbu_{tag}_fi.ll"
    bin_p = BUILD / f"bin_mbu_{tag}"

    subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         f"-atft-mode={mode}", *flags, "-S", str(SSA_LL), "-o", str(sut_ll)],
        check=True, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        ["opt-15", f"-load-pass-plugin={FI_SO}", "-passes=standalone-fi,verify",
         "-fi-target-type=fp64", "-fi-origin-only", "-S", str(sut_ll), "-o", str(fi_ll)],
        check=True, stderr=subprocess.DEVNULL
    )
    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Ibenchmarks", "-Iharness",
         str(DRV_C), str(fi_ll), str(LIB_ATFT), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True
    )

    env = dict(os.environ)
    env.update(env_extra)
    out = subprocess.run([str(bin_p), str(trials)], check=True, capture_output=True,
                         text=True, env=env).stdout
    return {(r["kernel"], r["fault_model"]): r for r in csv.DictReader(out.strip().splitlines())}


def main():
    trials = 400
    print(f"=== Running MBU & Burst Evaluation (trials={trials} per cell) ===")
    nat = build_and_run("native", "native", ["-atft-isa-avx512"], {}, trials)
    prot = build_and_run(
        "unified", "approx-simd",
        ["-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive", "-atft-dmr-generic"],
        {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}, trials
    )

    hdr = ["kernel", "fault_model", "num_events", "mbu_width", "trials",
           "nat_sdc_pct", "prot_sdc_pct", "prot_rec_pct", "prot_due_pct"]
    rows = []
    print("  ".join(f"{h:>14s}" for h in ["kernel", "fault_model", "nat_sdc_pct", "prot_sdc_pct", "prot_rec_pct"]))
    for key in nat:
        rn = nat[key]
        rp = prot[key]
        r = {
            "kernel": rn["kernel"],
            "fault_model": rn["fault_model"],
            "num_events": int(rn["num_events"]),
            "mbu_width": int(rn["mbu_width"]),
            "trials": int(rn["trials"]),
            "nat_sdc_pct": float(rn["sdc_pct"]),
            "prot_sdc_pct": float(rp["sdc_pct"]),
            "prot_rec_pct": float(rp["det_rec_pct"]),
            "prot_due_pct": float(rp["due_pct"]),
        }
        rows.append(r)
        print(f"{r['kernel']:>14s}  {r['fault_model']:>14s}  {r['nat_sdc_pct']:>14.2f}  "
              f"{r['prot_sdc_pct']:>14.2f}  {r['prot_rec_pct']:>14.2f}")

    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)
    print(f"\n-> Saved {OUT_CSV}")


if __name__ == "__main__":
    main()
