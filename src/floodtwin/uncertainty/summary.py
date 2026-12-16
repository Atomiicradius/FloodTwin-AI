"""Ensemble summaries: scenario envelopes, flood frequency, robustness, monotonicity.

Wording rules (``context/AGENTS.md`` P13, project-context §14): the quantile band is a
**scenario envelope** across plausible parameter sets, not a confidence interval and not
a guaranteed bound. "Flood frequency" is the share of *scenarios* in which a node floods;
it is not a probability of flooding.

Monotonicity is tested, not assumed: ``make_sweep_specs`` builds one-at-a-time sweeps of a
single parameter around several base samples, and ``monotonicity_from_sweeps`` classifies
each node's response along each sweep.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import replace

import numpy as np
import pandas as pd

from floodtwin.uncertainty._role_b import ParameterRange, ScenarioSpec

ROBUST_FLOODED = "ROBUST_FLOODED"
ROBUST_DRY = "ROBUST_DRY"
UNCERTAIN = "UNCERTAIN"


def scenario_envelope(
    nodes: pd.DataFrame,
    metric: str,
    *,
    lower: float = 0.05,
    upper: float = 0.95,
    by: Sequence[str] = ("event_id", "node_id"),
) -> pd.DataFrame:
    """Median and quantile envelope of ``metric`` across scenarios.

    Args:
        nodes: Long table from ``collect_node_summaries``.
        metric: Column to summarize, e.g. ``flood_volume_m3`` or ``max_depth_m``.
        lower, upper: Envelope quantiles.
        by: Grouping columns.

    Returns:
        One row per group with ``n_scenarios, median, mean, q_lower, q_upper, min, max``.
    """
    if not 0.0 <= lower < upper <= 1.0:
        raise ValueError(f"need 0 <= lower < upper <= 1, got {lower}, {upper}")
    g = nodes.groupby(list(by))[metric]
    out = pd.DataFrame(
        {
            "n_scenarios": g.size(),
            "median": g.median(),
            "mean": g.mean(),
            "q_lower": g.quantile(lower),
            "q_upper": g.quantile(upper),
            "min": g.min(),
            "max": g.max(),
        }
    ).reset_index()
    out.attrs.update(metric=metric, lower=lower, upper=upper)
    return out


def flood_frequency(
    nodes: pd.DataFrame,
    *,
    threshold_m3: float = 1.0,
    robust_flooded: float = 0.90,
    robust_dry: float = 0.10,
) -> pd.DataFrame:
    """Share of scenarios in which each node floods, and a robustness label.

    A node is ``ROBUST_FLOODED`` if it floods in at least ``robust_flooded`` of scenarios,
    ``ROBUST_DRY`` if in at most ``robust_dry``, otherwise ``UNCERTAIN`` (the conclusion
    depends on which plausible parameter set is true).
    """
    if not 0.0 <= robust_dry < robust_flooded <= 1.0:
        raise ValueError("need 0 <= robust_dry < robust_flooded <= 1")
    flooded = nodes.assign(_f=nodes["flood_volume_m3"] > threshold_m3)
    g = flooded.groupby(["event_id", "node_id"])["_f"]
    out = pd.DataFrame({"n_scenarios": g.size(), "flood_frequency": g.mean()}).reset_index()
    out["robustness"] = np.select(
        [out["flood_frequency"] >= robust_flooded, out["flood_frequency"] <= robust_dry],
        [ROBUST_FLOODED, ROBUST_DRY],
        default=UNCERTAIN,
    )
    out.attrs.update(threshold_m3=threshold_m3)
    return out


def scenario_totals(nodes: pd.DataFrame, *, threshold_m3: float = 1.0) -> pd.DataFrame:
    """Catchment-level outputs per scenario: total flood volume and flooded-node count."""
    g = nodes.groupby(["scenario_id", "event_id"])
    return pd.DataFrame(
        {
            "total_flood_volume_m3": g["flood_volume_m3"].sum(),
            "flooded_nodes": g["flood_volume_m3"].apply(lambda s: int((s > threshold_m3).sum())),
            "max_node_depth_m": g["max_depth_m"].max(),
        }
    ).reset_index()


# --- monotonicity --------------------------------------------------------------------------


def make_sweep_specs(
    base_specs: Sequence[ScenarioSpec],
    param: str,
    values: Sequence[float],
    ranges: dict[str, ParameterRange],
) -> list[ScenarioSpec]:
    """One-at-a-time sweeps: each base spec repeated with ``param`` set to each value.

    Values must lie inside ``param``'s range and be strictly increasing. Scenario ids get a
    ``_sw<param>_<k>`` suffix; seeds are kept from the base spec.
    """
    if param not in ranges:
        raise ValueError(f"{param!r} not in ranges.yaml")
    vals = [float(v) for v in values]
    if len(vals) < 3 or any(b <= a for a, b in itertools.pairwise(vals)):
        raise ValueError("need at least 3 strictly increasing sweep values")
    pr = ranges[param]
    if vals[0] < pr.min_val or vals[-1] > pr.max_val:
        raise ValueError(f"sweep values outside {param} range [{pr.min_val}, {pr.max_val}]")
    out = []
    for base in base_specs:
        for k, v in enumerate(vals):
            params = dict(base.params)
            params[param] = v
            out.append(
                replace(base, scenario_id=f"{base.scenario_id}_sw{param}_{k}", params=params)
            )
    return out


def classify_sequence(y: Sequence[float], *, rel_tol: float = 0.01, abs_tol: float = 0.5) -> str:
    """Label a response sequence ``INCREASING``, ``DECREASING``, ``FLAT`` or ``NON_MONOTONIC``.

    Uses the largest cumulative rise (``y[j] - y[i]`` for ``i < j``) and the largest
    cumulative fall. Either one counts only if it exceeds ``max(abs_tol, rel_tol * range(y))``,
    so tiny numerical wobbles do not count. A sequence that both rises and falls by more
    than the tolerance is ``NON_MONOTONIC``.
    """
    arr = np.asarray(y, dtype=float)
    span = float(arr.max() - arr.min())
    tol = max(abs_tol, rel_tol * span)
    rise = float(np.max(arr - np.minimum.accumulate(arr)))  # largest y[j] - min(y[:j+1])
    fall = float(np.max(np.maximum.accumulate(arr) - arr))  # largest max(y[:j+1]) - y[j]
    up, down = rise > tol, fall > tol
    if up and down:
        return "NON_MONOTONIC"
    if up:
        return "INCREASING"
    return "DECREASING" if down else "FLAT"


def monotonicity_from_sweeps(
    nodes: pd.DataFrame,
    param: str,
    *,
    metric: str = "flood_volume_m3",
    rel_tol: float = 0.01,
    abs_tol: float = 0.5,
) -> pd.DataFrame:
    """Classify each (base scenario, event, node) response along a sweep of ``param``.

    ``nodes`` must come from runs built with ``make_sweep_specs`` (ids end ``_sw<param>_<k>``).

    Returns:
        One row per (base_id, event_id, node_id) with ``shape`` and the swept values.
    """
    marker = f"_sw{param}_"
    sw = nodes[nodes["scenario_id"].str.contains(marker, regex=False)].copy()
    if sw.empty:
        raise ValueError(f"no sweep runs for {param!r} found")
    parts = sw["scenario_id"].str.rsplit(marker, n=1)
    sw["base_id"] = parts.str[0]
    sw["step"] = parts.str[1].astype(int)
    rows = []
    for (base, ev, node), grp in sw.sort_values("step").groupby(["base_id", "event_id", "node_id"]):
        y = grp[metric].to_numpy()
        rows.append(
            {
                "base_id": base,
                "event_id": ev,
                "node_id": node,
                "shape": classify_sequence(y, rel_tol=rel_tol, abs_tol=abs_tol),
                "values": [round(float(v), 4) for v in y],
            }
        )
    return pd.DataFrame(rows)
