"""The one place where Role C imports Role B / shared-contract code.

``context/AGENTS.md`` import rules: Role C imports ``common`` and calls Role B only
through ``run_scenario``. ``floodtwin.common`` does not exist yet (Role D), so Role B's
``floodtwin.swmm.contracts`` is the agreed stand-in for the shared contract (§6.2).
The parameter-range loader and the events loader are read-only helpers for Role B-owned
config files (``configs/params/ranges.yaml``, ``configs/events.yaml``): reusing them keeps
Role C's view of those files identical to Role B's.

When ``floodtwin.common`` lands, change the imports here and nowhere else.
"""

from __future__ import annotations

from floodtwin.swmm.contracts import (
    EXP_CLASS_VALUES,
    Modification,
    ScenarioSpec,
    get_git_info,
    get_software_versions,
    sha256_file,
    sha256_json,
)
from floodtwin.swmm.params import ParameterRange, load_parameter_ranges, validate_param_values
from floodtwin.swmm.rainfall import EventMeta, load_events_config

__all__ = [
    "EXP_CLASS_VALUES",
    "EventMeta",
    "Modification",
    "ParameterRange",
    "ScenarioSpec",
    "get_git_info",
    "get_software_versions",
    "load_events_config",
    "load_parameter_ranges",
    "sha256_file",
    "sha256_json",
    "validate_param_values",
]
