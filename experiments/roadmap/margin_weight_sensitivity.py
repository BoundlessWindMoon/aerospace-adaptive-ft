#!/usr/bin/env python3
"""Decision-chain weight w(m, eps) from the margin-flip law, and the resulting
A1-vs-LU priority reversal.

w(m, eps) = 0.5 * erfc(m / (2*sigma)), sigma = eps/sqrt(N)
A1 is prioritized over LU when w(m,eps)*e_A1 > w_LU*e_LU.
"""
import math

N = 128
EPS = 0.01          # relative z perturbation (e.g., A1 fault induced)
E_A1 = 0.045        # per-kernel SDC
E_LU = 0.135
W_LU = 0.110        # softmax-chain LU propagation weight

print("N,eps,m,sigma,w_A1,priority_ratio,winner")
for m in [1e-5, 3e-5, 1e-4, 2e-4, 3e-4, 5e-4, 7e-4, 1e-3, 2e-3, 5e-3, 1e-2, 3e-2]:
    sigma = EPS / math.sqrt(N)
    w = 0.5 * math.erfc(m / (2.0 * sigma))
    ratio = w * E_A1 / (W_LU * E_LU)
    winner = "A1" if ratio > 1.0 else "LU"
    print(f"{N},{EPS:.3f},{m:.1e},{sigma:.3e},{w:.4f},{ratio:.3f},{winner}")

# threshold margin where A1 overtakes LU
target_w = W_LU * E_LU / E_A1
sigma = EPS / math.sqrt(N)
# 0.5*erfc(x) = target_w -> x = erfc^{-1}(2*target_w); solve numerically
lo, hi = 0.0, 10.0
for _ in range(100):
    mid = (lo + hi) / 2
    if 0.5 * math.erfc(mid) > target_w:
        lo = mid
    else:
        hi = mid
x = (lo + hi) / 2
m_star = x * 2 * sigma
print(f"THRESHOLD,target_w={target_w:.4f},m_star={m_star:.4e}")
