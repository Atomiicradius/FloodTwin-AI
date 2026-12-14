"""Unit helpers. SI everywhere; rainfall depth in mm. Convert at the edges only."""

from __future__ import annotations

MM_PER_M = 1000.0
SECONDS_PER_HOUR = 3600.0
SECONDS_PER_MINUTE = 60.0


def mm_to_m(mm: float) -> float:
    """Millimetres to metres."""
    return mm / MM_PER_M


def m_to_mm(m: float) -> float:
    """Metres to millimetres."""
    return m * MM_PER_M


def mm_per_hr_to_m_per_s(rate_mm_hr: float) -> float:
    """Rainfall or infiltration rate, mm/h to m/s."""
    return rate_mm_hr / MM_PER_M / SECONDS_PER_HOUR


def mm_per_interval_to_mm_per_hr(depth_mm: float, interval_min: float) -> float:
    """Rainfall depth in one interval (mm) to an intensity (mm/h), per the 6.5 rainfall table."""
    if interval_min <= 0:
        raise ValueError(f"interval_min must be positive, got {interval_min}")
    return depth_mm * 60.0 / interval_min


def depth_to_volume_m3(depth_m: float, area_m2: float) -> float:
    """Water depth (m) over an area (m2) to volume (m3)."""
    return depth_m * area_m2
