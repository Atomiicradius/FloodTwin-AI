"""The one place where Role C imports shared-contract and Role B code.

``context/AGENTS.md`` import rules: Role C imports ``common`` and calls Role B only through
``run_scenario``. Since Role D's ``floodtwin.common`` v0 (D-007), the scenario contract
(``ScenarioSpec``, ``Modification``), the experiment-class vocabulary, hashing and the
git/software helpers come from ``common``.

Role B's read-only loaders for its own config files (``configs/params/ranges.yaml``,
``configs/events.yaml``) are still imported from ``floodtwin.swmm``: ``common`` validates
those files but does not load them into objects, and reusing Role B's loaders keeps Role C's
view of the files identical to Role B's.
"""

from __future__ import annotations

from floodtwin.common import (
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
