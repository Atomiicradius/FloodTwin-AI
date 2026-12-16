"""Shared library (Role D). Roles A-C import from here instead of re-implementing.

Contents (v0): vocabulary enums, id rules, seeding, hashing, time and CRS helpers, units, logging,
repo paths from ``configs/project.yaml``, the scenario/run contract (data-and-contracts.md 6.2), run
manifests, and validators for handoff artefacts and configs.

Design rules: only ``numpy`` and ``pyyaml`` are required at import time. pandas, pyproj and
geopandas are imported lazily inside the functions that need them.
"""

from floodtwin.common.contracts import Modification, RunResult, ScenarioSpec
from floodtwin.common.hashing import make_run_id, sha256_bytes, sha256_file, sha256_json
from floodtwin.common.manifest import get_git_info, get_software_versions, write_manifest
from floodtwin.common.seeds import make_rng, spawn_seeds
from floodtwin.common.vocab import (
    EVIDENCE_STATUS_VALUES,
    EXP_CLASS_VALUES,
    IDENTIFIABILITY_VALUES,
    PROVENANCE_VALUES,
)

__all__ = [
    "EVIDENCE_STATUS_VALUES",
    "EXP_CLASS_VALUES",
    "IDENTIFIABILITY_VALUES",
    "PROVENANCE_VALUES",
    "Modification",
    "RunResult",
    "ScenarioSpec",
    "get_git_info",
    "get_software_versions",
    "make_rng",
    "make_run_id",
    "sha256_bytes",
    "sha256_file",
    "sha256_json",
    "spawn_seeds",
    "write_manifest",
]
