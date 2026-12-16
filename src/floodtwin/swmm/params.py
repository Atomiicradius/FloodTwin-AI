"""Hydraulic parameter range loading, validation, and seeded sampling.

Reads ``configs/params/ranges.yaml`` and enforces ``context/data-and-contracts.md`` §7.5
provenance vocabulary and ``technical-specs.md`` §5.5 rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from scipy.stats.qmc import LatinHypercube

from floodtwin.swmm.contracts import PROVENANCE_VALUES

DEFAULT_RANGES_PATH = Path("configs/params/ranges.yaml")


@dataclass(frozen=True)
class ParameterRange:
    """Validated parameter range entry from ``configs/params/ranges.yaml``."""

    name: str
    unit: str
    min_val: float
    max_val: float
    distribution: str
    provenance: str
    source_note: str
    scope: str

    def __post_init__(self) -> None:
        if self.min_val > self.max_val:
            raise ValueError(
                f"Parameter {self.name!r}: min ({self.min_val}) > max ({self.max_val})"
            )
        if self.provenance not in PROVENANCE_VALUES:
            raise ValueError(
                f"Parameter {self.name!r}: invalid provenance {self.provenance!r}; "
                f"must be one of {sorted(PROVENANCE_VALUES)}"
            )
        if not self.source_note.strip():
            raise ValueError(f"Parameter {self.name!r}: source_note must be non-empty")

    @property
    def midpoint(self) -> float:
        """Arithmetic midpoint of ``[min_val, max_val]``."""
        return 0.5 * (self.min_val + self.max_val)


def load_parameter_ranges(path: Path | None = None) -> dict[str, ParameterRange]:
    """Load and validate all parameter ranges from YAML.

    Args:
        path: Path to ``ranges.yaml`` (defaults to ``configs/params/ranges.yaml``).

    Returns:
        Mapping of parameter name -> ``ParameterRange``.

    Raises:
        FileNotFoundError: If ``path`` does not exist.
        ValueError: If any entry violates schema or provenance vocabulary.
    """
    p = Path(path) if path is not None else DEFAULT_RANGES_PATH
    if not p.exists():
        raise FileNotFoundError(f"Parameter ranges file not found: {p}")
    with p.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh)
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {p}")

    ranges: dict[str, ParameterRange] = {}
    for key, entry in raw.items():
        if key.startswith("_"):
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"Parameter {key!r} must be a mapping")
        ranges[key] = ParameterRange(
            name=key,
            unit=str(entry["unit"]),
            min_val=float(entry["min"]),
            max_val=float(entry["max"]),
            distribution=str(entry.get("distribution", "uniform")),
            provenance=str(entry["provenance"]),
            source_note=str(entry["source_note"]),
            scope=str(entry.get("scope", "all")),
        )
    if not ranges:
        raise ValueError(f"No parameter entries found in {p}")
    return ranges


def midpoint_params(ranges: dict[str, ParameterRange]) -> dict[str, float]:
    """Return a deterministic parameter dictionary using range midpoints (SI units)."""
    return {name: pr.midpoint for name, pr in ranges.items()}


def sample_lhs(
    ranges: dict[str, ParameterRange],
    n_samples: int,
    seed: int,
    param_names: list[str] | None = None,
) -> list[dict[str, float]]:
    """Draw seeded Latin Hypercube samples across parameter ranges.

    Parameters not in ``param_names`` are held at their midpoint.

    Args:
        ranges: Validated ``ParameterRange`` mapping.
        n_samples: Number of samples to draw (``>= 1``).
        seed: Explicit integer RNG seed (no global RNG).
        param_names: Optional subset of parameter names to vary. Defaults to all.

    Returns:
        List of ``n_samples`` parameter dicts (SI units).
    """
    if n_samples < 1:
        raise ValueError(f"n_samples must be >= 1, got {n_samples}")
    names = sorted(param_names) if param_names is not None else sorted(ranges.keys())
    missing = [n for n in names if n not in ranges]
    if missing:
        raise ValueError(f"Unknown parameter names: {missing}")

    sampler = LatinHypercube(d=len(names), seed=int(seed))
    unit_samples = sampler.random(n=n_samples)  # shape (n_samples, d) in [0, 1)

    base = midpoint_params(ranges)
    out: list[dict[str, float]] = []
    for row in unit_samples:
        sample = dict(base)
        for j, name in enumerate(names):
            pr = ranges[name]
            u = float(row[j])
            if pr.distribution == "loguniform":
                if pr.min_val <= 0.0 or pr.max_val <= 0.0:
                    raise ValueError(
                        f"Parameter {name!r}: loguniform requires positive bounds, "
                        f"got [{pr.min_val}, {pr.max_val}]"
                    )
                sample[name] = float(
                    np.exp(np.log(pr.min_val) + u * (np.log(pr.max_val) - np.log(pr.min_val)))
                )
            elif pr.distribution == "uniform":
                sample[name] = float(pr.min_val + u * (pr.max_val - pr.min_val))
            else:
                raise ValueError(
                    f"Parameter {name!r}: unsupported distribution {pr.distribution!r} in sample_lhs"
                )
        out.append(sample)
    return out


def validate_param_values(
    params: dict[str, float],
    ranges: dict[str, ParameterRange],
    strict_bounds: bool = False,
) -> list[str]:
    """Check parameter values against configured ranges.

    Returns a list of warning/violation strings (empty if all in bounds).
    If ``strict_bounds=True``, raises ``ValueError`` on out-of-range values.
    """
    issues: list[str] = []
    for name, val in params.items():
        if name not in ranges:
            continue
        pr = ranges[name]
        if not np.isfinite(val):
            issues.append(f"{name}={val} is not finite")
        elif val < pr.min_val or val > pr.max_val:
            issues.append(
                f"{name}={val} outside configured range [{pr.min_val}, {pr.max_val}] {pr.unit}"
            )
    if strict_bounds and issues:
        raise ValueError("Parameter values outside configured ranges: " + "; ".join(issues))
    return issues
