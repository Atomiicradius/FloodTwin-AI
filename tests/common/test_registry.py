from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from floodtwin.common import Modification, ScenarioSpec, make_run_id, write_manifest
from floodtwin.common.registry import (
    RegistryError,
    connect,
    find_runs_by_manifest_field,
    get_run,
    index_directory,
    index_manifest,
    list_runs,
    main,
    validate_manifest,
    validate_registry,
)

T0 = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)


def _make_run(root, seed=1, exp_class="B_synthetic", event="20260101_toy"):
    spec = ScenarioSpec(
        scenario_id=f"s{seed}",
        exp_class=exp_class,
        catchment_id="toy_catchment",
        event_id=event,
        network_version="abc123",
        model_version="v0",
        params={"conduit_manning_n": 0.013},
        modifications=[Modification("capacity_factor", "L5", 0.5)],
        seed=seed,
    )
    rid = make_run_id(spec, T0 + timedelta(minutes=seed))
    d = root / rid
    d.mkdir(parents=True)
    (d / "node_summary.csv").write_text("node_id,flood_volume_m3\nN1,2.0\n", encoding="utf-8")
    write_manifest(
        d / "manifest.json",
        run_id=rid,
        spec=spec,
        config_hash="0123456789abcdef",
        model_inp_hash="f" * 64,
        input_file_hashes={"net": "a" * 64},
        continuity_errors={"runoff_pct": 0.0},
        start_utc=T0,
        end_utc=T0 + timedelta(seconds=3),
        runtime_s=3.0,
    )
    return rid, d


def test_index_and_query(tmp_path):
    rid, d = _make_run(tmp_path / "res", seed=1)
    rid2, _ = _make_run(tmp_path / "res", seed=2, exp_class="A_unit")
    con = connect(tmp_path / "reg.sqlite")
    done, skipped = index_directory(con, tmp_path / "res")
    assert sorted(done) == sorted([rid, rid2]) and skipped == {}
    assert [r["run_id"] for r in list_runs(con, exp_class="A_unit")] == [rid2]
    assert len(list_runs(con, catchment_id="toy_catchment", limit=1)) == 1
    run = get_run(con, rid)
    assert run["seed"] == 1 and run["config_hash"] == "0123456789abcdef"
    assert run["manifest"]["param_set_hash"] and run["git_commit"] is not None
    assert [o["name"] for o in run["outputs"]] == ["node_summary.csv"]
    assert get_run(con, "nope") is None
    assert validate_registry(con, tmp_path) == []


def test_reindex_is_idempotent(tmp_path):
    rid, d = _make_run(tmp_path / "res")
    con = connect(tmp_path / "reg.sqlite")
    index_manifest(con, d / "manifest.json")
    index_manifest(con, d / "manifest.json")
    assert len(list_runs(con)) == 1
    assert con.execute("SELECT COUNT(*) FROM outputs").fetchone()[0] == 1


def test_invalid_manifests_are_skipped_and_reported(tmp_path):
    _make_run(tmp_path / "res")
    bad = tmp_path / "res" / "bad"
    bad.mkdir()
    (bad / "manifest.json").write_text(json.dumps({"run_id": "x", "exp_class": "validation"}))
    notjson = tmp_path / "res" / "junk"
    notjson.mkdir()
    (notjson / "manifest.json").write_text("{nope")
    con = connect(tmp_path / "reg.sqlite")
    done, skipped = index_directory(con, tmp_path / "res")
    assert len(done) == 1 and len(skipped) == 2
    assert any("missing key" in v for v in skipped.values())
    assert any("cannot read" in v for v in skipped.values())
    with pytest.raises(RegistryError):
        index_manifest(con, bad / "manifest.json")


def test_validate_manifest_rules():
    good = json.loads(
        json.dumps(
            dict(
                run_id="20261211T051540Z_604660",
                exp_class="C_historical",
                seed=5,
                config_hash="63e5bdc66f8df5fc",
                git_commit=None,
                start_time_utc="2026-12-11T05:15:40+00:00",
                end_time_utc="2026-12-11T05:16:00Z",
                runtime_s=20,
            )
        )
    )
    assert validate_manifest(good) == []
    bad = dict(
        good,
        exp_class="validation",
        seed=-1,
        config_hash="zz",
        runtime_s=-1,
        run_id="run1",
        git_commit="xyz",
        start_time_utc="2026-12-11T05:15:40",
        end_time_utc="2026-12-11T05:00:00Z",
    )
    text = " | ".join(validate_manifest(bad))
    for frag in ("exp_class", "seed", "config_hash", "runtime_s", "run_id", "git_commit", "naive"):
        assert frag in text, frag
    swapped = dict(good, end_time_utc="2026-12-11T05:00:00Z")
    assert "before" in " | ".join(validate_manifest(swapped))
    assert validate_manifest({}) != []
    assert validate_manifest(dict(good, seed=True)) != []


def test_validate_registry_detects_edits_and_deletions(tmp_path):
    rid, d = _make_run(tmp_path / "res")
    con = connect(tmp_path / "reg.sqlite")
    index_manifest(con, d / "manifest.json")
    (d / "node_summary.csv").write_text("changed", encoding="utf-8")
    assert any("output changed" in p for p in validate_registry(con, tmp_path))
    (d / "node_summary.csv").unlink()
    assert any("output missing" in p for p in validate_registry(con, tmp_path))
    m = json.loads((d / "manifest.json").read_text())
    m["seed"] = 99
    (d / "manifest.json").write_text(json.dumps(m))
    assert any("manifest changed" in p for p in validate_registry(con, tmp_path))
    (d / "manifest.json").unlink()
    assert any("manifest file missing" in p for p in validate_registry(con, tmp_path))


def test_cli_roundtrip(tmp_path, capsys):
    _make_run(tmp_path / "res", seed=3)
    db = str(tmp_path / "r.sqlite")
    assert main(["index", "--root", str(tmp_path / "res"), "--db", db]) == 0
    assert main(["list", "--db", db, "--exp-class", "B_synthetic"]) == 0
    assert main(["check", "--db", db]) == 0
    out = capsys.readouterr().out
    assert "indexed 1 run(s)" in out and "B_synthetic" in out and "registry ok" in out


def test_find_runs_by_manifest_field(tmp_path):
    rid, d = _make_run(tmp_path / "res", seed=1)
    m = json.loads((d / "manifest.json").read_text())
    m["connector_mode"] = "mapped_only"
    (d / "manifest.json").write_text(json.dumps(m))
    con = connect(tmp_path / "reg.sqlite")
    index_manifest(con, d / "manifest.json")
    assert find_runs_by_manifest_field(con, "connector_mode", "mapped_only") == [rid]
    assert find_runs_by_manifest_field(con, "connector_mode", "other") == []
    with pytest.raises(ValueError):
        find_runs_by_manifest_field(con, "a'; drop", "x")
