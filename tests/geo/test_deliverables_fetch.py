"""Class A unit tests: Phase 4/5 deliverables, SWMM graph QA, fetch response logging."""

import http.server
import threading

import geopandas as gpd
import numpy as np
from rasterio.transform import from_origin
from shapely.geometry import LineString, Point

from floodtwin.geo import deliverables
from floodtwin.geo.fetch import _download

CRS = "EPSG:32643"


def _v2():
    nodes = gpd.GeoDataFrame({"node_id": ["A", "B", "C"], "elev_m": [10.0, 8.0, 9.0],
                              "node_type": ["junction", "outfall", "outfall"],
                              "node_type_if_connected": ["junction", "outfall", "junction"], "degree": [1, 1, 0]},
                             geometry=[Point(0, 0), Point(100, 0), Point(50, 50)], crs=CRS)
    links = gpd.GeoDataFrame({"link_id": ["l1"], "from_node": ["A"], "to_node": ["B"], "hierarchy": ["secondary"],
                              "length_m": [100.0], "dz_m": [2.0], "terrain_index": [0.1], "imagery_evidence": [0.0],
                              "evidence_score": [0.07], "evidence_status": ["DISPUTED"],
                              "dem_agreement": ["agrees"]}, geometry=[LineString([(0, 0), (100, 0)])], crs=CRS)
    conns = gpd.GeoDataFrame({"conn_id": ["C01"], "from_node": ["C"], "to_node": ["B"], "length_m": [71.0]},
                             geometry=[LineString([(50, 50), (100, 0)])], crs=CRS)
    return nodes, links, conns


def test_candidate_factors_lists_without_values():
    nodes, links, conns = _v2()
    cf = deliverables.candidate_factors(links, conns)
    assert set(cf["factor"]) == {"capacity_factor", "blockage", "connection"}
    assert "value" not in cf.columns  # Role A lists factors; Role B sets ranges
    assert cf.loc[cf.factor == "blockage", "why"].iloc[0].startswith("terrain-scale inconsistency")


def test_gnn_features_include_connectors_as_inferred_edges():
    nodes, links, conns = _v2()
    acc = np.ones((10, 10)); sink = np.zeros((10, 10))
    nf, ef = deliverables.gnn_features(nodes, links, conns, acc, sink, from_origin(-50, 200, 30, 30))
    assert list(nf["node_id"]) == ["A", "B", "C"] and set(ef["edge_id"]) == {"l1", "C01"}
    assert ef.set_index("edge_id").at["C01", "is_inferred"] == 1
    assert ef.set_index("edge_id").at["l1", "status_disputed"] == 1


def test_graph_qa_reads_inp_sections(tmp_path):
    nodes, links, conns = _v2()
    inp = tmp_path / "m.inp"
    inp.write_text("[JUNCTIONS]\n;;id elev\nA 10 0\nC 9 0\n[OUTFALLS]\nB 8 FREE\n[CONDUITS]\nl1 A B 100 0.013\n"
                   "C01 C B 71 0.013 ; connector\n", encoding="utf-8")
    qa = deliverables.graph_qa(inp, nodes, links, conns)
    assert qa["match"] and qa["connectors_used"] == ["C01"]
    inp.write_text("[JUNCTIONS]\nA 1\n[OUTFALLS]\nB 1\n[CONDUITS]\nl1 A B 1\nX9 A B 1\n", encoding="utf-8")
    qa = deliverables.graph_qa(inp, nodes, links, conns)
    assert not qa["match"] and qa["links_extra_in_inp"] == ["X9"] and qa["nodes_missing_in_inp"] == ["C"]


def test_download_records_status_and_headers(tmp_path):
    body = b"hello flood data"

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("ETag", '"abc"')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        info = _download(f"http://127.0.0.1:{srv.server_port}/f.bin", tmp_path / "f.bin")
    finally:
        srv.shutdown()
    assert (tmp_path / "f.bin").read_bytes() == body
    assert info["http_status"] == 200 and info["headers"]["ETag"] == '"abc"'


def test_sentinel1_new_water_logic_and_filtering():
    """Class A: hand-made dB grids; only the patch that turns dark, and was not water when dry, is new water."""
    from floodtwin.geo.sentinel1 import speckle_robustness
    pre = np.full((20, 20), -8.0)
    dry = np.full((20, 20), -8.0)
    ev = np.full((20, 20), -8.0)
    ev[5:10, 5:10] = -22.0          # new water (25 px = 0.0025 km2 at 10 m)
    ev[12:15, 12:15] = -22.0
    dry[12:15, 12:15] = -22.0       # permanent water: excluded
    r = speckle_robustness(ev, pre, dry, sizes=(1,))["1x1"]
    assert abs(r["new_water_km2_whole_grid"] - 0.0025) <= 0.0005  # 25 px of 100 m2, rounded to 3 decimals
    assert r["brightening_ge3db_pct"] == 0.0
