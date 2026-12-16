"""Schema and validator for ``reports/tables/scenario_library.json`` (precomputed class B scenario grid).

Like the other validators, ``check`` returns a list of problems (empty = valid). Rules: class B only,
midpoint (uncalibrated) parameters must be stated, every scenario carries run id, totals, node count,
continuity error and per-node flood volumes, and the numbers must be internally consistent.
"""

from __future__ import annotations

import math
from typing import Any

SCHEMA = "scenario_library/1"
CAPACITY_ACTIONS = ("none", "restore_capacity", "clear_blockage")
SCENARIO_KEYS = (
    "scenario_id",
    "depth_mm",
    "connectors",
    "capacity_action",
    "rainfall_scale",
    "run_id",
    "total_flood_volume_m3",
    "flooded_node_count",
    "n_nodes",
    "continuity_errors",
    "node_flood_volume_m3",
)
TOP_KEYS = (
    "schema",
    "exp_class",
    "catchment_id",
    "network_version",
    "model_version",
    "seed",
    "base_event_id",
    "base_depth_mm",
    "parameters_note",
    "caveats",
    "axes",
    "actions",
    "baseline_id",
    "scenarios",
)


def _num(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def check(d: dict[str, Any]) -> list[str]:
    """Return the problems found in a scenario library (empty if it is acceptable)."""
    p = [f"missing {k!r}" for k in TOP_KEYS if k not in d]
    if p:
        return p
    if d["schema"] != SCHEMA:
        p.append(f"schema must be {SCHEMA}")
    if d["exp_class"] != "B_synthetic":
        p.append("exp_class must be B_synthetic")
    note = str(d["parameters_note"]).lower()
    if "midpoint" not in note or "not calibrated" not in note:
        p.append("parameters_note must say the parameters are midpoints and not calibrated")
    if not d["caveats"]:
        p.append("caveats are required")
    axes = d["axes"]
    depths = axes.get("depth_mm") if isinstance(axes, dict) else None
    if not depths or not all(_num(v) and v > 0 for v in depths):
        p.append("axes.depth_mm must be a list of positive numbers")
        return p
    if sorted(axes.get("capacity_action", [])) != sorted(CAPACITY_ACTIONS):
        p.append(f"axes.capacity_action must be {list(CAPACITY_ACTIONS)}")
    sc = d["scenarios"]
    if not isinstance(sc, list) or not sc:
        return [*p, "scenarios must be a non-empty list"]
    expected = len(depths) * 2 * len(CAPACITY_ACTIONS)
    if len(sc) != expected:
        p.append(f"expected {expected} scenarios, found {len(sc)}")
    ids = [s.get("scenario_id") for s in sc]
    if len(set(ids)) != len(ids):
        p.append("scenario ids must be unique")
    if d["baseline_id"] not in ids:
        p.append("baseline_id must name a scenario")
    for s in sc:
        sid = s.get("scenario_id")
        miss = [k for k in SCENARIO_KEYS if k not in s]
        if miss:
            p.append(f"{sid}: missing {miss}")
            continue
        if s["capacity_action"] not in CAPACITY_ACTIONS:
            p.append(f"{sid}: unknown capacity_action {s['capacity_action']!r}")
        nodes = s["node_flood_volume_m3"]
        if not isinstance(nodes, dict) or len(nodes) != s["n_nodes"]:
            p.append(f"{sid}: node_flood_volume_m3 must list all {s['n_nodes']} nodes")
            continue
        if any(not _num(v) or v < 0 for v in nodes.values()):
            p.append(f"{sid}: node flood volumes must be finite and non-negative")
            continue
        if s["flooded_node_count"] != sum(1 for v in nodes.values() if v > 0):
            p.append(f"{sid}: flooded_node_count disagrees with the node volumes")
        tol = max(1.0, 1e-3 * s["total_flood_volume_m3"]) + 0.05 * len(
            nodes
        )  # volumes are rounded per node
        if abs(sum(nodes.values()) - s["total_flood_volume_m3"]) > tol:
            p.append(f"{sid}: total_flood_volume_m3 disagrees with the node volumes")
        ce = s["continuity_errors"]
        if not isinstance(ce, dict) or not _num(ce.get("flow_routing_pct")):
            p.append(f"{sid}: continuity_errors.flow_routing_pct is required")
        if not str(s["run_id"]):
            p.append(f"{sid}: run_id is required")
    return p
