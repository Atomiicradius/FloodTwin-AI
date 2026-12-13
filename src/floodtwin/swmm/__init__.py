"""Role B — Hydraulic modelling package (SWMM builder, rainfall, subcatchments, runner).

All internal computations use SI units (m, m3, s, m3/s, mm for rainfall),
metric CRS EPSG:32643, and UTC timezone-aware timestamps.
"""

from floodtwin.swmm.contracts import (
    EVIDENCE_STATUS_VALUES,
    EXP_CLASS_VALUES,
    IDENTIFIABILITY_VALUES,
    PROVENANCE_VALUES,
    Modification,
    RunResult,
    ScenarioSpec,
    load_swmm_config,
    make_rng,
)
from floodtwin.swmm.runner import run_scenario

__all__ = [
    "EVIDENCE_STATUS_VALUES",
    "EXP_CLASS_VALUES",
    "IDENTIFIABILITY_VALUES",
    "PROVENANCE_VALUES",
    "Modification",
    "RunResult",
    "ScenarioSpec",
    "load_swmm_config",
    "make_rng",
    "run_scenario",
]
