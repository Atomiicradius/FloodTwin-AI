from __future__ import annotations

import sqlite3

import pytest
from toy_network import LINKS as TOY_LINKS
from toy_network import NODES as TOY_NODES
from toy_network import write_toy_network

from floodtwin.common.paths import get_paths, repo_root
from floodtwin.common.validate import (
    LINKS,
    SchemaError,
    check,
    main,
    validate_dataframe,
    validate_events,
    validate_network_gpkg,
    validate_ranges,
)


def test_repo_paths_come_from_config():
    p = get_paths()
    assert p.root == repo_root() and p.data_processed == p.root / "data" / "processed"
    assert p.catchment_dir("x") == p.data_processed / "x"
    with pytest.raises(FileNotFoundError):
        repo_root(p.root.anchor)


def test_toy_network_has_at_most_10_nodes_and_validates(tmp_path):
    assert len(TOY_NODES) <= 10 and len(TOY_LINKS) == len(TOY_NODES) - 1
    assert validate_network_gpkg(write_toy_network(tmp_path / "network_v1.gpkg")) == []


def test_network_errors_reported(tmp_path):
    assert "file not found" in validate_network_gpkg(tmp_path / "none.gpkg")[0]
    bad = write_toy_network(tmp_path / "bad.gpkg", epsg=4326)
    con = sqlite3.connect(bad)
    con.execute("UPDATE links SET evidence_status='LIKELY' WHERE link_id='L1'")
    con.execute("UPDATE links SET to_node='NX' WHERE link_id='L2'")
    con.execute("UPDATE nodes SET node_id='N1' WHERE node_id='N2'")
    con.commit()
    con.close()
    text = " | ".join(validate_network_gpkg(bad))
    assert "LIKELY" in text and "reference a node" in text
    assert "not unique" in text and "EPSG:4326" in text


def test_missing_layer_and_column(tmp_path):
    p = write_toy_network(tmp_path / "n.gpkg")
    con = sqlite3.connect(p)
    con.execute("DELETE FROM gpkg_contents WHERE table_name='rejected'")
    con.execute("ALTER TABLE links RENAME COLUMN length_m TO len")
    con.commit()
    con.close()
    text = " | ".join(validate_network_gpkg(p))
    assert "missing layer 'rejected'" in text and "missing column 'length_m'" in text
    junk = tmp_path / "junk.gpkg"
    junk.write_bytes(b"not sqlite")
    assert "not a readable" in validate_network_gpkg(junk)[0]


def test_ranges_rules():
    good = {
        "_meta": {},
        "x": dict(
            unit="m", min=1, max=2, distribution="uniform", provenance="ASSUMED", source_note="why"
        ),
    }
    assert validate_ranges(good) == []
    bad = {"x": dict(unit="m", min=3, max=2, distribution="weird", provenance="GUESSED")}
    text = " | ".join(validate_ranges(bad))
    assert (
        "min 3 > max 2" in text and "GUESSED" in text and "weird" in text and "source_note" in text
    )
    assert validate_ranges({"y": 5}) == ["y: must be a mapping"]


def _ev(eid, role, cls, **kw):
    return dict(event_id=eid, role=role, exp_class=cls, **kw)


def test_events_rules():
    ok = {
        "events": [
            _ev("20260101_a", "synthetic", "B_synthetic"),
            _ev("20220905_b", "calibration", "C_historical"),
            _ev("20261005_c", "heldout", "C_historical"),
        ]
    }
    assert validate_events(ok) == []
    no_held = {"events": [_ev("20220905_b", "calibration", "C_historical")]}
    assert any("heldout" in p for p in validate_events(no_held))
    bad = {
        "events": [
            _ev("bad", "synthetic", "C_historical", catchment_id="Big"),
            _ev("bad", "oops", "B_synthetic"),
        ]
    }
    text = " | ".join(validate_events(bad))
    assert "YYYYMMDD" in text and "duplicate" in text and "P11" in text and "oops" in text
    assert "slug" in text
    assert validate_events({}) != []


def test_dataframe_validator():
    pd = pytest.importorskip("pandas")
    df = pd.DataFrame({"link_id": ["a", "a"], "hierarchy": ["primary", "weird"]})
    text = " | ".join(validate_dataframe(df, LINKS))
    assert "missing column 'from_node'" in text and "weird" in text and "not unique" in text


def test_check_raises_with_all_problems():
    check([])
    with pytest.raises(SchemaError) as ei:
        check(["a", "b"])
    assert ei.value.problems == ["a", "b"]


def test_cli(tmp_path, capsys):
    net = write_toy_network(tmp_path / "network_v1.gpkg")
    assert main(["network", str(net)]) == 0
    assert main(["all"]) == 0
    assert main(["ranges"]) == 0 and main(["events"]) == 0
    assert main(["bogus"]) == 2
    out = capsys.readouterr().out
    assert "[ok]" in out
