"""Class A unit tests: imagery labels, evidence v1 rule with imagery (hand-built fixtures)."""

import numpy as np
import pandas as pd
import pytest

from floodtwin.evidence.imagery import LABEL_VALUE, load_labels, values_for_ids
from floodtwin.evidence.scoring import assign_status
from floodtwin.geo.config import evidence_config


def _labels(tmp_path, rows):
    p = tmp_path / "lab.csv"
    pd.DataFrame(rows, columns=["set", "link_id", "label"]).to_csv(p, index=False)
    return load_labels(p)


def test_label_mapping_and_unknown_label_rejected(tmp_path):
    lab = _labels(tmp_path, [("s", "A", "VISIBLE"), ("s", "B", "CONTRADICTED"), ("s", "C", "UNCLEAR")])
    assert lab["imagery_evidence"].iloc[0] == 1.0 and lab["imagery_evidence"].iloc[1] == 0.0
    assert np.isnan(lab["imagery_evidence"].iloc[2])
    with pytest.raises(ValueError):
        _labels(tmp_path, [("s", "A", "MAYBE")])
    assert set(LABEL_VALUE) == {"VISIBLE", "CONTRADICTED", "UNCLEAR"}


def test_values_follow_splits_both_ways(tmp_path):
    lab = _labels(tmp_path, [("s", "P1_0", "VISIBLE"), ("s", "S2_0.a", "CONTRADICTED"), ("s", "S2_0.b", "UNCLEAR"),
                             ("s", "S3_0.a", "VISIBLE"), ("s", "S3_0.b", "CONTRADICTED")])
    v = values_for_ids(["P1_0", "P1_0.1", "S2_0", "S3_0", "X9_0"], lab)
    assert v[0] == 1.0 and v[1] == 1.0          # child of a reviewed pre-split id
    assert v[2] == 0.0                          # parent: only known child value
    assert np.isnan(v[3]) and np.isnan(v[4])    # conflicting children; not reviewed


def _row(h, ti, img):
    return {"link_id": f"{h}{ti}{img}", "hierarchy": h, "terrain_alignment": ti, "terminal_plausibility": ti,
            "connectivity_consistency": ti, "imagery_evidence": img, "historical_count": 0}


def test_imagery_changes_status_as_an_independent_source():
    cfg = evidence_config()
    t = pd.DataFrame([_row("secondary", 0.5, 1.0),      # terrain inconclusive + visible -> SUPPORTED
                      _row("secondary", 0.9, 0.0),      # terrain agrees, imagery contradicts -> DISPUTED
                      _row("tertiary", np.nan, 1.0),    # tertiary + visible -> SUPPORTED (official+imagery)
                      _row("secondary", 0.5, np.nan)])  # nothing else -> UNVERIFIED
    st = list(assign_status(t, cfg)["evidence_status"])
    assert st == ["SUPPORTED", "DISPUTED", "SUPPORTED", "UNVERIFIED"]
    notes = assign_status(t, cfg)["evidence_notes"].iloc[1]
    assert "not proof of absence" in notes and "probability" not in notes


def test_use_imagery_switch_restores_terrain_only_rule():
    cfg = evidence_config()
    cfg["status_rule"]["use_imagery"] = False
    t = pd.DataFrame([_row("secondary", 0.5, 1.0), _row("secondary", 0.9, 0.0)])
    assert list(assign_status(t, cfg)["evidence_status"]) == ["UNVERIFIED", "SUPPORTED"]


def test_window_centres_short_and_long():
    from shapely.geometry import LineString

    from floodtwin.evidence.imagery import window_centres
    assert len(window_centres(LineString([(0, 0), (100, 0)]))) == 1
    pts = window_centres(LineString([(0, 0), (400, 0)]))
    assert [p.x for p in pts] == [100.0, 200.0, 300.0]


def test_fetch_window_and_panel_use_service_then_cache(tmp_path, monkeypatch):
    """The imagery service is replaced by a stub (no network): checks request handling,
    metadata parsing, caching and the red overlay."""
    import io

    from PIL import Image
    from shapely.geometry import LineString

    from floodtwin.evidence import imagery

    calls = {"n": 0}

    class Resp:
        def __init__(self, content=b"", js=None):
            self.content, self._js = content, js

        def raise_for_status(self):
            pass

        def json(self):
            return self._js

    def fake_get(url, **kw):
        calls["n"] += 1
        if url == imagery.EXPORT:
            b = io.BytesIO()
            Image.new("RGB", (kw["params"]["size"].count(",") and 60, 60), (10, 20, 30)).save(b, "PNG")
            return Resp(b.getvalue())
        return Resp(js={"results": [{"attributes": {"DATE (YYYYMMDD)": "20260108", "RESOLUTION (M)": "0.5",
                                                     "ACCURACY (M)": "8.47", "DESCRIPTION": "WV02"}}]})

    monkeypatch.setattr(imagery.requests, "get", fake_get)
    img, meta = imagery.fetch_window(1000.0, 2000.0, 50, 60, 32643, tmp_path)
    assert meta["date"] == "20260108" and meta["sensor"] == "WV02" and img.size == (60, 60)
    n_after_first = calls["n"]
    imagery.fetch_window(1000.0, 2000.0, 50, 60, 32643, tmp_path)  # second call: from cache
    assert calls["n"] == n_after_first
    panel, metas = imagery.panel_for_link(LineString([(950, 2000), (1050, 2000)]), 50, 60, 32643, tmp_path)
    assert panel.size == (60 * 2 + 4, 60) and len(metas) == 1
    over = panel.crop((64, 0, 124, 60))
    assert (255, 0, 0) in [over.getpixel((x, 30)) for x in range(60)]  # mapped line drawn in red
