"""Scenario generator: experiment config -> list of ``ScenarioSpec`` (no file IO).

Samples the uncertain parameters in ``configs/params/ranges.yaml`` with a seeded design
and emits one ``ScenarioSpec`` (``context/data-and-contracts.md`` §6.2) per
(parameter sample, event) pair. The same parameter sample is reused across events, so
results for different events are paired.

Guards enforced here (``context/AGENTS.md``):

- ``exp_class`` must match each event's class in ``configs/events.yaml`` (P11).
- Held-out events are refused unless the config sets ``allow_heldout: true`` (P6,
  hard rule 4). Only a frozen-model evaluation should ever set it.
- Historical events whose rainfall is not available are refused (Gate 1).
- With ``fixed_topology: true`` (the default) no modification may change the graph
  (team-plan.md §11 "topology changes sneak into interventions"; technical-specs §5.9).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from floodtwin.uncertainty._role_b import (
    EXP_CLASS_VALUES,
    EventMeta,
    Modification,
    ParameterRange,
    ScenarioSpec,
    validate_param_values,
)
from floodtwin.uncertainty.sampling import SAMPLING_METHODS, to_parameter_values, unit_design

log = logging.getLogger(__name__)

# Modification kinds that change the network graph (which links exist or their direction).
TOPOLOGY_KINDS: frozenset[str] = frozenset({"connection", "invert_slope_direction"})


@dataclass(frozen=True)
class GeneratorConfig:
    """Everything needed to generate one experiment's scenarios.

    Attributes:
        exp_id: Experiment id, used as the scenario_id prefix and results folder name.
        exp_class: ``A_unit`` | ``B_synthetic`` | ``C_historical``.
        catchment_id: Catchment slug, e.g. ``domlur_a25_b13``.
        event_ids: Events from ``configs/events.yaml``; every sample runs on each.
        method: ``lhs`` | ``sobol`` | ``saltelli`` | ``random``.
        n_samples: Number of parameter samples (base N for ``saltelli``).
        seed: Master seed; per-scenario seeds are derived from it.
        model_version: Model builder version the specs target (e.g. ``role_b_v1``).
        network_version: 16-hex content hash of the network GeoPackage. If empty,
            ``network_path`` must be given and the hash is computed from it.
        network_path: Optional path to the network GeoPackage.
        vary: Parameters to sample. Empty means all parameters in ``ranges.yaml``.
        fixed: Parameter values held constant (must lie inside their ranges).
        modifications: Modifications applied to every scenario.
        fixed_topology: Refuse modifications in ``TOPOLOGY_KINDS``.
        allow_heldout: Permit held-out events (frozen-model evaluation only).
        ranges_path: Path to ``ranges.yaml``.
        events_path: Path to ``events.yaml``.
    """

    exp_id: str
    exp_class: str
    catchment_id: str
    event_ids: tuple[str, ...]
    method: str
    n_samples: int
    seed: int
    model_version: str
    network_version: str = ""
    network_path: Path | None = None
    vary: tuple[str, ...] = ()
    fixed: Mapping[str, float] = field(default_factory=dict)
    modifications: tuple[Modification, ...] = ()
    fixed_topology: bool = True
    allow_heldout: bool = False
    ranges_path: Path = Path("configs/params/ranges.yaml")
    events_path: Path = Path("configs/events.yaml")

    def __post_init__(self) -> None:
        if not self.exp_id or not self.exp_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"exp_id must be a non-empty slug, got {self.exp_id!r}")
        if self.exp_class not in EXP_CLASS_VALUES:
            raise ValueError(f"exp_class {self.exp_class!r} not in {sorted(EXP_CLASS_VALUES)}")
        if not self.event_ids:
            raise ValueError("event_ids must list at least one event")
        if self.method not in SAMPLING_METHODS:
            raise ValueError(f"method {self.method!r} not in {sorted(SAMPLING_METHODS)}")
        if not self.model_version:
            raise ValueError("model_version is required")
        if not self.network_version and self.network_path is None:
            raise ValueError("give network_version or network_path")
        overlap = set(self.vary) & set(self.fixed)
        if overlap:
            raise ValueError(f"parameters both varied and fixed: {sorted(overlap)}")

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> GeneratorConfig:
        """Build from a parsed YAML mapping (an experiment's ``config.yaml``)."""
        known = set(cls.__dataclass_fields__)
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"unknown generator config keys: {sorted(unknown)}")
        data = dict(raw)
        data["event_ids"] = tuple(str(e) for e in data.get("event_ids", ()))
        data["vary"] = tuple(str(v) for v in data.get("vary", ()) or ())
        data["fixed"] = {str(k): float(v) for k, v in (data.get("fixed") or {}).items()}
        data["modifications"] = tuple(
            Modification(
                kind=str(m["kind"]),
                target=str(m["target"]),
                value=m["value"],
                note=str(m.get("note", "")),
            )
            for m in data.get("modifications", ()) or ()
        )
        for key in ("network_path", "ranges_path", "events_path"):
            if data.get(key) is not None:
                data[key] = Path(data[key])
        for key in ("n_samples", "seed"):
            if key in data:
                data[key] = int(data[key])
        return cls(**data)


def derive_seeds(master_seed: int, n: int) -> list[int]:
    """Derive ``n`` independent, reproducible 32-bit seeds from one master seed."""
    children = np.random.SeedSequence(int(master_seed)).spawn(n)
    return [int(c.generate_state(1, dtype=np.uint32)[0]) for c in children]


def check_events(cfg: GeneratorConfig, events: Mapping[str, EventMeta]) -> list[EventMeta]:
    """Return the configured events after enforcing the class / held-out / rainfall guards."""
    selected: list[EventMeta] = []
    for event_id in cfg.event_ids:
        if event_id not in events:
            raise ValueError(f"event {event_id!r} not in {cfg.events_path}")
        ev = events[event_id]
        if ev.catchment_id != cfg.catchment_id:
            raise ValueError(
                f"event {event_id!r} belongs to {ev.catchment_id!r}, not {cfg.catchment_id!r}"
            )
        if ev.exp_class != cfg.exp_class:
            raise ValueError(
                f"event {event_id!r} is {ev.exp_class}, but the experiment is {cfg.exp_class} (P11)"
            )
        if ev.role == "heldout" and not cfg.allow_heldout:
            raise ValueError(
                f"event {event_id!r} is a held-out event; it may only be used for the single "
                f"frozen-model evaluation (P6). Set allow_heldout: true only for that run."
            )
        if not ev.rainfall_available:
            raise ValueError(
                f"event {event_id!r} has no rainfall series yet (rainfall_available: false)"
            )
        selected.append(ev)
    return selected


def check_modifications(mods: tuple[Modification, ...], fixed_topology: bool) -> None:
    """Refuse topology-changing modifications when the topology must stay fixed."""
    if not fixed_topology:
        return
    bad = [m for m in mods if m.kind in TOPOLOGY_KINDS]
    if bad:
        raise ValueError(
            f"fixed_topology is on, but these modifications change the graph: "
            f"{[(m.kind, m.target) for m in bad]}"
        )


def varied_names(cfg: GeneratorConfig, ranges: Mapping[str, ParameterRange]) -> list[str]:
    """Sorted names of the parameters ``cfg`` samples (``vary``, or all not ``fixed``)."""
    return sorted(cfg.vary) if cfg.vary else sorted(set(ranges) - set(cfg.fixed))


def unit_samples(
    cfg: GeneratorConfig, ranges: Mapping[str, ParameterRange]
) -> tuple[list[str], np.ndarray]:
    """The unit-hypercube design behind ``cfg`` (needed by Morris/Sobol analysis).

    Returns:
        ``(varied_names, unit)`` with one row per parameter sample, in scenario order.
    """
    varied = varied_names(cfg, ranges)
    if not varied:
        raise ValueError("nothing to vary: every parameter is fixed")
    return varied, unit_design(cfg.method, cfg.n_samples, len(varied), cfg.seed)


def sample_parameters(
    cfg: GeneratorConfig, ranges: Mapping[str, ParameterRange]
) -> tuple[list[str], list[dict[str, float]]]:
    """Draw the parameter sets for ``cfg``.

    Unvaried, unfixed parameters sit at their range midpoint (the same rule as Role B's
    ``sample_lhs``), so a spec always carries every parameter.

    Returns:
        ``(varied_names, samples)``; ``varied_names`` is sorted for reproducibility.
    """
    unknown = (set(cfg.vary) | set(cfg.fixed)) - set(ranges)
    if unknown:
        raise ValueError(f"parameters not in ranges.yaml: {sorted(unknown)}")
    validate_param_values(dict(cfg.fixed), dict(ranges), strict_bounds=True)

    varied, unit = unit_samples(cfg, ranges)
    base = {name: pr.midpoint for name, pr in ranges.items()}
    base.update(cfg.fixed)
    values = to_parameter_values(unit, varied, dict(ranges))
    samples = []
    for row in values:
        s = dict(base)
        s.update({name: float(v) for name, v in zip(varied, row, strict=False)})
        samples.append(s)
    return varied, samples


def generate_scenarios(
    cfg: GeneratorConfig,
    ranges: Mapping[str, ParameterRange],
    events: Mapping[str, EventMeta],
    network_version: str,
) -> list[ScenarioSpec]:
    """Generate the experiment's ``ScenarioSpec`` list (deterministic given ``cfg``).

    Args:
        cfg: Generator config.
        ranges: Loaded ``ranges.yaml``.
        events: Loaded ``events.yaml``.
        network_version: 16-hex network hash (``cfg.network_version`` or computed).

    Returns:
        Specs ordered by sample index, then by the order of ``cfg.event_ids``.
    """
    selected = check_events(cfg, events)
    check_modifications(cfg.modifications, cfg.fixed_topology)
    _, samples = sample_parameters(cfg, ranges)
    seeds = derive_seeds(cfg.seed, len(samples))

    specs: list[ScenarioSpec] = []
    for i, (params, seed) in enumerate(zip(samples, seeds, strict=False)):
        for ev in selected:
            specs.append(
                ScenarioSpec(
                    scenario_id=f"{cfg.exp_id}_s{i:05d}_{ev.event_id}",
                    exp_class=cfg.exp_class,
                    catchment_id=cfg.catchment_id,
                    event_id=ev.event_id,
                    network_version=network_version,
                    model_version=cfg.model_version,
                    params=dict(params),
                    modifications=list(cfg.modifications),
                    seed=seed,
                )
            )
    log.info(
        "generated %d scenarios (%d samples x %d events, method=%s, seed=%d)",
        len(specs),
        len(samples),
        len(selected),
        cfg.method,
        cfg.seed,
    )
    return specs
