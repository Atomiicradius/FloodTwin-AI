"""Scenario library: schema rules, consistency with the existing baseline scenarios, API."""

from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from floodtwin.api.app import create_app
from floodtwin.common import scenario_library_schema as sch
from floodtwin.common.paths import repo_root

ROOT = repo_root()
LIB = ROOT / "reports" / "tables" / "scenario_library.json"
VERIF = ROOT / "reports" / "tables" / "b_synthetic_verification.json"


@pytest.fixture(scope="module")
def lib():
    return json.loads(LIB.read_text(encoding="utf-8"))


def test_tracked_library_is_valid_and_class_b(lib):
    assert sch.check(lib) == []
    assert lib["exp_class"] == "B_synthetic"
    assert len(lib["scenarios"]) == 36
    assert lib["axes"]["depth_mm"] == [40, 60, 80, 100, 130, 160]
    assert "midpoint" in lib["parameters_note"] and "not calibrated" in lib["parameters_note"]


def test_library_baselines_match_the_existing_vertical_slice(lib):
    v = json.loads(VERIF.read_text(encoding="utf-8"))["vertical_slice"]
    by = {s["scenario_id"]: s for s in lib["scenarios"]}
    for sid, key in (
        ("d080_mapped_none", "mapped_only"),
        ("d080_conn_none", "with_all_connectors"),
    ):
        assert by[sid]["total_flood_volume_m3"] == pytest.approx(
            v[key]["total_flood_volume_m3"], abs=1.0
        )
        assert by[sid]["flooded_node_count"] == v[key]["flooded_node_count"]
    assert (
        lib["network_version"] == json.loads(VERIF.read_text(encoding="utf-8"))["network_version"]
    )


def test_more_rain_more_flooding_without_actions(lib):
    tot = {
        s["depth_mm"]: s["total_flood_volume_m3"]
        for s in lib["scenarios"]
        if s["capacity_action"] == "none" and not s["connectors"]
    }
    ds = sorted(tot)
    assert all(tot[a] < tot[b] for a, b in zip(ds, ds[1:], strict=False))


@pytest.mark.parametrize(
    "mutate,expect",
    [
        (lambda d: d.update(exp_class="C_historical"), "exp_class"),
        (lambda d: d.update(parameters_note="calibrated"), "midpoints"),
        (lambda d: d["scenarios"].pop(), "expected 36"),
        (lambda d: d["scenarios"][0]["node_flood_volume_m3"].popitem(), "all"),
        (lambda d: d["scenarios"][0].update(flooded_node_count=0), "flooded_node_count"),
        (lambda d: d["scenarios"][0].update(total_flood_volume_m3=1.0), "total_flood_volume"),
        (
            lambda d: d["scenarios"][1].update(scenario_id=d["scenarios"][0]["scenario_id"]),
            "unique",
        ),
    ],
)
def test_validator_refuses_bad_library(lib, mutate, expect):
    d = copy.deepcopy(lib)
    mutate(d)
    assert any(expect in p for p in sch.check(d)), sch.check(d)


def test_api_list_and_one():
    c = TestClient(create_app(ROOT))
    r = c.get("/v1/scenario-library")
    assert r.status_code == 200
    j = r.json()
    assert j["exp_class"] == "B_synthetic" and j["provenance"]["network_version"]
    assert len(j["data"]["scenarios"]) == 36
    assert "node_flood_volume_m3" not in j["data"]["scenarios"][0]
    r1 = c.get("/v1/scenario-library/d080_mapped_none")
    assert r1.status_code == 200
    s = r1.json()["data"]["scenario"]
    assert len(s["node_flood_volume_m3"]) == s["n_nodes"] == 69
    assert c.get("/v1/scenario-library/nope").status_code == 404
    # the existing endpoint keeps its shape
    old = c.get("/v1/scenarios").json()["data"]
    assert set(old["scenarios"]) >= {"mapped_only", "with_all_connectors"}


def test_api_refuses_invalid_file(tmp_path, lib):
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "project.yaml").write_text(
        (ROOT / "configs" / "project.yaml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    t = tmp_path / "reports" / "tables"
    t.mkdir(parents=True)
    bad = copy.deepcopy(lib)
    bad["exp_class"] = "C_historical"
    (t / "scenario_library.json").write_text(json.dumps(bad), encoding="utf-8")
    c = TestClient(create_app(tmp_path))
    assert c.get("/v1/scenario-library").status_code == 502
