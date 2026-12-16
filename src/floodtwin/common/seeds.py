"""Seeding. Hard rule 12: never use the global RNG; always seed."""

from __future__ import annotations

import numpy as np


def make_rng(seed: int) -> np.random.Generator:
    """Create an explicit, isolated NumPy generator.

    Args:
        seed: Non-negative integer seed. Record it in the run manifest.

    Returns:
        A ``numpy.random.Generator`` that shares no state with the global RNG.
    """
    if int(seed) < 0:
        raise ValueError(f"seed must be non-negative, got {seed}")
    return np.random.default_rng(int(seed))


def spawn_seeds(seed: int, n: int) -> list[int]:
    """Derive ``n`` independent child seeds from one parent seed (e.g. one per ensemble member).

    The same ``(seed, n)`` always returns the same list, and a longer ``n`` extends a shorter one.

    Args:
        seed: Parent seed.
        n: Number of child seeds (>= 0).

    Returns:
        A list of ``n`` integers in ``[0, 2**32)``.
    """
    if n < 0:
        raise ValueError(f"n must be >= 0, got {n}")
    children = np.random.SeedSequence(int(seed)).spawn(n)
    return [int(c.generate_state(1, dtype=np.uint32)[0]) for c in children]
