"""Role B re-exports of the shared ``floodtwin.common`` contract + SWMM config loader.

All contract dataclasses (``Modification``, ``ScenarioSpec``, ``RunResult``),
vocabularies, hashing, seeding, and manifest writers come directly from Role D's
``floodtwin.common`` so Roles B, C, and D share one single source of truth.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from floodtwin.common import (
    EVIDENCE_STATUS_VALUES,
    EXP_CLASS_VALUES,
    IDENTIFIABILITY_VALUES,
    PROVENANCE_VALUES,
    Modification,
    RunResult,
    ScenarioSpec,
    get_git_info,
    get_software_versions,
    make_rng,
    make_run_id,
    sha256_bytes,
    sha256_file,
    sha256_json,
    write_manifest,
)

DEFAULT_CONFIG_PATH = Path("configs/swmm.yaml")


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


__all__ = [
    "DEFAULT_CONFIG_PATH",
    "EVIDENCE_STATUS_VALUES",
    "EXP_CLASS_VALUES",
    "IDENTIFIABILITY_VALUES",
    "PROVENANCE_VALUES",
    "Modification",
    "RunResult",
    "ScenarioSpec",
    "get_git_info",
    "get_software_versions",
    "load_swmm_config",
    "make_rng",
    "make_run_id",
    "sha256_bytes",
    "sha256_file",
    "sha256_json",
    "write_manifest",
]
