"""Read-only endpoints over Role C's tracked summary tables (class B). Uses the real tracked files."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from floodtwin.api.app import create_app
from floodtwin.common.paths import repo_root

TABLES = repo_root() / "reports" / "tables" / "role_c"
pytestmark = pytest.mark.skipif(
    not TABLES.is_dir(), reason="reports/tables/role_c not in this checkout"
)


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    (tmp_path / "configs").mkdir()
    shutil.copy(repo_root() / "configs" / "project.yaml", tmp_path / "configs" / "project.yaml")
    shutil.copytree(TABLES, tmp_path / "reports" / "tables" / "role_c")
    return tmp_path


@pytest.fixture()
def client(root: Path) -> TestClient:
    return TestClient(create_app(root))


@pytest.mark.parametrize("url", ["/v1/interactions", "/v1/gnn-benchmark"])
def test_envelope_class_and_provenance(client, url):
    body = client.get(url).json()
    assert body["exp_class"] == "B_synthetic"
    p = body["provenance"]
    assert p["source"].startswith("reports/tables/role_c/") and len(p["sha256"]) == 64
    assert p["network_version"] == "686ff654f522c87f" and p["producer"].startswith("Role C")
    assert any("Synthetic experiment" in c for c in p["caveats"])


def test_interactions_connectors_worsened_in_all_members(client):
    d = client.get("/v1/interactions").json()["data"]
    assert d["n_scenarios"] == 8
    cf = {c["factor"]: c for c in d["counterfactuals"]}
    c = cf["connectors_on"]
    # delta = baseline - counterfactual; none of the 8 members decreased, all of them got worse downstream
    assert (
        c["n"] == 8 and c["fraction_decreased"] == 0.0 and c["fraction_downstream_worsened"] == 1.0
    )
    assert (
        c["delta_flood_m3_median"] < 0 and c["delta_flood_m3_envelope_max"] < 0
    )  # worse in every member
    # the baseline the deltas are measured against (same 8-member ensemble), used for the percentage on the dashboard
    assert d["baseline_total_flood_m3"]["n"] == 8 and d["baseline_total_flood_m3"]["median"] > 0
    assert d["interactions"] and "member_results" not in json.dumps(d)
    assert all(
        "downstream_worsened_nodes" not in x for x in d["counterfactuals"]
    )  # reduced to counts


def test_gnn_unseen_storm_error_is_visible_and_large(client):
    d = client.get("/v1/gnn-benchmark").json()["data"]
    unseen = [t for t in d["targets"] if t["split"] == "heldout_event"]
    assert unseen and all(t["relative_error"] > 0.3 for t in unseen)
    seen = d["seen_storm_accuracy_at_1600"]
    assert seen and all(s["total_volume_rel_error_median"] < 0.05 for s in seen)
    assert 3000 < d["speedup_per_scenario"] < 3200
    assert (
        d["break_even"]["n_constant_verification"] == 2307
        and d["break_even"]["n_scaled_verification"] == 2333
    )
    assert d["final_claims_source"] == "SWMM"


def test_file_that_fails_validator_is_refused(root, client):
    p = root / "reports" / "tables" / "role_c" / "c008_gnn_benchmark" / "gnn_benchmark.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["break_even_n"] = 5  # contradicts the timing block
    p.write_text(json.dumps(d), encoding="utf-8")
    r = client.get("/v1/gnn-benchmark")
    assert r.status_code == 502 and "failed validation" in r.json()["detail"]


def test_missing_tables_are_404(tmp_path):
    (tmp_path / "configs").mkdir()
    shutil.copy(repo_root() / "configs" / "project.yaml", tmp_path / "configs" / "project.yaml")
    assert TestClient(create_app(tmp_path)).get("/v1/interactions").status_code == 404
