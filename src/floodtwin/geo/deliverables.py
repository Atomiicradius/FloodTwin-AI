"""Role A deliverables for later phases, built from network_v2 (all real-data products).

* Phase 4 (team-plan §8): `candidate_factors.csv`, the list of disputed / unverified links and
  the uncertain factors Role B/C may vary in counterfactuals. Role A only LISTS factors and the
  evidence behind them; it assigns no values (ranges belong to configs/params/ranges.yaml, Role B).
* Phase 5 (technical-specs §5.9): `gnn_node_features.parquet`, `gnn_edge_features.parquet`,
  static graph features (elevation, upstream area, class, evidence status, ...).
* `graph_qa`: check that a SWMM .inp built by Role B has exactly the nodes/links of network_v2.
"""

from __future__ import annotations

import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

STATUSES = ["VERIFIED", "SUPPORTED", "DISPUTED", "UNVERIFIED"]
HIERARCHIES = ["primary", "secondary", "tertiary", "other"]


def candidate_factors(links: gpd.GeoDataFrame, conns: gpd.GeoDataFrame) -> pd.DataFrame:
    """One row per (target, factor) that is uncertain in the data, with the evidence for it."""
    rows = []
    for r in links.itertuples():
        rows.append({"target": r.link_id, "target_kind": "link", "factor": "capacity_factor",
                     "why": "no diameter/width/depth in source data (all links)",
                     "evidence_status": r.evidence_status, "priority": "all"})
        if r.evidence_status == "DISPUTED":
            why = []
            if getattr(r, "terrain_index", np.nan) <= 0.3:
                why.append(f"terrain-scale inconsistency (terrain_index={r.terrain_index:.2f})")
            if getattr(r, "imagery_evidence", np.nan) == 0.0:
                why.append("no corridor on imagery along the mapped line")
            rows.append({"target": r.link_id, "target_kind": "link", "factor": "blockage",
                         "why": "; ".join(why) or "sources disagree",
                         "evidence_status": r.evidence_status, "priority": "high"})
        if r.dem_agreement == "conflicts":
            rows.append({"target": r.link_id, "target_kind": "link", "factor": "invert_slope_direction",
                         "why": f"inferred flow direction runs {abs(r.dz_m):.2f} m uphill on the DSM",
                         "evidence_status": r.evidence_status, "priority": "medium"})
        if r.evidence_status == "UNVERIFIED" and r.hierarchy == "primary":
            rows.append({"target": r.link_id, "target_kind": "link", "factor": "roughness",
                         "why": "primary drain without terrain or imagery support",
                         "evidence_status": r.evidence_status, "priority": "medium"})
    for r in conns.itertuples():
        rows.append({"target": r.conn_id, "target_kind": "inferred_connection", "factor": "connection",
                     "why": f"terrain-traced connector ({r.length_m:.0f} m) not on the official map",
                     "evidence_status": "INFERRED", "priority": "high"})
    return pd.DataFrame(rows)


def gnn_features(nodes: gpd.GeoDataFrame, links: gpd.GeoDataFrame, conns: gpd.GeoDataFrame,
                 acc_km2: np.ndarray, sink_m: np.ndarray, transform) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Static node and edge features (SI units). Connectors are edges with is_inferred=1."""
    from floodtwin.evidence.indicators import local_max
    nf = pd.DataFrame({
        "node_id": nodes["node_id"], "x_m": nodes.geometry.x, "y_m": nodes.geometry.y,
        "elev_m": nodes["elev_m"],
        "upstream_area_km2": [local_max(acc_km2, transform, g.x, g.y) for g in nodes.geometry],
        "sink_depth_m": [local_max(sink_m, transform, g.x, g.y) for g in nodes.geometry],
        "is_outfall_mapped": (nodes["node_type"] == "outfall").astype(int),
        "is_outfall_if_connected": (nodes["node_type_if_connected"] == "outfall").astype(int),
        "degree": nodes["degree"],
    })
    z = nodes.set_index("node_id")["elev_m"]
    e = pd.DataFrame({
        "edge_id": links["link_id"], "from_node": links["from_node"], "to_node": links["to_node"],
        "length_m": links["length_m"], "dz_m": links["dz_m"],
        "slope_dem": links["dz_m"] / links["length_m"],
        "terrain_index": links["terrain_index"], "imagery_evidence": links["imagery_evidence"],
        "evidence_score": links["evidence_score"], "is_inferred": 0,
    })
    for h in HIERARCHIES:
        e[f"class_{h}"] = (links["hierarchy"] == h).astype(int).to_numpy()
    for s in STATUSES:
        e[f"status_{s.lower()}"] = (links["evidence_status"] == s).astype(int).to_numpy()
    if len(conns):
        c = pd.DataFrame({
            "edge_id": conns["conn_id"], "from_node": conns["from_node"], "to_node": conns["to_node"],
            "length_m": conns["length_m"],
            "dz_m": [z[a] - z[b] for a, b in zip(conns["from_node"], conns["to_node"])],
            "terrain_index": np.nan, "imagery_evidence": np.nan, "evidence_score": np.nan, "is_inferred": 1})
        c["slope_dem"] = c["dz_m"] / c["length_m"]
        for h in HIERARCHIES:
            c[f"class_{h}"] = 0
        for s in STATUSES:
            c[f"status_{s.lower()}"] = 0
        e = pd.concat([e, c[e.columns]], ignore_index=True)
    return nf, e


SECTION = re.compile(r"^\s*\[([A-Z_]+)\]\s*$")


def read_inp_ids(text: str) -> dict[str, set[str]]:
    """Node and link ids from a SWMM .inp ([JUNCTIONS]/[OUTFALLS]/[STORAGE]/[DIVIDERS], [CONDUITS]...)."""
    node_secs = {"JUNCTIONS", "OUTFALLS", "STORAGE", "DIVIDERS"}
    link_secs = {"CONDUITS", "PUMPS", "ORIFICES", "WEIRS", "OUTLETS"}
    ids = {"nodes": set(), "links": set()}
    sec = None
    for line in text.splitlines():
        m = SECTION.match(line)
        if m:
            sec = m.group(1)
            continue
        s = line.split(";", 1)[0].strip()
        if not s or sec is None:
            continue
        if sec in node_secs:
            ids["nodes"].add(s.split()[0])
        elif sec in link_secs:
            ids["links"].add(s.split()[0])
    return ids


def graph_qa(inp_path: Path, nodes: gpd.GeoDataFrame, links: gpd.GeoDataFrame,
             conns: gpd.GeoDataFrame | None = None) -> dict:
    """Compare a SWMM model's ids with network_v2 (connectors counted only if present in the .inp)."""
    ids = read_inp_ids(Path(inp_path).read_text(encoding="utf-8", errors="replace"))
    want_n, want_l = set(nodes["node_id"]), set(links["link_id"])
    used_conns = set(conns["conn_id"]) & ids["links"] if conns is not None and len(conns) else set()
    return {
        "nodes_missing_in_inp": sorted(want_n - ids["nodes"]),
        "nodes_extra_in_inp": sorted(ids["nodes"] - want_n),
        "links_missing_in_inp": sorted(want_l - ids["links"]),
        "links_extra_in_inp": sorted(ids["links"] - want_l - used_conns),
        "connectors_used": sorted(used_conns),
        "match": not ((want_n ^ ids["nodes"]) or (want_l - ids["links"]) or (ids["links"] - want_l - used_conns)),
    }
