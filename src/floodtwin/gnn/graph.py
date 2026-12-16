"""Fixed-topology graph and per-scenario features for the GNN surrogate (no torch here).

Topology (technical-specs §5.9, "topology fixed in v1"): the mapped links of Role A's
``network_v2`` (inferred connectors excluded, i.e. Role B's ``mapped_only`` mode). Every
scenario shares this graph; only node, edge and global features change.

Inputs are read from files only (import rules): Role A's ``gnn_node_features.parquet`` /
``gnn_edge_features.parquet`` and a Role C ensemble's ``nodes.parquet`` + ``run_specs.csv``.

Feature design (one row per scenario):

- node static: elevation, log upstream area, sink depth, mapped-outfall flag, degree;
- edge static: log length, DEM elevation drop, slope, hierarchy one-hot, evidence-status
  one-hot, plus a direction flag (each link is used in both directions, because water
  can back up against the mapped flow direction);
- global (broadcast to every node): every parameter scaled to [0, 1] by its range in
  ``ranges.yaml`` and the event's scaled rainfall total and peak intensity.

Targets per node: ``log1p(flood_volume_m3)`` and the ``surcharged`` flag.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from floodtwin.uncertainty._role_b import EventMeta, ParameterRange

NODE_STATIC = ["elev_m", "log_upstream_area", "sink_depth_m", "is_outfall_mapped", "degree"]
EDGE_STATIC = [
    "log_length",
    "dz_m",
    "slope_dem",
    "class_primary",
    "class_secondary",
    "class_tertiary",
    "class_other",
    "status_verified",
    "status_supported",
    "status_disputed",
    "status_unverified",
]
EVENT_FEATURES = ["rain_total_mm_scaled", "rain_peak_mm_hr_scaled"]


@dataclass(frozen=True)
class FixedGraph:
    """The shared graph: node order, directed edge index and static features.

    Attributes:
        node_ids: Node order used by every array.
        edge_ids: Mapped link ids, one per undirected link.
        edge_index: ``(2, 2E)`` int array, forward edges then reversed edges.
        node_static: ``(N, len(NODE_STATIC))`` standardized node features.
        edge_static: ``(2E, len(EDGE_STATIC) + 1)`` standardized edge features plus a
            direction flag (+1 mapped direction, -1 reversed).
    """

    node_ids: tuple[str, ...]
    edge_ids: tuple[str, ...]
    edge_index: np.ndarray
    node_static: np.ndarray
    edge_static: np.ndarray

    @property
    def n_nodes(self) -> int:
        return len(self.node_ids)


def _standardize(a: np.ndarray, binary: Sequence[bool]) -> np.ndarray:
    out = a.astype(float).copy()
    for j, is_bin in enumerate(binary):
        if is_bin:
            continue
        col = out[:, j]
        sd = col.std()
        out[:, j] = (col - col.mean()) / (sd if sd > 0 else 1.0)
    return out


def load_fixed_graph(catchment_dir: Path, node_ids: Sequence[str] | None = None) -> FixedGraph:
    """Build the fixed graph from Role A's GNN feature files.

    Args:
        catchment_dir: ``data/processed/<catchment_id>``.
        node_ids: Optional node order (e.g. the nodes SWMM reports). Defaults to Role A's
            order. Every node must exist in Role A's table.

    Raises:
        FileNotFoundError: If the feature files have not been generated (they are not
            committed; Role A's pipeline writes them).
        ValueError: If an edge refers to a node outside ``node_ids``.
    """
    nf_path = Path(catchment_dir) / "gnn_node_features.parquet"
    ef_path = Path(catchment_dir) / "gnn_edge_features.parquet"
    for p in (nf_path, ef_path):
        if not p.exists():
            raise FileNotFoundError(
                f"{p} not found; run Role A's pipeline (floodtwin.geo.pipeline)"
            )
    nf = pd.read_parquet(nf_path).set_index("node_id")
    ef = pd.read_parquet(ef_path)
    ef = ef[ef["is_inferred"] == 0].reset_index(drop=True)  # fixed topology: mapped links only

    order = list(node_ids) if node_ids is not None else list(nf.index)
    missing = set(order) - set(nf.index)
    if missing:
        raise ValueError(f"nodes without Role A features: {sorted(missing)[:5]}")
    nf = nf.loc[order]
    nf["log_upstream_area"] = np.log1p(nf["upstream_area_km2"].clip(lower=0))
    node_static = _standardize(
        nf[NODE_STATIC].to_numpy(), [c == "is_outfall_mapped" for c in NODE_STATIC]
    )

    pos = {n: i for i, n in enumerate(order)}
    bad = [
        (a, b)
        for a, b in zip(ef["from_node"], ef["to_node"], strict=False)
        if a not in pos or b not in pos
    ]
    if bad:
        raise ValueError(f"edges refer to unknown nodes, e.g. {bad[:3]}")
    src = ef["from_node"].map(pos).to_numpy()
    dst = ef["to_node"].map(pos).to_numpy()
    edge_index = np.vstack([np.concatenate([src, dst]), np.concatenate([dst, src])]).astype(
        np.int64
    )

    ef["log_length"] = np.log1p(ef["length_m"].clip(lower=0))
    e = ef[EDGE_STATIC].fillna(0.0).to_numpy()
    e = _standardize(e, [c.startswith(("class_", "status_")) for c in EDGE_STATIC])
    fwd = np.hstack([e, np.ones((len(e), 1))])
    rev = np.hstack([e, -np.ones((len(e), 1))])
    return FixedGraph(
        tuple(order), tuple(ef["edge_id"]), edge_index, node_static, np.vstack([fwd, rev])
    )


def global_features(
    params: pd.DataFrame,
    event_ids: Sequence[str],
    ranges: Mapping[str, ParameterRange],
    events: Mapping[str, EventMeta],
    param_names: Sequence[str],
) -> np.ndarray:
    """Per-scenario global features: parameters scaled to [0, 1] plus scaled rainfall.

    Args:
        params: One row per scenario with one column per parameter.
        event_ids: Event of each scenario (same order as ``params``).
        param_names: Parameter columns to use (fixed order).

    Returns:
        ``(S, len(param_names) + 2)`` array.
    """
    cols = []
    for name in param_names:
        pr = ranges[name]
        span = pr.max_val - pr.min_val
        cols.append((params[name].to_numpy(float) - pr.min_val) / (span if span > 0 else 1.0))
    scale = params["rainfall_scale"].to_numpy(float)
    totals = np.array([events[e].total_rain_mm or np.nan for e in event_ids], dtype=float)
    peaks = np.array([events[e].peak_intensity_mm_hr or np.nan for e in event_ids], dtype=float)
    if np.isnan(totals).any() or np.isnan(peaks).any():
        raise ValueError("events need total_rain_mm and peak_intensity_mm_hr for GNN features")
    # Divide by fixed reference values so features are O(1) and identical across datasets.
    cols.append(totals * scale / 100.0)
    cols.append(peaks * scale / 100.0)
    return np.column_stack(cols)


@dataclass(frozen=True)
class ScenarioArrays:
    """Model-ready arrays for a set of scenarios (all share ``graph``).

    Attributes:
        scenario_ids, event_ids: Scenario metadata, length S.
        globals_: ``(S, G)`` global features.
        y_log_volume: ``(S, N)`` log1p flood volume (m³).
        y_surcharged: ``(S, N)`` 0/1 surcharge flags.
        rainfall_scale: ``(S,)`` sampled rainfall multiplier (for splits).
    """

    scenario_ids: np.ndarray
    event_ids: np.ndarray
    globals_: np.ndarray
    y_log_volume: np.ndarray
    y_surcharged: np.ndarray
    rainfall_scale: np.ndarray

    def subset(self, idx: np.ndarray) -> ScenarioArrays:
        return ScenarioArrays(
            self.scenario_ids[idx],
            self.event_ids[idx],
            self.globals_[idx],
            self.y_log_volume[idx],
            self.y_surcharged[idx],
            self.rainfall_scale[idx],
        )

    def __len__(self) -> int:
        return len(self.scenario_ids)


def load_scenarios(
    results_dir: Path,
    graph: FixedGraph,
    ranges: Mapping[str, ParameterRange],
    events: Mapping[str, EventMeta],
    param_names: Sequence[str],
) -> ScenarioArrays:
    """Read an ensemble's ``nodes.parquet`` + ``run_specs.csv`` into model arrays.

    Only scenarios with a usable run (present in ``nodes.parquet``) are included; every
    graph node must appear in each scenario.
    """
    nodes = pd.read_parquet(Path(results_dir) / "nodes.parquet")
    specs = pd.read_csv(Path(results_dir) / "run_specs.csv").set_index("scenario_id")
    if (specs["modifications"] != "[]").any():
        raise ValueError("GNN data must have no modifications (fixed topology, plain samples)")
    vol = nodes.pivot(index="scenario_id", columns="node_id", values="flood_volume_m3")
    sur = nodes.pivot(index="scenario_id", columns="node_id", values="surcharged")
    missing = set(graph.node_ids) - set(vol.columns)
    if missing:
        raise ValueError(f"SWMM results miss graph nodes: {sorted(missing)[:5]}")
    vol, sur = vol[list(graph.node_ids)], sur[list(graph.node_ids)]
    if vol.isna().any().any():
        raise ValueError("some scenarios lack some nodes")
    sids = vol.index.to_numpy()
    sp = specs.loc[sids]
    ev = sp["event_id"].to_numpy()
    return ScenarioArrays(
        scenario_ids=sids,
        event_ids=ev,
        globals_=global_features(sp, ev, ranges, events, param_names),
        y_log_volume=np.log1p(vol.to_numpy(float).clip(min=0)),
        y_surcharged=sur.to_numpy().astype(float),
        rainfall_scale=sp["rainfall_scale"].to_numpy(float),
    )
