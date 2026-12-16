"""Cost model and break-even scenario count (technical-specs §5.9, project-context §21).

    T_SWMM(N) = T_setup + N · t_swmm
    T_GNN(N)  = T_training_data + T_training + N · t_inference + T_verification(N)
    T_verification(N) = max(verify_min, verify_fraction · N) · t_swmm

The verification term is SWMM re-runs of GNN-screened scenarios (P9: SWMM stays the
reference). ``t_swmm`` is the wall-clock cost per run *on the same machine and with the
same parallelism* used to make the training data, so both sides are measured the same way.
Break-even N* is the smallest N with ``T_GNN(N) < T_SWMM(N)``; it may not exist.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CostModel:
    """All times in seconds of wall-clock time."""

    t_swmm: float
    t_inference: float
    t_training_data: float
    t_training: float
    t_setup: float = 0.0
    verify_fraction: float = 0.02
    verify_min: int = 20

    def __post_init__(self) -> None:
        if self.t_swmm <= 0 or self.t_inference < 0:
            raise ValueError("t_swmm must be > 0 and t_inference >= 0")
        if not 0.0 <= self.verify_fraction < 1.0 or self.verify_min < 0:
            raise ValueError("verify_fraction in [0, 1), verify_min >= 0")

    def t_direct(self, n: float | np.ndarray) -> float | np.ndarray:
        return self.t_setup + np.asarray(n) * self.t_swmm

    def t_surrogate(self, n: float | np.ndarray) -> float | np.ndarray:
        n = np.asarray(n, dtype=float)
        verify = np.maximum(self.verify_min, self.verify_fraction * n) * self.t_swmm
        return self.t_training_data + self.t_training + n * self.t_inference + verify


def break_even(cm: CostModel) -> int | None:
    """Smallest integer N with T_GNN(N) < T_SWMM(N), or ``None`` if there is none.

    ``D(N) = T_SWMM - T_GNN`` is piecewise linear with a kink at
    ``N_k = verify_min / verify_fraction``, so each piece is solved exactly.
    """
    fixed = cm.t_training_data + cm.t_training - cm.t_setup
    n_k = math.inf if cm.verify_fraction == 0 else cm.verify_min / cm.verify_fraction
    # piece 1: N <= N_k, verification = verify_min runs
    slope1 = cm.t_swmm - cm.t_inference
    if slope1 > 0:
        n1 = (fixed + cm.verify_min * cm.t_swmm) / slope1
        cand = max(0, math.floor(n1) + 1)
        if cand <= n_k:
            return cand
    # piece 2: N > N_k, verification = fraction of N
    slope2 = cm.t_swmm * (1.0 - cm.verify_fraction) - cm.t_inference
    if slope2 <= 0:
        return None
    cand = max(math.floor(fixed / slope2) + 1, math.floor(n_k) + 1)
    return int(cand)


def cost_curves(cm: CostModel, ns: np.ndarray) -> pd.DataFrame:
    """Both totals over a grid of scenario counts (for plots and tables)."""
    ns = np.asarray(ns, dtype=float)
    return pd.DataFrame(
        {"n_scenarios": ns.astype(int), "t_swmm_s": cm.t_direct(ns), "t_gnn_s": cm.t_surrogate(ns)}
    )


def summary(cm: CostModel) -> dict:
    """Cost model plus break-even, ready for a manifest."""
    n_star = break_even(cm)
    return {
        **asdict(cm),
        "break_even_n": n_star,
        "speedup_per_scenario": cm.t_swmm / cm.t_inference if cm.t_inference > 0 else None,
    }
