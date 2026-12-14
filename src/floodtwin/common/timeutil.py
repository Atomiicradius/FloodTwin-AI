"""Time handling. Store UTC (ISO 8601); display IST (UTC+05:30) in the dashboard only."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


def ensure_utc(ts: datetime) -> datetime:
    """Return ``ts`` as a UTC-aware datetime. Naive timestamps are rejected, never guessed.

    Raises:
        ValueError: If ``ts`` has no timezone.
    """
    if ts.tzinfo is None:
        raise ValueError("naive timestamp: attach a timezone (store UTC) instead of guessing")
    return ts.astimezone(timezone.utc)


def parse_utc(text: str) -> datetime:
    """Parse an ISO 8601 string (``Z`` or an offset) into a UTC-aware datetime."""
    return ensure_utc(datetime.fromisoformat(text.replace("Z", "+00:00")))


def to_ist(ts: datetime) -> datetime:
    """Convert a UTC-aware datetime to IST for display."""
    return ensure_utc(ts).astimezone(IST)


def iso_utc(ts: datetime) -> str:
    """ISO 8601 string in UTC with a trailing ``Z``."""
    return ensure_utc(ts).strftime("%Y-%m-%dT%H:%M:%SZ")
