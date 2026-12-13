# `floodtwin.calib` — Calibration, Held-Out Validation & Identifiability (Role B)

## Purpose
Implements `technical-specs.md` §5.6–5.7 and Principles P6, P7, P8, P11:
- **P6 guardrail:** `calibrate_ensemble` raises `ValueError` if any event with `role == "heldout"` is passed in, and `evaluate_heldout` rejects any event that was used in calibration.
- **Ensemble acceptance:** returns a `FrozenEnsemble` of acceptable parameter sets (never a single "best" set), serialized with git commit, config hash, and seed before held-out evaluation.
- **P7 identifiability:** classifies every varied parameter strictly into `STRONGLY_CONSTRAINED`, `WEAKLY_CONSTRAINED`, or `NON_IDENTIFIABLE` based on accepted 5–95% range narrowing and Spearman rank correlation with the objective.
- **P8 fair comparison:** `run_fair_comparison` runs official-network (`apply_evidence_status=False, use_connectors=False`) vs. reconciled/uncertainty-aware models under identical rainfall, objective, search budget, events, and seeds.
