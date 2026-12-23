#!/usr/bin/env python3
"""Shared protection selection and orbital rate proxy.

The classifier supplies calibrated costs and conditional risks to
protection_curve, adaptive_plan and cumulative_plan. Older experiments use
the separate build_menu and integration helpers below.
"""
from bisect import bisect_left
import csv
from fractions import Fraction
from itertools import accumulate
from math import isfinite
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OPT = os.path.join(ROOT, "results", "opt")
TS_PATH = os.path.join(ROOT, "results", "rq9_orbit_timeseries.csv")
B_THRESH = 26000.0
L_MAX = 2.0

# --- SAMPEX 轨道常量（与 adaptive_budget.py 口径一致，4 MiB 故障空间）----------
# 活跃计算态的故障率（faults/sec）。SAA 内外比 ~200×。
LAM_LEO_QUIET = 4.31008e-05     # SAA 外（静默 LEO）
LAM_LEO_SAA = 0.00862015        # SAA 内（峰值）
LEO_PERIOD_S = 96.58 * 60.0
LEO_SAA_FRAC = 0.1856           # rq9 选定行 b=26000

# SSO 相对 LEO 的轨道平均率标度（实测 4.04e-7 / 4.21e-6）
SSO_SCALE = 4.04e-7 / 4.21e-6
SSO_PERIOD_S = 98.48 * 60.0
SSO_SAA_FRAC = 0.2107

# GEO：静默背景远低于 LEO 静默；耀斑峰值相对静默 ~1e4（文献 1e3~1e5 的几何中位）
LAM_GEO_QUIET = LAM_LEO_QUIET * 1e-2     # GEO 静默背景（GCR 主导，低通量）
GEO_FLARE_FACTOR = 1.0e4                  # 耀斑相对静默的增强倍数


# Deterministic, per-slot risk budget. Historical hardware assumptions and
# expected-risk optimizers below are not inputs to these decisions.
def cheapest_feasible(cands, lam, eps):
    """Return the cheapest action meeting the pointwise cap, or None."""
    return min((c for c in cands if lam * c["e"] <= eps),
               key=lambda c: c["o"], default=None)


def protection_curve(cost, risk):
    """Return undominated actions, ordered from cheapest to safest.

    Cost is per task. Risk is conditional on a fault. For exact cost ties
    keep the safer action, then the first input if both coordinates tie.
    """
    if not cost or cost.keys() != risk.keys():
        raise ValueError("Need matching costs and risks for a nonempty set of actions")
    if any(not isfinite(c) or c <= 0 for c in cost.values()):
        raise ValueError("Action costs must be positive and finite")
    if any(not 0 <= q <= 1 for q in risk.values()):
        raise ValueError("Conditional risks must be probabilities")
    curve = []
    for a in sorted(cost, key=lambda a: (cost[a], risk[a])):
        if not curve or risk[a] < curve[-1]["e"]:
            curve.append(dict(policy=a, o=cost[a], e=risk[a]))
    return curve


def adaptive_plan(curve, rates, cap):
    """Choose a feasible point at each rate. Never silently exceed the cap."""
    if not isfinite(cap) or cap < 0:
        raise ValueError("Invalid failure-rate cap")
    plan = []
    for rate in rates:
        if not isfinite(rate) or rate < 0:
            raise ValueError("Invalid fault rate")
        choice = cheapest_feasible(curve, rate, cap)
        if choice is None:
            raise ValueError(f"No feasible action at lambda={rate}, cap={cap}")
        plan.append(choice["policy"])
    return plan


def cumulative_plan(cost, risk, rates, seconds, budget):
    """Exact offline comparison for one, two or three undominated actions.

    Slots have equal duration and weight. Costs and conditional risks are
    constant per action. No pointwise cap, switching cost or fractional action.
    Return None for an infeasible expected-count budget.
    """
    curve = protection_curve(cost, risk)
    if len(curve) > 3:
        raise ValueError("This discrete comparison supports up to three frontier actions")
    if not len(rates) or not isfinite(seconds) or seconds <= 0:
        raise ValueError("Need a nonempty trace with a positive sampling interval")
    if not isfinite(budget) or budget < 0 or any(not isfinite(x) or x < 0 for x in rates):
        raise ValueError("Expected count and fault rates must be finite and nonnegative")

    # Preserve decimal inputs at equality, including when rates are tied.
    def exact(x):
        return Fraction(str(x))

    n = len(rates)
    order = sorted(range(n), key=rates.__getitem__, reverse=True)
    dt = exact(seconds)
    exposure = list(accumulate((exact(rates[i]) * dt for i in order), initial=0))
    low, high = curve[0]["policy"], curve[-1]["policy"]
    q = {a: exact(x) for a, x in risk.items()}
    c = {a: exact(x) for a, x in cost.items()}
    excess = exposure[n] * q[low] - exact(budget)
    if excess <= 0:
        return [low] * n
    if exposure[n] * q[high] > exact(budget):
        return None

    # For fixed counts, exchange puts safer actions at higher rates.
    # Put high on the first h slots and at least middle on the first k.
    # For each h the cheapest feasible k is a prefix lower bound.
    middle = curve[1]["policy"]
    best = None
    for h in (range(n + 1) if len(curve) == 3 else (0,)):
        need = (excess - exposure[h] * (q[middle] - q[high])) / (q[low] - q[middle])
        k = bisect_left(exposure, need, lo=h)
        if k > n:
            continue
        total = h * c[high] + (k - h) * c[middle] + (n - k) * c[low]
        if best is None or total < best[0]:
            best = total, h, k
    _, h, k = best
    plan = [low] * n
    for rank, slot in enumerate(order[:k]):
        plan[slot] = high if rank < h else middle
    return plan


# Orbit geometry determines the shape of a proxy rate, not device telemetry.
def load_continuous_lambda(orbit, scale=1.0, *, source=None, field_threshold=B_THRESH,
                           shell_max=L_MAX, quiet_rate=LAM_LEO_QUIET, peak_rate=LAM_LEO_SAA):
    with open(source or TS_PATH, newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["orbit"] == orbit]
    if len(rows)<2:
        raise ValueError(f"Insufficient trace data for {orbit}")
    T = [float(r["t_s"]) for r in rows]
    B = [float(r["b_nt"]) for r in rows]
    L = [float(r["l_shell"]) for r in rows]
    belt = [b for b, l in zip(B, L) if l < shell_max and b < field_threshold]
    b_min = min(belt) if belt else field_threshold
    span = max(field_threshold - b_min, 1.0)
    dt = T[1] - T[0]
    out = []
    for t, b, l in zip(T, B, L):
        if l < shell_max and b < field_threshold:
            depth = min(1.0, max(0.0, (field_threshold - b) / span))
        else:
            depth = 0.0
        lam = quiet_rate * (peak_rate / quiet_rate) ** depth * scale
        out.append((t, lam))
    return out, dt


# Historical comparisons only. These constants and menus do not enter
# the classifier's calibration or scheduling.
GNC_LOOP_HZ = 10.0
GNC_DEADLINE_S = 1.0 / GNC_LOOP_HZ


def load_csv(name):
    with open(os.path.join(OPT, name)) as f:
        return list(csv.DictReader(f))


def build_menu():
    """每核的候选策略 (o=开销×, e=残余每故障失效概率)。

    旧版对照中，只有 native 的 e 来自 solid 矩阵，保护动作的 e 设为零。
    分类主实验通过 cheapest_feasible 传入各档校准上界。
    旧菜单的 o 取自周期比、粗粒度冗余测量或手工配置，仅供历史实验使用。
    """
    props = {r["benchmark"]: r
             for r in load_csv("kernel_properties_a4_t200_matrix_solid.csv")}
    coarse = {r["benchmark"]: float(r["coarse_dmr_rerun"])
              for r in load_csv("coarse_overhead_subset.csv")}
    # 可做 ~1× 强校验且 e≈0 的核：可约→ABFT；cholesky/lu→Freivalds 结果校验
    CHEAP_CHECK = {
        "pb_2mm": ("abft", None), "pb_3mm": ("abft", None), "pb_gemm": ("abft", None),
        "pb_cholesky": ("freivalds", 1.10), "pb_lu": ("freivalds", 1.07),
    }
    menu = {}
    for b, r in props.items():
        e_nat = float(r["fp64_sdc_native"]) / 100.0
        cands = [{"policy": "native", "o": 1.0, "e": e_nat}]
        # 非结构化核的 SIMD-slack（仅 seidel 实测可达 1.49×、SDC=0）
        if b == "pb_seidel2d":
            cands.append({"policy": "simd_slack", "o": float(r["cyc_x_simd_tmr"]),
                          "e": 0.0})
        if b in CHEAP_CHECK:
            kind, o_fix = CHEAP_CHECK[b]
            o = o_fix if o_fix is not None else max(1.05, float(r["cyc_x_abft"]))
            cands.append({"policy": kind, "o": o, "e": 0.0})
        # 粗粒度整内核 DMR+重执行：全类别、e≈0。串行开销实测；并行(有空核)≈1.0×
        o_coarse = coarse.get(b, 2.1)
        cands.append({"policy": "coarse_serial", "o": o_coarse, "e": 0.0})
        cands.append({"policy": "coarse_parallel", "o": 1.0, "e": 0.0})
        menu[b] = cands
    return menu


def pick(cands, lam, eps, parallel_cores):
    """约束优化的逐核 KKT 解：在 λ·e ≤ ε 的可行集里取最便宜。

    并行(有空核)时 coarse_parallel 的 o=1.0 恒为可行最便宜 → 并行场景自适应退化成
    "总是 1×、处处达标"，正是前面核饱和研究的理想上界。串行(无空核)时 coarse 要 ~2×，
    于是 native↔coarse 之间出现真正的 λ 门限 λ* = ε/e_native。
    """
    chosen = cheapest_feasible(avail(cands, parallel_cores), lam, eps)
    if chosen is None:
        return min(cands, key=lambda c: c["e"]), False
    return chosen, True


# ===== 协态最优控制（把手调 ε 换成由任务失效预算 B 反解的 μ）==================
# 原理：min ∫o dt  s.t. ∫λe dt ≤ B 的拉格朗日量是 ∫(o + μ·λe) dt。单一积分约束 →
# 单个乘子 μ（协态），沿最优轨迹恒定（Pontryagin/横截条件）。给定 μ，逐点逐核取
# 离散动作下，乘子搜索可能跳过目标预算。分类链的等时长离线对照使用 cumulative_plan。
def avail(cands, parallel_cores):
    """按硬件场景过滤可用候选：并行用 coarse_parallel(1×)、串行用 coarse_serial。"""
    out = []
    for c in cands:
        if c["policy"] == "coarse_parallel" and not parallel_cores:
            continue
        if c["policy"] == "coarse_serial" and parallel_cores:
            continue
        out.append(c)
    return out


def choose_costate(cands, lam, parallel_cores, mu):
    """协态 argmin：min_j (o_j + μ·λ·e_j)。"""
    cs = avail(cands, parallel_cores)
    return min(cs, key=lambda c: c["o"] + mu * lam * c["e"])


def choose_ratecap(cands, lam, parallel_cores, eps):
    """逐点速率上限：λe≤ε 的可行集里取最便宜；不可行取 e 最小。"""
    cs = avail(cands, parallel_cores)
    chosen = cheapest_feasible(cs, lam, eps)
    return chosen if chosen is not None else min(cs, key=lambda c: c["e"])


def choose_low(cands, lam, p):
    return next(c for c in cands if c["policy"] == "native")


def choose_high(cands, lam, p):
    cs = [c for c in avail(cands, p) if c["e"] <= 1e-9]
    return min(cs, key=lambda c: c["o"])


def mwtf(o_mean, F):
    """MWTF ∝ 完成的有用工作 / 失效次数 = (T/o_mean)/F；此处返回 ∝ 1/(o_mean·F)。"""
    return 1.0 / (o_mean * F) if F > 0 else float("inf")


def integrate(trace, menu, chooser, parallel_cores, dt):
    """沿轨迹积分：返回 (时间加权平均开销×, 任务期望失效次数 F)。"""
    kernels = sorted(menu)
    O = F = T = 0.0
    for (t, lam) in trace:
        o_sum = f_sum = 0.0
        for b in kernels:
            c = chooser(menu[b], lam, parallel_cores)
            o_sum += c["o"]; f_sum += lam * c["e"]
        O += (o_sum / len(kernels)) * dt
        F += f_sum * dt
        T += dt
    return O / T, F
def solve_to_budget(trace, menu, parallel_cores, dt, B, mode):
    """二分反解控制参数，使任务失效积分 F 恰好等于预算 B。

    mode='costate' 解 μ（F 随 μ 单调减）；mode='ratecap' 解 ε（F 随 ε 单调增）。
    返回 (参数, 平均开销×, 达到的 F)。
    """
    if mode == "costate":
        lo, hi = 0.0, 1.0
        chooser = lambda c, l, p: choose_costate(c, l, p, hi)
        while integrate(trace, menu, chooser, parallel_cores, dt)[1] > B:
            hi *= 10.0                      # 放大 μ 直到 F 压到 B 以下
            if hi > 1e12:
                break
        for _ in range(100):
            mid = 0.5 * (lo + hi)
            f = integrate(trace, menu,
                          lambda c, l, p: choose_costate(c, l, p, mid),
                          parallel_cores, dt)[1]
            if f > B:
                lo = mid
            else:
                hi = mid
        o, f = integrate(trace, menu,
                         lambda c, l, p: choose_costate(c, l, p, hi),
                         parallel_cores, dt)
        return hi, o, f
    else:
        lo, hi = 0.0, 1.0
        for _ in range(100):
            mid = 0.5 * (lo + hi)
            f = integrate(trace, menu,
                          lambda c, l, p: choose_ratecap(c, l, p, mid),
                          parallel_cores, dt)[1]
            if f > B:
                hi = mid
            else:
                lo = mid
        o, f = integrate(trace, menu,
                         lambda c, l, p: choose_ratecap(c, l, p, lo),
                         parallel_cores, dt)
        return lo, o, f
# ===== λ(t) 轨迹 ============================================================
def trace_leo(dt=30.0, orbits=3):
    """LEO 极轨：每周期在 SAA 内外之间方波切换（dwell=18.56%）。"""
    out = []
    saa = LEO_SAA_FRAC * LEO_PERIOD_S
    n = int(orbits * LEO_PERIOD_S / dt)
    for i in range(n):
        ph = (i * dt) % LEO_PERIOD_S
        lam = LAM_LEO_SAA if ph < saa else LAM_LEO_QUIET
        out.append((i * dt, lam))
    return out


def trace_sso(dt=30.0, orbits=3):
    """SSO：同样 SAA 调制，整体标度到 Alsat-1 实测均率（约 LEO 的 1/10）。"""
    out = []
    saa = SSO_SAA_FRAC * SSO_PERIOD_S
    n = int(orbits * SSO_PERIOD_S / dt)
    for i in range(n):
        ph = (i * dt) % SSO_PERIOD_S
        lam = (LAM_LEO_SAA if ph < saa else LAM_LEO_QUIET) * SSO_SCALE
        out.append((i * dt, lam))
    return out


def trace_geo_flare(dt=300.0, hours=72):
    """GEO：静默背景上叠加一次太阳耀斑（24h 起爆，2h 上升，12h 平台，12h 衰减）。

    增强倍数 1e4 取自文献 1e3~1e5 的几何中位；峰值对应 0.7 upset/bit-day 量级。
    """
    out = []
    n = int(hours * 3600.0 / dt)
    t_on, t_rise, t_plat, t_decay = 24 * 3600, 2 * 3600, 12 * 3600, 12 * 3600
    for i in range(n):
        t = i * dt
        g = 1.0
        if t_on <= t < t_on + t_rise:
            g = GEO_FLARE_FACTOR ** ((t - t_on) / t_rise)
        elif t_on + t_rise <= t < t_on + t_rise + t_plat:
            g = GEO_FLARE_FACTOR
        elif t_on + t_rise + t_plat <= t < t_on + t_rise + t_plat + t_decay:
            frac = (t - t_on - t_rise - t_plat) / t_decay
            g = GEO_FLARE_FACTOR ** (1.0 - frac)
        out.append((t, LAM_GEO_QUIET * g))
    return out




