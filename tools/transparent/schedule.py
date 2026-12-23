"""Feed measured fallback policies to the project's existing budget selector."""

import ctypes as ct
from pathlib import Path
import sys
from functools import lru_cache
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))
from atft_core import adaptive_plan, protection_curve

MODE = {"dual": 0, "local": 1, "checked": 2}


@lru_cache(None)
def upper(failures, n, tail):
    if not 0 <= failures <= n or not n or not 0 < tail < 1:
        raise ValueError("invalid calibration counts")
    return 1.0 if failures == n else float(beta.isf(tail, failures + 1, n - failures))


def schedule(cost, calibration, rates, cap, tail):
    """Refuse missing coverage and infeasible budgets. No held samples here."""
    risk = {}
    for name, record in calibration.items():
        if name not in MODE or record["split"] != "cal":
            raise ValueError("expected calibration records only")
        risk[name] = upper(record["failures"], record["n"], tail)
    return adaptive_plan(protection_curve(cost, risk), rates, cap), risk


def select(lib, action):
    lib.atft_set_mode.argtypes = [ct.c_int]
    lib.atft_set_mode.restype = ct.c_int
    if lib.atft_set_mode(MODE[action]) != 0:
        raise ValueError(f"action unavailable in this build: {action}")
