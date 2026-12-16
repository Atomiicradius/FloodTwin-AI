"""Seeded design-of-experiments samplers over parameter ranges (pure functions, no IO).

Two steps, kept separate so that each can be tested on its own:

1. ``unit_design``: an ``(n, d)`` array in the unit hypercube ``[0, 1)^d``
   (Latin hypercube, scrambled Sobol, Saltelli, or plain Monte Carlo).
2. ``to_parameter_values``: maps each column through the inverse CDF of that
   parameter's ``distribution`` from ``configs/params/ranges.yaml``.

Every function takes an explicit integer ``seed``; the global RNG is never used.
Units are whatever ``ranges.yaml`` declares (SI).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence

import numpy as np
from scipy.stats import qmc

from floodtwin.uncertainty._role_b import ParameterRange

log = logging.getLogger(__name__)

SAMPLING_METHODS: frozenset[str] = frozenset({"lhs", "sobol", "saltelli", "morris", "random"})
SUPPORTED_DISTRIBUTIONS: frozenset[str] = frozenset({"uniform", "loguniform"})


def _is_power_of_two(n: int) -> bool:
    return n >= 1 and (n & (n - 1)) == 0


def unit_problem(n_dims: int) -> dict:
    """SALib problem over the unit hypercube (parameters are mapped to ranges afterwards)."""
    return {
        "num_vars": n_dims,
        "names": [f"x{i}" for i in range(n_dims)],
        "bounds": [[0.0, 1.0]] * n_dims,
    }


def unit_design(method: str, n_samples: int, n_dims: int, seed: int) -> np.ndarray:
    """Draw a seeded design in the unit hypercube.

    Args:
        method: ``lhs`` (Latin hypercube), ``sobol`` (scrambled Sobol; ``n_samples``
            must be a power of two so the sequence keeps its balance properties),
            ``saltelli`` (Saltelli scheme for Sobol sensitivity indices; ``n_samples``
            is the base N, also a power of two, and the result has ``N * (2d + 2)``
            rows), ``morris`` (Morris elementary-effects screening; ``n_samples`` is the
            number of trajectories r, the result has ``r * (d + 1)`` rows on a 4-level
            grid that includes 1.0), or ``random`` (plain Monte Carlo).
        n_samples: Number of samples (base N for ``saltelli``, trajectories for
            ``morris``), ``>= 1``.
        n_dims: Number of varied parameters, ``>= 1``.
        seed: Explicit integer seed.

    Returns:
        Array of shape ``(rows, n_dims)`` with values in ``[0, 1)`` (``[0, 1]`` for ``morris``).

    Raises:
        ValueError: On an unknown method or invalid sizes.
    """
    if method not in SAMPLING_METHODS:
        raise ValueError(
            f"Unknown sampling method {method!r}; use one of {sorted(SAMPLING_METHODS)}"
        )
    if n_samples < 1:
        raise ValueError(f"n_samples must be >= 1, got {n_samples}")
    if n_dims < 1:
        raise ValueError(f"n_dims must be >= 1, got {n_dims}")

    if method == "lhs":
        return qmc.LatinHypercube(d=n_dims, seed=int(seed)).random(n=n_samples)
    if method == "random":
        return np.random.default_rng(int(seed)).random((n_samples, n_dims))
    if method == "morris":
        from SALib.sample import morris as salib_morris

        return np.asarray(
            salib_morris.sample(unit_problem(n_dims), n_samples, num_levels=4, seed=int(seed)),
            dtype=float,
        )
    if not _is_power_of_two(n_samples):
        lower = 2 ** math.floor(math.log2(n_samples))
        raise ValueError(
            f"{method} needs n_samples to be a power of two (got {n_samples}); "
            f"try {lower} or {lower * 2}"
        )
    if method == "sobol":
        return qmc.Sobol(d=n_dims, scramble=True, seed=int(seed)).random(n=n_samples)

    # saltelli: unit problem, so SALib's output is already in [0, 1)
    from SALib.sample import sobol as salib_sobol

    return np.asarray(
        salib_sobol.sample(unit_problem(n_dims), n_samples, calc_second_order=True, seed=int(seed)),
        dtype=float,
    )


def _inverse_cdf(pr: ParameterRange, u: np.ndarray) -> np.ndarray:
    lo, hi = pr.min_val, pr.max_val
    if pr.distribution == "uniform":
        return lo + u * (hi - lo)
    if pr.distribution == "loguniform":
        if lo <= 0:
            raise ValueError(f"Parameter {pr.name!r}: loguniform needs min > 0, got {lo}")
        return np.exp(np.log(lo) + u * (np.log(hi) - np.log(lo)))
    raise ValueError(
        f"Parameter {pr.name!r}: distribution {pr.distribution!r} is not supported by the "
        f"Role C generator (supported: {sorted(SUPPORTED_DISTRIBUTIONS)}). Add it here with a "
        f"test rather than letting it fall back to uniform."
    )


def to_parameter_values(
    unit: np.ndarray, names: Sequence[str], ranges: dict[str, ParameterRange]
) -> np.ndarray:
    """Map a unit design to parameter values through each parameter's distribution.

    Args:
        unit: Array ``(rows, len(names))`` in ``[0, 1)``.
        names: Parameter names, one per column, all present in ``ranges``.
        ranges: Validated ranges from ``configs/params/ranges.yaml``.

    Returns:
        Array of the same shape in parameter units (SI).
    """
    unit = np.asarray(unit, dtype=float)
    if unit.ndim != 2 or unit.shape[1] != len(names):
        raise ValueError(f"unit design shape {unit.shape} does not match {len(names)} names")
    out = np.empty_like(unit)
    for j, name in enumerate(names):
        if name not in ranges:
            raise ValueError(f"Unknown parameter {name!r}; not in ranges.yaml")
        out[:, j] = _inverse_cdf(ranges[name], unit[:, j])
    return out
