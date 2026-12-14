from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from toy_network import write_toy_network

from floodtwin.api.app import create_app
from floodtwin.common import vocab
from floodtwin.common.registry import connect, index_directory

URLS = [
    "/v1/health",
    "/v1/catchments",
    "/v1/catchments/domlur_a25_b13",
    "/v1/catchments/domlur_a25_b13/layers/nodes",
    "/v1/catchments/domlur_a25_b13/layers/links",
    "/v1/catchments/domlur_a25_b13/layers/inferred_connections",
    "/v1/runs",
    "/v1/scenarios",
    "/v1/counterfactuals",
    "/v1/counterfactuals/restore_all_disputed_2x",
    "/v1/calibration",
]


@pytest.mark.parametrize("url", URLS)
def test_every_response_has_exp_class_and_provenance(client, url):
    body = client.get(url).json()
    assert {"exp_class", "provenance", "data"} <= set(body), url
    assert body["exp_class"] is None or body["exp_class"] in vocab.EXP_CLASS_VALUES | {"mixed"}
    prov = body["provenance"]
    assert prov["source"] and prov["producer"] and isinstance(prov["caveats"], list)


def test_run_responses_have_envelope_too(client):
    run_id = client.get("/v1/runs").json()["data"][0]["run_id"]
    for url in (f"/v1/runs/{run_id}", f"/v1/runs/{run_id}/nodes"):
        body = client.get(url).json()
        assert body["exp_class"] == "B_synthetic" and body["provenance"]["run_ids"] == [run_id]


def test_health_is_not_an_experiment(client):
    body = client.get("/v1/health").json()
    assert body["exp_class"] is None and body["data"]["read_only"] is True


def test_catchment_is_labelled_proposed(client):
    body = client.get("/v1/catchments").json()
    row = body["data"][0]
    assert row["catchment_id"] == "domlur_a25_b13" and row["label"] == "Domlur"
    assert row["status"] == "PROPOSED" and "D-002" in " ".join(body["provenance"]["caveats"])


def test_catchment_summary_counts_and_vocabulary(client):
    d = client.get("/v1/catchments/domlur_a25_b13").json()["data"]
    assert d["layers"]["nodes"] == 69 and d["layers"]["links"] == 62
    assert d["layers"]["inferred_connections"] == 5
    assert sum(d["link_evidence_status"].values()) == 62
    assert set(d["link_evidence_status"]) <= vocab.EVIDENCE_STATUS_VALUES


def test_links_layer_is_geojson_lonlat_with_evidence_status(client):
    body = client.get("/v1/catchments/domlur_a25_b13/layers/links").json()
    fc = body["data"]
    assert (
        fc["type"] == "FeatureCollection" and fc["crs"] == "EPSG:4326" and len(fc["features"]) == 62
    )
    for f in fc["features"]:
        assert f["properties"]["evidence_status"] in vocab.EVIDENCE_STATUS_VALUES
        lon, lat = f["geometry"]["coordinates"][0]
        assert 77.4 < lon < 77.8 and 12.8 < lat < 13.2
    text = " ".join(body["provenance"]["caveats"])
    assert "not a probability" in text and "never proof" in text
    assert body["provenance"]["catchment_status"] == "PROPOSED"


def test_connectors_never_called_drains(client):
    body = client.get("/v1/catchments/domlur_a25_b13/layers/inferred_connections").json()
    assert any("INFERRED" in c for c in body["provenance"]["caveats"])
    assert len(body["data"]["features"]) == 5


def test_unknown_resources_404(client):
    for url in (
        "/v1/catchments/nope",
        "/v1/catchments/domlur_a25_b13/layers/bogus",
        "/v1/catchments/domlur_a25_b13?version=9",
        "/v1/runs/20260101T000000Z_deadbeef",
        "/v1/counterfactuals/nope",
    ):
        assert client.get(url).status_code == 404, url


def test_runs_listing_filters(client):
    rows = client.get("/v1/runs").json()["data"]
    assert len(rows) == 4 and {r["exp_class"] for r in rows} == {"B_synthetic"}
    assert client.get("/v1/runs?exp_class=C_historical").json()["data"] == []
    assert client.get("/v1/runs?exp_class=bogus").status_code == 422
    assert len(client.get("/v1/runs?limit=2").json()["data"]) == 2
    caveats = " ".join(client.get("/v1/runs").json()["provenance"]["caveats"])
    assert "not validation" in caveats


def test_run_detail_and_nodes(client):
    rows = client.get("/v1/runs?event_id=20260101_domlur_syn_mod").json()["data"]
    assert len(rows) == 2
    rid = rows[0]["run_id"]
    d = client.get(f"/v1/runs/{rid}").json()["data"]
    assert d["manifest"]["seed"] == d["seed"] and d["git_commit"]
    assert any(o["name"] == "node_summary.parquet" for o in d["outputs"])
    nodes = client.get(f"/v1/runs/{rid}/nodes").json()
    flooded = client.get(f"/v1/runs/{rid}/nodes?flooded_only=true").json()["data"]
    assert len(nodes["data"]) > len(flooded) > 0 and all(r["flood_volume_m3"] > 0 for r in flooded)
    assert "not a flood map" in " ".join(nodes["provenance"]["caveats"])


def test_scenarios_match_run_manifest(client):
    sc = client.get("/v1/scenarios").json()["data"]["scenarios"]
    manifests = {
        r["run_id"]: client.get(f"/v1/runs/{r['run_id']}").json()["data"]["manifest"]
        for r in client.get("/v1/runs?event_id=20260101_domlur_syn_mod").json()["data"]
    }
    totals = sorted(round(m["total_flood_volume_m3"], 1) for m in manifests.values())
    assert totals == sorted(round(v["total_flood_volume_m3"], 1) for v in sc.values())
    for v in sc.values():
        assert v["surface_spreading"]["volume_rel_error"] < 0.01  # conservation (code-standards)


def test_counterfactuals_are_envelopes_from_swmm(client):
    body = client.get("/v1/counterfactuals").json()
    names = set(body["data"]["counterfactuals"])
    assert {"restore_all_disputed_2x", "reduce_rainfall_25pct"} <= names
    text = " ".join(body["provenance"]["caveats"])
    assert "scenario envelopes" in text and "SWMM runs only" in text
    assert "member_results" not in json.dumps(body["data"])
    detail = client.get("/v1/counterfactuals/restore_all_disputed_2x").json()
    assert detail["exp_class"] == "B_synthetic" and detail["data"]["member_results"]
    assert detail["data"]["fraction_downstream_worsened"] > 0  # non-monotonic, P13


def test_calibration_is_flagged_not_validation(client):
    body = client.get("/v1/calibration").json()
    assert body["exp_class"] == "B_synthetic"
    assert "not validation" in " ".join(body["provenance"]["caveats"])
    assert {s["identifiability"] for s in body["data"]["reconciled_identifiability"]} <= (
        vocab.IDENTIFIABILITY_VALUES
    )


def test_service_is_read_only(client):
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)("/v1/runs").status_code == 405


def test_provenance_carries_checksum_of_source(client):
    body = client.get("/v1/counterfactuals").json()
    assert len(body["provenance"]["sha256"]) == 64


def test_registry_db_is_used_when_present(classb_root):
    db = classb_root / "results" / "registry.sqlite"
    con = connect(db)
    done, _ = index_directory(con, classb_root / "results")
    con.close()
    assert len(done) == 4
    before = db.stat().st_mtime_ns
    c = TestClient(create_app(classb_root))
    assert len(c.get("/v1/runs").json()["data"]) == 4
    assert db.stat().st_mtime_ns == before  # read-only


def test_empty_checkout_degrades_gracefully(tmp_path):
    import shutil

    from floodtwin.common.paths import repo_root

    (tmp_path / "configs").mkdir()
    shutil.copy(repo_root() / "configs" / "project.yaml", tmp_path / "configs" / "project.yaml")
    c = TestClient(create_app(tmp_path))
    assert c.get("/v1/catchments").json()["data"] == []
    assert c.get("/v1/runs").json()["data"] == []
    assert c.get("/v1/counterfactuals").status_code == 404


def test_toy_network_served(tmp_path):
    import shutil

    from floodtwin.common.paths import repo_root

    (tmp_path / "configs").mkdir()
    shutil.copy(repo_root() / "configs" / "project.yaml", tmp_path / "configs" / "project.yaml")
    d = tmp_path / "data" / "processed" / "toy_catchment"
    d.mkdir(parents=True)
    write_toy_network(d / "network_v1.gpkg")
    c = TestClient(create_app(tmp_path))
    body = c.get("/v1/catchments/toy_catchment").json()
    assert body["exp_class"] is None and body["data"]["layers"]["nodes"] == 8
    assert body["data"]["link_evidence_status"] == {"DISPUTED": 1, "SUPPORTED": 4, "UNVERIFIED": 2}
    links = c.get("/v1/catchments/toy_catchment/layers/links").json()["data"]["features"]
    assert len(links) == 7 and links[0]["geometry"] is None


def test_scenarios_link_to_registry_runs(client):
    sc = client.get("/v1/scenarios").json()
    runs = {k: v["run_id"] for k, v in sc["data"]["scenarios"].items()}
    assert all(runs.values()) and len(set(runs.values())) == 2
    assert set(runs.values()) <= set(sc["provenance"]["run_ids"])
    m = client.get(f"/v1/runs/{runs['mapped_only']}").json()["data"]["manifest"]
    assert m["connector_mode"] == "mapped_only"


def test_scenarios_report_semantic_network_version(client):
    """b_synthetic_verification.json carries the semantic network_version (686ff654...), not a file hash."""
    prov = client.get("/v1/scenarios").json()["provenance"]
    assert prov["network_version"] == "686ff654f522c87f"


def test_catchment_identity_is_semantic_network_version(client):
    """The network identity comes from network_v2_validation.json, not from a file hash or the v1 manifest."""
    r = client.get("/v1/catchments/domlur_a25_b13").json()
    assert r["data"]["network_version"] == "686ff654f522c87f"
    assert r["provenance"]["network_version"] == "686ff654f522c87f"
    layer = client.get("/v1/catchments/domlur_a25_b13/layers/links").json()
    assert layer["provenance"]["network_version"] == "686ff654f522c87f"
    assert (
        layer["provenance"]["network_version"] != "60466023aaac0ce1"
    )  # v1 value in Role A manifest.json


def test_runs_expose_runtime_continuity_and_model_hash(client):
    rows = client.get("/v1/runs").json()["data"]
    assert rows
    for r in rows:
        assert r["runtime_s"] > 0 and r["start_time_utc"] < r["end_time_utc"]
        assert r["model_inp_hash"] and len(r["model_inp_hash"]) == 64
        assert r["continuity_runoff_pct"] is not None and r["continuity_routing_pct"] is not None
        assert r["param_set_hash"] and r["git_dirty"] in (0, 1)
