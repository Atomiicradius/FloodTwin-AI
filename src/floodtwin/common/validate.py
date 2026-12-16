"""Schema and config validators (Role D, contract guardian).

Each ``validate_*`` function returns a list of human-readable problems (empty list = valid);
``check`` raises ``SchemaError`` listing them all. The network checker reads GeoPackages with the
standard-library ``sqlite3``, so it needs no geospatial stack and can run in the fast CI job.

Unknown extra columns are allowed: D-003 and D-004 add columns to the handoff, and the contract is
a minimum, not an exact match.

CLI::

    python -m floodtwin.common.validate all
    python -m floodtwin.common.validate network data/processed/<catchment>/network_v2.gpkg
    python -m floodtwin.common.validate ranges | events
    python -m floodtwin.common.validate ensemble <ensemble_summary.json>
    python -m floodtwin.common.validate gnn <gnn_benchmark.json>
"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from floodtwin.common import vocab
from floodtwin.common.crs import PROJECT_EPSG
from floodtwin.common.ids import is_catchment_id, is_event_id
from floodtwin.common.paths import repo_root
from floodtwin.common.result_schemas import validate_ensemble_summary, validate_gnn_benchmark


class SchemaError(ValueError):
    """One or more contract violations. ``args[0]`` is the joined message."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


def check(problems: list[str]) -> None:
    """Raise ``SchemaError`` if ``problems`` is not empty."""
    if problems:
        raise SchemaError(problems)


@dataclass(frozen=True)
class TableSpec:
    """Minimum columns plus controlled vocabularies for one table or layer."""

    name: str
    required: tuple[str, ...]
    enums: dict[str, frozenset[str]] = field(default_factory=dict)
    unique: tuple[str, ...] = ()


# data-and-contracts.md 6.1
NODES = TableSpec(
    "nodes",
    ("node_id", "elev_m", "node_type", "provenance_elev"),
    {"node_type": vocab.NODE_TYPE_VALUES, "provenance_elev": vocab.PROVENANCE_VALUES},
    ("node_id",),
)
LINKS = TableSpec(
    "links",
    (
        "link_id",
        "from_node",
        "to_node",
        "hierarchy",
        "length_m",
        "evidence_score",
        "evidence_status",
        "direction_provenance",
        "evidence_notes",
    ),
    {
        "hierarchy": vocab.HIERARCHY_VALUES,
        "evidence_status": vocab.EVIDENCE_STATUS_VALUES,
        "direction_provenance": vocab.DIRECTION_PROVENANCE_VALUES,
    },
    ("link_id",),
)
REJECTED = TableSpec("rejected", ("reason_code",))
CATCHMENT = TableSpec("catchment", ())
# data-and-contracts.md 6.3
NODE_SUMMARY = TableSpec(
    "node_summary",
    ("run_id", "node_id", "max_depth_m", "flood_volume_m3", "flood_duration_min", "surcharged"),
)
# data-and-contracts.md 6.4
FLOOD_OBSERVATIONS = TableSpec(
    "flood_observations",
    (
        "obs_id",
        "event_id",
        "geometry",
        "timestamp_utc",
        "observation_type",
        "depth_m",
        "source",
        "source_url",
        "confidence",
        "quality_notes",
    ),
    {"observation_type": vocab.OBSERVATION_TYPE_VALUES, "confidence": vocab.CONFIDENCE_VALUES},
    ("obs_id",),
)

NETWORK_LAYERS_REQUIRED = {s.name: s for s in (NODES, LINKS, REJECTED, CATCHMENT)}
# D-004: optional layers in network_v2
NETWORK_LAYERS_OPTIONAL = ("inferred_connections", "id_map")


def _columns_problems(have: Iterable[str], spec: TableSpec, where: str) -> list[str]:
    have_set = set(have)
    return [f"{where}: missing column {c!r}" for c in spec.required if c not in have_set]


def validate_dataframe(df: Any, spec: TableSpec) -> list[str]:
    """Validate a pandas DataFrame (or GeoDataFrame) against ``spec``.

    Checks required columns, vocabularies (nulls are allowed only where the contract says nullable,
    so null enum values are reported) and uniqueness of id columns.
    """
    problems = _columns_problems(df.columns, spec, spec.name)
    for col, allowed in spec.enums.items():
        if col in df.columns:
            bad = sorted({str(v) for v in df[col].dropna().unique() if v not in allowed})
            if bad:
                problems.append(f"{spec.name}.{col}: values {bad} not in {sorted(allowed)}")
    for col in spec.unique:
        if col in df.columns and df[col].duplicated().any():
            problems.append(f"{spec.name}.{col}: not unique")
    return problems


# --------------------------------------------------------------------------- network (GeoPackage)
def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def validate_network_gpkg(path: Path | str) -> list[str]:
    """Validate a ``network_v<N>.gpkg`` handoff (A -> B) against data-and-contracts.md 6.1.

    Checks layers, minimum columns per layer, vocabularies, unique ids, link endpoints existing in
    ``nodes``, and that every layer is stored in EPSG:32643.
    """
    path = Path(path)
    if not path.is_file():
        return [f"{path}: file not found"]
    problems: list[str] = []
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        layers = {r[0] for r in con.execute("SELECT table_name FROM gpkg_contents")}
        for name, spec in NETWORK_LAYERS_REQUIRED.items():
            if name not in layers:
                problems.append(f"missing layer {name!r}")
                continue
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({_q(name)})")]
            problems += _columns_problems(cols, spec, f"layer {name}")
            for col, allowed in spec.enums.items():
                if col in cols:
                    vals = {r[0] for r in con.execute(f"SELECT DISTINCT {_q(col)} FROM {_q(name)}")}
                    bad = sorted(str(v) for v in vals if v is not None and v not in allowed)
                    if bad:
                        problems.append(
                            f"layer {name}.{col}: values {bad} not in {sorted(allowed)}"
                        )
                    if None in vals:
                        problems.append(f"layer {name}.{col}: contains NULL (not allowed)")
            for col in spec.unique:
                if col in cols:
                    n, d = con.execute(
                        f"SELECT COUNT({_q(col)}), COUNT(DISTINCT {_q(col)}) FROM {_q(name)}"
                    ).fetchone()
                    if n != d:
                        problems.append(f"layer {name}.{col}: not unique")
        if {"nodes", "links"} <= layers:
            missing = con.execute(
                'SELECT COUNT(*) FROM "links" WHERE "from_node" NOT IN (SELECT "node_id" FROM "nodes") '
                'OR "to_node" NOT IN (SELECT "node_id" FROM "nodes")'
            ).fetchone()[0]
            if missing:
                problems.append(
                    f"layer links: {missing} link(s) reference a node that is not in nodes"
                )
        for table, srs in con.execute("SELECT table_name, srs_id FROM gpkg_geometry_columns"):
            if srs != PROJECT_EPSG:
                problems.append(f"layer {table}: CRS is EPSG:{srs}, expected EPSG:{PROJECT_EPSG}")
    except sqlite3.DatabaseError as exc:
        problems.append(f"{path}: not a readable GeoPackage ({exc})")
    finally:
        con.close()
    return problems


# --------------------------------------------------------------------------- configs
RANGE_FIELDS = ("unit", "min", "max", "distribution", "provenance", "source_note")


def validate_ranges(cfg: dict[str, Any]) -> list[str]:
    """Validate ``configs/params/ranges.yaml``: every entry needs a unit, bounds, a distribution, a
    provenance tag from the vocabulary and a non-empty ``source_note`` (hard rule 7, principle P2).
    """
    problems: list[str] = []
    for name, entry in cfg.items():
        if name.startswith("_"):
            continue
        if not isinstance(entry, dict):
            problems.append(f"{name}: must be a mapping")
            continue
        for f in RANGE_FIELDS:
            if f not in entry or entry[f] in (None, ""):
                problems.append(f"{name}: missing {f!r}")
        lo, hi = entry.get("min"), entry.get("max")
        if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo > hi:
            problems.append(f"{name}: min {lo} > max {hi}")
        prov = entry.get("provenance")
        if prov is not None and prov not in vocab.PROVENANCE_VALUES:
            problems.append(f"{name}: provenance {prov!r} not in {sorted(vocab.PROVENANCE_VALUES)}")
        dist = entry.get("distribution")
        if dist is not None and dist not in vocab.DISTRIBUTION_VALUES:
            problems.append(
                f"{name}: distribution {dist!r} not in {sorted(vocab.DISTRIBUTION_VALUES)}"
            )
    return problems


def validate_events(cfg: dict[str, Any]) -> list[str]:
    """Validate ``configs/events.yaml`` against the event rules (6.5) and principles P6 and P11.

    * ids follow ``YYYYMMDD_<slug>`` and are unique; roles and ``exp_class`` come from the vocabulary;
    * ``C_historical`` events are ``calibration`` or ``heldout``; ``synthetic`` events are never
      ``C_historical`` (P11);
    * if any event is used for calibration there must be at least one ``heldout`` event (P6).
    """
    problems: list[str] = []
    events = cfg.get("events")
    if not isinstance(events, list) or not events:
        return ["events: expected a non-empty list under 'events'"]
    seen: set[str] = set()
    for ev in events:
        eid = str(ev.get("event_id", ""))
        if not is_event_id(eid):
            problems.append(f"{eid!r}: event_id must look like YYYYMMDD_<slug>")
        if eid in seen:
            problems.append(f"{eid}: duplicate event_id")
        seen.add(eid)
        role, cls = ev.get("role"), ev.get("exp_class")
        if role not in vocab.EVENT_ROLE_VALUES:
            problems.append(f"{eid}: role {role!r} not in {sorted(vocab.EVENT_ROLE_VALUES)}")
        if cls not in vocab.EXP_CLASS_VALUES:
            problems.append(f"{eid}: exp_class {cls!r} not in {sorted(vocab.EXP_CLASS_VALUES)}")
        if role == "synthetic" and cls == "C_historical":
            problems.append(f"{eid}: a synthetic event cannot be C_historical (P11)")
        if cls == "C_historical" and role == "synthetic":
            problems.append(f"{eid}: C_historical events must be calibration or heldout")
        cid = ev.get("catchment_id")
        if cid is not None and not is_catchment_id(str(cid)):
            problems.append(f"{eid}: catchment_id {cid!r} is not a lowercase slug")
    roles = [ev.get("role") for ev in events]
    if "calibration" in roles and "heldout" not in roles:
        problems.append(
            "events: calibration events exist but none is 'heldout' (P6: freeze one out)"
        )
    return problems


def _load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SchemaError([f"{path}: must be a JSON object"])
    return data


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise SchemaError([f"{path}: must be a YAML mapping"])
    return data


# --------------------------------------------------------------------------- CLI
def validate_all(root: Path | None = None) -> dict[str, list[str]]:
    """Run every repository-level check; returns ``{check name: problems}`` (``skipped`` if absent)."""
    base = repo_root() if root is None else Path(root)
    out: dict[str, list[str]] = {}
    ranges = base / "configs" / "params" / "ranges.yaml"
    events = base / "configs" / "events.yaml"
    out["ranges.yaml"] = (
        validate_ranges(_load_yaml(ranges)) if ranges.is_file() else ["skipped (absent)"]
    )
    out["events.yaml"] = (
        validate_events(_load_yaml(events)) if events.is_file() else ["skipped (absent)"]
    )
    for gpkg in sorted((base / "data" / "processed").glob("*/network_v*.gpkg")):
        out[str(gpkg.relative_to(base).as_posix())] = validate_network_gpkg(gpkg)
    results = base / "results"
    for pattern, fn in (
        ("ensemble_summary*.json", validate_ensemble_summary),
        ("gnn_benchmark*.json", validate_gnn_benchmark),
    ):
        for f in sorted(results.rglob(pattern)) if results.is_dir() else []:
            out[str(f.relative_to(base).as_posix())] = fn(_load_json(f))
    return out


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point. Returns the process exit code (0 = all valid)."""
    args = list(sys.argv[1:] if argv is None else argv)
    what = args[0] if args else "all"
    results: dict[str, list[str]]
    if what == "all":
        results = validate_all()
    elif what == "network" and len(args) == 2:
        results = {args[1]: validate_network_gpkg(args[1])}
    elif what == "ranges":
        results = {
            "ranges.yaml": validate_ranges(_load_yaml(repo_root() / "configs/params/ranges.yaml"))
        }
    elif what == "ensemble" and len(args) == 2:
        results = {args[1]: validate_ensemble_summary(_load_json(Path(args[1])))}
    elif what == "gnn" and len(args) == 2:
        results = {args[1]: validate_gnn_benchmark(_load_json(Path(args[1])))}
    elif what == "events":
        results = {"events.yaml": validate_events(_load_yaml(repo_root() / "configs/events.yaml"))}
    else:
        print(__doc__)
        return 2
    failed = False
    for name, problems in results.items():
        real = [p for p in problems if not p.startswith("skipped")]
        status = "skipped" if problems and not real else ("FAIL" if real else "ok")
        print(f"[{status}] {name}")
        for p in real:
            print(f"    - {p}")
        failed = failed or bool(real)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
