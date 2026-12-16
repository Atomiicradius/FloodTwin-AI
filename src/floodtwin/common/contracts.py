"""Scenario and run contract (data-and-contracts.md 6.2): ``Modification``, ``ScenarioSpec``, ``RunResult``.

These are the same definitions Role B shipped in ``floodtwin.swmm.contracts``, moved here so that
Roles B, C and D share one source. ``swmm.contracts`` can re-export from this module without any
change to its callers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from floodtwin.common.vocab import EXP_CLASS_VALUES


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
        network_version: Semantic network identity: content hash of the node, link and connector tables (Role A), not the GeoPackage file hash, which varies by machine.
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
