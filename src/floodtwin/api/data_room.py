"""Read-only views behind the Data room (``#/data``): small, tracked input files only.

Rules enforced here, not in the browser:

* only files on ``ALLOWED`` are ever read; each must exist, be at most ``MAX_BYTES`` and, when the checkout is
  a git repository, be tracked by git (otherwise the request is refused);
* the held-out event (``HELDOUT_EVENT_IDS``) is dropped from every table and a table that still mentions it is
  refused, whatever the source file says (P6);
* nothing is computed beyond reshaping; coordinates come from the existing gpkg reader (EPSG:4326).
"""

from __future__ import annotations

import csv
import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from floodtwin.api import gpkg, replay
from floodtwin.api.repo import NotFound

MAX_BYTES = 200_000
HELDOUT_EVENT_IDS = replay.HELDOUT_EVENT_IDS
HELDOUT_REFS = frozenset(e.split("_")[0] for e in HELDOUT_EVENT_IDS)

ALLOWED: dict[str, str] = {
    "replay": "reports/tables/real_rain_replay.json",
    "aws_list": "data/raw/ksndmc_aws_bengaluru_list/ksndmc_aws_bengaluru_list.csv",
    "stations": "data/processed/bengaluru/rain_stations.gpkg",
    "news": "data/curated/news_flood_reports.yaml",
    "observations": "data/processed/domlur_a25_b13/flood_observations.parquet",
    "manifest": "data/MANIFEST.yaml",
    "lock": "data/MANIFEST.lock.yaml",
}

TAG_REAL = "REAL INPUT"
TAG_DERIVED = "DERIVED"
TAG_SYNTHETIC = "SYNTHETIC RESULT"
TAGS = (TAG_REAL, TAG_DERIVED, TAG_SYNTHETIC)


class Refused(ValueError):
    """The file is not allowed to be served (too big, untracked, or not on the list)."""


def _git_tracked(root: Path, rel: str) -> bool | None:
    """True/False inside a git checkout, None if ``root`` is not one."""
    if not (root / ".git").exists():
        return None
    r = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--error-unmatch", "--", rel],
        capture_output=True,
        check=False,
    )
    return r.returncode == 0


def small_tracked(root: Path, key: str) -> Path:
    """Resolve an allowed file, refusing anything missing, over 200 KB or untracked."""
    rel = ALLOWED[key]
    p = root / rel
    if not p.is_file():
        raise NotFound(f"{rel} not found")
    if p.stat().st_size > MAX_BYTES:
        raise Refused(f"{rel} is {p.stat().st_size} bytes, over the {MAX_BYTES} byte limit")
    if _git_tracked(root, rel) is False:
        raise Refused(f"{rel} is not tracked by git")
    return p


def _scan_heldout(obj: Any) -> list[str]:
    """Held-out identifiers found anywhere in a JSON-like structure."""
    text = json.dumps(obj, default=str)
    return sorted({h for h in (*HELDOUT_EVENT_IDS, *HELDOUT_REFS) if h in text})


def _refuse_heldout(table: Any) -> None:
    found = _scan_heldout(table)
    if found:
        raise Refused(f"held-out event {found} must never be served (P6)")


# ---------------------------------------------------------------- manifest
def _manifest(root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    m = yaml.safe_load(small_tracked(root, "manifest").read_text(encoding="utf-8"))
    lock = yaml.safe_load(small_tracked(root, "lock").read_text(encoding="utf-8")) or {}
    return list(m["sources"]), lock


def provenance_view(root: Path) -> dict[str, Any]:
    """Every ``data/MANIFEST.yaml`` entry with its lock-file hash and retrieval date. Owner: Role A."""
    sources, lock = _manifest(root)
    rows = []
    for s in sources:
        lk = lock.get(s["id"], {}) or {}
        rows.append(
            {
                "id": s["id"],
                "title": s.get("title"),
                "publisher": s.get("publisher"),
                "kind": s.get("kind"),
                "licence": s.get("licence"),
                "dataset_page": s.get("dataset_page"),
                "filename": s.get("filename"),
                "crs": s.get("crs"),
                "provenance": s.get("provenance"),
                "notes": s.get("notes"),
                "sha256": lk.get("sha256"),
                "bytes": lk.get("bytes"),
                "retrieved_utc": lk.get("accessed_utc"),
                "producing_role": "Role A (geo / data acquisition)",
            }
        )
    _refuse_heldout(rows)
    return {"tag": TAG_REAL, "n_sources": len(rows), "sources": rows}


# ---------------------------------------------------------------- rainfall
def rainfall_view(root: Path) -> dict[str, Any]:
    """The replay events' hourly reanalysis series with the reported IMD figures and sources."""
    d = replay.replay_view(small_tracked(root, "replay"))
    sources, lock = _manifest(root)
    by_id = {s["id"]: s for s in sources}
    events = []
    for e in d["events"]:
        r = e["rainfall"]
        sid = e["provenance"]["rainfall_source_id"]
        src = by_id.get(sid, {})
        events.append(
            {
                "event_id": e["event_id"],
                "window_utc": e["event_window_utc"],
                "series": {
                    "interval_min": r["interval_min"],
                    "station": r["station"],
                    "total_mm_in_window": r["total_mm_in_window"],
                    "peak_hourly_mm": r["peak_hourly_mm"],
                    "hourly": r["hourly"],
                },
                "series_provenance": e["provenance"]["rainfall_provenance"],
                "forcing_note": e["provenance"]["forcing_note"],
                "reported": r.get("reported"),
                "source": {
                    "id": sid,
                    "title": src.get("title"),
                    "publisher": src.get("publisher"),
                    "licence": src.get("licence"),
                    "dataset_page": src.get("dataset_page"),
                    "sha256": (lock.get(sid) or {}).get("sha256"),
                    "retrieved_utc": (lock.get(sid) or {}).get("accessed_utc"),
                },
            }
        )
    out = {"tag": TAG_REAL, "events": events, "caveats": d["caveats"]}
    _refuse_heldout(out)
    return out


# ---------------------------------------------------------------- stations
def stations_view(root: Path) -> dict[str, Any]:
    """Tracked KSNDMC gauge list plus the located subset (points, EPSG:4326)."""
    aws_path = small_tracked(root, "aws_list")
    text = aws_path.read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    header_i = next(i for i, r in enumerate(rows) if r and r[0].strip().upper().startswith("SL"))
    tracked = [
        {
            "sl_no": r[0].strip(),
            "district": r[1].strip(),
            "taluk": r[2].strip(),
            "hobli": r[3].strip(),
            "location": r[4].strip(),
            "commissioned": r[5].strip(),
        }
        for r in rows[header_i + 1 :]
        if len(r) >= 6 and r[0].strip()
    ]
    feats, _ = gpkg.read_layer(small_tracked(root, "stations"), "rain_stations")
    located = [
        {
            "station_id": f["properties"]["station_id"],
            "name": f["properties"]["station_name"],
            "lon": f["geometry"]["coordinates"][0],
            "lat": f["geometry"]["coordinates"][1],
            "data_access": f["properties"]["data_access"],
        }
        for f in feats
    ]
    return {
        "tag": TAG_REAL,
        "tracked": tracked,
        "located": located,
        "note": "Gauge locations only. The 15-minute series are not openly available, so no gauge data drive any model here.",
    }


# ---------------------------------------------------------------- flood reports
def _is_heldout(ref: Any) -> bool:
    s = str(ref)
    return s in HELDOUT_EVENT_IDS or s.split("_")[0] in HELDOUT_REFS


def flood_reports_view(root: Path) -> dict[str, Any]:
    """Curated news reports and the located observations inside the catchment, held-out event removed."""
    news = yaml.safe_load(small_tracked(root, "news").read_text(encoding="utf-8"))
    reports = [
        {
            "event_ref": str(r["event_ref"]),
            "place": r.get("place"),
            "timestamp_ist": str(r.get("timestamp_ist")) if r.get("timestamp_ist") else None,
            "depth_m_reported": r.get("depth_m_reported"),
            "depth_note": r.get("depth_note"),
            "geocode_note": r.get("geocode_note"),
            "source_url": r.get("source_url"),
            "observation_type": r.get("observation_type"),
        }
        for r in news["reports"]
        if not _is_heldout(r.get("event_ref"))
    ]
    events = [
        {
            "event_ref": str(e["event_ref"]),
            "description": e.get("description"),
            "rainfall_notes": e.get("rainfall_notes"),
        }
        for e in news["events"]
        if not _is_heldout(e.get("event_ref"))
    ]
    obs = pd.read_parquet(small_tracked(root, "observations"))
    inside = [
        {
            "obs_id": str(o.obs_id),
            "event_id": str(o.event_id),
            "timestamp_utc": o.timestamp_utc.isoformat() if pd.notna(o.timestamp_utc) else None,
            "place": str(o.source),
            "confidence": str(o.confidence),
            "source_url": str(o.source_url),
            "quality_notes": str(o.quality_notes),
        }
        for o in obs.itertuples()
        if not _is_heldout(o.event_id)
    ]
    out = {
        "tag": TAG_REAL,
        "events": events,
        "reports": reports,
        "inside_catchment": inside,
        "note": "Locality-level press reports, low confidence. They are context, not measurements of flood depth or extent.",
    }
    _refuse_heldout(out)
    return out
