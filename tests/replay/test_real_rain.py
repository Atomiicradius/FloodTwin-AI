"""Real-rainfall replay (D-014): held-out refusal, rainfall conversion, report rules, API."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
import yaml

from floodtwin.api import replay as api_replay
from floodtwin.common.hashing import sha256_file
from floodtwin.common.paths import repo_root
from floodtwin.replay import real_rain as rr
from floodtwin.swmm.rainfall import EventMeta

ROOT = repo_root()
HELD = "20261005_bengaluru"
REPORT = ROOT / "reports" / "tables" / "real_rain_replay.json"


def _ev(role: str) -> EventMeta:
    t0 = datetime(2026, 10, 5, 9, 30, tzinfo=timezone.utc)
    return EventMeta(
        "x_bengaluru", "domlur_a25_b13", "C_historical", role, t0, t0.replace(hour=21), 15, False
    )


# ---------------------------------------------------------------- held-out event is refused (P6)
def test_heldout_refused_by_id_even_if_config_says_otherwise():
    with pytest.raises(rr.HeldOutEventError):
        rr.refuse_heldout(HELD, {})
    with pytest.raises(rr.HeldOutEventError):
        rr.refuse_heldout(HELD, {HELD: _ev("calibration")})


def test_heldout_refused_by_role():
    with pytest.raises(rr.HeldOutEventError):
        rr.refuse_heldout("x_bengaluru", {"x_bengaluru": _ev("heldout")})
    rr.refuse_heldout("x_bengaluru", {"x_bengaluru": _ev("calibration")})  # fine


def test_main_refuses_before_running_or_writing(tmp_path):
    with pytest.raises(rr.HeldOutEventError):
        rr.main(root=ROOT, events_to_run=["20220905_bengaluru", HELD])
    assert not (tmp_path / "x").exists()


def test_heldout_is_not_a_source_nor_in_the_manifest_nor_fetched():
    assert HELD not in rr.SOURCES and HELD in rr.HELDOUT_EVENT_IDS
    ids = [
        s["id"]
        for s in yaml.safe_load((ROOT / "data" / "MANIFEST.yaml").read_text(encoding="utf-8"))[
            "sources"
        ]
    ]
    assert not [i for i in ids if "20261005" in i]
    assert not list((ROOT / "data" / "raw").glob("*20261005*"))
    with pytest.raises(rr.HeldOutEventError):
        rr.run_event(HELD, ROOT, None, "v", {}, None, {})  # type: ignore[arg-type]


def test_events_config_role_of_heldout_event():
    ev = yaml.safe_load((ROOT / "configs" / "events.yaml").read_text(encoding="utf-8"))["events"]
    assert {e["event_id"]: e["role"] for e in ev}[HELD] == "heldout"


# ---------------------------------------------------------------- rainfall conversion
def _raw(tmp_path: Path, times: list[str], vals: list[float | None]) -> Path:
    p = tmp_path / "om.json"
    p.write_text(
        json.dumps(
            {
                "hourly_units": {"precipitation": "mm"},
                "hourly": {"time": times, "precipitation": vals},
            }
        )
    )
    return p


def test_hour_end_labels_are_shifted_to_interval_start(tmp_path):
    times = [f"2022-09-04T{h:02d}:00" for h in range(10, 16)]
    raw = rr.read_openmeteo(_raw(tmp_path, times, [0.0, 1.0, 2.0, 3.0, 0.5, 0.0]))
    start = datetime(2022, 9, 4, 12, 30, tzinfo=timezone.utc)
    # window: 24 h before .. 15:00; only the six labels exist
    tab = rr.rainfall_table(
        "20220905_bengaluru", raw, start, datetime(2022, 9, 4, 15, 0, tzinfo=timezone.utc)
    )
    assert list(tab["interval_min"].unique()) == [60]
    assert tab["timestamp_utc"].iloc[0] == pd.Timestamp(
        "2022-09-04T09:00", tz="UTC"
    )  # label 10:00 covers 09-10
    assert tab["rain_mm_per_interval"].sum() == pytest.approx(6.5)
    assert set(tab["quality_flag"]) == {"reanalysis_hourly"} and set(tab["station_id"]) == {
        rr.STATION_ID
    }


def test_missing_hourly_values_are_an_error_not_a_zero(tmp_path):
    with pytest.raises(ValueError, match="missing"):
        rr.read_openmeteo(_raw(tmp_path, ["2022-09-04T10:00", "2022-09-04T11:00"], [1.0, None]))


def test_wrong_unit_is_an_error(tmp_path):
    p = tmp_path / "om.json"
    p.write_text(
        json.dumps(
            {
                "hourly_units": {"precipitation": "inch"},
                "hourly": {"time": ["2022-09-04T10:00"], "precipitation": [1]},
            }
        )
    )
    with pytest.raises(ValueError, match="unit"):
        rr.read_openmeteo(p)


def test_tracked_raw_files_match_the_lock_and_cover_the_window():
    lock = yaml.safe_load((ROOT / "data" / "MANIFEST.lock.yaml").read_text(encoding="utf-8"))
    events = yaml.safe_load((ROOT / "configs" / "events.yaml").read_text(encoding="utf-8"))[
        "events"
    ]
    by_id = {e["event_id"]: e for e in events}
    for eid, sid in rr.SOURCES.items():
        p = ROOT / "data" / "raw" / sid / f"openmeteo_precip_hourly_{eid[:8]}.json"
        assert sha256_file(p) == lock[sid]["sha256"]
        raw = rr.read_openmeteo(p)
        start = pd.Timestamp(by_id[eid]["start_utc"]) - pd.Timedelta(hours=24)
        assert raw["label_end_utc"].min() <= start.ceil("h") and raw[
            "label_end_utc"
        ].max() >= pd.Timestamp(by_id[eid]["end_utc"]).floor("h")


# ---------------------------------------------------------------- the tracked report
def test_tracked_report_rules():
    d = json.loads(REPORT.read_text(encoding="utf-8"))
    assert api_replay.check(d) == []
    assert (
        d["exp_class"] == "C_historical"
        and d["validation"] is False
        and d["plausibility_check_only"] is True
    )
    assert HELD in d["excluded_event_ids"] and HELD not in json.dumps(d["events"])
    for e in d["events"]:
        assert e["run"]["status"] == "ok" and e["provenance"]["seed"] == rr.SEED
        assert e["provenance"]["rainfall_provenance"] == "ESTIMATED"
        assert "not validation" in e["statement"]
        banned = ("csi", "f1", "skill", "calibrat")
        assert not [k for k in e if k.lower() in banned]


def test_report_checker_rejects_bad_files():
    d = json.loads(REPORT.read_text(encoding="utf-8"))
    bad = dict(d, exp_class="B_synthetic")
    assert any("C_historical" in p for p in api_replay.check(bad))
    bad = dict(d, validation=True)
    assert api_replay.check(bad)
    bad = json.loads(json.dumps(d))
    bad["events"][0]["event_id"] = HELD
    assert any("held-out" in p for p in api_replay.check(bad))


# ---------------------------------------------------------------- API
@pytest.fixture()
def client(tmp_path):
    from fastapi.testclient import TestClient

    from floodtwin.api.app import create_app

    (tmp_path / "configs").mkdir()
    shutil.copy(ROOT / "configs" / "project.yaml", tmp_path / "configs" / "project.yaml")
    (tmp_path / "reports" / "tables").mkdir(parents=True)
    shutil.copy(REPORT, tmp_path / "reports" / "tables" / REPORT.name)
    return TestClient(create_app(tmp_path)), tmp_path


def test_api_envelope(client):
    c, _ = client
    body = c.get("/v1/real-rain-replay").json()
    assert body["exp_class"] == "C_historical"
    p = body["provenance"]
    assert p["producer"].startswith("Role D") and len(p["sha256"]) == 64 and p["run_ids"]
    assert any("not validation" in x.lower() for x in p["caveats"]) and any(
        "reanalysis" in x for x in p["caveats"]
    )
    assert [e["event_id"] for e in body["data"]["events"]] == sorted(rr.SOURCES)


def test_api_refuses_report_that_mentions_heldout(client):
    c, root = client
    p = root / "reports" / "tables" / REPORT.name
    d = json.loads(p.read_text(encoding="utf-8"))
    d["events"][0]["event_id"] = HELD
    p.write_text(json.dumps(d), encoding="utf-8")
    r = c.get("/v1/real-rain-replay")
    assert r.status_code == 502 and "held-out" in r.json()["detail"]


def test_api_404_without_report(tmp_path):
    from fastapi.testclient import TestClient

    from floodtwin.api.app import create_app

    (tmp_path / "configs").mkdir()
    shutil.copy(ROOT / "configs" / "project.yaml", tmp_path / "configs" / "project.yaml")
    assert TestClient(create_app(tmp_path)).get("/v1/real-rain-replay").status_code == 404


# ---------------------------------------------------------------- one real run (needs SWMM + network_v2)
@pytest.mark.skipif(
    not (ROOT / "data/processed/domlur_a25_b13/network_v2.gpkg").exists(),
    reason="network_v2.gpkg absent",
)
def test_one_event_runs_as_class_c_and_reproduces_the_tracked_report(tmp_path):
    import geopandas as gpd

    from floodtwin.swmm.builder import load_network_gpkg
    from floodtwin.swmm.params import load_parameter_ranges
    from floodtwin.swmm.rainfall import load_events_config

    cat = ROOT / "data/processed/domlur_a25_b13"
    net = load_network_gpkg(cat / "network_v2.gpkg")
    nv = json.loads((cat / "network_v2_validation.json").read_text(encoding="utf-8"))[
        "network_version"
    ]
    obs = gpd.read_parquet(cat / "flood_observations.parquet")
    args = (net, nv, load_parameter_ranges(), obs, load_events_config())
    a = rr.run_event("20220905_bengaluru", ROOT, *args, results_dir=tmp_path / "a")
    man = json.loads(
        (tmp_path / "a" / "20220905_bengaluru" / "manifest.json").read_text(encoding="utf-8")
    )
    assert (
        man["exp_class"] == "C_historical"
        and man["seed"] == rr.SEED
        and man["connector_mode"] == "mapped_only"
    )
    assert man["event_id"] == "20220905_bengaluru" and man["status"] == "ok"
    ref = json.loads(REPORT.read_text(encoding="utf-8"))["events"][0]["run"]
    # same inputs and seed reproduce the tracked report exactly
    assert a["run"]["run_id"] == ref["run_id"]
    assert a["run"]["total_flood_volume_m3"] == ref["total_flood_volume_m3"]
    assert a["run"]["flooded_node_count"] == ref["flooded_node_count"]


# ---------------------------------------------------------------- reported rainfall (DOCUMENTED)
def test_reported_figures_are_documented_quoted_and_only_for_replayed_events():
    assert set(rr.REPORTED_RAINFALL) <= set(rr.SOURCES)  # never the held-out event
    for rep in rr.REPORTED_RAINFALL.values():
        assert rep["provenance"] == "DOCUMENTED" and rep["source_url"].startswith("https://")
        h = rep["headline"]
        assert (
            f"{h['mm']:g}" in h["as_quoted"]
        )  # the number is copied from the quoted text, not typed separately
        for o in rep["others"]:
            assert f"{o['mm']:g}" in o["as_quoted"]


def test_event_without_a_figure_has_no_reported_block(tmp_path):
    raw = rr.read_openmeteo(_raw(tmp_path, ["2022-09-04T10:00"], [1.0]))
    assert rr.reported_vs_reanalysis("20990101_nowhere", raw, "2099-01-01") is None


def test_ratio_uses_the_24h_ending_0830_ist(tmp_path):
    times = [f"2022-09-{d:02d}T{h:02d}:00" for d in (4, 5) for h in range(24)]
    vals = [
        1.0 if t.startswith("2022-09-05T0") and int(t[11:13]) <= 3 else 0.0 for t in times
    ]  # labels 00..03 Z on the 5th
    vals[times.index("2022-09-05T04:00")] = 50.0  # after 03:00Z: must not count
    raw = rr.read_openmeteo(_raw(tmp_path, times, vals))
    out = rr.reported_vs_reanalysis("20220905_bengaluru", raw, "2022-09-05")
    assert out is not None and out["reanalysis_same_24h_mm"] == 4.0
    assert out["headline"]["reanalysis_pct_of_reported"] == round(100 * 4.0 / 131.0)


def test_tracked_report_has_ratio_and_statement():
    d = json.loads(REPORT.read_text(encoding="utf-8"))
    for e in d["events"]:
        rep = e["rainfall"]["reported"]
        assert rep["headline"]["reanalysis_pct_of_reported"] < 100
        assert (
            f"about {rep['headline']['reanalysis_pct_of_reported']:.0f} % of the reported rainfall"
            in e["statement"]
        )


def test_checker_rejects_undocumented_reported_rainfall():
    d = json.loads(REPORT.read_text(encoding="utf-8"))
    bad = json.loads(json.dumps(d))
    bad["events"][0]["rainfall"]["reported"]["provenance"] = "ESTIMATED"
    assert any("DOCUMENTED" in p for p in api_replay.check(bad))
    bad = json.loads(json.dumps(d))
    bad["events"][0]["rainfall"]["reported"]["source_url"] = ""
    assert any("source_url" in p for p in api_replay.check(bad))
