"""Data room endpoints: only small tracked files, held-out event never served."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from floodtwin.api import data_room
from floodtwin.api.app import create_app
from floodtwin.common.paths import repo_root

ROOT = repo_root()
HELD = "20261005"
PATHS = ("rainfall", "stations", "flood-reports", "provenance")


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(ROOT))


@pytest.mark.parametrize("name", PATHS)
def test_endpoints_serve_with_envelope(client, name):
    r = client.get(f"/v1/data-room/{name}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["exp_class"] == "C_historical" and j["provenance"]["source"]
    assert j["data"]["tag"] in data_room.TAGS


@pytest.mark.parametrize("name", PATHS)
def test_held_out_event_is_never_served(client, name):
    assert HELD not in client.get(f"/v1/data-room/{name}").text


def test_flood_reports_exclude_the_held_out_event_from_curated_file(client):
    raw = yaml.safe_load(
        (ROOT / "data/curated/news_flood_reports.yaml").read_text(encoding="utf-8")
    )
    assert any(str(r["event_ref"]) == HELD for r in raw["reports"])  # the source does contain it...
    d = client.get("/v1/data-room/flood-reports").json()["data"]
    assert all(r["event_ref"] != HELD for r in d["reports"])  # ...and the API does not
    assert all(e["event_ref"] != HELD for e in d["events"])
    assert len(d["reports"]) == sum(1 for r in raw["reports"] if str(r["event_ref"]) != HELD)


def test_provenance_lists_every_manifest_entry(client):
    d = client.get("/v1/data-room/provenance").json()["data"]
    m = yaml.safe_load((ROOT / "data/MANIFEST.yaml").read_text(encoding="utf-8"))
    assert [s["id"] for s in d["sources"]] == [s["id"] for s in m["sources"]]
    assert all(s["sha256"] and s["retrieved_utc"] and s["licence"] for s in d["sources"])


def test_rainfall_has_two_events_with_series_and_sources(client):
    d = client.get("/v1/data-room/rainfall").json()["data"]
    assert len(d["events"]) == 2
    for e in d["events"]:
        assert e["series"]["hourly"] and e["reported"]["headline"]["mm"] > 0
        assert e["source"]["sha256"] and e["source"]["licence"]


def test_stations_tracked_and_located(client):
    d = client.get("/v1/data-room/stations").json()["data"]
    assert len(d["tracked"]) == 197 and len(d["located"]) == 185
    assert all(-180 < s["lon"] < 180 and -90 < s["lat"] < 90 for s in d["located"])


def _mini(tmp_path: Path) -> Path:
    for rel in ("configs/project.yaml", *data_room.ALLOWED.values()):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, dst)
    return tmp_path


def test_files_over_200_kb_are_refused(tmp_path):
    root = _mini(tmp_path)
    big = root / data_room.ALLOWED["aws_list"]
    big.write_bytes(big.read_bytes() + b"x" * 210_000)
    with pytest.raises(data_room.Refused, match="byte limit"):
        data_room.stations_view(root)
    r = TestClient(create_app(root)).get("/v1/data-room/stations")
    assert r.status_code == 502


def test_untracked_files_are_refused(tmp_path, monkeypatch):
    root = _mini(tmp_path)
    (root / ".git").mkdir()
    monkeypatch.setattr(data_room, "_git_tracked", lambda r, rel: False)
    with pytest.raises(data_room.Refused, match="not tracked"):
        data_room.provenance_view(root)


def test_only_listed_files_can_be_resolved():
    assert set(data_room.ALLOWED) >= {"manifest", "lock", "stations"}
    with pytest.raises(KeyError):
        data_room.small_tracked(ROOT, "../../etc/passwd")


def test_a_table_that_mentions_the_held_out_event_is_refused(tmp_path):
    root = _mini(tmp_path)
    p = root / data_room.ALLOWED["manifest"]
    m = yaml.safe_load(p.read_text(encoding="utf-8"))
    m["sources"][0]["notes"] = "see event 20261005_bengaluru"
    p.write_text(yaml.safe_dump(m), encoding="utf-8")
    with pytest.raises(data_room.Refused, match="held-out"):
        data_room.provenance_view(root)
    assert json.dumps(data_room.flood_reports_view(ROOT)).count(HELD) == 0
