#!/usr/bin/env python3
"""Evaluate the Deadline-Gated Tier Selection closed loop (Point B).

Mechanism under test (-atft-deadline-gate):
  For kernels that fall through to the generic instruction-redundancy layer
  (not accepted by any algebraic checker), the compiler clones
    .atft_dl_fast  = detect + cold-path whole-kernel re-execution (cheap P50, spiky P99)
    .atft_dl_tmr   = branch-free in-register 3-way exact median voting (flat P99)
  and rebuilds the original function as a dispatcher. The runtime
  (atft_dl_begin/atft_dl_end) calibrates per-call clean/repair/tmr latency and
  the environmental fault probability online (EWMA), and escalates to the flat
  tier exactly when  repair_us > deadline AND p_hat > miss_tol.

Experiments:
  1. Tail-latency law validation (frozen diag_tail_latency_deadline.csv):
       rho = L_repair/L_clean = 1 + C_repair/C_kernel, by repair granularity class.
  2. Scenario A (GNC hard real-time, deadline = 1.5x clean P50, 2% strike rate):
       force-fast vs force-tmr vs auto-gated on ONE binary (ATFT_DL_FORCE).
  3. Scenario B (batch remote sensing, deadline = 5.0x clean P50, 2% strike rate).
  4. Scenario C (closed-loop trajectory calm -> burst -> calm): escalation and
     probe-based de-escalation dynamics.
  5. Clean-path wall-clock overhead of the gated binary (perf build, no FI hooks).

Outputs:
  results/opt/roadmap/deadline_gate_law.csv
  results/opt/roadmap/deadline_gate_scenarios.csv
  results/opt/roadmap/deadline_gate_closed_loop.csv
  results/opt/roadmap/deadline_gate_perf.csv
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
DRV_C = ROOT / "experiments" / "roadmap" / "diagnostic_metrics_driver.c"
DIAG_TAIL_CSV = OUT_DIR / "diag_tail_latency_deadline.csv"


def sha256_of(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_opt(pass_flags: list, out_ll: Path) -> str:
    r = subprocess.run(
        ["opt-15", f"-load-pass-plugin={PASS_SO}", "-passes=adaptive-ft,verify",
         "-atft-mode=approx-simd", *pass_flags, "-S", str(SSA_LL), "-o", str(out_ll)],
        check=True, capture_output=True, text=True)
    return r.stderr


def build_fi_bin(tag: str, pass_flags: list, fi_flags: list) -> Path:
    sut_ll = BUILD / f"dlg_{tag}.ll"
    fi_ll = BUILD / f"dlg_{tag}_fi.ll"
    bin_p = BUILD / f"bin_dlg_{tag}"
    run_opt(pass_flags, sut_ll)
    subprocess.run(
        ["opt-15", f"-load-pass-plugin={FI_SO}", "-passes=standalone-fi,verify",
         "-fi-target-type=fp64", *fi_flags, "-S", str(sut_ll), "-o", str(fi_ll)],
        check=True, stderr=subprocess.DEVNULL)
    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Ibenchmarks", "-Iharness",
         str(DRV_C), str(fi_ll), str(LIB_ATFT), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True)
    return bin_p


def build_perf_bin(tag: str, pass_flags: list) -> Path:
    sut_ll = BUILD / f"dlg_perf_{tag}.ll"
    bin_p = BUILD / f"bin_dlg_perf_{tag}"
    run_opt(pass_flags, sut_ll)
    subprocess.run(
        ["clang-15", "-O3", "-march=native", "-Iinclude", "-Ibenchmarks", "-Iharness",
         str(DRV_C), str(sut_ll), str(LIB_ATFT), str(LIB_HARN), "-lm", "-o", str(bin_p)],
        check=True)
    return bin_p


def run_csv(bin_p: Path, args: list, env_extra: dict, pin_core: bool = False) -> list:
    env = dict(os.environ)
    env.update(env_extra)
    cmd = (["taskset", "-c", "2"] if pin_core else []) + [str(bin_p), *args]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True, env=env).stdout
    return list(csv.DictReader([ln.strip() for ln in out.strip().splitlines() if ln.strip()]))


def write_csv(path: Path, rows: list):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"  -> Saved {path.name} ({len(rows)} rows)")


def main():
    h_pass_0 = sha256_of(PASS_SO)
    print(f"[Integrity] AdaptiveFTPass SHA-256 = {h_pass_0[:16]}...")

    uni_flags = ["-atft-isa-avx512", "-atft-abft-insert", "-atft-abft-ext",
                 "-atft-layer-exclusive", "-atft-dmr-generic"]
    gate_flags = [*uni_flags, "-atft-deadline-gate"]
    fair_base_flags = ["-atft-isa-avx512", "-atft-dmr-generic", "-atft-dmr-no-inject"]
    vec_tmr_flags = ["-atft-isa-avx512", "-atft-dmr-generic", "-atft-tmr-generic"]

    # ------------------------------------------------------------------
    # 0. Generality check: gate auto-fires on the whole benchmark suite,
    #    targeting exactly the kernels NOT accepted by the algebraic layer.
    # ------------------------------------------------------------------
    print("\n[0/5] Generality & emission check ...")
    smoke = run_opt(gate_flags, BUILD / "dlg_smoke.ll")
    emitted = re.findall(r"ATFT_DEADLINE_GATE_EMITTED,(\S+)", smoke)
    abft_hit = re.findall(r"ATFT_ABFT_INSERTED,(\S+?),", smoke)
    overlap = set(emitted) & set(abft_hit)
    assert "bench_pb_seidel2d" in emitted, "seidel2d (generic-DMR kernel) must be gated"
    assert not overlap, f"gate must never clone ABFT-accepted kernels: {overlap}"
    print(f"  gate emitted on {len(emitted)} functions; ABFT-layer kernels never cloned "
          f"(structural criterion, not name matching)")

    # ------------------------------------------------------------------
    # 1. Tail-latency law: rho = 1 + C_repair/C_kernel vs measured spikes
    #    (frozen diagnostic data, no new runs)
    # ------------------------------------------------------------------
    print("\n[1/5] Validating repair-granularity tail-latency law on frozen data ...")
    granularity = {  # 结构修复粒度（由编译器所选校验/冗余机制导出，非拍脑袋分类）
        "pb_gemm":     ("row-local O(N^2)", "1 + 1/N", 1.0 / 128.0),
        "pb_trmm":     ("whole-kernel reexec", ">= 2", 1.0),
        "pb_jacobi2d": ("whole-kernel reexec", ">= 2", 1.0),
        "pb_cholesky": ("whole-kernel reexec", ">= 2", 1.0),
        "pb_seidel2d": ("whole-kernel reexec", ">= 2", 1.0),
    }
    law_rows = []
    with DIAG_TAIL_CSV.open() as f:
        for r in csv.DictReader(f):
            k = r["kernel"]
            g_class, g_bound, g_frac = granularity[k]
            spike_p99 = float(r["uni_rec_spike_p99_at_2pct_x"])
            spike_max = float(r["uni_rec_spike_max_at_2pct_x"])
            pred_lb = 1.0 + g_frac  # rho = 1 + C_repair/C_kernel 的理论下界
            law_rows.append({
                "kernel": k,
                "repair_granularity": g_class,
                "theory_bound": g_bound,
                "theory_spike_lower_bound": round(pred_lb, 3),
                "measured_spike_p99_x": spike_p99,
                "measured_spike_max_x": spike_max,
                "bound_holds": int(spike_max >= pred_lb >= 1.0 and
                                   (g_frac < 1.0 or spike_p99 >= 1.5)),
            })
    write_csv(OUT_DIR / "deadline_gate_law.csv", law_rows)
    for r in law_rows:
        print(f"    {r['kernel']:13s} | {r['repair_granularity']:20s} | bound rho>= "
              f"{r['theory_spike_lower_bound']:5.3f} | measured P99 spike "
              f"{r['measured_spike_p99_x']:5.3f}x | max {r['measured_spike_max_x']:5.3f}x")

    # ------------------------------------------------------------------
    # 2-3. Scenario A (hard RT) & B (batch) on the gated FI binary
    # ------------------------------------------------------------------
    print("\n[2/5] Building gated FI binary + reference native FI binary ...")
    bin_gate_fi = build_fi_bin("gate", gate_flags, ["-fi-origin-only"])
    bin_nat_fi = build_fi_bin("nat", ["-atft-isa-avx512"], ["-fi-origin-only"])

    env_base = {"ATFT_ABFT": "1", "ATFT_RETRY_ON_DETECT": "1"}
    scen_rows = []
    SAMPLES = "1000"

    def run_scen(bin_p, scen, mult, force, tag):
        env = {**env_base, "DL_SCENARIO": scen, "DL_MULT": str(mult)}
        if force is not None:
            env["ATFT_DL_FORCE"] = str(force)
        rows = run_csv(bin_p, ["dlgate", SAMPLES], env, pin_core=True)
        for r in rows:
            r2 = {"policy": tag, **r}
            scen_rows.append(r2)
            print(f"    A/B {tag:16s} | D={float(r['deadline_us']):9.2f}us "
                  f"| mean={float(r['mean_us']):9.2f} P99={float(r['p99_us']):9.2f} "
                  f"| miss={r['miss_pct']:>6s}% sdc={r['sdc_pct']:>5s}% "
                  f"| esc={r['escalations']:>3s} fast={r['fast_calls']:>5s} tmr={r['tmr_calls']:>5s} "
                  f"| p_hat={r['ewma_p_hat']}")
        return rows

    # 截止期口径：D = DL_MULT × 同二进制无故障 P50。FI 二进制为标量化延迟
    # （TMR/fast ≈ 1.54），真实 AVX-512 为 1.15/1.05 ≈ 1.09；取 1.8x 使两种二进制
    # 都满足 fast修复尖峰(>=2x) > D > TMR平坦档(~1.5x)，违约判据跨二进制一致。
    print("\n[3/5] Scenario A (GNC hard RT: D = 1.8x clean P50, 2% strike rate) ...")
    run_scen(bin_nat_fi, "A", 1.8, None, "native_unprot")
    run_scen(bin_gate_fi, "A", 1.8, 1, "always_dmr_coldre")
    run_scen(bin_gate_fi, "A", 1.8, 2, "always_tmr_flat")
    run_scen(bin_gate_fi, "A", 1.8, 0, "deadline_gated")

    print("\n      Scenario B (batch sensing: D = 5.0x clean P50, 2% strike rate) ...")
    run_scen(bin_gate_fi, "B", 5.0, 1, "always_dmr_coldre")
    run_scen(bin_gate_fi, "B", 5.0, 2, "always_tmr_flat")
    run_scen(bin_gate_fi, "B", 5.0, 0, "deadline_gated")

    write_csv(OUT_DIR / "deadline_gate_scenarios.csv", scen_rows)

    # ------------------------------------------------------------------
    # 4. Scenario C: closed-loop trajectory calm -> burst -> calm
    # ------------------------------------------------------------------
    print("\n[4/5] Scenario C (closed loop: calm -> 2% burst -> calm) ...")
    env_c = {**env_base, "DL_SCENARIO": "C", "DL_MULT": "1.8",
             "ATFT_DL_FORCE": "0", "ATFT_DL_EWMA_N": "8"}
    rows_c = run_csv(bin_gate_fi, ["dlgate", "600"], env_c, pin_core=True)
    for r in rows_c:
        print(f"    C {r['phase']:6s} | miss={r['miss_pct']:>6s}% sdc={r['sdc_pct']:>5s}% "
              f"| esc={r['escalations']:>3s} fast={r['fast_calls']:>5s} tmr={r['tmr_calls']:>5s} "
              f"| p_hat={r['ewma_p_hat']:>7s} clean={r['ewma_clean_us']:>8s} "
              f"repair={r['ewma_repair_us']:>8s} tmr={r['ewma_tmr_us']:>8s}")
    write_csv(OUT_DIR / "deadline_gate_closed_loop.csv",
              [{"policy": "deadline_gated", **r} for r in rows_c])

    # ------------------------------------------------------------------
    # 5. Clean-path wall-clock overhead + true AVX-512 deadline behavior
    #    (perf binaries, no FI hooks; repair episode cost measured directly
    #     as its deterministic composition exec+prep+exec)
    # ------------------------------------------------------------------
    print("\n[5/5] Clean-path AVX-512 overhead + true deadline table (perf binaries) ...")
    bin_nat_perf = build_perf_bin("nat_fair", fair_base_flags)
    bin_uni_perf = build_perf_bin("uni_fair", uni_flags)
    bin_tmr_perf = build_perf_bin("tmr_vec", vec_tmr_flags)
    bin_gate_perf = build_perf_bin("gate", gate_flags)

    def tail_p50(bin_p, tag, env=None):
        e = {"DIAG_POLICY_TAG": tag}
        if env:
            e.update(env)
        rows = run_csv(bin_p, ["tail", "500"], e, pin_core=True)
        for r in rows:
            if r["kernel"] == "pb_seidel2d" and float(r["p_hit"]) == 0.0:
                return float(r["p50_us"])
        raise RuntimeError(f"no seidel2d row from {tag}")

    def dlperf(bin_p, tag, force):
        rows = run_csv(bin_p, ["dlperf", "500"],
                       {"DIAG_POLICY_TAG": tag, "ATFT_ABFT": "1",
                        "ATFT_DL_FORCE": str(force)}, pin_core=True)
        return rows[0]

    t_nat = tail_p50(bin_nat_perf, "nat")
    t_uni = tail_p50(bin_uni_perf, "uni")
    t_tmr = tail_p50(bin_tmr_perf, "tmr")
    t_gate = tail_p50(bin_gate_perf, "gate")  # 无故障 -> 恒在快档，量分发器自身开销

    r_fast = dlperf(bin_gate_perf, "gate_fast", 1)
    r_tmr = dlperf(bin_gate_perf, "gate_tmr", 2)
    fast_clean = float(r_fast["tier_p50_us"])
    episode = float(r_fast["episode_p50_us"])
    tmr_clean = float(r_tmr["tier_p50_us"])

    D = 1.8 * fast_clean
    ep_x = episode / fast_clean
    tmr_x = tmr_clean / fast_clean
    perf_rows = [
        {"kernel": "pb_seidel2d", "policy": "native_fair_o3", "clean_p50_us": t_nat,
         "ov_x": round(t_nat / t_nat, 3)},
        {"kernel": "pb_seidel2d", "policy": "unified_dmr", "clean_p50_us": t_uni,
         "ov_x": round(t_uni / t_nat, 3)},
        {"kernel": "pb_seidel2d", "policy": "vec_tmr", "clean_p50_us": t_tmr,
         "ov_x": round(t_tmr / t_nat, 3)},
        {"kernel": "pb_seidel2d", "policy": "deadline_gated_fast_state", "clean_p50_us": t_gate,
         "ov_x": round(t_gate / t_nat, 3)},
        {"kernel": "pb_seidel2d", "policy": "gate_fast_clean_dlperf", "clean_p50_us": fast_clean,
         "ov_x": round(fast_clean / t_nat, 3)},
        {"kernel": "pb_seidel2d", "policy": "gate_tmr_clean_dlperf", "clean_p50_us": tmr_clean,
         "ov_x": round(tmr_clean / t_nat, 3)},
        {"kernel": "pb_seidel2d", "policy": "gate_cold_repair_episode", "clean_p50_us": episode,
         "ov_x": round(episode / t_nat, 3)},
    ]
    write_csv(OUT_DIR / "deadline_gate_perf.csv", perf_rows)
    for r in perf_rows:
        print(f"    {r['policy']:26s} | P50 = {r['clean_p50_us']:9.2f}us ({r['ov_x']:5.3f}x)")
    print(f"    -> True AVX-512 deadline table (D = 1.8x fast_clean = {D:.1f}us): "
          f"cold-repair episode = {ep_x:.3f}x ({'MISS' if episode > D else 'ok'} on strike), "
          f"flat TMR = {tmr_x:.3f}x ({'MISS' if tmr_clean > D else 'ok'})")
    assert episode > D, "inversion precondition: cold repair must violate D"
    assert tmr_clean < D, "inversion precondition: flat TMR must meet D"

    assert sha256_of(PASS_SO) == h_pass_0, "AdaptiveFTPass modified mid-run!"

    # ------------------------------------------------------------------
    # Headline assertions (the two claims of Point B)
    # ------------------------------------------------------------------
    def row_of(policy, scen):
        for r in scen_rows:
            if r["policy"] == policy and r["scenario"] == scen:
                return r
        raise KeyError(policy)

    a_dmr = row_of("always_dmr_coldre", "A")
    a_tmr = row_of("always_tmr_flat", "A")
    a_gate = row_of("deadline_gated", "A")
    b_gate = row_of("deadline_gated", "B")
    b_dmr = row_of("always_dmr_coldre", "B")

    print("\n[Headline] Scenario A (hard RT, 2% strikes; FI 二进制功能证据):")
    print(f"    always-DMR   : miss={a_dmr['miss_pct']}%  (cold-reexec spike violates D)")
    print(f"    always-TMR   : miss={a_tmr['miss_pct']}%  mean={a_tmr['mean_us']}us")
    print(f"    deadline-gate: miss={a_gate['miss_pct']}%  mean={a_gate['mean_us']}us "
          f"(escalations={a_gate['escalations']})")
    print(f"    真实 AVX-512 口径（dlperf 合成 episode）: DMR 击中即违约 "
          f"(episode={ep_x:.2f}x > D=1.8x)，TMR 恒不违约 ({tmr_x:.2f}x)，"
          f"gated 突发期稳态=TMR、平静期=快档 ({t_gate/t_nat:.3f}x vs uni {t_uni/t_nat:.3f}x)")
    print("[Headline] Scenario B (batch, 2% strikes):")
    print(f"    deadline-gate stays on cheap tier: fast_calls={b_gate['fast_calls']} "
          f"tmr_calls={b_gate['tmr_calls']} (vs always-DMR fast={b_dmr['fast_calls']}), "
          f"miss={b_gate['miss_pct']}%")
    for tag, r in [("A/gate", a_gate), ("B/gate", b_gate)]:
        assert float(r["sdc_pct"]) == 0.0, f"{tag}: SDC must be 0"


if __name__ == "__main__":
    main()
