"""Single-factor SWMM counterfactual engine with downstream non-monotonicity checks.

Implements ``context/reference/technical-specs.md`` §5.8:
- ``ΔFlood = Flood_baseline - Flood_counterfactual`` (positive means flooding decreased).
- Always executes directly in SWMM via ``run_scenario`` (P9).
- Always reports downstream nodes along the directed network to detect non-monotonic
  effects where restoring upstream capacity worsens downstream flooding (P13).
- Across an accepted ensemble, reports median ΔFlood, ``[p05, p95]`` scenario envelope,
  and the exact fraction of sampled scenarios where flooding decreased.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd

from floodtwin.swmm.builder import LoadedNetwork
from floodtwin.swmm.contracts import Modification, ScenarioSpec, load_swmm_config
from floodtwin.swmm.runner import run_scenario

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CounterfactualResult:
    """Result of one single-factor counterfactual vs. its baseline SWMM run."""

    modification: Modification
    baseline_run_id: str
    counterfactual_run_id: str
    exp_class: str
    baseline_total_flood_m3: float
    counterfactual_total_flood_m3: float
    delta_total_flood_m3: float
    target_nodes: tuple[str, ...]
    delta_target_flood_m3: float
    downstream_nodes: tuple[str, ...]
    delta_downstream_flood_m3: float
    downstream_worsened_nodes: tuple[str, ...]
    non_monotonic_downstream_worsening: bool
    per_node_delta: pd.DataFrame
    delta_flooded_area_m2: float | None = None

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "modification": asdict(self.modification),
            "baseline_run_id": self.baseline_run_id,
            "counterfactual_run_id": self.counterfactual_run_id,
            "exp_class": self.exp_class,
            "baseline_total_flood_m3": self.baseline_total_flood_m3,
            "counterfactual_total_flood_m3": self.counterfactual_total_flood_m3,
            "delta_total_flood_m3": self.delta_total_flood_m3,
            "target_nodes": list(self.target_nodes),
            "delta_target_flood_m3": self.delta_target_flood_m3,
            "downstream_nodes": list(self.downstream_nodes),
            "delta_downstream_flood_m3": self.delta_downstream_flood_m3,
            "downstream_worsened_nodes": list(self.downstream_worsened_nodes),
            "non_monotonic_downstream_worsening": self.non_monotonic_downstream_worsening,
            "delta_flooded_area_m2": self.delta_flooded_area_m2,
        }


@dataclass(frozen=True)
class EnsembleCounterfactualSummary:
    """Scenario-envelope summary of a single-factor counterfactual across an ensemble."""

    modification: Modification
    exp_class: str
    n_scenarios: int
    median_delta_total_flood_m3: float
    p05_delta_total_flood_m3: float
    p95_delta_total_flood_m3: float
    fraction_decreased_total: float
    median_delta_downstream_flood_m3: float
    fraction_downstream_worsened: float
    member_results: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "modification": asdict(self.modification),
            "exp_class": self.exp_class,
            "n_scenarios": self.n_scenarios,
            "median_delta_total_flood_m3": self.median_delta_total_flood_m3,
            "p05_delta_total_flood_m3": self.p05_delta_total_flood_m3,
            "p95_delta_total_flood_m3": self.p95_delta_total_flood_m3,
            "fraction_decreased_total": self.fraction_decreased_total,
            "median_delta_downstream_flood_m3": self.median_delta_downstream_flood_m3,
            "fraction_downstream_worsened": self.fraction_downstream_worsened,
            "member_results": list(self.member_results),
        }


def _build_directed_graph(network: LoadedNetwork, include_connectors: bool = True) -> nx.DiGraph:
    g = nx.DiGraph()
    for nid in network.nodes["node_id"]:
        g.add_node(str(nid))
    for row in network.links.itertuples():
        g.add_edge(str(row.from_node), str(row.to_node), link_id=str(row.link_id))
    if include_connectors and len(network.inferred_connections):
        for row in network.inferred_connections.itertuples():
            g.add_edge(str(row.from_node), str(row.to_node), link_id=str(row.conn_id))
    return g


def resolve_target_and_downstream_nodes(
    network: LoadedNetwork,
    modification: Modification,
    *,
    include_connectors: bool = True,
) -> tuple[list[str], list[str]]:
    """Find the directly affected target node(s) and all reachable downstream nodes."""
    g = _build_directed_graph(network, include_connectors=include_connectors)
    target_nodes: set[str] = set()

    if modification.target in ("global", "all"):
        return sorted(g.nodes()), []
    if modification.target == "disputed":
        sub = network.links[network.links["evidence_status"] == "DISPUTED"]
        for row in sub.itertuples():
            target_nodes.add(str(row.from_node))
            target_nodes.add(str(row.to_node))
    else:
        # Check mapped links
        m_links = network.links[network.links["link_id"] == modification.target]
        if len(m_links):
            for row in m_links.itertuples():
                target_nodes.add(str(row.from_node))
                target_nodes.add(str(row.to_node))
        elif len(network.inferred_connections):
            m_conns = network.inferred_connections[
                network.inferred_connections["conn_id"] == modification.target
            ]
            for row in m_conns.itertuples():
                target_nodes.add(str(row.from_node))
                target_nodes.add(str(row.to_node))
        if not target_nodes and modification.target in g:
            target_nodes.add(modification.target)

    downstream: set[str] = set()
    for tn in target_nodes:
        if tn in g:
            downstream.update(nx.descendants(g, tn))
    downstream -= target_nodes
    return sorted(target_nodes), sorted(downstream)


def downstream_nodes_of(
    network: LoadedNetwork,
    node_or_link_id: str,
    *,
    include_connectors: bool = True,
) -> list[str]:
    """Return all nodes reachable downstream of ``node_or_link_id`` in the directed network."""
    _, downstream = resolve_target_and_downstream_nodes(
        network,
        Modification(kind="capacity_factor", target=node_or_link_id, value=1.0),
        include_connectors=include_connectors,
    )
    return downstream


def run_counterfactual(
    *,
    baseline_spec: ScenarioSpec,
    modification: Modification,
    network: LoadedNetwork,
    out_dir: Path,
    baseline_summary: pd.DataFrame | None = None,
    baseline_run_id: str | None = None,
    rainfall_df: pd.DataFrame | None = None,
    dem_path: Path | None = None,
    mask_path: Path | None = None,
    config_path: Path | None = None,
    use_connectors: bool | None = None,
    apply_evidence_status: bool = True,
    run_surface_spreading: bool = False,
) -> CounterfactualResult:
    """Execute a single-factor counterfactual directly in SWMM and compute ΔFlood.

    ``ΔFlood = Flood_baseline - Flood_counterfactual``:
    - Positive ``ΔFlood`` means the modification **reduced** simulated flooding.
    - Negative ``ΔFlood`` at downstream nodes flags non-monotonic downstream worsening.
    """
    cfg = load_swmm_config(config_path)
    cf_cfg = cfg["counterfactual"]
    allowed = set(cf_cfg["allowed_modification_kinds"])
    if modification.kind not in allowed:
        raise ValueError(
            f"Modification.kind={modification.kind!r} not in allowed kinds {sorted(allowed)}"
        )
    tol_m3 = float(cf_cfg.get("non_monotonic_tolerance_m3", 1.0))

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Run baseline if not already provided
    base_area_m2: float | None = None
    if baseline_summary is None:
        base_res = run_scenario(
            spec=baseline_spec,
            out_dir=out_dir / "baseline",
            network=network,
            dem_path=dem_path,
            mask_path=mask_path,
            rainfall_df=rainfall_df,
            config_path=config_path,
            use_connectors=use_connectors,
            apply_evidence_status=apply_evidence_status,
            run_surface_spreading=run_surface_spreading,
        )
        base_df = pd.read_parquet(base_res.node_summary_path)
        base_rid = base_res.run_id
        if run_surface_spreading:
            b_man = json.loads(base_res.manifest_path.read_text(encoding="utf-8"))
            if b_man.get("surface_spreading"):
                base_area_m2 = float(b_man["surface_spreading"]["flooded_area_m2"])
    else:
        base_df = baseline_summary
        base_rid = baseline_run_id or str(base_df["run_id"].iloc[0])

    # 2. Construct single-factor counterfactual ScenarioSpec and execute in SWMM
    cf_spec = ScenarioSpec(
        scenario_id=f"{baseline_spec.scenario_id}_cf_{modification.kind}_{modification.target}",
        exp_class=baseline_spec.exp_class,
        catchment_id=baseline_spec.catchment_id,
        event_id=baseline_spec.event_id,
        network_version=baseline_spec.network_version,
        model_version=baseline_spec.model_version,
        params=dict(baseline_spec.params),
        modifications=[*baseline_spec.modifications, modification],
        seed=baseline_spec.seed,
    )
    cf_res = run_scenario(
        spec=cf_spec,
        out_dir=out_dir / "counterfactual",
        network=network,
        dem_path=dem_path,
        mask_path=mask_path,
        rainfall_df=rainfall_df,
        config_path=config_path,
        use_connectors=use_connectors,
        apply_evidence_status=apply_evidence_status,
        run_surface_spreading=run_surface_spreading,
    )
    cf_df = pd.read_parquet(cf_res.node_summary_path)
    delta_area_m2: float | None = None
    if run_surface_spreading and base_area_m2 is not None:
        c_man = json.loads(cf_res.manifest_path.read_text(encoding="utf-8"))
        if c_man.get("surface_spreading"):
            delta_area_m2 = round(
                base_area_m2 - float(c_man["surface_spreading"]["flooded_area_m2"]), 2
            )

    # 3. Compute ΔFlood = Flood_baseline - Flood_counterfactual per node
    merged = base_df[["node_id", "max_depth_m", "flood_volume_m3"]].merge(
        cf_df[["node_id", "max_depth_m", "flood_volume_m3"]],
        on="node_id",
        suffixes=("_base", "_cf"),
        how="inner",
    )
    merged["delta_flood_volume_m3"] = (
        merged["flood_volume_m3_base"] - merged["flood_volume_m3_cf"]
    ).round(4)
    merged["delta_max_depth_m"] = (
        merged["max_depth_m_base"] - merged["max_depth_m_cf"]
    ).round(5)

    target_nodes, downstream_nodes = resolve_target_and_downstream_nodes(
        network, modification, include_connectors=True
    )

    base_tot = float(merged["flood_volume_m3_base"].sum())
    cf_tot = float(merged["flood_volume_m3_cf"].sum())
    delta_tot = base_tot - cf_tot

    t_rows = merged[merged["node_id"].isin(target_nodes)]
    delta_target = float(t_rows["delta_flood_volume_m3"].sum()) if len(t_rows) else 0.0

    d_rows = merged[merged["node_id"].isin(downstream_nodes)]
    delta_downstream = float(d_rows["delta_flood_volume_m3"].sum()) if len(d_rows) else 0.0
    worsened = sorted(
        d_rows.loc[d_rows["delta_flood_volume_m3"] < -tol_m3, "node_id"].astype(str).tolist()
    )

    merged.to_parquet(out_dir / "per_node_delta.parquet", index=False)

    return CounterfactualResult(
        modification=modification,
        baseline_run_id=base_rid,
        counterfactual_run_id=cf_res.run_id,
        exp_class=baseline_spec.exp_class,
        baseline_total_flood_m3=round(base_tot, 4),
        counterfactual_total_flood_m3=round(cf_tot, 4),
        delta_total_flood_m3=round(delta_tot, 4),
        target_nodes=tuple(target_nodes),
        delta_target_flood_m3=round(delta_target, 4),
        downstream_nodes=tuple(downstream_nodes),
        delta_downstream_flood_m3=round(delta_downstream, 4),
        downstream_worsened_nodes=tuple(worsened),
        non_monotonic_downstream_worsening=bool(worsened),
        per_node_delta=merged,
        delta_flooded_area_m2=delta_area_m2,
    )


def run_counterfactual_ensemble(
    *,
    baseline_specs: list[ScenarioSpec],
    modification: Modification,
    network: LoadedNetwork,
    out_dir: Path,
    rainfall_df: pd.DataFrame | None = None,
    dem_path: Path | None = None,
    mask_path: Path | None = None,
    config_path: Path | None = None,
    use_connectors: bool | None = None,
    apply_evidence_status: bool = True,
) -> EnsembleCounterfactualSummary:
    """Run a single-factor counterfactual across an ensemble of baseline scenarios.

    Reports median ΔFlood, 5-95% scenario envelope, fraction of scenarios where
    flooding decreased, and fraction showing downstream non-monotonic worsening.
    """
    if not baseline_specs:
        raise ValueError("baseline_specs must contain at least one scenario")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results: list[CounterfactualResult] = []
    for idx, bspec in enumerate(baseline_specs):
        res = run_counterfactual(
            baseline_spec=bspec,
            modification=modification,
            network=network,
            out_dir=out_dir / f"member_{idx:03d}",
            rainfall_df=rainfall_df,
            dem_path=dem_path,
            mask_path=mask_path,
            config_path=config_path,
            use_connectors=use_connectors,
            apply_evidence_status=apply_evidence_status,
        )
        results.append(res)

    deltas = np.array([r.delta_total_flood_m3 for r in results], dtype=np.float64)
    ds_deltas = np.array([r.delta_downstream_flood_m3 for r in results], dtype=np.float64)
    n = len(results)

    summary = EnsembleCounterfactualSummary(
        modification=modification,
        exp_class=baseline_specs[0].exp_class,
        n_scenarios=n,
        median_delta_total_flood_m3=round(float(np.median(deltas)), 4),
        p05_delta_total_flood_m3=round(float(np.percentile(deltas, 5)), 4),
        p95_delta_total_flood_m3=round(float(np.percentile(deltas, 95)), 4),
        fraction_decreased_total=round(float(np.mean(deltas > 0.0)), 4),
        median_delta_downstream_flood_m3=round(float(np.median(ds_deltas)), 4),
        fraction_downstream_worsened=round(
            float(np.mean([r.non_monotonic_downstream_worsening for r in results])), 4
        ),
        member_results=tuple(r.to_summary_dict() for r in results),
    )
    (out_dir / "counterfactual_ensemble_summary.json").write_text(
        json.dumps(summary.to_dict(), indent=2, sort_keys=True), encoding="utf-8"
    )
    return summary
