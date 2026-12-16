"""Replay of real historical rainfall (hourly Open-Meteo reanalysis) through the existing SWMM runner.

What this is: the baseline (mapped-only) network, midpoint parameters and a fixed seed, forced with hourly
reanalysis rainfall for a historical event, run through the existing ``run_scenario`` as class ``C_historical``.
The result is compared only *qualitatively* with the reported flood localities.

What it is not: validation. Reanalysis is not a gauge; hourly totals smooth sub-hourly bursts, so simulated
flooding is likely underestimated. No skill score, no CSI, no calibration or tuning (P6, P11). The held-out
event is refused here and never fetched (P6).

Usage:  python -m floodtwin.replay.real_rain         # writes reports/tables/real_rain_replay.json
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from pyproj import Transformer

from floodtwin.common.hashing import sha256_file
from floodtwin.swmm.builder import load_network_gpkg
from floodtwin.swmm.contracts import ScenarioSpec, make_run_id
from floodtwin.swmm.params import load_parameter_ranges, midpoint_params
from floodtwin.swmm.rainfall import EventMeta, load_events_config, validate_rainfall_table
from floodtwin.swmm.runner import run_scenario

log = logging.getLogger(__name__)

CATCHMENT_ID = "domlur_a25_b13"
# Belt and braces: refused whatever configs/events.yaml says (P6).
HELDOUT_EVENT_IDS = frozenset({"20261005_bengaluru"})
# event_id -> manifest source id of its raw Open-Meteo response
SOURCES = {
    "20220905_bengaluru": "openmeteo_archive_20220905",
    "20250518_bengaluru": "openmeteo_archive_20250518",
}
SEED = 20261217
NEAR_M = 1000.0  # "in or near" a reported locality: reports are locality-level, not exact spots
STATION_ID = "openmeteo_reanalysis_12.97N_77.645E"
OUT_JSON = Path("reports/tables/real_rain_replay.json")
RESULTS_DIR = Path("results/real_rain_replay")

CAVEATS = [
    "Plausibility check, not validation: no skill score, no calibration, no tuning (P6, P11).",
    "Rainfall is hourly reanalysis (Open-Meteo, grid cell of about 10 km or coarser), not a gauge. Sub-hourly bursts are "
    "smoothed, so simulated flooding is likely underestimated.",
    "Reported localities are low-confidence news reports geocoded to a locality, not to the exact flooded spot.",
    "Baseline network (mapped drains only), midpoint parameters; node flooding volumes are SWMM outputs, not a flood map (P5).",
]


# Reported rainfall totals (provenance DOCUMENTED): figures quoted from IMD / KSNDMC by news reports, copied as
# published. Nothing here is estimated. An event with no reliable figure is simply absent from this dict.
# IMD's daily total is the 24 h ending 08:30 IST (03:00 UTC); we compare with the reanalysis over the same 24 h.
REPORTED_CUTOFF_UTC_HOUR = 3
REPORTED_RAINFALL: dict[str, dict[str, Any]] = {
    "20220905_bengaluru": {
        "headline": {
            "label": "IMD, Bengaluru City station",
            "mm": 131.0,
            "as_quoted": "Bengaluru City saw 131 mm of rain overnight, data by the India Meteorological Department said on Monday, September 5.",
            "cutoff_stated": False,
        },
        "others": [],
        "provenance": "DOCUMENTED",
        "source_url": "https://www.thenewsminute.com/article/bengaluru-flooded-again-after-rains-marathahalli-orr-under-water-167535",
        "source_name": "The News Minute, 5 Sep 2022 (quoting IMD)",
        "note": "The article says 'overnight' and does not state the accumulation window; compared here with the 24 h ending 08:30 IST (IMD's daily convention), which is an assumption.",
    },
    "20250518_bengaluru": {
        "headline": {
            "label": "IMD, Bengaluru City station",
            "mm": 105.5,
            "as_quoted": "According to the IMD, Bengaluru City recorded 105.5 mm of rainfall as of 8:30 am on Monday, with nearly 90 mm of rainfall in the intervening night between Sunday and Monday.",
            "cutoff_stated": True,
        },
        "others": [
            {
                "label": "IMD, HAL station (nearest to the catchment)",
                "mm": 78.3,
                "as_quoted": "The Kempegowda International Airport weather station recorded 44.2 mm rainfall while HAL station recorded 78.3 mm rain.",
            },
        ],
        "provenance": "DOCUMENTED",
        "source_url": "https://www.deccanherald.com/india/karnataka/bengaluru/flooding-in-many-parts-of-bengaluru-after-torrential-overnight-rain-3546886",
        "source_name": "Deccan Herald, 19 May 2025 (quoting IMD); city figure also in The News Minute, 19 May 2025",
        "note": "Another outlet (The News Minute) gives a different airport figure; the HAL figure agrees in both. Station readings are points; the reanalysis is a grid-cell average.",
    },
}


def reported_vs_reanalysis(
    event_id: str, raw: pd.DataFrame, rain_date: str
) -> dict[str, Any] | None:
    """Reported rainfall next to the reanalysis over the same 24 h (ending 08:30 IST). None if no figure exists."""
    rep = REPORTED_RAINFALL.get(event_id)
    if rep is None:
        return None
    cut = pd.Timestamp(rain_date, tz="UTC") + pd.Timedelta(hours=REPORTED_CUTOFF_UTC_HOUR)
    sel = raw[(raw["label_end_utc"] > cut - pd.Timedelta(hours=24)) & (raw["label_end_utc"] <= cut)]
    reanalysis = round(float(sel["precip_mm"].sum()), 1)

    def ratio(mm: float) -> float:
        return round(100.0 * reanalysis / mm, 0)

    out = {k: v for k, v in rep.items()}
    out["reanalysis_same_24h_mm"] = reanalysis
    out["reanalysis_window_utc"] = [(cut - pd.Timedelta(hours=24)).isoformat(), cut.isoformat()]
    out["headline"] = {
        **rep["headline"],
        "reanalysis_pct_of_reported": ratio(rep["headline"]["mm"]),
    }
    out["others"] = [{**o, "reanalysis_pct_of_reported": ratio(o["mm"])} for o in rep["others"]]
    return out


class HeldOutEventError(ValueError):
    """Raised for the held-out event: it must never be fetched, run or shown (P6)."""


def refuse_heldout(event_id: str, events: dict[str, EventMeta] | None = None) -> None:
    """Raise ``HeldOutEventError`` if ``event_id`` is held out, by id or by ``role`` in the events config."""
    if event_id in HELDOUT_EVENT_IDS:
        raise HeldOutEventError(f"{event_id} is the held-out event and is never replayed (P6)")
    ev = (events if events is not None else load_events_config()).get(event_id)
    if ev is not None and ev.role == "heldout":
        raise HeldOutEventError(
            f"{event_id} has role 'heldout' in events config and is never replayed (P6)"
        )


def read_openmeteo(path: Path) -> pd.DataFrame:
    """Raw Open-Meteo JSON -> columns ``label_end_utc`` (end of the hour) and ``precip_mm``."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    h = d["hourly"]
    if d.get("hourly_units", {}).get("precipitation") != "mm":
        raise ValueError(f"{path}: precipitation unit is not mm")
    t = pd.to_datetime(h["time"]).tz_localize("UTC")
    p = pd.to_numeric(pd.Series(h["precipitation"]), errors="raise")
    if p.isna().any():
        raise ValueError(f"{path}: missing hourly values; fill gaps explicitly, not silently")
    return pd.DataFrame({"label_end_utc": t, "precip_mm": p.to_numpy()})


def rainfall_table(
    event_id: str, raw: pd.DataFrame, start_utc: datetime, end_utc: datetime
) -> pd.DataFrame:
    """Build the §6.5 rainfall table for the event window plus 24 h before.

    Open-Meteo stamps each hourly total at the END of the hour; SWMM needs the interval START, so the stamp is
    shifted back by one hour. Rows whose interval lies inside [floor(start - 24 h), ceil(end)] are kept.
    """
    lo = pd.Timestamp(start_utc - timedelta(hours=24)).floor("h")
    hi = pd.Timestamp(end_utc).ceil("h")
    out = raw.copy()
    out["timestamp_utc"] = out["label_end_utc"] - pd.Timedelta(hours=1)
    out = out[(out["timestamp_utc"] >= lo) & (out["label_end_utc"] <= hi)]
    if out.empty:
        raise ValueError(f"{event_id}: no rainfall rows inside the window {lo} .. {hi}")
    return validate_rainfall_table(
        pd.DataFrame(
            {
                "event_id": event_id,
                "station_id": STATION_ID,
                "timestamp_utc": out["timestamp_utc"].to_numpy(),
                "rain_mm_per_interval": out["precip_mm"].to_numpy(),
                "interval_min": 60,
                "quality_flag": "reanalysis_hourly",
            }
        )
    )


def _rel(p: Path, root: Path) -> str:
    try:
        return str(p.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(p)


def _lonlat(xs: list[float], ys: list[float]) -> list[tuple[float, float]]:
    tr = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)
    return [tuple(map(float, tr.transform(x, y))) for x, y in zip(xs, ys, strict=True)]


def compare_with_reports(
    nodes: gpd.GeoDataFrame, summary: pd.DataFrame, reports: gpd.GeoDataFrame
) -> list[dict[str, Any]]:
    """Qualitative comparison: for each reported locality, how far is the nearest flooded node, and how many
    nodes (flooded or not) lie within ``NEAR_M``. No score is computed."""
    flooded_ids = set(summary.loc[summary["flood_volume_m3"] > 0, "node_id"])
    fl = nodes[nodes["node_id"].isin(flooded_ids)]
    rows: list[dict[str, Any]] = []
    for r in reports.itertuples():
        d_all = nodes.geometry.distance(r.geometry)
        d_fl = fl.geometry.distance(r.geometry) if len(fl) else pd.Series(dtype=float)
        lon, lat = _lonlat([r.geometry.x], [r.geometry.y])[0]
        rows.append(
            {
                "obs_id": r.obs_id,
                "locality": r.source,
                "source_url": r.source_url,
                "confidence": r.confidence,
                "published_utc": pd.Timestamp(r.timestamp_utc).isoformat(),
                "lon": round(lon, 5),
                "lat": round(lat, 5),
                "nodes_within_near_m": int((d_all <= NEAR_M).sum()),
                "flooded_nodes_within_near_m": int((d_fl <= NEAR_M).sum()) if len(fl) else 0,
                "flooded_fraction_within_near": (
                    round(float((d_fl <= NEAR_M).sum()) / max(1, int((d_all <= NEAR_M).sum())), 2)
                    if len(fl)
                    else 0.0
                ),
                "nearest_flooded_node_m": round(float(d_fl.min()), 0) if len(fl) else None,
                "flooding_in_or_near_report": bool(len(fl) and (d_fl <= NEAR_M).any()),
            }
        )
    return rows


def _statement(
    n_flooded: int,
    n_nodes: int,
    vol: float,
    comp: list[dict[str, Any]],
    reported: dict[str, Any] | None,
) -> str:
    if n_flooded == 0:
        core = "The model shows no node flooding for this rainfall."
    else:
        near = sum(1 for c in comp if c["flooding_in_or_near_report"])
        core = (
            f"The model floods {n_flooded} of {n_nodes} nodes ({vol:,.0f} m³ in total); flooded nodes lie within "
            f"{NEAR_M:,.0f} m of {near} of {len(comp)} reported locality point(s)."
        )
        if n_flooded / n_nodes >= 0.25:
            core += (
                " Because a large share of the network floods anyway, 'flooding near a report' is close to certain "
                "and does not discriminate: it says little about whether the model is right."
            )
    if reported is not None:
        h = reported["headline"]
        core += (
            f" The reanalysis captured about {h['reanalysis_pct_of_reported']:.0f} % of the reported rainfall "
            f"({reported['reanalysis_same_24h_mm']} mm vs {h['mm']} mm, {h['label']}, same 24 h)."
        )
    return (
        f"{core} Plausibility check only, not validation. The rainfall is coarse hourly reanalysis, so the real "
        "event was probably more intense than this forcing."
    )


def run_event(
    event_id: str,
    root: Path,
    network: Any,
    net_version: str,
    ranges: dict[str, Any],
    reports_all: gpd.GeoDataFrame,
    events: dict[str, EventMeta],
    *,
    results_dir: Path | None = None,
) -> dict[str, Any]:
    """Run one event and return its report block. Refuses the held-out event before reading anything."""
    refuse_heldout(event_id, events)
    if event_id not in SOURCES:
        raise ValueError(f"{event_id}: no registered rainfall source (known: {sorted(SOURCES)})")
    ev = events[event_id]
    raw_path = (
        root / "data" / "raw" / SOURCES[event_id] / f"openmeteo_precip_hourly_{event_id[:8]}.json"
    )
    raw = read_openmeteo(raw_path)
    rain = rainfall_table(event_id, raw, ev.start_utc, ev.end_utc)
    reported = reported_vs_reanalysis(event_id, raw, ev.end_utc.date().isoformat())

    params = midpoint_params(ranges)
    params["conduit_diameter_m"] = 0.85
    params["burial_depth_m"] = 2.0
    spec = ScenarioSpec(
        scenario_id=f"replay_{event_id}_baseline",
        exp_class="C_historical",
        catchment_id=CATCHMENT_ID,
        event_id=event_id,
        network_version=net_version,
        model_version="role_b_v1",
        params=params,
        modifications=[],
        seed=SEED,
    )
    out_dir = (results_dir or root / RESULTS_DIR) / event_id
    res = run_scenario(
        spec,
        out_dir,
        network=network,
        rainfall_df=rain,
        use_connectors=False,
        apply_evidence_status=True,
        run_id=make_run_id(spec, ev.start_utc),
    )
    summary = pd.read_parquet(res.node_summary_path)
    flooded = summary[summary["flood_volume_m3"] > 0].sort_values(
        "flood_volume_m3", ascending=False
    )
    nodes = network.nodes
    lonlat = dict(
        zip(
            nodes["node_id"],
            _lonlat(list(nodes.geometry.x), list(nodes.geometry.y)),
            strict=True,
        )
    )
    rep = reports_all[reports_all["event_id"] == event_id]
    comp = compare_with_reports(nodes, summary, rep)
    vol = float(summary["flood_volume_m3"].sum())
    prov = {
        "rainfall_source_id": SOURCES[event_id],
        "rainfall_file_sha256": sha256_file(raw_path),
        "rainfall_provenance": "ESTIMATED",
        "forcing_note": "hourly reanalysis (Open-Meteo), not a gauge; sub-hourly bursts smoothed",
        "timestamp_convention": "Open-Meteo stamps the hour END; shifted back 1 h to the SWMM interval start",
        "network_version": net_version,
        "seed": SEED,
        "parameters": "midpoint of configs/params/ranges.yaml, diameter 0.85 m, burial 2.0 m (no calibration)",
    }
    (out_dir / "replay_provenance.json").write_text(json.dumps(prov, indent=1), encoding="utf-8")
    hourly = [
        {"t_start_utc": t.isoformat(), "mm": float(m)}
        for t, m in zip(rain["timestamp_utc"], rain["rain_mm_per_interval"], strict=True)
    ]
    window_mm = float(rain["rain_mm_per_interval"].sum())
    return {
        "event_id": event_id,
        "event_window_utc": [ev.start_utc.isoformat(), ev.end_utc.isoformat()],
        "rainfall": {
            "interval_min": 60,
            "station": STATION_ID,
            "total_mm_in_window": round(window_mm, 1),
            "peak_hourly_mm": float(rain["rain_mm_per_interval"].max()),
            "hourly": hourly,
            "reported": reported,
        },
        "run": {
            "run_id": res.run_id,
            "status": res.status,
            "manifest": _rel(out_dir / "manifest.json", root),
            "continuity_errors_pct": res.continuity_errors,
            "total_flood_volume_m3": round(vol, 1),
            "flooded_node_count": int(len(flooded)),
            "n_nodes": int(len(summary)),
            "flooded_nodes": [
                {
                    "node_id": r.node_id,
                    "flood_volume_m3": round(float(r.flood_volume_m3), 1),
                    "max_depth_m": round(float(r.max_depth_m), 2),
                    "lon": round(lonlat[r.node_id][0], 5),
                    "lat": round(lonlat[r.node_id][1], 5),
                }
                for r in flooded.head(30).itertuples()
            ],
        },
        "reported_localities": comp,
        "flooded_fraction_catchment": round(len(flooded) / max(1, len(summary)), 2),
        "statement": _statement(int(len(flooded)), int(len(summary)), vol, comp, reported),
        "provenance": prov,
    }


def main(root: Path | None = None, events_to_run: list[str] | None = None) -> dict[str, Any]:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    root = Path(root) if root is not None else Path.cwd()
    events = load_events_config(root / "configs" / "events.yaml")
    ids = events_to_run or sorted(SOURCES)
    for e in ids:
        refuse_heldout(e, events)
    cat = root / "data" / "processed" / CATCHMENT_ID
    network = load_network_gpkg(cat / "network_v2.gpkg")
    net_version = str(
        json.loads((cat / "network_v2_validation.json").read_text(encoding="utf-8"))[
            "network_version"
        ]
    )
    reports_all = gpd.read_parquet(cat / "flood_observations.parquet")
    # The held-out event's reports are never used: only the requested events' rows are read below.
    reports_all = reports_all[~reports_all["event_id"].isin(HELDOUT_EVENT_IDS)]
    ranges = load_parameter_ranges(root / "configs" / "params" / "ranges.yaml")
    blocks = [run_event(e, root, network, net_version, ranges, reports_all, events) for e in ids]
    report = {
        "schema": "real_rain_replay/1",
        "exp_class": "C_historical",
        "catchment_id": CATCHMENT_ID,
        "network_version": net_version,
        "model_version": "role_b_v1",
        "seed": SEED,
        "plausibility_check_only": True,
        "validation": False,
        "near_distance_m": NEAR_M,
        "excluded_event_ids": sorted(HELDOUT_EVENT_IDS),
        "caveats": CAVEATS,
        "events": blocks,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    out = root / OUT_JSON
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    log.info("wrote %s", out)
    for b in blocks:
        log.info("%s: %s", b["event_id"], b["statement"])
    return report


if __name__ == "__main__":
    main()
