"""Role B — Single-factor counterfactual diagnosis engine (technical-specs.md §5.8, Principle P9).

All counterfactual conclusions are computed directly in EPA SWMM via ``run_scenario``
(never via a GNN surrogate). Downstream nodes are always tracked to detect
non-monotonic effects (e.g., upstream capacity restoration increasing downstream flooding).
"""

from __future__ import annotations

from floodtwin.cf.engine import (
    CounterfactualResult,
    EnsembleCounterfactualSummary,
    downstream_nodes_of,
    run_counterfactual,
    run_counterfactual_ensemble,
)

__all__ = [
    "CounterfactualResult",
    "EnsembleCounterfactualSummary",
    "downstream_nodes_of",
    "run_counterfactual",
    "run_counterfactual_ensemble",
]
