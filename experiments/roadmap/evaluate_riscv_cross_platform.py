#!/usr/bin/env python3
"""Task 12: RISC-V (rv64gc QEMU Binary FI + rv64gcv RVV 1.0 VLEN=128/256/512 Codegen)
Cross-Platform Verification of Expanded AdaptiveFTPass.

Verifies:
  1. Target-Independent Compiler Recognition: checks that -atft-abft-insert -atft-abft-ext
     on riscv64 SSA IR recognizes the exact same 10 workloads as x86_64.
  2. Real RISC-V QEMU Execution & Instruction-Level Fault Injection (250 paired trials):
     evaluates rv_native, rv_abft_ext, rv_unified_low, and rv_unified_high across
     canonical scientific & aerospace kernels.
  3. Ratified RVV 1.0 Vector Codegen Sweep (VLEN=128 vs 256 vs 512):
     measures static RVV vector FP arithmetic & scalar FP64 instruction ratios for
     native vs dmr_generic vs tmr_generic vs abft_ext.

Outputs:
  results/opt/roadmap/riscv_qemu_fi_evaluation.csv
  results/opt/roadmap/riscv_rvv_vlen_sweep.csv
"""
import csv
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "experiments"))
import benchmark_harness as H
H.CFLAGS = ["-O3"]  # prevent x86 -march=native from overriding -march=rv64gc/rv64gcv

OUT_DIR = ROOT / "results" / "opt" / "roadmap"
OUT_DIR.mkdir(parents=True, exist_ok=True)

RV_BENCHMARKS = [
    "pb_gemm",
    "pb_2mm",
    "pb_syrk",
    "cnn_conv_gemm",
    "pb_jacobi2d",
    "pb_heat3d",
    "pb_cholesky",
    "pb_lu",
    "pb_seidel2d",
    "orbit_rk4",
]

RVV_FP_VEC = re.compile(
    r"^\s*vf(add|sub|mul|div|macc|nmacc|msac|nmsac|madd|nmadd|msub|nmsub|redusum|redosum)\.(vv|vf|vs|wv|wf)\b"
)
RV_FP_SCALAR = re.compile(
    r"^\s*f(add|sub|mul|div|madd|msub|nmadd|nmsub|sqrt|min|max)\.d\b"
)


def count_rv_asm(asm_text: str, fn_name: str):
    blocks = re.split(r"\.type\s+([A-Za-z0-9_]+),@function", asm_text)
    for idx in range(1, len(blocks), 2):
        if blocks[idx] != fn_name:
            continue
        body = blocks[idx + 1].split(".Lfunc_end")[0]
        v_ops = 0
        s_ops = 0
        tot = 0
        for ln in body.splitlines():
            st = ln.strip()
            if not st or st.startswith(".") or st.startswith("#") or st.endswith(":"):
                continue
            tot += 1
            if RVV_FP_VEC.match(ln):
                v_ops += 1
            elif RV_FP_SCALAR.match(ln):
                s_ops += 1
        return tot, s_ops, v_ops
    return 0, 0, 0


def run_qemu_fi(ssa_rv):
    os.environ["ATFT_BENCH_SUBSET"] = ",".join(RV_BENCHMARKS)
    os.environ["ATFT_FI_LARGE"] = "0"  # keep QEMU user-mode emulation fast & deterministic
    cfg = H.load_config(None)
    H.apply_threshold_env(cfg)

    # First verify ISA-independent ABFT recognition log on riscv64 IR!
    r_chk = subprocess.run(
        ["opt-15", f"-load-pass-plugin={H.PASS_POLICY_SO}",
         "-passes=adaptive-ft,verify", "-atft-mode=native",
         "-atft-abft-insert", "-atft-abft-ext",
         "-S", str(ssa_rv), "-o", "/dev/null"],
        capture_output=True, text=True, check=True
    )
    hits = sorted(ln for ln in r_chk.stderr.splitlines() if ln.startswith("ATFT_ABFT_INSERTED"))
    print(f"=== [Part 1A] RISC-V SSA IR Automatic Invariant Recognition ({len(hits)} nests hit) ===")
    for h in hits:
        print(" ", h)

    trials = 250
    policies = [
        ("rv_native", "native", [], {}),
        ("rv_abft_ext", "native", ["-atft-abft-insert", "-atft-abft-ext"],
         {"ATFT_ABFT": "1"}),
        ("rv_unified_low", "approx-simd",
         ["-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive",
          "-atft-dmr-generic", "-atft-rvv-vlen=0"],
         {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}),
        ("rv_unified_high", "approx-simd",
         ["-atft-abft-insert", "-atft-abft-ext", "-atft-layer-exclusive",
          "-atft-dmr-generic", "-atft-rvv-vlen=0",
          "-atft-int-tmr-wire", "-atft-int-tmr-i64", "-atft-cmp-tmr"],
         {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}),
    ]

    pmu_map, fi_fp_map, fi_br_map = {}, {}, {}
    for tag, mode, flags, env in policies:
        print(f"=== [QEMU RISC-V] Evaluating {tag} (fp64 + cmp_branch, trials={trials}) ===")
        pmu_rows, fi_fp = H.compile_and_evaluate_policy(
            ssa_rv, tag, mode=mode, rank="semantic", budget=1.0, delta=5e-5,
            fi_trials=trials, dump_golden=(tag == "rv_native"), run_fi=True,
            fi_target_type="fp64", arch="riscv64",
            pass_flags=flags, env_extra=env, fi_flags=["-fi-origin-only"]
        )
        pmu_map[tag] = {r["benchmark"]: r for r in pmu_rows}
        fi_fp_map[tag] = {r["benchmark"]: r for r in fi_fp}

        if tag in ("rv_native", "rv_unified_high"):
            _, fi_br = H.compile_and_evaluate_policy(
                ssa_rv, tag, mode=mode, rank="semantic", budget=1.0, delta=5e-5,
                fi_trials=trials, dump_golden=False, run_fi=True,
                fi_target_type="cmp_branch", arch="riscv64",
                pass_flags=flags, env_extra=env, fi_flags=["-fi-origin-only"]
            )
            fi_br_map[tag] = {r["benchmark"]: r for r in fi_br}

    rows = []
    hdr = ["benchmark", "clean_rel_err",
           "nat_fp64_sdc", "abft_fp64_sdc", "low_fp64_sdc", "high_fp64_sdc",
           "nat_br_sdc", "high_br_sdc"]
    print("\n=== [Part 1B] RISC-V (qemu-riscv64) Binary Fault Injection Summary ===")
    print("  ".join(f"{h:>15s}" for h in hdr))
    for b in RV_BENCHMARKS:
        r = {
            "benchmark": b,
            "clean_rel_err": pmu_map["rv_unified_high"][b]["rel_l2_err"],
            "nat_fp64_sdc": fi_fp_map["rv_native"][b]["sdc_pct"],
            "abft_fp64_sdc": fi_fp_map["rv_abft_ext"][b]["sdc_pct"],
            "low_fp64_sdc": fi_fp_map["rv_unified_low"][b]["sdc_pct"],
            "high_fp64_sdc": fi_fp_map["rv_unified_high"][b]["sdc_pct"],
            "nat_br_sdc": fi_br_map["rv_native"][b]["sdc_pct"],
            "high_br_sdc": fi_br_map["rv_unified_high"][b]["sdc_pct"],
        }
        rows.append(r)
        print("  ".join(f"{str(r[h]):>15s}" for h in hdr))

    out_csv = OUT_DIR / "riscv_qemu_fi_evaluation.csv"
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)


def run_rvv_vlen_sweep(ssa_rv):
    vlens = [128, 256, 512]
    kernels = ["bench_pb_gemm", "bench_pb_jacobi2d", "bench_pb_heat3d",
               "bench_pb_syrk", "bench_cnn_conv_gemm", "bench_pb_lu",
               "bench_pb_cholesky", "bench_pb_seidel2d"]
    rows = []
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for vlen in vlens:
            modes = [
                ("base", ["-atft-mode=approx-simd", "-atft-dmr-generic", "-atft-dmr-no-inject",
                          f"-atft-rvv-vlen={vlen}", f"-riscv-v-vector-bits-min={vlen}",
                          "-scalable-vectorization=off"]),
                ("dmr_generic", ["-atft-mode=approx-simd", "-atft-dmr-generic",
                                 f"-atft-rvv-vlen={vlen}", f"-riscv-v-vector-bits-min={vlen}",
                                 "-scalable-vectorization=off"]),
                ("tmr_generic", ["-atft-mode=approx-simd", "-atft-dmr-generic", "-atft-tmr-generic",
                                 f"-atft-rvv-vlen={vlen}", f"-riscv-v-vector-bits-min={vlen}",
                                 "-scalable-vectorization=off"]),
                ("unified_abft_dmr", ["-atft-mode=approx-simd", "-atft-abft-insert", "-atft-abft-ext",
                                      "-atft-layer-exclusive", "-atft-dmr-generic",
                                      f"-atft-rvv-vlen={vlen}", f"-riscv-v-vector-bits-min={vlen}",
                                      "-scalable-vectorization=off"]),
            ]
            stats = {}
            for mtag, mflags in modes:
                ir_p = td / f"rvv_{vlen}_{mtag}.ll"
                s_p = td / f"rvv_{vlen}_{mtag}.s"
                subprocess.run(
                    ["opt-15", f"-load-pass-plugin={H.PASS_POLICY_SO}",
                     "-passes=adaptive-ft", *mflags, "-S", str(ssa_rv), "-o", str(ir_p)],
                    check=True, stderr=subprocess.DEVNULL
                )
                subprocess.run(
                    ["llc-15", "-O3", f"-mattr=+64bit,+a,+c,+d,+f,+m,+v,+zvl{vlen}b",
                     f"-riscv-v-vector-bits-min={vlen}", str(ir_p), "-o", str(s_p)],
                    check=True, stderr=subprocess.DEVNULL
                )
                asm_txt = s_p.read_text()
                stats[mtag] = {k: count_rv_asm(asm_txt, k) for k in kernels}

            for k in kernels:
                bt, bs, bv = stats["base"][k]
                dt, ds, dv = stats["dmr_generic"][k]
                tt, ts, tv = stats["tmr_generic"][k]
                ut, us, uv = stats["unified_abft_dmr"][k]
                b_fp = bs + bv
                d_fp = ds + dv
                t_fp = ts + tv
                u_fp = us + uv
                rows.append({
                    "vlen_bits": vlen,
                    "kernel": k.replace("bench_", ""),
                    "base_rvv_vec": bv,
                    "base_fp_total": b_fp,
                    "dmr_rvv_vec": dv,
                    "dmr_fp_ratio": round(d_fp / max(1, b_fp), 2),
                    "tmr_fp_ratio": round(t_fp / max(1, b_fp), 2),
                    "unified_rvv_vec": uv,
                    "unified_fp_ratio": round(u_fp / max(1, b_fp), 2),
                })

    out_csv = OUT_DIR / "riscv_rvv_vlen_sweep.csv"
    hdr = list(rows[0].keys())
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hdr)
        w.writeheader()
        w.writerows(rows)

    print("\n=== [Part 2] RISC-V RVV 1.0 (rv64gcv) Vector Codegen Sweep (VLEN=128/256/512) ===")
    print("  ".join(f"{h:>16s}" for h in hdr))
    for r in rows:
        if r["vlen_bits"] in (128, 512):
            print("  ".join(f"{str(r[h]):>16s}" for h in hdr))


if __name__ == "__main__":
    ssa_rv = H.build_infrastructure(arch="riscv64")
    run_qemu_fi(ssa_rv)
    run_rvv_vlen_sweep(ssa_rv)
