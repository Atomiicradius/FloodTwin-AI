"""Role C: scenario generation and uncertainty propagation (see README.md)."""

from floodtwin.uncertainty.generator import (
    TOPOLOGY_KINDS,
    GeneratorConfig,
    derive_seeds,
    generate_scenarios,
    sample_parameters,
    varied_names,
)
from floodtwin.uncertainty.sampling import (
    SAMPLING_METHODS,
    SUPPORTED_DISTRIBUTIONS,
    to_parameter_values,
    unit_design,
)

__all__ = [
    "SAMPLING_METHODS",
    "SUPPORTED_DISTRIBUTIONS",
    "TOPOLOGY_KINDS",
    "GeneratorConfig",
    "derive_seeds",
    "generate_scenarios",
    "sample_parameters",
    "to_parameter_values",
    "unit_design",
    "varied_names",
]
