"""Rainfall event metadata and UTC 15-minute time-series pipeline for SWMM.

Implements ``context/data-and-contracts.md`` §6.5:
- ``rainfall_events`` table columns:
  ``event_id, station_id, timestamp_utc, rain_mm_per_interval, interval_min, quality_flag``
- ``configs/events.yaml`` metadata:
  ``event_id, start_utc, end_utc, role (calibration|heldout|synthetic), notes``

All timestamps are strictly UTC timezone-aware (ISO 8601).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

log = logging.getLogger(__name__)

RAINFALL_REQUIRED_COLS: tuple[str, ...] = (
    "event_id",
    "station_id",
    "timestamp_utc",
    "rain_mm_per_interval",
    "interval_min",
    "quality_flag",
)
VALID_EVENT_ROLES: frozenset[str] = frozenset({"calibration", "heldout", "synthetic"})
DEFAULT_EVENTS_PATH = Path("configs/events.yaml")


@dataclass(frozen=True)
class EventMeta:
    """Metadata for a single rainfall event from ``configs/events.yaml``."""

    event_id: str
    catchment_id: str
    exp_class: str
    role: str
    start_utc: datetime
    end_utc: datetime
    interval_min: int
    rainfall_available: bool
    total_rain_mm: float | None = None
    peak_intensity_mm_hr: float | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        if self.role not in VALID_EVENT_ROLES:
            raise ValueError(
                f"Event {self.event_id!r}: invalid role {self.role!r}; "
                f"expected one of {sorted(VALID_EVENT_ROLES)}"
            )
        if self.start_utc.tzinfo is None or self.end_utc.tzinfo is None:
            raise ValueError(f"Event {self.event_id!r}: timestamps must be UTC timezone-aware")
        if self.end_utc <= self.start_utc:
            raise ValueError(f"Event {self.event_id!r}: end_utc must be after start_utc")


def _parse_utc(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError(f"Naive datetime not allowed (must be UTC): {value!r}")
        return value.astimezone(timezone.utc)
    dt = pd.Timestamp(value)
    if dt.tzinfo is None:
        raise ValueError(f"Naive timestamp string not allowed (must include Z or +00:00): {value!r}")
    return dt.tz_convert("UTC").to_pydatetime()


def load_events_config(path: Path | None = None) -> dict[str, EventMeta]:
    """Load event metadata and calibration/heldout splits from ``configs/events.yaml``."""
    p = Path(path) if path is not None else DEFAULT_EVENTS_PATH
    if not p.exists():
        raise FileNotFoundError(f"Events config not found: {p}")
    with p.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh)
    events: dict[str, EventMeta] = {}
    for item in raw.get("events", []):
        ev = EventMeta(
            event_id=str(item["event_id"]),
            catchment_id=str(item["catchment_id"]),
            exp_class=str(item["exp_class"]),
            role=str(item["role"]),
            start_utc=_parse_utc(item["start_utc"]),
            end_utc=_parse_utc(item["end_utc"]),
            interval_min=int(item.get("interval_min", 15)),
            rainfall_available=bool(item.get("rainfall_available", item["role"] == "synthetic")),
            total_rain_mm=float(item["total_rain_mm"]) if item.get("total_rain_mm") is not None else None,
            peak_intensity_mm_hr=(
                float(item["peak_intensity_mm_hr"])
                if item.get("peak_intensity_mm_hr") is not None
                else None
            ),
            notes=str(item.get("notes", "")),
        )
        events[ev.event_id] = ev
    return events


def validate_rainfall_table(df: pd.DataFrame) -> pd.DataFrame:
    """Validate a rainfall DataFrame against contract §6.5 and return a clean UTC copy.

    Args:
        df: Rainfall table with required columns.

    Returns:
        Sorted DataFrame with UTC-aware ``timestamp_utc`` and float ``rain_mm_per_interval``.

    Raises:
        ValueError: If columns are missing, timestamps are naive, or rain values are negative.
    """
    missing = [c for c in RAINFALL_REQUIRED_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Rainfall table missing required columns: {missing}")
    out = df.copy()
    ts = pd.to_datetime(out["timestamp_utc"], errors="raise")
    if ts.dt.tz is None:
        raise ValueError("Rainfall timestamp_utc column must be timezone-aware (UTC)")
    out["timestamp_utc"] = ts.dt.tz_convert("UTC")
    out["rain_mm_per_interval"] = pd.to_numeric(out["rain_mm_per_interval"], errors="raise")
    if (out["rain_mm_per_interval"] < 0).any():
        raise ValueError("Rainfall depths (rain_mm_per_interval) must be non-negative")
    if out["rain_mm_per_interval"].isna().any():
        raise ValueError("Rainfall table contains NaN depths; handle missing gaps explicitly")
    out = out.sort_values(["station_id", "timestamp_utc"]).reset_index(drop=True)
    return out


def load_rainfall_file(path: Path, event_id: str | None = None) -> pd.DataFrame:
    """Load a rainfall table from Parquet or CSV and validate §6.5 schema."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Rainfall file not found: {p}")
    if p.suffix.lower() == ".parquet":
        df = pd.read_parquet(p)
    else:
        df = pd.read_csv(p)
    df = validate_rainfall_table(df)
    if event_id is not None:
        df = df[df["event_id"] == event_id].reset_index(drop=True)
        if df.empty:
            raise ValueError(f"No rainfall records found for event_id={event_id!r} in {p}")
    return df


def check_rainfall_completeness(
    df: pd.DataFrame,
    start_utc: datetime,
    end_utc: datetime,
    interval_min: int = 15,
) -> dict[str, Any]:
    """Audit rainfall completeness and gap count over ``[start_utc, end_utc)`` (UTC)."""
    df = validate_rainfall_table(df)
    expected_steps = int(round((end_utc - start_utc).total_seconds() / (interval_min * 60)))
    present_steps = int(df["timestamp_utc"].nunique())
    completeness = present_steps / max(expected_steps, 1)
    return {
        "expected_steps": expected_steps,
        "present_steps": present_steps,
        "completeness_ratio": round(min(completeness, 1.0), 4),
        "total_rain_mm": round(float(df["rain_mm_per_interval"].sum()), 3),
        "max_step_mm": round(float(df["rain_mm_per_interval"].max()), 3) if len(df) else 0.0,
    }


def make_synthetic_hyetograph(
    event_id: str,
    start_utc: datetime,
    end_utc: datetime,
    total_rain_mm: float,
    interval_min: int = 15,
    peak_position: float = 0.40,
    station_id: str = "SYN_G1",
) -> pd.DataFrame:
    """Create a deterministic synthetic design-storm hyetograph (Class A_unit / B_synthetic ONLY).

    Uses a smooth unimodal triangular-exponential storm profile normalized so the
    sum of ``rain_mm_per_interval`` equals ``total_rain_mm`` exactly. Never use this
    for Class C historical validation (P11).

    Args:
        event_id: Synthetic event identifier.
        start_utc: Storm start time (UTC timezone-aware).
        end_utc: Storm end time (UTC timezone-aware).
        total_rain_mm: Total rainfall depth over the storm (mm).
        interval_min: Time step in minutes (default 15).
        peak_position: Relative peak time in ``(0, 1)`` (default 0.40).
        station_id: Synthetic gauge identifier.

    Returns:
        Validated §6.5 rainfall DataFrame (UTC).
    """
    if start_utc.tzinfo is None or end_utc.tzinfo is None:
        raise ValueError("start_utc and end_utc must be UTC timezone-aware")
    if total_rain_mm < 0:
        raise ValueError("total_rain_mm must be non-negative")
    n_steps = int((end_utc - start_utc).total_seconds() // (interval_min * 60))
    if n_steps < 1:
        raise ValueError("Storm window shorter than one rainfall interval")

    t_rel = np.linspace(0.0, 1.0, n_steps, endpoint=False) + 0.5 / n_steps
    # Asymmetric exponential-peak storm profile (Chicago-like)
    sigma_left = max(peak_position * 0.45, 0.05)
    sigma_right = max((1.0 - peak_position) * 0.45, 0.05)
    weights = np.where(
        t_rel <= peak_position,
        np.exp(-((np.abs(peak_position - t_rel)) / sigma_left) ** 1.5),
        np.exp(-((np.abs(t_rel - peak_position)) / sigma_right) ** 1.5),
    )
    depths = weights / weights.sum() * float(total_rain_mm)

    timestamps = [start_utc + timedelta(minutes=i * interval_min) for i in range(n_steps)]
    df = pd.DataFrame(
        {
            "event_id": event_id,
            "station_id": station_id,
            "timestamp_utc": pd.to_datetime(timestamps, utc=True),
            "rain_mm_per_interval": depths,
            "interval_min": int(interval_min),
            "quality_flag": "SYNTHETIC_B",
        }
    )
    return validate_rainfall_table(df)


def format_swmm_timeseries(
    df: pd.DataFrame,
    series_name: str = "TS_RAIN",
    rainfall_scale: float = 1.0,
) -> tuple[str, int]:
    """Format a validated single-station rainfall DataFrame into SWMM ``[TIMESERIES]`` lines.

    Args:
        df: Validated rainfall DataFrame (UTC, ``rain_mm_per_interval`` in mm).
        series_name: SWMM time-series identifier.
        rainfall_scale: Dimensionless multiplier (from ``params['rainfall_scale']`` or modification).

    Returns:
        Tuple of ``(swmm_timeseries_text, interval_min)``.
    """
    if rainfall_scale < 0:
        raise ValueError(f"rainfall_scale must be >= 0, got {rainfall_scale}")
    clean = validate_rainfall_table(df)
    stations = clean["station_id"].unique()
    if len(stations) > 1:
        # Average across stations inside/near catchment if multiple are passed; caller can pre-select
        agg = (
            clean.groupby("timestamp_utc", as_index=False)
            .agg(rain_mm_per_interval=("rain_mm_per_interval", "mean"), interval_min=("interval_min", "first"))
        )
    else:
        agg = clean

    interval_min = int(agg["interval_min"].iloc[0])
    lines = [";;Name           Date       Time     Value (mm per interval, UTC)"]
    for row in agg.itertuples():
        ts: datetime = row.timestamp_utc.to_pydatetime().astimezone(timezone.utc)
        date_str = ts.strftime("%m/%d/%Y")
        time_str = ts.strftime("%H:%M")
        val = float(row.rain_mm_per_interval) * float(rainfall_scale)
        lines.append(f"{series_name:<16s} {date_str} {time_str}    {val:.4f}")
    return "\n".join(lines), interval_min
