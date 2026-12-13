"""Shared contract dataclasses, vocabulary validators, hashing, and run manifests.

Matches ``context/data-and-contracts.md`` §6.2, §7.5, and §7.6 exactly.
Once Role D lands ``floodtwin.common``, these definitions can be re-exported
from ``floodtwin.common`` with zero downstream API changes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import platform
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import yaml

log = logging.getLogger(__name__)

# Vocabulary enums enforced by context/data-and-contracts.md §7.5
PROVENANCE_VALUES: frozenset[str] = frozenset(
    {"MEASURED", "DOCUMENTED", "ESTIMATED", "ASSUMED", "INFERRED"}
)
EVIDENCE_STATUS_VALUES: frozenset[str] = frozenset(
    {"VERIFIED", "SUPPORTED", "DISPUTED", "UNVERIFIED"}
)
EXP_CLASS_VALUES: frozenset[str] = frozenset(
    {"A_unit", "B_synthetic", "C_historical"}
)
IDENTIFIABILITY_VALUES: frozenset[str] = frozenset(
    {"STRONGLY_CONSTRAINED", "WEAKLY_CONSTRAINED", "NON_IDENTIFIABLE"}
)

DEFAULT_CONFIG_PATH = Path("configs/swmm.yaml")


@dataclass(frozen=True)
class Modification:
    """Single-factor modification applied prior to SWMM ``.inp`` generation.

    Attributes:
        kind: Factor type (e.g., ``capacity_factor``, ``blockage``,
            ``rainfall_scale``, ``roughness``, ``infiltration``,
            ``imperviousness``, ``connection``).
        target: ``link_id``, ``node_id``, ``conn_id``, ``"disputed"``, or ``"global"``.
        value: Numeric multiplier/value (SI units) or boolean for ``connection``.
        note: Optional human-readable justification.
    """

    kind: str
    target: str
    value: float | bool
    note: str = ""

    def __post_init__(self) -> None:
        if not self.kind or not isinstance(self.kind, str):
            raise ValueError(f"Modification.kind must be a non-empty string, got {self.kind!r}")
        if not self.target or not isinstance(self.target, str):
            raise ValueError(f"Modification.target must be a non-empty string, got {self.target!r}")


@dataclass(frozen=True)
class ScenarioSpec:
    """Full specification for a single deterministic SWMM simulation run.

    Matches ``context/data-and-contracts.md`` §6.2.

    Attributes:
        scenario_id: Unique identifier for the scenario.
        exp_class: Experiment class (``A_unit`` | ``B_synthetic`` | ``C_historical``).
        catchment_id: Lowercase catchment slug (e.g., ``domlur_a25_b13``).
        event_id: Event identifier matching ``configs/events.yaml``.
        network_version: Content hash of the input network GeoPackage.
        model_version: Git tag or hash of the SWMM model builder.
        params: Fully sampled hydraulic/hydrologic parameter values (SI units).
        modifications: Ordered list of single-factor modifications.
        seed: Explicit integer RNG seed for reproducibility.
    """

    scenario_id: str
    exp_class: str
    catchment_id: str
    event_id: str
    network_version: str
    model_version: str
    params: dict[str, float]
    modifications: list[Modification] = field(default_factory=list)
    seed: int = 0

    def __post_init__(self) -> None:
        if self.exp_class not in EXP_CLASS_VALUES:
            raise ValueError(
                f"Invalid exp_class {self.exp_class!r}; must be one of {sorted(EXP_CLASS_VALUES)}"
            )
        if not self.scenario_id:
            raise ValueError("scenario_id must be non-empty")

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON/YAML-compatible dictionary."""
        return {
            "scenario_id": self.scenario_id,
            "exp_class": self.exp_class,
            "catchment_id": self.catchment_id,
            "event_id": self.event_id,
            "network_version": self.network_version,
            "model_version": self.model_version,
            "params": dict(self.params),
            "modifications": [asdict(m) for m in self.modifications],
            "seed": int(self.seed),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScenarioSpec:
        """Deserialize from a dictionary (e.g., loaded from YAML/JSON)."""
        mods = [
            Modification(
                kind=str(m["kind"]),
                target=str(m["target"]),
                value=m["value"],
                note=str(m.get("note", "")),
            )
            for m in data.get("modifications", [])
        ]
        params = {str(k): float(v) for k, v in data.get("params", {}).items()}
        return cls(
            scenario_id=str(data["scenario_id"]),
            exp_class=str(data["exp_class"]),
            catchment_id=str(data["catchment_id"]),
            event_id=str(data["event_id"]),
            network_version=str(data["network_version"]),
            model_version=str(data["model_version"]),
            params=params,
            modifications=mods,
            seed=int(data.get("seed", 0)),
        )

    @classmethod
    def from_yaml(cls, path: Path) -> ScenarioSpec:
        """Load a ``ScenarioSpec`` from a YAML file."""
        with Path(path).open("r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        if not isinstance(raw, dict):
            raise ValueError(f"Scenario YAML at {path} must be a mapping")
        return cls.from_dict(raw)


@dataclass(frozen=True)
class RunResult:
    """Outputs and diagnostics from a single SWMM scenario execution.

    Matches ``context/data-and-contracts.md`` §6.2.

    Attributes:
        run_id: Unique run identifier (UTC timestamp + short content hash).
        status: ``"ok"`` | ``"continuity_warning"`` | ``"failed"``.
        runtime_s: Wall-clock runtime in seconds.
        continuity_errors: Dict with ``runoff_pct`` and ``flow_routing_pct``.
        node_summary_path: Path to ``node_summary.parquet``.
        node_timeseries_path: Optional path to ``node_timeseries.parquet``.
        inundation_path: Optional path to ``inundation.tif``.
        manifest_path: Path to ``manifest.json``.
        inp_path: Path to the generated SWMM ``.inp`` file.
        rpt_path: Path to the SWMM ``.rpt`` report file.
        model_hash: SHA-256 hash of the generated ``.inp`` content.
    """

    run_id: str
    status: str
    runtime_s: float
    continuity_errors: dict[str, float | None]
    node_summary_path: Path
    node_timeseries_path: Path | None
    inundation_path: Path | None
    manifest_path: Path
    inp_path: Path
    rpt_path: Path
    model_hash: str


def make_rng(seed: int) -> np.random.Generator:
    """Create an explicit, isolated NumPy RNG (never uses global RNG)."""
    return np.random.default_rng(int(seed))


def sha256_bytes(data: bytes) -> str:
    """Return full hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Return full hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    """Return deterministic SHA-256 digest of a JSON-serializable object."""
    payload = json.dumps(obj, sort_keys=True, default=str).encode("utf-8")
    return sha256_bytes(payload)


def make_run_id(spec: ScenarioSpec, timestamp_utc: datetime | None = None) -> str:
    """Generate a traceable run_id: ``YYYYMMDDTHHMMSSZ_<8-char-hash>``."""
    ts = timestamp_utc or datetime.now(timezone.utc)
    short = sha256_json(spec.to_dict())[:8]
    return f"{ts.strftime('%Y%m%dT%H%M%SZ')}_{short}"


def load_swmm_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load Role B's YAML configuration from ``configs/swmm.yaml``."""
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"SWMM config not found at {path}. Pass config_path explicitly or run from repo root."
        )
    with path.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    if not isinstance(cfg, dict):
        raise ValueError(f"Config at {path} must be a YAML mapping")
    return cfg


def get_git_info(repo_dir: Path | None = None) -> tuple[str | None, bool | None]:
    """Return ``(git_commit_sha, git_dirty)`` or ``(None, None)`` if outside git."""
    cwd = str(repo_dir) if repo_dir is not None else None
    try:
        commit = (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=cwd, stderr=subprocess.DEVNULL
            )
            .decode("utf-8")
            .strip()
        )
        status = (
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=cwd, stderr=subprocess.DEVNULL
            )
            .decode("utf-8")
            .strip()
        )
        return commit, bool(status)
    except (subprocess.SubprocessError, OSError):
        return None, None


def get_software_versions() -> dict[str, str | None]:
    """Collect versions of key scientific packages for the run manifest."""
    versions: dict[str, str | None] = {"python": platform.python_version()}
    for mod_name in ("pyswmm", "swmm.toolkit", "geopandas", "rasterio", "numpy", "scipy", "pandas"):
        try:
            mod = __import__(mod_name, fromlist=["__version__"])
            versions[mod_name] = getattr(mod, "__version__", "unknown")
        except ImportError:
            versions[mod_name] = None
    return versions


def write_manifest(
    out_path: Path,
    *,
    run_id: str,
    spec: ScenarioSpec,
    config_hash: str,
    model_inp_hash: str,
    input_file_hashes: dict[str, str],
    continuity_errors: dict[str, float | None],
    start_utc: datetime,
    end_utc: datetime,
    runtime_s: float,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Write a contract-compliant ``manifest.json`` (§7.6).

    Args:
        out_path: Destination file path for ``manifest.json``.
        run_id: Run identifier.
        spec: ``ScenarioSpec`` executed.
        config_hash: SHA-256 of the config dict used.
        model_inp_hash: SHA-256 of the generated SWMM ``.inp`` file.
        input_file_hashes: Mapping of input file labels to SHA-256 hashes.
        continuity_errors: Dict of SWMM runoff and flow-routing continuity errors (%).
        start_utc: Run start timestamp (UTC timezone-aware).
        end_utc: Run end timestamp (UTC timezone-aware).
        runtime_s: Wall-clock runtime (s).
        extra: Optional additional metadata (e.g., ``connector_mode``, surface assumptions).

    Returns:
        Path to the written manifest file.
    """
    git_commit, git_dirty = get_git_info()
    manifest: dict[str, Any] = {
        "run_id": run_id,
        "scenario_id": spec.scenario_id,
        "exp_class": spec.exp_class,
        "catchment_id": spec.catchment_id,
        "event_id": spec.event_id,
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "config_hash": config_hash,
        "network_version": spec.network_version,
        "model_version": spec.model_version,
        "model_inp_hash": model_inp_hash,
        "param_set_hash": sha256_json(spec.params),
        "params": dict(spec.params),
        "modifications": [asdict(m) for m in spec.modifications],
        "input_file_hashes": dict(input_file_hashes),
        "seed": int(spec.seed),
        "continuity_errors": dict(continuity_errors),
        "software_versions": get_software_versions(),
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "start_time_utc": start_utc.astimezone(timezone.utc).isoformat(),
        "end_time_utc": end_utc.astimezone(timezone.utc).isoformat(),
        "runtime_s": round(float(runtime_s), 4),
    }
    if extra:
        manifest.update(extra)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return out_path
