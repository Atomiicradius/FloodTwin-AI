"""Run registry: a SQLite *index* over run manifests (team-plan: simulation orchestration + run registry).

The manifests on disk (``manifest.json``, data-and-contracts.md "Reproducibility and run manifests")
stay the source of truth. The database is a rebuildable index: delete it and run
``make registry`` to recreate it. Each row stores the queried columns, the complete manifest JSON,
the manifest's SHA-256 (to detect edits after indexing) and the list of output files next to it.

CLI::

    python -m floodtwin.common.registry index [--root results] [--db results/registry.sqlite]
    python -m floodtwin.common.registry list [--exp-class B_synthetic]
    python -m floodtwin.common.registry check
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from floodtwin.common.hashing import sha256_file
from floodtwin.common.ids import is_run_id
from floodtwin.common.paths import get_paths
from floodtwin.common.timeutil import parse_utc
from floodtwin.common.vocab import EXP_CLASS_VALUES

SCHEMA_VERSION = 2  # v2: model_inp_hash and the two continuity-error columns
HEX_LEN_MIN = 8  # config_hash may be a 16-char short hash or a full SHA-256

REQUIRED_MANIFEST_KEYS = (
    "run_id",
    "exp_class",
    "seed",
    "config_hash",
    "git_commit",
    "start_time_utc",
    "end_time_utc",
    "runtime_s",
)

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    run_id          TEXT PRIMARY KEY,
    scenario_id     TEXT,
    exp_class       TEXT NOT NULL,
    catchment_id    TEXT,
    event_id        TEXT,
    seed            INTEGER NOT NULL,
    config_hash     TEXT NOT NULL,
    git_commit      TEXT,
    git_dirty       INTEGER,
    network_version TEXT,
    model_version   TEXT,
    param_set_hash  TEXT,
    start_time_utc  TEXT NOT NULL,
    end_time_utc    TEXT NOT NULL,
    runtime_s       REAL NOT NULL,
    model_inp_hash  TEXT,
    continuity_runoff_pct  REAL,
    continuity_routing_pct REAL,
    manifest_path   TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    manifest_json   TEXT NOT NULL,
    indexed_at_utc  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_exp_class ON runs (exp_class);
CREATE INDEX IF NOT EXISTS runs_catchment ON runs (catchment_id, event_id);
CREATE TABLE IF NOT EXISTS outputs (
    run_id     TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    rel_path   TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256     TEXT NOT NULL,
    PRIMARY KEY (run_id, rel_path)
);
"""

_COLUMNS = (
    "run_id",
    "scenario_id",
    "exp_class",
    "catchment_id",
    "event_id",
    "seed",
    "config_hash",
    "git_commit",
    "git_dirty",
    "network_version",
    "model_version",
    "param_set_hash",
    "start_time_utc",
    "end_time_utc",
    "runtime_s",
    "model_inp_hash",
    "continuity_runoff_pct",
    "continuity_routing_pct",
)

# columns added after schema v1: existing databases are migrated in place by ``connect``
_V2_COLUMNS = (
    ("model_inp_hash", "TEXT"),
    ("continuity_runoff_pct", "REAL"),
    ("continuity_routing_pct", "REAL"),
)


class RegistryError(RuntimeError):
    """Registry-level failure (bad database, unreadable manifest)."""


def _is_hex(text: object, min_len: int = HEX_LEN_MIN) -> bool:
    return (
        isinstance(text, str)
        and len(text) >= min_len
        and all(c in "0123456789abcdef" for c in text.lower())
    )


def validate_manifest(m: dict[str, Any]) -> list[str]:
    """Return the problems that stop ``m`` from being indexed (empty list = valid).

    Checks the keys the registry needs, the ``exp_class`` vocabulary, the run id format, an integer
    seed, hex hashes, timezone-aware UTC timestamps in the right order, and a non-negative runtime.
    """
    problems = [f"missing key {k!r}" for k in REQUIRED_MANIFEST_KEYS if k not in m]
    if problems:
        return problems
    if m["exp_class"] not in EXP_CLASS_VALUES:
        problems.append(f"exp_class {m['exp_class']!r} not in {sorted(EXP_CLASS_VALUES)}")
    if not is_run_id(str(m["run_id"])):
        problems.append(f"run_id {m['run_id']!r} is not YYYYMMDDTHHMMSSZ_<hash>")
    if isinstance(m["seed"], bool) or not isinstance(m["seed"], int) or m["seed"] < 0:
        problems.append(f"seed must be a non-negative integer, got {m['seed']!r}")
    if not _is_hex(m["config_hash"]):
        problems.append(f"config_hash {m['config_hash']!r} is not a hex digest")
    commit = m["git_commit"]
    if commit is not None and not _is_hex(commit, 7):
        problems.append(f"git_commit {commit!r} is not a hex SHA (or null)")
    times: list[datetime] = []
    for key in ("start_time_utc", "end_time_utc"):
        try:
            times.append(parse_utc(str(m[key])))
        except ValueError as exc:
            problems.append(f"{key}: {exc}")
    if len(times) == 2 and times[1] < times[0]:
        problems.append("end_time_utc is before start_time_utc")
    rt = m["runtime_s"]
    if isinstance(rt, bool) or not isinstance(rt, (int, float)) or rt < 0:
        problems.append(f"runtime_s must be a non-negative number, got {rt!r}")
    inp = m.get("model_inp_hash")
    if inp is not None and not _is_hex(inp):
        problems.append(f"model_inp_hash {inp!r} is not a hex digest")
    ce = m.get("continuity_errors")
    if ce is not None:
        if not isinstance(ce, dict):
            problems.append("continuity_errors must be an object")
        else:
            for k, v in ce.items():
                if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                    problems.append(f"continuity_errors[{k!r}] must be a number or null, got {v!r}")
    return problems


def connect(db_path: Path | str) -> sqlite3.Connection:
    """Open (creating if needed) the registry database and ensure the schema exists."""
    path = Path(db_path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(_DDL)
    have = {r["name"] for r in con.execute("PRAGMA table_info(runs)")}
    for name, typ in _V2_COLUMNS:
        if name not in have:
            con.execute(
                f"ALTER TABLE runs ADD COLUMN {name} {typ}"
            )  # old rows stay NULL until re-indexed
    con.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    con.commit()
    return con


def connect_readonly(db_path: Path | str) -> sqlite3.Connection:
    """Open an existing registry database read-only (never creates or alters it).

    Raises:
        RegistryError: If the file does not exist.
    """
    path = Path(db_path)
    if not path.is_file():
        raise RegistryError(f"{path}: registry database not found (run `make registry`)")
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    have = {r["name"] for r in con.execute("PRAGMA table_info(runs)")}
    if not {name for name, _ in _V2_COLUMNS} <= have:
        con.close()
        raise RegistryError(
            f"{path}: registry schema is older than v{SCHEMA_VERSION} (run `make registry`)"
        )
    return con


def _output_files(manifest_path: Path) -> Iterator[Path]:
    for p in sorted(manifest_path.parent.rglob("*")):
        if p.is_file() and p != manifest_path:
            yield p


def index_manifest(con: sqlite3.Connection, manifest_path: Path | str) -> str:
    """Index one ``manifest.json`` (and the files beside it); return its ``run_id``.

    Re-indexing the same run replaces its row, so the call is idempotent.

    Raises:
        RegistryError: If the file is not JSON or the manifest fails ``validate_manifest``.
    """
    path = Path(manifest_path).resolve()
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RegistryError(f"{path}: cannot read manifest ({exc})") from exc
    if not isinstance(manifest, dict):
        raise RegistryError(f"{path}: manifest must be a JSON object")
    problems = validate_manifest(manifest)
    if problems:
        raise RegistryError(f"{path}: invalid manifest: " + "; ".join(problems))
    root = get_paths().root
    try:
        stored_path = path.relative_to(root).as_posix()
    except ValueError:
        stored_path = path.as_posix()
    row = {c: manifest.get(c) for c in _COLUMNS}
    ce = manifest.get("continuity_errors") or {}
    row["continuity_runoff_pct"] = ce.get("runoff_pct")
    row["continuity_routing_pct"] = ce.get("flow_routing_pct")
    if row["git_dirty"] is not None:
        row["git_dirty"] = int(bool(row["git_dirty"]))
    run_id = str(manifest["run_id"])
    with con:
        con.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
        con.execute(
            f"INSERT INTO runs ({', '.join(_COLUMNS)}, manifest_path, manifest_sha256, "
            f"manifest_json, indexed_at_utc) VALUES ({', '.join('?' * len(_COLUMNS))}, ?, ?, ?, ?)",
            (
                *row.values(),
                stored_path,
                sha256_file(path),
                json.dumps(manifest, sort_keys=True),
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            ),
        )
        for f in _output_files(path):
            rel = f.relative_to(path.parent).as_posix()
            con.execute(
                "INSERT INTO outputs (run_id, name, rel_path, size_bytes, sha256) VALUES (?,?,?,?,?)",
                (run_id, f.name, rel, f.stat().st_size, sha256_file(f)),
            )
    return run_id


def index_directory(con: sqlite3.Connection, root: Path | str) -> tuple[list[str], dict[str, str]]:
    """Index every ``manifest.json`` under ``root``.

    Returns:
        ``(indexed run ids, {manifest path: reason})`` for manifests that were skipped. Skipping is
        reported, never silent.
    """
    done: list[str] = []
    skipped: dict[str, str] = {}
    for mp in sorted(Path(root).rglob("manifest.json")):
        try:
            done.append(index_manifest(con, mp))
        except RegistryError as exc:
            skipped[mp.as_posix()] = str(exc)
    return done, skipped


def list_runs(
    con: sqlite3.Connection,
    *,
    exp_class: str | None = None,
    catchment_id: str | None = None,
    event_id: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Rows of the ``runs`` table (without the full manifest), newest first."""
    where: list[str] = []
    args: list[Any] = []
    for col, val in (
        ("exp_class", exp_class),
        ("catchment_id", catchment_id),
        ("event_id", event_id),
    ):
        if val is not None:
            where.append(f"{col} = ?")
            args.append(val)
    sql = f"SELECT {', '.join(_COLUMNS)}, manifest_path FROM runs"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY start_time_utc DESC, run_id"
    if limit is not None:
        sql += " LIMIT ?"
        args.append(limit)
    return [dict(r) for r in con.execute(sql, args)]


def find_runs_by_manifest_field(con: sqlite3.Connection, key: str, value: str) -> list[str]:
    """Run ids whose manifest has top-level ``key`` equal to ``value`` (string compare)."""
    if not key.replace("_", "").isalnum():
        raise ValueError(f"invalid manifest key {key!r}")
    rows = con.execute(
        "SELECT run_id FROM runs WHERE json_extract(manifest_json, ?) = ? ORDER BY start_time_utc, run_id",
        (f"$.{key}", value),
    )
    return [r[0] for r in rows]


def get_run(con: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    """One run with its full ``manifest`` and its ``outputs``, or ``None`` if unknown."""
    r = con.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if r is None:
        return None
    out = {c: r[c] for c in (*_COLUMNS, "manifest_path", "manifest_sha256", "indexed_at_utc")}
    out["manifest"] = json.loads(r["manifest_json"])
    out["outputs"] = [
        dict(o)
        for o in con.execute(
            "SELECT name, rel_path, size_bytes, sha256 FROM outputs WHERE run_id = ? ORDER BY rel_path",
            (run_id,),
        )
    ]
    return out


def validate_registry(con: sqlite3.Connection, root: Path | None = None) -> list[str]:
    """Check the index against its own rules and against the files on disk.

    Reports rows with an invalid manifest, an ``exp_class`` outside the vocabulary, a manifest that
    changed or vanished since indexing (SHA-256 mismatch), and outputs that changed or vanished.
    """
    base = get_paths().root if root is None else Path(root)
    problems: list[str] = []
    for r in con.execute(
        "SELECT run_id, exp_class, manifest_path, manifest_sha256, manifest_json FROM runs"
    ):
        rid = r["run_id"]
        for p in validate_manifest(json.loads(r["manifest_json"])):
            problems.append(f"{rid}: {p}")
        if r["exp_class"] not in EXP_CLASS_VALUES:
            problems.append(f"{rid}: exp_class {r['exp_class']!r} not in vocabulary")
        mp = Path(r["manifest_path"])
        mp = mp if mp.is_absolute() else base / mp
        if not mp.is_file():
            problems.append(f"{rid}: manifest file missing ({r['manifest_path']})")
            continue
        if sha256_file(mp) != r["manifest_sha256"]:
            problems.append(
                f"{rid}: manifest changed since it was indexed (re-run `make registry`)"
            )
        for o in con.execute("SELECT rel_path, sha256 FROM outputs WHERE run_id = ?", (rid,)):
            f = mp.parent / o["rel_path"]
            if not f.is_file():
                problems.append(f"{rid}: output missing ({o['rel_path']})")
            elif sha256_file(f) != o["sha256"]:
                problems.append(f"{rid}: output changed since indexed ({o['rel_path']})")
    return problems


def _fmt(rows: Iterable[dict[str, Any]]) -> str:
    lines = [
        f"{'run_id':<30} {'exp_class':<13} {'seed':>10}  {'event_id':<26} {'runtime_s':>9} git"
    ]
    for r in rows:
        git = (r["git_commit"] or "-")[:8] + ("*" if r["git_dirty"] else "")
        lines.append(
            f"{r['run_id']:<30} {r['exp_class']:<13} {r['seed']:>10}  {str(r['event_id']):<26} {r['runtime_s']:>9.2f} {git}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point; returns the process exit code."""
    ap = argparse.ArgumentParser(prog="floodtwin.common.registry", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("index", "list", "check"):
        sp = sub.add_parser(name)
        sp.add_argument("--db", type=Path, default=None)
        if name == "index":
            sp.add_argument("--root", type=Path, default=None)
        if name == "list":
            sp.add_argument("--exp-class", default=None)
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    paths = get_paths()
    with closing(connect(args.db or paths.registry_db)) as con:
        if args.cmd == "index":
            done, skipped = index_directory(con, args.root or paths.results)
            print(f"indexed {len(done)} run(s); skipped {len(skipped)}")
            for mp, why in skipped.items():
                print(f"  skipped {mp}: {why}")
            return 0
        if args.cmd == "list":
            print(_fmt(list_runs(con, exp_class=args.exp_class)))
            return 0
        problems = validate_registry(con)
        print("registry ok" if not problems else "\n".join(problems))
        return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
