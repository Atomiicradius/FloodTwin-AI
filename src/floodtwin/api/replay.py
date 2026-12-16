"""Read-only view of the real-rainfall replay report (``reports/tables/real_rain_replay.json``, D-014).

The report is class C (historical event) but is a plausibility check with hourly reanalysis rainfall, never
validation. A file that breaks these rules, or that mentions the held-out event, is refused (HTTP 502)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HELDOUT_EVENT_IDS = frozenset({"20261005_bengaluru"})  # P6: never served, whatever the file says
REQUIRED_EVENT_KEYS = (
    "event_id",
    "rainfall",
    "run",
    "reported_localities",
    "statement",
    "provenance",
)


class InvalidReplay(ValueError):
    """The replay report breaks a rule."""


def check(d: dict[str, Any]) -> list[str]:
    """Return the problems found in a replay report (empty if it is acceptable)."""
    problems: list[str] = []
    if d.get("exp_class") != "C_historical":
        problems.append("exp_class must be C_historical")
    if d.get("plausibility_check_only") is not True or d.get("validation") is not False:
        problems.append("report must declare plausibility_check_only=true and validation=false")
    if not d.get("caveats"):
        problems.append("caveats are required")
    events = d.get("events")
    if not isinstance(events, list) or not events:
        return [*problems, "events must be a non-empty list"]
    for e in events:
        missing = [k for k in REQUIRED_EVENT_KEYS if k not in e]
        if missing:
            problems.append(f"event {e.get('event_id')}: missing {missing}")
        if e.get("event_id") in HELDOUT_EVENT_IDS:
            problems.append(f"held-out event {e.get('event_id')} must never appear (P6)")
        if e.get("provenance", {}).get("rainfall_provenance") != "ESTIMATED":
            problems.append(f"event {e.get('event_id')}: rainfall provenance must be ESTIMATED")
        problems.extend(check_reported(e))
    return problems


def check_reported(e: dict[str, Any]) -> list[str]:
    """A reported rainfall figure must be DOCUMENTED, carry a source URL and be quoted, never estimated."""
    rep = e.get("rainfall", {}).get("reported")
    if rep is None:
        return []
    out = []
    if rep.get("provenance") != "DOCUMENTED":
        out.append(f"event {e.get('event_id')}: reported rainfall must have provenance DOCUMENTED")
    if not str(rep.get("source_url", "")).startswith("https://"):
        out.append(f"event {e.get('event_id')}: reported rainfall needs an https source_url")
    if not rep.get("headline", {}).get("as_quoted"):
        out.append(f"event {e.get('event_id')}: reported rainfall needs the quoted source text")
    return out


def replay_view(path: Path) -> dict[str, Any]:
    d = json.loads(path.read_text(encoding="utf-8"))
    problems = check(d)
    if problems:
        raise InvalidReplay(f"{path.name} failed validation: " + "; ".join(problems[:5]))
    assert isinstance(d, dict)
    return d
