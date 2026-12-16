# Role C review of D-008 (result schemas §6.7 / §6.8) and the Role D scaffold

**Date:** 2026-12-16 · **From:** Role C · **To:** Role D (Sam) · **Status:** for discussion; no Role D file was changed

Role C now writes both result files and validates them with `floodtwin.common.result_schemas`:

- `floodtwin.uncertainty.result_files` writes `ensemble_summary_<event_id>.json` for envelope
  and factorial experiments (c002, c005, c007, c009, c011 in `results/`).
- `floodtwin.gnn.result_files` writes `gnn_benchmark.json` (c008).
- Both drivers write them automatically at the end of a run. Every file passes
  `python -m floodtwin.common.validate ensemble|gnn <file>`.

Role C accepts §6.7 and §6.8 as they stand. Five points are proposed for v2, in order of importance.

## 1. §6.8: the validator rejects any `random` target, even alongside held-out ones

The text says "`random` alone is rejected", but `validate_gnn_benchmark` rejects every target
whose `split` is `random`. In-distribution accuracy is the headline number of a surrogate, and
P10 needs it next to the extrapolation error. **Proposal:** accept `random` targets when at
least one `heldout_event` or `heldout_param_region` target is present. **Until then:**
`targets` holds the held-out tests only, and in-distribution accuracy goes in
`learning_curve` (with extra fields `total_volume_rel_error_median`, `flooded_node_f1`, `n_test`).

## 2. §6.8: verification cost is fixed, but it should grow with N

`T_GNN(N)` treats `t_verification_s` as a constant. P9 requires re-running a share of the
GNN-screened scenarios in SWMM, so verification grows with N. Our benchmark uses
`max(verify_min, verify_fraction · N) · t_single_swmm`. **Proposal:** optional
`verify_fraction` and `verify_min_runs` in `timing`, with `compute_break_even` solving the
piecewise-linear case (`floodtwin.gnn.benchmark.break_even` already does this exactly, and it
is tested against brute force). **Until then:** `t_verification_s` = 20 SWMM runs. c008 gives
`break_even_n` = 2,307 under the schema, against 2,333 under the N-scaled rule. The second
number is in the extra field `break_even_report_n`.

## 3. §6.7: `interaction_effect_m3` and its statistic

The identity `interaction = combined − Σ individual` holds per ensemble member and for means,
but not for medians. Role C reports medians elsewhere (more robust for small ensembles).
**Proposal:** a required `statistic` field (`mean` | `single_member`) on `interactions[]`. The
identity check applies to those; medians go in a separate optional block without the check.
**Until then:** Role C writes means and adds `"statistic": "mean over members"`.

## 4. §6.7: definition of `downstream_worsened_nodes` for global factors

For a global factor (rainfall, roughness, connectors) there is no single downstream set.
**Proposal:** define it as "nodes outside the factor's target whose flood volume rose by more
than the flood threshold in at least one member", with the threshold in the file. Role C
already uses this definition and states it in `limitations`.

## 5. Dependencies for Role C code (`pyproject.toml`)

Role C code needs `SALib` (sensitivity), `torch` (GNN, CPU build is enough) and optionally
`psutil` (peak memory in GNN manifests). None of these are in any extra yet, so the `full` CI
job would fail on `tests/uncertainty` (SALib import) and skip `tests/gnn`. **Proposal:** an
`ml` extra, `["SALib>=1.4", "torch>=2.1", "psutil>=5.9"]`, with `all` including it.

## Already done on the Role C side

- `floodtwin.uncertainty._role_b` now imports `ScenarioSpec`, `Modification`,
  `EXP_CLASS_VALUES`, hashing and git/software helpers from `floodtwin.common`. Only Role B's
  config loaders (`ranges.yaml`, `events.yaml`) still come from `floodtwin.swmm`. All Role C
  tests pass, including the class B integration test that runs SWMM through `run_scenario`.
- Role C code passes ruff 0.6.9 and black 24.8.0 with the repository config, with no exclusions.
- Decision numbering: Role C's proposal is D-009 (D-007/D-008 are Role D's).
