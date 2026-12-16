"""Parameter identifiability and trade-off analysis (technical-specs.md §5.7, Principle P7).

Classifies each calibrated parameter strictly using the contract vocabulary
(``data-and-contracts.md`` §7.5):
- ``STRONGLY_CONSTRAINED``
- ``WEAKLY_CONSTRAINED``
- ``NON_IDENTIFIABLE``
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from floodtwin.swmm.contracts import IDENTIFIABILITY_VALUES
from floodtwin.swmm.params import ParameterRange


@dataclass(frozen=True)
class IdentifiabilityRow:
    """Identifiability diagnosis for a single hydraulic parameter."""

    parameter: str
    unit: str
    provenance: str
    prior_min: float
    prior_max: float
    accepted_p05: float
    accepted_median: float
    accepted_p95: float
    range_ratio: float
    spearman_rho: float
    spearman_p: float
    identifiability: str
    evidence_note: str

    def __post_init__(self) -> None:
        if self.identifiability not in IDENTIFIABILITY_VALUES:
            raise ValueError(
                f"Invalid identifiability {self.identifiability!r}; "
                f"must be in {sorted(IDENTIFIABILITY_VALUES)}"
            )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_identifiability(
    all_samples: pd.DataFrame,
    accepted_samples: pd.DataFrame,
    objectives: np.ndarray | list[float],
    ranges: dict[str, ParameterRange],
    ident_cfg: dict[str, Any] | None = None,
) -> list[IdentifiabilityRow]:
    """Classify each parameter's identifiability from calibration search results.

    Uses two complementary signals:
    1. **Posterior-like range narrowing:**
       ``range_ratio = (accepted_p95 - accepted_p05) / (prior_max - prior_min)``.
    2. **Objective sensitivity:** Spearman rank correlation ``|rho|`` between the
       parameter and the calibration objective across all ``N_cal`` runs.

    Args:
        all_samples: DataFrame of all ``N_cal`` sampled parameter sets.
        accepted_samples: Subset DataFrame of accepted parameter sets.
        objectives: Objective values corresponding to ``all_samples``.
        ranges: Prior ``ParameterRange`` dictionary from ``configs/params/ranges.yaml``.
        ident_cfg: Thresholds from ``configs/swmm.yaml -> calibration.identifiability``.

    Returns:
        List of ``IdentifiabilityRow`` sorted by ``range_ratio`` ascending.
    """
    cfg = ident_cfg or {}
    strong_thr = float(cfg.get("strongly_constrained_ratio", 0.40))
    weak_thr = float(cfg.get("weakly_constrained_ratio", 0.75))
    min_rho = float(cfg.get("min_spearman_abs", 0.30))

    obj = np.asarray(objectives, dtype=np.float64)
    rows: list[IdentifiabilityRow] = []

    for name, pr in sorted(ranges.items()):
        if name not in all_samples.columns or name not in accepted_samples.columns:
            continue
        prior_span = pr.max_val - pr.min_val
        if prior_span <= 0.0:
            continue
        acc_vals = accepted_samples[name].to_numpy(dtype=np.float64)
        all_vals = all_samples[name].to_numpy(dtype=np.float64)
        if acc_vals.size == 0 or np.allclose(all_vals, all_vals[0]):
            continue

        p05 = float(np.percentile(acc_vals, 5))
        med = float(np.median(acc_vals))
        p95 = float(np.percentile(acc_vals, 95))
        ratio = float(np.clip((p95 - p05) / prior_span, 0.0, 1.0))

        if all_vals.size >= 3 and np.std(all_vals) > 0 and np.std(obj) > 0:
            rho, pval = spearmanr(all_vals, obj)
            rho_f = float(rho) if np.isfinite(rho) else 0.0
            pval_f = float(pval) if np.isfinite(pval) else 1.0
        else:
            rho_f, pval_f = 0.0, 1.0

        if ratio <= strong_thr and abs(rho_f) >= min_rho:
            label = "STRONGLY_CONSTRAINED"
            note = f"Accepted 5-95% span narrowed to {ratio*100:.0f}% of prior; |rho|={abs(rho_f):.2f}"
        elif ratio <= weak_thr or abs(rho_f) >= min_rho:
            label = "WEAKLY_CONSTRAINED"
            note = f"Moderate narrowing ({ratio*100:.0f}% of prior) or sensitivity (|rho|={abs(rho_f):.2f})"
        else:
            label = "NON_IDENTIFIABLE"
            note = f"Accepted span covers {ratio*100:.0f}% of prior with weak sensitivity (|rho|={abs(rho_f):.2f})"

        rows.append(
            IdentifiabilityRow(
                parameter=name,
                unit=pr.unit,
                provenance=pr.provenance,
                prior_min=round(pr.min_val, 5),
                prior_max=round(pr.max_val, 5),
                accepted_p05=round(p05, 5),
                accepted_median=round(med, 5),
                accepted_p95=round(p95, 5),
                range_ratio=round(ratio, 4),
                spearman_rho=round(rho_f, 4),
                spearman_p=round(pval_f, 4),
                identifiability=label,
                evidence_note=note,
            )
        )

    # Derived combined product for confounded DISPUTED-link parameters (P7, reports/c_ranges_review.md #2):
    # SWMM sees only effective_disputed_capacity = status_capacity_factor * (1 - blockage_fraction).
    if (
        "status_capacity_factor" in all_samples.columns
        and "blockage_fraction" in all_samples.columns
        and "status_capacity_factor" in ranges
        and "blockage_fraction" in ranges
    ):
        all_eff = all_samples["status_capacity_factor"].to_numpy(dtype=np.float64) * (
            1.0 - all_samples["blockage_fraction"].to_numpy(dtype=np.float64)
        )
        acc_eff = accepted_samples["status_capacity_factor"].to_numpy(dtype=np.float64) * (
            1.0 - accepted_samples["blockage_fraction"].to_numpy(dtype=np.float64)
        )
        pr_cap = ranges["status_capacity_factor"]
        pr_blk = ranges["blockage_fraction"]
        eff_min = pr_cap.min_val * (1.0 - pr_blk.max_val)
        eff_max = pr_cap.max_val * (1.0 - pr_blk.min_val)
        if acc_eff.size > 0 and eff_max > eff_min and not np.allclose(all_eff, all_eff[0]):
            p05 = float(np.percentile(acc_eff, 5))
            med = float(np.median(acc_eff))
            p95 = float(np.percentile(acc_eff, 95))
            ratio = float(np.clip((p95 - p05) / (eff_max - eff_min), 0.0, 1.0))
            if all_eff.size >= 3 and np.std(all_eff) > 0 and np.std(obj) > 0:
                rho, pval = spearmanr(all_eff, obj)
                rho_f = float(rho) if np.isfinite(rho) else 0.0
                pval_f = float(pval) if np.isfinite(pval) else 1.0
            else:
                rho_f, pval_f = 0.0, 1.0
            if ratio <= strong_thr and abs(rho_f) >= min_rho:
                label = "STRONGLY_CONSTRAINED"
            elif ratio <= weak_thr or abs(rho_f) >= min_rho:
                label = "WEAKLY_CONSTRAINED"
            else:
                label = "NON_IDENTIFIABLE"
            rows.append(
                IdentifiabilityRow(
                    parameter="effective_disputed_capacity",
                    unit="fraction",
                    provenance="ASSUMED",
                    prior_min=round(eff_min, 5),
                    prior_max=round(eff_max, 5),
                    accepted_p05=round(p05, 5),
                    accepted_median=round(med, 5),
                    accepted_p95=round(p95, 5),
                    range_ratio=round(ratio, 4),
                    spearman_rho=round(rho_f, 4),
                    spearman_p=round(pval_f, 4),
                    identifiability=label,
                    evidence_note=(
                        "Derived product status_capacity_factor * (1 - blockage_fraction) "
                        f"(individual terms confounded in SWMM; span={ratio*100:.0f}%, |rho|={abs(rho_f):.2f})"
                    ),
                )
            )

    rows.sort(key=lambda r: (r.range_ratio, -abs(r.spearman_rho)))
    return rows


def parameter_tradeoffs(accepted_samples: pd.DataFrame, param_names: list[str] | None = None) -> pd.DataFrame:
    """Compute Spearman correlation matrix among accepted parameters to expose equifinality trade-offs."""
    cols = param_names or list(accepted_samples.columns)
    cols = [c for c in cols if c in accepted_samples.columns and accepted_samples[c].nunique() > 1]
    if len(cols) < 2 or len(accepted_samples) < 3:
        return pd.DataFrame(index=cols, columns=cols, dtype=float)
    return accepted_samples[cols].corr(method="spearman").round(4)
