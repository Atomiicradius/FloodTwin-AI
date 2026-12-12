"""Make the catchment network usable by Role B's SWMM builder (network_v2).

network_v1 met the column contract, but its links were oriented one at a time, so on flat
ground neighbouring drains pointed in opposite directions and the main network had no path
to the catchment outlet. This module fixes that without inventing any drain:

1. `orient_to_outlets`: in every connected piece, the outlet is its lowest node (conditioned
   DEM); each link points toward that outlet along the network. Because the pieces are trees
   (checked), this is unique. Agreement with the terrain is recorded per link
   (`dem_agreement`: agrees / flat / conflicts); conflicts are flagged, not hidden.
2. `propose_connections`: a piece that does not drain to the catchment outlet gets a
   terrain-traced (D8) path from its outlet to the first mapped drain of the main piece. These
   connectors are INFERRED and PROPOSED: they live in their own layer, never in `links`.
   Where a connector meets a drain away from its nodes, that drain is split at the meeting
   point (same operation as the T-junction splits in v1); `id_map` records every split.
3. `node_type` describes the mapped-only network (dead ends are outfalls);
   `node_type_if_connected` describes the network with the proposed connectors. Role B
   chooses with one switch, or samples the choice (technical-specs §5.5 "connection").
4. `validate_network`: contract columns, unique IDs, CRS, every node reaches an outfall,
   no directed cycles, no zero-length links.

All geometry in EPSG:32643 metres.
"""

from __future__ import annotations

import logging

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import shapely
from rasterio.transform import rowcol
from shapely.geometry import LineString, Point
from shapely.ops import substring

from floodtwin.geo.terrain import trace_downstream

log = logging.getLogger(__name__)

NODE_COLS = ["node_id", "geometry", "elev_m", "node_type", "provenance_elev"]
LINK_COLS = ["link_id", "from_node", "to_node", "geometry", "hierarchy", "length_m", "evidence_score",
             "evidence_status", "direction_provenance", "evidence_notes"]
STATUSES = {"VERIFIED", "SUPPORTED", "DISPUTED", "UNVERIFIED"}
NODE_TYPES = {"junction", "outfall", "storage"}


def _node_id(x: float, y: float, taken: set[str]) -> str:
    base = f"N{int(round(x))}_{int(round(y))}"
    nid, k = base, 1
    while nid in taken:
        nid, k = f"{base}_{k}", k + 1
    taken.add(nid)
    return nid


def orient_to_outlets(links: gpd.GeoDataFrame, nodes: gpd.GeoDataFrame, flat_m: float = 1.0,
                      forced_outlets: set[str] | None = None
                      ) -> tuple[gpd.GeoDataFrame, dict[str, str]]:
    """Point every link toward its piece's outlet.

    The outlet of a piece is the node from `forced_outlets` it contains (at most one), else
    its lowest node.

    Args:
        links: link frame with from_node/to_node and LineString geometry.
        nodes: node frame with node_id and elev_m (m).
        flat_m: |elevation drop| below this counts as flat ground.
        forced_outlets: node ids that must be outlets (e.g. where a drain leaves the catchment).

    Returns:
        (oriented links with `direction_basis`, `dem_agreement`, `dz_m`; node_id -> outlet id).

    Raises:
        ValueError: if a piece contains a loop (orientation would not be unique).
    """
    z = nodes.set_index("node_id")["elev_m"]
    g = nx.Graph()
    g.add_edges_from(zip(links["from_node"], links["to_node"]))
    outlet_of: dict[str, str] = {}
    hops: dict[str, int] = {}
    for comp in nx.connected_components(g):
        sub = g.subgraph(comp)
        if sub.number_of_edges() != sub.number_of_nodes() - 1:
            raise ValueError(f"piece with {len(comp)} nodes contains a loop; orientation not unique")
        forced = sorted(comp & (forced_outlets or set()))
        if len(forced) > 1:
            raise ValueError(f"piece has more than one forced outlet: {forced}")
        out = forced[0] if forced else min(sorted(comp), key=lambda n: (z[n], n))  # deterministic tie-break
        for n, d in nx.shortest_path_length(sub, out).items():
            hops[n] = d
            outlet_of[n] = out
    res = links.copy()
    flip = np.array([hops[a] < hops[b] for a, b in zip(res["from_node"], res["to_node"])])
    f, t = res["from_node"].to_numpy().copy(), res["to_node"].to_numpy().copy()
    res["from_node"] = np.where(flip, t, f)
    res["to_node"] = np.where(flip, f, t)
    res["geometry"] = [geom.reverse() if fl else geom for geom, fl in zip(res.geometry, flip)]
    drop = np.array([z[a] - z[b] for a, b in zip(res["from_node"], res["to_node"])])
    res["dz_m"] = drop
    res["dem_agreement"] = np.where(drop >= flat_m, "agrees", np.where(drop <= -flat_m, "conflicts", "flat"))
    res["direction_basis"] = "network_path_to_outlet"
    res["direction_provenance"] = "INFERRED"
    return res, outlet_of


def _trace_xy(fdir: np.ndarray, transform, x: float, y: float, max_steps: int) -> np.ndarray:
    r, c = rowcol(transform, x, y)
    if not (0 <= r < fdir.shape[0] and 0 <= c < fdir.shape[1]):
        return np.empty((0, 2))
    path = np.array(trace_downstream(fdir, int(r), int(c), max_steps), dtype=float)
    return np.column_stack([transform.c + (path[:, 1] + 0.5) * transform.a,
                            transform.f + (path[:, 0] + 0.5) * transform.e])


def propose_connections(links: gpd.GeoDataFrame, nodes: gpd.GeoDataFrame, outlet_of: dict[str, str],
                        main_outlet: str, catchment, fdir: np.ndarray, transform,
                        reach_m: float, snap_to_node_m: float, max_trace_m: float, cell_m: float
                        ) -> tuple[gpd.GeoDataFrame, list[dict]]:
    """Trace terrain flow from each secondary piece's outlet to the main piece.

    Returns:
        (connectors frame, list of piece-outlet outcomes). Each connector has
        `conn_id`, `from_node` (piece outlet), `to_node` (existing node id, or the id a split
        will create), `target_link`, `split_at_m` (chainage on target link, NaN = no split),
        `length_m`, `provenance=INFERRED`, `status=PROPOSED`, `note`.
    """
    main_nodes = {n for n, o in outlet_of.items() if o == main_outlet}
    main_links = links[links["from_node"].isin(main_nodes)].reset_index(drop=True)
    tree = shapely.STRtree(main_links.geometry.values)
    pos = nodes.set_index("node_id").geometry
    taken = set(nodes["node_id"])
    created: dict[str, list[tuple[float, str]]] = {}  # link_id -> [(chainage, new node id)]
    conns, outcomes = [], []
    for k, out in enumerate(sorted({o for o in outlet_of.values() if o != main_outlet})):
        p = pos[out]
        rec = {"piece_outlet": out, "piece_nodes": sum(1 for o in outlet_of.values() if o == out)}
        if not p.within(catchment):
            rec["outcome"] = "outside_catchment"  # drains out of the study area
            outcomes.append(rec)
            continue
        path = _trace_xy(fdir, transform, p.x, p.y, int(max_trace_m / cell_m))
        hit = None
        for i, (x, y) in enumerate(path):
            q = Point(x, y)
            if not q.within(catchment):
                rec["outcome"] = "trace_leaves_catchment"
                rec["trace_m"] = i * cell_m
                break
            j = tree.query(q, predicate="dwithin", distance=reach_m)
            if len(j):
                ln = main_links.iloc[sorted(j, key=lambda jj: main_links.geometry.iloc[jj].distance(q))[0]]
                hit = (i, q, ln)
                break
        if hit is None:
            rec.setdefault("outcome", "no_connection_found")
            outcomes.append(rec)
            continue
        i, q, ln = hit
        geom = ln.geometry
        d = geom.project(q)
        on_line = geom.interpolate(d)
        a, b = pos[ln.from_node], pos[ln.to_node]
        prior = [(pd_, pid) for pd_, pid in created.get(ln.link_id, []) if abs(pd_ - d) <= snap_to_node_m]
        if on_line.distance(a) <= snap_to_node_m:
            target, split = ln.from_node, np.nan
        elif on_line.distance(b) <= snap_to_node_m:
            target, split = ln.to_node, np.nan
        elif prior:  # another connector already splits this drain here: share its node
            d, target = prior[0]
            on_line = geom.interpolate(d)
            split = np.nan
        else:
            target, split = _node_id(on_line.x, on_line.y, taken), float(d)
            created.setdefault(ln.link_id, []).append((float(d), target))
        coords = [(p.x, p.y), *[tuple(c) for c in path[1:i + 1]], (on_line.x, on_line.y)]
        cg = LineString(coords) if len(coords) >= 2 else LineString([(p.x, p.y), (on_line.x, on_line.y)])
        cid = f"C{k + 1:02d}_{out}"
        conns.append({
            "conn_id": cid, "from_node": out, "to_node": target, "target_link": ln.link_id,
            "split_at_m": split, "split_xy": (on_line.x, on_line.y), "length_m": cg.length,
            "provenance": "INFERRED", "status": "PROPOSED",
            "note": (f"D8 terrain flow path from dead end {out} meets mapped drain {ln.link_id} "
                     f"after {i * cell_m:.0f} m; not a mapped drain, a modelling option"),
            "geometry": cg,
        })
        rec.update(outcome="connector_proposed", conn_id=cid, target_link=ln.link_id, connector_m=round(cg.length, 1))
        outcomes.append(rec)
    cols = ["conn_id", "from_node", "to_node", "target_link", "split_at_m", "length_m", "provenance",
            "status", "note", "geometry"]
    cf = gpd.GeoDataFrame(conns, geometry="geometry", crs=links.crs) if conns else gpd.GeoDataFrame(
        columns=cols, geometry="geometry", crs=links.crs)
    return cf, outcomes


def split_links(links: gpd.GeoDataFrame, conns: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, list[dict], list[dict]]:
    """Split mapped links where proposed connectors meet them mid-link.

    Child links are `<link_id>.a` (upstream part) and `<link_id>.b`; attributes are inherited,
    `length_m` recomputed. Elevation-based columns (`dz_m`, `dem_agreement`) must be refreshed
    with `refresh_dem_agreement` once the new nodes have elevations.
    Returns (links, new-node records, id_map rows).
    """
    todo = conns.dropna(subset=["split_at_m"]) if len(conns) else conns
    by_link: dict[str, list] = {}
    for r in todo.itertuples():
        by_link.setdefault(r.target_link, []).append((r.split_at_m, r.to_node))
    rows, new_nodes, id_map = [], [], []
    for r in links.itertuples(index=False):
        rr = r._asdict()
        if rr["link_id"] not in by_link:
            rows.append(rr)
            id_map.append({"v1_link_id": rr["link_id"], "v2_link_id": rr["link_id"], "change": "unchanged"})
            continue
        cuts = sorted(by_link[rr["link_id"]])
        bounds = [0.0, *[c[0] for c in cuts], rr["geometry"].length]
        ends = [rr["from_node"], *[c[1] for c in cuts], rr["to_node"]]
        for k in range(len(bounds) - 1):
            child = dict(rr)
            child["geometry"] = substring(rr["geometry"], bounds[k], bounds[k + 1])
            child["link_id"] = f"{rr['link_id']}.{chr(ord('a') + k)}"
            child["from_node"], child["to_node"] = ends[k], ends[k + 1]
            child["length_m"] = child["geometry"].length
            rows.append(child)
            id_map.append({"v1_link_id": rr["link_id"], "v2_link_id": child["link_id"],
                           "change": "split where an inferred connector meets it"})
        for d, nid in cuts:
            pt = rr["geometry"].interpolate(d)
            new_nodes.append({"node_id": nid, "geometry": pt, "created_by": "split_for_connector",
                              "on_link": rr["link_id"]})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=links.crs), new_nodes, id_map


def refresh_dem_agreement(links: gpd.GeoDataFrame, nodes: gpd.GeoDataFrame, flat_m: float) -> gpd.GeoDataFrame:
    """Recompute `dz_m` (from-node minus to-node elevation, m) and `dem_agreement` per link."""
    z = nodes.set_index("node_id")["elev_m"]
    out = links.copy()
    drop = np.array([z[a] - z[b] for a, b in zip(out["from_node"], out["to_node"])], dtype=float)
    out["dz_m"] = drop
    out["dem_agreement"] = np.where(drop >= flat_m, "agrees", np.where(drop <= -flat_m, "conflicts", "flat"))
    return out


def classify_nodes(nodes: gpd.GeoDataFrame, links: gpd.GeoDataFrame, conns: gpd.GeoDataFrame,
                   main_outlet: str, catchment) -> gpd.GeoDataFrame:
    """Set `node_type` (mapped-only) and `node_type_if_connected`, with reasons."""
    out = nodes.copy()
    outdeg = links["from_node"].value_counts()
    connected_from = set(conns["from_node"]) if len(conns) else set()
    types, types_c, reasons = [], [], []
    for n, g in zip(out["node_id"], out.geometry):
        if outdeg.get(n, 0) > 0:
            types.append("junction"); types_c.append("junction"); reasons.append("")
        elif n == main_outlet:
            types.append("outfall"); types_c.append("outfall")
            reasons.append("catchment outlet: where the main mapped network leaves the basin, nearest the DEM pour point"
                           if not g.within(catchment) else "catchment outlet: lowest node of the main network")
        elif not g.within(catchment):
            types.append("outfall"); types_c.append("outfall")
            reasons.append("network leaves the catchment here")
        else:
            types.append("outfall")
            types_c.append("junction" if n in connected_from else "outfall")
            reasons.append("dead end of a disconnected mapped piece; " +
                           ("an inferred connector is proposed" if n in connected_from else "no terrain connection found"))
    out["node_type"] = types
    out["node_type_if_connected"] = types_c
    out["node_type_note"] = reasons
    return out


def validate_network(nodes: gpd.GeoDataFrame, links: gpd.GeoDataFrame, catchment: gpd.GeoDataFrame,
                     crs: str, conns: gpd.GeoDataFrame | None = None, node_type_col: str = "node_type"
                     ) -> list[dict]:
    """Run handoff checks. Returns a list of {check, passed, detail}."""
    res = []

    def chk(name, ok, detail=""):
        res.append({"check": name, "passed": bool(ok), "detail": detail})

    for name, frame, cols in [("nodes", nodes, NODE_COLS), ("links", links, LINK_COLS)]:
        missing = [c for c in cols if c not in frame.columns]
        chk(f"{name}: contract columns present", not missing, f"missing {missing}" if missing else "")
        chk(f"{name}: CRS is {crs}", str(frame.crs).upper().endswith(crs.split(":")[1]) or frame.crs == crs, str(frame.crs))
    chk("catchment: CRS", catchment.crs == nodes.crs, str(catchment.crs))
    chk("node_id unique", nodes["node_id"].is_unique)
    chk("link_id unique", links["link_id"].is_unique)
    ends = set(links["from_node"]) | set(links["to_node"])
    if conns is not None and len(conns):
        ends |= set(conns["from_node"]) | set(conns["to_node"])
    miss = ends - set(nodes["node_id"])
    chk("every link end is a node", not miss, f"{sorted(miss)[:5]}")
    chk("no zero-length links", (links["length_m"] > 0.5).all(), f"min {links['length_m'].min():.2f} m")
    chk("evidence_status in enum", links["evidence_status"].isin(STATUSES).all())
    chk(f"{node_type_col} in enum", nodes[node_type_col].isin(NODE_TYPES).all())
    chk("geometry matches from/to nodes", _ends_match(nodes, links), "link start/end within 0.01 m of its nodes")
    g = nx.DiGraph()
    g.add_nodes_from(nodes["node_id"])
    g.add_edges_from(zip(links["from_node"], links["to_node"]))
    if conns is not None and len(conns):
        g.add_edges_from(zip(conns["from_node"], conns["to_node"]))
    chk("no directed cycles", nx.is_directed_acyclic_graph(g))
    outf = set(nodes.loc[nodes[node_type_col] == "outfall", "node_id"])
    stranded = [n for n in g if not (n in outf or any(o in outf for o in nx.descendants(g, n)))]
    chk("every node drains to an outfall", not stranded, f"{len(stranded)} stranded")
    bad_out = [n for n in outf if g.out_degree(n) > 0]
    chk("outfalls have no outgoing link", not bad_out, f"{bad_out[:5]}")
    return res


def _ends_match(nodes, links, tol=0.01) -> bool:
    pos = nodes.set_index("node_id").geometry
    for r in links.itertuples():
        c = r.geometry.coords
        if Point(c[0]).distance(pos[r.from_node]) > tol or Point(c[-1]).distance(pos[r.to_node]) > tol:
            return False
    return True
