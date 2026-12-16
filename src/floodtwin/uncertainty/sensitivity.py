"""Global sensitivity: Morris screening and Sobol indices over the generator's design.

Both analyses work in the unit hypercube the generator sampled (``unit_samples``), so a
parameter's index does not depend on its physical units. Morris ``mu_star`` is therefore
"change in output per full-range move of the input", comparable across parameters.

Typical use (project plan: screen first, then quantify):

1. Morris with ``method: morris`` to drop parameters that barely matter.
2. Sobol with ``method: saltelli`` on the remaining ones.

Outputs are catchment totals per scenario (``scenario_totals``) or any per-scenario
column. Indices describe the *model's* sensitivity within Role B's provisional ranges;
they say nothing about the real catchment until ranges are calibrated (P7, P11).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from floodtwin.uncertainty.sampling import unit_problem


def _problem(names: Sequence[str]) -> dict:
    p = unit_problem(len(names))
    p["names"] = list(names)
    return p


def _outputs_in_design_order(
    totals: pd.DataFrame, scenario_ids: Sequence[str], output: str
) -> np.ndarray:
    """Pick ``output`` for ``scenario_ids`` in order; every id must be present and finite."""
    s = totals.set_index("scenario_id")[output]
    missing = [i for i in scenario_ids if i not in s.index]
    if missing:
        raise ValueError(
            f"{len(missing)} design points have no usable run (e.g. {missing[:3]}); Morris and "
            f"Sobol need every point, so re-run failed scenarios before analysing"
        )
    y = s.loc[list(scenario_ids)].to_numpy(dtype=float)
    if not np.all(np.isfinite(y)):
        raise ValueError(f"non-finite values in {output}")
    return y


def morris_indices(
    names: Sequence[str],
    unit: np.ndarray,
    totals: pd.DataFrame,
    scenario_ids: Sequence[str],
    output: str,
    *,
    seed: int,
) -> pd.DataFrame:
    """Morris elementary effects for one output and one event.

    Args:
        names: Varied parameter names (column order of ``unit``).
        unit: Morris unit design, shape ``(r * (d + 1), d)``.
        totals: Per-scenario outputs (e.g. from ``scenario_totals``).
        scenario_ids: Scenario id of each design row, same order as ``unit``.
        output: Column of ``totals`` to analyse.
        seed: Seed for the bootstrap confidence interval of ``mu_star``.

    Returns:
        One row per parameter: ``mu_star``, ``mu_star_conf``, ``mu``, ``sigma``,
        and ``mu_star_rank`` (1 = most influential), sorted by rank.
    """
    from SALib.analyze import morris

    y = _outputs_in_design_order(totals, scenario_ids, output)
    res = morris.analyze(_problem(names), np.asarray(unit), y, num_levels=4, seed=int(seed))
    df = pd.DataFrame(
        {
            "parameter": list(names),
            "mu_star": res["mu_star"],
            "mu_star_conf": res["mu_star_conf"],
            "mu": res["mu"],
            "sigma": res["sigma"],
        }
    )
    df["mu_star_rank"] = df["mu_star"].rank(ascending=False, method="min").astype(int)
    df["output"] = output
    return df.sort_values("mu_star_rank").reset_index(drop=True)


def sobol_indices(
    names: Sequence[str],
    totals: pd.DataFrame,
    scenario_ids: Sequence[str],
    output: str,
    *,
    seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """First-order, total and second-order Sobol indices from a Saltelli design.

    Returns:
        ``(first_total, second_order)``: per-parameter ``S1, S1_conf, ST, ST_conf`` and
        per-pair ``S2, S2_conf``. A large ``ST - S1`` gap means the parameter acts mostly
        through interactions.
    """
    from SALib.analyze import sobol

    y = _outputs_in_design_order(totals, scenario_ids, output)
    res = sobol.analyze(_problem(names), y, calc_second_order=True, seed=int(seed))
    first = pd.DataFrame(
        {
            "parameter": list(names),
            "S1": res["S1"],
            "S1_conf": res["S1_conf"],
            "ST": res["ST"],
            "ST_conf": res["ST_conf"],
        }
    )
    first["interaction_share"] = (first["ST"] - first["S1"]).clip(lower=0.0)
    first["output"] = output
    pairs = []
    for i, a in enumerate(names):
        for j in range(i + 1, len(names)):
            pairs.append(
                {
                    "parameter_a": a,
                    "parameter_b": names[j],
                    "S2": res["S2"][i, j],
                    "S2_conf": res["S2_conf"][i, j],
                    "output": output,
                }
            )
    return first.sort_values("ST", ascending=False).reset_index(drop=True), pd.DataFrame(pairs)
