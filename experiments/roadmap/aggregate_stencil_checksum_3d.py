#!/usr/bin/env python3
"""Aggregate heat-3d stencil_checksum_3d raw CSVs with Wilson 95% CIs."""
import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
IN = ROOT / "results" / "opt" / "roadmap"
OUT = IN / "stencil_checksum_3d_summary.csv"


def wilson(k, n):
    if n <= 0:
        return 0.0, 0.0, 0.0
    z = 1.959963985
    p = k / n
    den = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z / den * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return 100.0 * max(0.0, c - h), 100.0 * min(1.0, c + h), 100.0 * p


def main():
    rows = []
    for f in sorted(IN.glob("stencil_checksum_3d_N*.csv")):
        for line in f.read_text().splitlines():
            parts = line.strip().split(",")
            if parts[0] == "OVERHEAD3D":
                _, N, T, K, M, base, prot, ratio, md0, mdi, mdj, t0, ti, tj = parts
                rows.append({
                    "kind": "overhead", "N": int(N), "T": int(T), "K": int(K),
                    "modes": int(M), "base_s": float(base), "prot_s": float(prot),
                    "ratio": float(ratio),
                    "max_clean_diff": max(float(md0), float(mdi), float(mdj)),
                })
            elif parts[0] == "DETECT3D":
                _, N, T, K, bit, trials, det, ss, sr, su, rd, mk = parts
                n = int(trials)
                det, su = int(det), int(su)
                lo, hi, rate = wilson(det, n)
                slo, shi, srate = wilson(su, n)
                rows.append({
                    "kind": "detect", "N": int(N), "T": int(T), "K": int(K),
                    "bit": bit, "trials": n, "detected": det,
                    "silent_spectral": int(ss), "silent_range": int(sr),
                    "silent_union": int(su), "range_det": int(rd), "masked": int(mk),
                    "det_rate_pct": rate, "det_ci_lo": lo, "det_ci_hi": hi,
                    "silent_union_rate_pct": srate,
                    "silent_ci_lo": slo, "silent_ci_hi": shi,
                })

    fields = sorted({k for r in rows for k in r})
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print(f"-> {OUT} ({len(rows)} rows)")
    print("N,K,bit,det%,silent_union%")
    for r in rows:
        if r["kind"] == "detect":
            print(f'{r["N"]},{r["K"]},{r["bit"]},{r["det_rate_pct"]:.1f},{r["silent_union_rate_pct"]:.1f}')


if __name__ == "__main__":
    main()
