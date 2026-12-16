"""Read-only view of the precomputed scenario library (``reports/tables/scenario_library.json``, class B).

A file that breaks the schema rules is refused (HTTP 502) rather than shown."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from floodtwin.common import scenario_library_schema as schema


class InvalidLibrary(ValueError):
    """The scenario library breaks a rule."""


def load(path: Path) -> dict[str, Any]:
    d = json.loads(path.read_text(encoding="utf-8"))
    problems = schema.check(d)
    if problems:
        raise InvalidLibrary(f"{path.name} failed validation: " + "; ".join(problems[:5]))
    return d


def _head(d: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "schema",
        "catchment_id",
        "network_version",
        "model_version",
        "seed",
        "base_event_id",
        "base_depth_mm",
        "parameters_note",
        "axes",
        "actions",
        "baseline_id",
    )
    return {k: d[k] for k in keys}


def list_view(d: dict[str, Any]) -> dict[str, Any]:
    """Library header plus one summary row per scenario (no per-node volumes)."""
    rows = [{k: v for k, v in s.items() if k != "node_flood_volume_m3"} for s in d["scenarios"]]
    return {**_head(d), "scenarios": rows}


def one_view(d: dict[str, Any], scenario_id: str) -> dict[str, Any] | None:
    for s in d["scenarios"]:
        if s["scenario_id"] == scenario_id:
            return {**_head(d), "scenario": s}
    return None
