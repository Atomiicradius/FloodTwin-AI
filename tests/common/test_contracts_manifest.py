from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone

import pytest

from floodtwin.common import (
    Modification,
    ScenarioSpec,
    make_run_id,
    sha256_bytes,
    sha256_file,
    sha256_json,
    write_manifest,
)
from floodtwin.common.ids import is_run_id
from floodtwin.common.manifest import DirtyTreeError, get_git_info, require_clean_tree


def _spec(**kw):
    base = dict(
        scenario_id="s1",
        exp_class="A_unit",
        catchment_id="toy_catchment",
        event_id="20260101_toy",
        network_version="abc",
        model_version="v0",
        params={"conduit_manning_n": 0.013},
        modifications=[Modification("capacity_factor", "L5", 0.5)],
        seed=3,
    )
    base.update(kw)
    return ScenarioSpec(**base)


def test_scenario_roundtrip_and_validation():
    s = _spec()
    assert ScenarioSpec.from_dict(s.to_dict()) == s
    with pytest.raises(ValueError, match="exp_class"):
        _spec(exp_class="validation")
    with pytest.raises(ValueError):
        Modification("", "L1", 1.0)


def test_scenario_from_yaml(tmp_path):
    import yaml

    p = tmp_path / "s.yaml"
    p.write_text(yaml.safe_dump(_spec().to_dict()), encoding="utf-8")
    assert ScenarioSpec.from_yaml(p) == _spec()
    p.write_text("- not a mapping", encoding="utf-8")
    with pytest.raises(ValueError):
        ScenarioSpec.from_yaml(p)


def test_hashes_are_stable(tmp_path):
    assert sha256_json({"b": 1, "a": 2}) == sha256_json({"a": 2, "b": 1})
    f = tmp_path / "x.bin"
    f.write_bytes(b"abc")
    assert sha256_file(f) == sha256_bytes(b"abc")


def test_run_id_format_and_naive_rejected():
    ts = datetime(2026, 12, 11, 5, 15, 40, tzinfo=timezone.utc)
    rid = make_run_id(_spec(), ts)
    assert rid.startswith("20261211T051540Z_") and is_run_id(rid)
    assert make_run_id(_spec(), ts) == rid
    assert make_run_id(_spec(seed=4), ts) != rid
    with pytest.raises(ValueError):
        make_run_id(_spec(), datetime(2026, 1, 1))


def test_write_manifest_has_contract_keys(tmp_path):
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    out = write_manifest(
        tmp_path / "sub" / "manifest.json",
        run_id="r",
        spec=_spec(),
        config_hash="c",
        model_inp_hash="m",
        input_file_hashes={"net": "h"},
        continuity_errors={"runoff_pct": 0.1},
        start_utc=t0,
        end_utc=t0,
        runtime_s=1.23456,
        extra={"connector_mode": "off"},
    )
    m = json.loads(out.read_text(encoding="utf-8"))
    for key in (
        "run_id",
        "exp_class",
        "git_commit",
        "git_dirty",
        "config_hash",
        "network_version",
        "model_version",
        "param_set_hash",
        "input_file_hashes",
        "seed",
        "software_versions",
        "hardware",
        "start_time_utc",
        "end_time_utc",
        "runtime_s",
    ):
        assert key in m, key
    assert m["connector_mode"] == "off" and m["runtime_s"] == 1.2346 and m["seed"] == 3


def _git(cwd, *args):
    subprocess.check_call(["git", *args], cwd=cwd, stdout=subprocess.DEVNULL)


def test_git_info_and_clean_tree(tmp_path):
    assert get_git_info(tmp_path / "nope") == (None, None)
    with pytest.raises(DirtyTreeError, match="not a git"):
        require_clean_tree(tmp_path)
    _git(tmp_path, "init", "-q")
    (tmp_path / "f.txt").write_text("x")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    assert len(require_clean_tree(tmp_path)) == 40
    (tmp_path / "f.txt").write_text("y")
    with pytest.raises(DirtyTreeError, match="uncommitted"):
        require_clean_tree(tmp_path)
