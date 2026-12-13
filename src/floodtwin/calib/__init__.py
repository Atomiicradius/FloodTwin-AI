"""Role B — Calibration, held-out validation, fair comparison (P8), and identifiability (P7)."""

from floodtwin.calib.identifiability import (
    IdentifiabilityRow,
    analyze_identifiability,
    parameter_tradeoffs,
)
from floodtwin.calib.metrics import (
    classification_metrics,
    composite_objective,
    depth_metrics,
    ensemble_summary,
    evaluate_inundation_against_observations,
    extent_iou,
    timing_error_min,
)
from floodtwin.calib.protocol import (
    CalibrationResult,
    FairComparisonResult,
    FrozenEnsemble,
    calibrate_ensemble,
    evaluate_heldout,
    run_fair_comparison,
)

__all__ = [
    "CalibrationResult",
    "FairComparisonResult",
    "FrozenEnsemble",
    "IdentifiabilityRow",
    "analyze_identifiability",
    "calibrate_ensemble",
    "classification_metrics",
    "composite_objective",
    "depth_metrics",
    "ensemble_summary",
    "evaluate_heldout",
    "evaluate_inundation_against_observations",
    "extent_iou",
    "parameter_tradeoffs",
    "run_fair_comparison",
    "timing_error_min",
]
