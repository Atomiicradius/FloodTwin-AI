"""Interaction analysis of counterfactual factors (technical-specs §5.8, Role C layer).

Every number here comes from SWMM runs (P9): each factor combination is a real
``ScenarioSpec`` executed by Role B's runner. Nothing is interpolated.

Definitions, for one ensemble member (base scenario) and one output ``F``:

- ``Δ(S) = F(baseline) - F(baseline with the factors in S switched on)``.
  Positive Δ means the combination *reduces* flooding.
- Individual effect of factor i: ``Δ({i})``. Combined effect: ``Δ(all)``.
- Interaction effect: ``Δ(all) - Σ_i Δ({i})`` (0 when effects simply add up).
- Pairwise interaction: ``Δ({i,j}) - Δ({i}) - Δ({j})``.
- Shapley value of factor i: its average marginal contribution over all orders in which
  factors can be switched on. The Shapley values sum to ``Δ(all)``. With the full 2^k
  factorial they are exact; for k > 6 they are estimated from sampled permutations.

Across the ensemble we report the median and envelope of each effect, and the share of
members where an effect reduced flooding (computed, never assumed). Before naming any
"dominant factor", check the interaction terms (P12).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import pandas as pd

from floodtwin.uncertainty._role_b import Modification, ScenarioSpec


@dataclass(frozen=True)
class Factor:
    """One counterfactual factor: what switching it on does to a base scenario.

    Attributes:
        name: Short slug used in scenario ids and tables (letters, digits, underscore).
        kind: ``Modification.kind`` understood by Role B's builder.
        target: ``link_id``, ``node_id``, ``conn_id``, ``"disputed"`` or ``"global"``.
        value: Fixed modification value; used when ``normalize_param`` is empty.
        normalize_param: If set, the modification value is
            ``normalize_to / base.params[normalize_param]``, i.e. a multiplier that brings
            that sampled parameter to ``normalize_to`` (e.g. rainfall_scale -> 1.0).
        normalize_to: Target value for ``normalize_param``.
        note: Why this factor is tested (shown in tables).
    """

    name: str
    kind: str
    target: str
    value: float | bool | None = None
    normalize_param: str = ""
    normalize_to: float | None = None
    note: str = ""

    def __post_init__(self) -> None:
        if not self.name.replace("_", "").isalnum():
            raise ValueError(f"factor name must be a slug, got {self.name!r}")
        if self.normalize_param:
            if self.normalize_to is None:
                raise ValueError(f"factor {self.name}: normalize_to is required")
        elif self.value is None:
            raise ValueError(f"factor {self.name}: give value or normalize_param")

    def modification(self, base: ScenarioSpec) -> Modification:
        """The ``Modification`` this factor adds to ``base`` when switched on."""
        if self.normalize_param:
            current = float(base.params[self.normalize_param])
            if current <= 0:
                raise ValueError(f"cannot normalize {self.normalize_param}={current}")
            value: float | bool = float(self.normalize_to) / current
        else:
            value = self.value  # type: ignore[assignment]
        return Modification(kind=self.kind, target=self.target, value=value, note=self.note)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Factor:
        unknown = set(raw) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown factor keys: {sorted(unknown)}")
        return cls(**dict(raw))


def factorial_combinations(k: int, *, max_k: int = 6) -> list[tuple[int, ...]]:
    """All 2^k on/off combinations as 0/1 tuples, baseline (all zeros) first."""
    if k < 1:
        raise ValueError("need at least one factor")
    if k > max_k:
        raise ValueError(
            f"{k} factors means {2 ** k} runs per member; above k={max_k} use "
            f"permutation Shapley (make_permutation_specs) instead"
        )
    return [tuple(c) for c in itertools.product((0, 1), repeat=k)]


def _combo_tag(combo: Sequence[int]) -> str:
    return "f" + "".join(str(b) for b in combo)


def _spec_for(base: ScenarioSpec, factors: Sequence[Factor], combo: Sequence[int]) -> ScenarioSpec:
    mods = list(base.modifications) + [
        f.modification(base) for f, on in zip(factors, combo, strict=False) if on
    ]
    return replace(base, scenario_id=f"{base.scenario_id}_{_combo_tag(combo)}", modifications=mods)


def make_factorial_specs(
    base_specs: Sequence[ScenarioSpec], factors: Sequence[Factor], *, max_k: int = 6
) -> list[ScenarioSpec]:
    """Full 2^k factorial for every base spec (ensemble member)."""
    names = [f.name for f in factors]
    if len(set(names)) != len(names):
        raise ValueError("factor names must be unique")
    combos = factorial_combinations(len(factors), max_k=max_k)
    return [_spec_for(b, factors, c) for b in base_specs for c in combos]


def permutation_combos(
    k: int, n_permutations: int, seed: int
) -> tuple[list[tuple[int, ...]], list[tuple[int, ...]]]:
    """Sampled factor orders and the distinct on/off combinations they visit.

    Returns:
        ``(permutations, combos)``; running every combo is enough to evaluate all
        sampled permutations' marginal contributions.
    """
    rng = np.random.default_rng(int(seed))
    perms = [tuple(int(i) for i in rng.permutation(k)) for _ in range(n_permutations)]
    seen: dict[tuple[int, ...], None] = {tuple([0] * k): None}
    for p in perms:
        state = [0] * k
        for i in p:
            state[i] = 1
            seen[tuple(state)] = None
    return perms, list(seen)


def make_permutation_specs(
    base_specs: Sequence[ScenarioSpec], factors: Sequence[Factor], combos: Sequence[tuple[int, ...]]
) -> list[ScenarioSpec]:
    """Specs for the combos visited by sampled permutations (k > 6)."""
    return [_spec_for(b, factors, c) for b in base_specs for c in combos]


def _parse(df: pd.DataFrame, k: int) -> pd.DataFrame:
    """Split ``<base>_f0101`` scenario ids into ``base_id`` and a combo tuple."""
    out = df.copy()
    parts = out["scenario_id"].str.rsplit("_f", n=1)
    out["base_id"] = parts.str[0]
    out["combo"] = parts.str[1].map(lambda s: tuple(int(c) for c in s))
    if not out["combo"].map(len).eq(k).all():
        raise ValueError("scenario ids do not match the number of factors")
    return out


def _shapley_exact(v: Mapping[tuple[int, ...], float], k: int) -> list[float]:
    phi = [0.0] * k
    for i in range(k):
        for combo, val in v.items():
            if combo[i]:
                continue
            s = sum(combo)
            with_i = tuple(1 if j == i else b for j, b in enumerate(combo))
            w = math.factorial(s) * math.factorial(k - s - 1) / math.factorial(k)
            phi[i] += w * (v[with_i] - val)
    return phi


def _shapley_sampled(
    v: Mapping[tuple[int, ...], float], perms: Sequence[tuple[int, ...]], k: int
) -> list[float]:
    phi = [0.0] * k
    for p in perms:
        state = [0] * k
        prev = v[tuple(state)]
        for i in p:
            state[i] = 1
            cur = v[tuple(state)]
            phi[i] += cur - prev
            prev = cur
    return [x / len(perms) for x in phi]


def factorial_effects(
    totals: pd.DataFrame,
    factors: Sequence[Factor],
    output: str,
    *,
    permutations: Sequence[tuple[int, ...]] | None = None,
) -> pd.DataFrame:
    """Per-member effects for one output.

    Args:
        totals: Per-scenario outputs with ``scenario_id`` (``<base>_f<bits>``) and ``output``.
        factors: The factors, in the order used to build the specs.
        output: Column to analyse (e.g. ``total_flood_volume_m3``).
        permutations: Sampled orders for k > 6; ``None`` means a full factorial.

    Returns:
        Long table: one row per (base_id, event_id, effect) with ``effect_type`` in
        {``individual``, ``combined``, ``interaction``, ``pairwise_interaction``,
        ``shapley``} and the value ``delta`` (positive = less flooding).
    """
    k = len(factors)
    names = [f.name for f in factors]
    df = _parse(totals, k)
    zero, ones = tuple([0] * k), tuple([1] * k)
    rows: list[dict[str, Any]] = []
    for (base, ev), grp in df.groupby(["base_id", "event_id"]):
        y = dict(zip(grp["combo"], grp[output].astype(float), strict=False))
        if zero not in y:
            raise ValueError(f"{base}/{ev}: baseline run missing")
        delta = {c: y[zero] - val for c, val in y.items()}  # Δ(S) = F(base) - F(S)
        full = permutations is None
        if full and len(delta) != 2**k:
            raise ValueError(f"{base}/{ev}: {len(delta)} of {2 ** k} factorial runs present")

        def add(effect_type: str, effect: str, value: float, *, b=base, e=ev) -> None:
            rows.append(
                {
                    "base_id": b,
                    "event_id": e,
                    "output": output,
                    "effect_type": effect_type,
                    "effect": effect,
                    "delta": float(value),
                }
            )

        singles = [tuple(1 if j == i else 0 for j in range(k)) for i in range(k)]
        if all(s in delta for s in singles):
            for name, s in zip(names, singles, strict=False):
                add("individual", name, delta[s])
            if ones in delta:
                add("combined", "+".join(names), delta[ones])
                add("interaction", "+".join(names), delta[ones] - sum(delta[s] for s in singles))
        if full:
            for i, j in itertools.combinations(range(k), 2):
                pair = tuple(1 if m in (i, j) else 0 for m in range(k))
                add(
                    "pairwise_interaction",
                    f"{names[i]}+{names[j]}",
                    delta[pair] - delta[singles[i]] - delta[singles[j]],
                )
            phi = _shapley_exact(delta, k)
        else:
            phi = _shapley_sampled(delta, permutations, k)
        for name, val in zip(names, phi, strict=False):
            add("shapley", name, val)
    return pd.DataFrame(rows)


def summarize_effects(
    effects: pd.DataFrame, *, lower: float = 0.05, upper: float = 0.95
) -> pd.DataFrame:
    """Median, envelope and share of members with a flood reduction, per effect."""
    g = effects.groupby(["event_id", "output", "effect_type", "effect"])["delta"]
    return pd.DataFrame(
        {
            "n_members": g.size(),
            "median_delta": g.median(),
            "q_lower": g.quantile(lower),
            "q_upper": g.quantile(upper),
            "share_members_reduced": g.apply(lambda s: float((s > 0).mean())),
            "share_members_worsened": g.apply(lambda s: float((s < 0).mean())),
        }
    ).reset_index()


def node_effects(
    nodes: pd.DataFrame, factors: Sequence[Factor], *, metric: str = "flood_volume_m3"
) -> pd.DataFrame:
    """Per-node Δ for every single factor and the all-on combination.

    Used to catch downstream worsening (§5.8): a factor can reduce flooding at its target
    and increase it elsewhere. Returns one row per (base_id, event_id, node_id, effect).
    """
    k = len(factors)
    df = _parse(nodes, k)
    zero = tuple([0] * k)
    wanted = {tuple(1 if j == i else 0 for j in range(k)): f.name for i, f in enumerate(factors)}
    wanted[tuple([1] * k)] = "all_factors"
    base = df[df["combo"] == zero].set_index(["base_id", "event_id", "node_id"])[metric]
    out = []
    for combo, label in wanted.items():
        sub = df[df["combo"] == combo].set_index(["base_id", "event_id", "node_id"])[metric]
        d = (base - sub).dropna().rename("delta").reset_index()
        d["effect"] = label
        out.append(d)
    return pd.concat(out, ignore_index=True)
