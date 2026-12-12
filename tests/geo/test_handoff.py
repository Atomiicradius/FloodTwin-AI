"""Class A unit tests for floodtwin.geo.handoff (tiny hand-built networks, not data)."""

import geopandas as gpd
import numpy as np
import pytest
from rasterio.transform import from_origin
from shapely.geometry import LineString, Point, box

from floodtwin.geo import handoff

CRS = "EPSG:32643"


def _net(edges, z):
    """edges: (link_id, from, to, coords); z: node_id -> (x, y, elev)."""
    nodes = gpd.GeoDataFrame({"node_id": list(z), "elev_m": [v[2] for v in z.values()],
                              "node_type": "junction", "provenance_elev": "ESTIMATED"},
                             geometry=[Point(v[0], v[1]) for v in z.values()], crs=CRS)
    links = gpd.GeoDataFrame({
        "link_id": [e[0] for e in edges], "from_node": [e[1] for e in edges], "to_node": [e[2] for e in edges],
        "hierarchy": "secondary", "length_m": [LineString(e[3]).length for e in edges],
        "evidence_score": 0.5, "evidence_status": "UNVERIFIED", "direction_provenance": "INFERRED",
        "evidence_notes": ""}, geometry=[LineString(e[3]) for e in edges], crs=CRS)
    return nodes, links


def test_orient_points_every_link_to_lowest_node():
    z = {"A": (0, 0, 10), "B": (100, 0, 9), "C": (200, 0, 8), "D": (100, 100, 9.5)}
    # B->A is digitised uphill and would create an internal sink at A
    nodes, links = _net([("l1", "B", "A", [(100, 0), (0, 0)]), ("l2", "B", "C", [(100, 0), (200, 0)]),
                         ("l3", "D", "B", [(100, 100), (100, 0)])], z)
    out, outlet_of = handoff.orient_to_outlets(links, nodes)
    assert set(outlet_of.values()) == {"C"}
    assert dict(zip(out.link_id, zip(out.from_node, out.to_node))) == {"l1": ("A", "B"), "l2": ("B", "C"), "l3": ("D", "B")}
    assert out.set_index("link_id").at["l1", "dem_agreement"] == "agrees"
    assert out.geometry.iloc[0].coords[0] == (0.0, 0.0)  # geometry reversed with the link


def test_forced_outlet_overrides_lowest_node():
    # the drain continues to E outside the basin; E is 1 m higher (DSM noise) but is where water leaves
    z = {"A": (0, 0, 10), "B": (100, 0, 8), "E": (200, 0, 9)}
    nodes, links = _net([("l1", "A", "B", [(0, 0), (100, 0)]), ("l2", "E", "B", [(200, 0), (100, 0)])], z)
    out, outlet_of = handoff.orient_to_outlets(links, nodes, forced_outlets={"E"})
    assert set(outlet_of.values()) == {"E"}
    t = out.set_index("link_id")
    assert (t.at["l2", "from_node"], t.at["l2", "to_node"]) == ("B", "E")
    assert t.at["l2", "dem_agreement"] == "conflicts"  # flagged, not hidden


def test_orient_flags_conflict_instead_of_hiding_it():
    z = {"A": (0, 0, 10), "B": (100, 0, 12), "C": (200, 0, 5)}
    nodes, links = _net([("l1", "A", "B", [(0, 0), (100, 0)]), ("l2", "B", "C", [(100, 0), (200, 0)])], z)
    out, _ = handoff.orient_to_outlets(links, nodes)
    assert out.set_index("link_id").at["l1", "dem_agreement"] == "conflicts"


def test_orient_rejects_loops():
    z = {"A": (0, 0, 1), "B": (100, 0, 2), "C": (50, 50, 3)}
    nodes, links = _net([("l1", "A", "B", [(0, 0), (100, 0)]), ("l2", "B", "C", [(100, 0), (50, 50)]),
                         ("l3", "C", "A", [(50, 50), (0, 0)])], z)
    with pytest.raises(ValueError):
        handoff.orient_to_outlets(links, nodes)


def test_connector_traced_split_and_validation():
    # main drain runs east along y=15 (row 9); a dead-end piece sits at the top, terrain flows south
    z = {"M1": (15, 15, 10), "M2": (285, 15, 5), "P1": (165, 285, 20), "P2": (165, 225, 19)}
    nodes, links = _net([("main", "M1", "M2", [(15, 15), (285, 15)]),
                         ("piece", "P1", "P2", [(165, 285), (165, 225)])], z)
    out, outlet_of = handoff.orient_to_outlets(links, nodes)
    tr = from_origin(0, 300, 30, 30)
    fdir = np.full((10, 10), 4, dtype=int)  # everything flows south
    catch = box(0, 0, 300, 300)
    conns, outcomes = handoff.propose_connections(out, nodes, outlet_of, "M2", catch, fdir, tr,
                                                  reach_m=45, snap_to_node_m=30, max_trace_m=3000, cell_m=30)
    assert len(conns) == 1 and conns["provenance"].iat[0] == "INFERRED" and conns["status"].iat[0] == "PROPOSED"
    assert conns["target_link"].iat[0] == "main" and not np.isnan(conns["split_at_m"].iat[0])
    links2, new_nodes, id_map = handoff.split_links(out, conns)
    assert set(links2.link_id) == {"main.a", "main.b", "piece"} and len(new_nodes) == 1
    n2 = gpd.GeoDataFrame(new_nodes, geometry="geometry", crs=CRS).assign(elev_m=7.0, provenance_elev="ESTIMATED")
    allnodes = gpd.GeoDataFrame(np.concatenate([nodes.to_dict("records"), n2.to_dict("records")]).tolist(),
                                geometry="geometry", crs=CRS)
    links2 = handoff.refresh_dem_agreement(links2, allnodes, 1.0)
    t2 = links2.set_index("link_id")
    assert t2.at["main.a", "dz_m"] == 3.0 and t2.at["main.b", "dz_m"] == 2.0  # 10 -> 7 -> 5, not inherited
    allnodes = handoff.classify_nodes(allnodes, links2, conns, "M2", catch)
    t = allnodes.set_index("node_id")
    assert t.at["M2", "node_type"] == "outfall"
    assert t.at["P2", "node_type"] == "outfall" and t.at["P2", "node_type_if_connected"] == "junction"
    cat = gpd.GeoDataFrame(geometry=[catch], crs=CRS)
    for col, cf in [("node_type", None), ("node_type_if_connected", conns)]:
        res = handoff.validate_network(allnodes, links2, cat, CRS, cf, col)
        assert all(r["passed"] for r in res), [r for r in res if not r["passed"]]


def test_two_connectors_meeting_same_point_share_one_split_node():
    z = {"M1": (15, 15, 10), "M2": (285, 15, 5), "P1": (165, 285, 20), "P2": (165, 225, 19),
         "Q1": (195, 285, 20), "Q2": (165, 255, 19.5)}
    # piece Q drains into the same column as piece P but is a separate mapped piece
    nodes, links = _net([("main", "M1", "M2", [(15, 15), (285, 15)]),
                         ("piece", "P1", "P2", [(165, 285), (165, 225)]),
                         ("q", "Q1", "Q2", [(195, 285), (165, 255)])], z)
    nodes.loc[nodes.node_id == "Q2", "geometry"] = Point(170, 160)  # q ends further down the same column
    links.loc[links.link_id == "q", "geometry"] = LineString([(195, 285), (170, 160)])
    out, outlet_of = handoff.orient_to_outlets(links, nodes)
    fdir = np.full((10, 10), 4, dtype=int)
    conns, _ = handoff.propose_connections(out, nodes, outlet_of, "M2", box(0, 0, 300, 300), fdir,
                                           from_origin(0, 300, 30, 30), 45, 30, 3000, 30)
    assert len(conns) == 2 and conns["to_node"].nunique() == 1
    links2, new_nodes, _ = handoff.split_links(out, conns)
    assert len(new_nodes) == 1 and (links2.length_m > 0.5).all()


def test_validator_catches_stranded_node():
    z = {"A": (0, 0, 10), "B": (100, 0, 9)}
    nodes, links = _net([("l1", "A", "B", [(0, 0), (100, 0)])], z)  # no outfall at all
    res = {r["check"]: r["passed"] for r in handoff.validate_network(
        nodes, links, gpd.GeoDataFrame(geometry=[box(-10, -10, 110, 10)], crs=CRS), CRS)}
    assert res["every node drains to an outfall"] is False
