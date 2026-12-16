# `floodtwin.uncertainty`: scenarios, ensembles, sensitivity and interactions (Role C)

## Purpose
- `generator.py`, `sampling.py`, `generate.py`: turn an experiment config into seeded `ScenarioSpec` files (`context/data-and-contracts.md` §6.2), sampling the uncertain parameters in `configs/params/ranges.yaml`.
- `ensemble.py`: runs specs in parallel through Role B's `run_scenario`, one process and one folder per run. Resumable; failures are recorded, never dropped.
- `summary.py`: scenario envelopes (P13 wording), flood frequency, robustness labels, and a monotonicity test based on one-at-a-time sweeps.
- `sensitivity.py`: Morris screening and Sobol indices (SALib), computed in the unit hypercube.
- `interactions.py`: 2^k factorial counterfactuals with individual, combined, interaction and pairwise effects, exact Shapley values, permutation Shapley for k > 6, and per-node effects to catch downstream worsening.
- `experiment.py`: runs one whole experiment (generate → run → analyse) from one config file.
- `figures.py`: report figures for an experiment folder, chosen by its analysis type (`python -m floodtwin.uncertainty.figures --exp-dir results/<exp_id>`); PNGs go to `results/<exp_id>/figures/`.
- `result_files.py`: writes `ensemble_summary_<event_id>.json` (data-and-contracts §6.7) for envelope and factorial experiments, validated with `floodtwin.common.result_schemas`; called automatically at the end of `experiment.py`.

Thresholds (envelope quantiles, flood threshold, robustness cut-offs, tolerances) live in `configs/uncertainty.yaml`.

## Run an experiment
```powershell
$env:PYTHONPATH="src"
python -m floodtwin.uncertainty.experiment --config experiments/c002_envelope/config.yaml
```
`analysis.type`: `envelope`, `morris` (generator `method: morris`), `sobol` (`method: saltelli`), `sweep` (`param`, `values`), `factorial` (`factors`). Outputs go to `results/<exp_id>/`: CSV tables, `nodes.parquet`, per-run folders in `runs/`, and `experiment_manifest.json`.

## Generate specs only
```powershell
$env:PYTHONPATH="src"
python -m floodtwin.uncertainty.generate --config experiments/c001_generator_smoke/config.yaml
```
Output, under `results/<exp_id>/scenarios/` (not committed):
- `specs/<scenario_id>.yaml`: one spec each, runnable with `python -m floodtwin.swmm.run --scenario <file> --out-dir <dir>`.
- `scenarios.csv`: one row per scenario, with the seed and every parameter value.
- `manifest.json`: git commit, config hash, input file hashes, seed, software versions.

## Config (`generator:` block)
| Key | Meaning |
|---|---|
| `exp_id`, `exp_class` | Experiment id and class (`A_unit` / `B_synthetic` / `C_historical`) |
| `catchment_id`, `event_ids` | Each parameter sample runs on every listed event (paired design) |
| `method` | `lhs`, `sobol` (n must be a power of 2), `saltelli` (for Sobol indices; gives N·(2d+2) rows), `random` |
| `n_samples`, `seed` | Sample count and master seed; each scenario's seed is derived from the master seed |
| `vary` / `fixed` | Parameters to sample, or to pin. Any parameter that is neither sits at its range midpoint, as in Role B's `sample_lhs` |
| `modifications` | `Modification`s applied to every scenario |
| `network_version` or `network_path` | Network hash (16 hex characters), or the GeoPackage to hash |
| `model_version` | Version of Role B's model builder (currently `role_b_v1`) |
| `fixed_topology` | Default `true`: refuses `connection` and `invert_slope_direction` modifications |
| `allow_heldout` | Default `false`: held-out events are refused (P6) |

## Guards
- An event's class in `configs/events.yaml` must match `exp_class` (P11).
- Held-out events are refused unless `allow_heldout: true`. Set it only for the single frozen-model evaluation.
- Events without a rainfall series (`rainfall_available: false`) are refused, so historical runs are blocked until Gate 1 passes.
- A distribution the generator doesn't know raises an error instead of falling back to uniform. Supported: `uniform`, `loguniform`.

## Interpreting results
- Envelopes and flood frequencies describe spread across Role B's *provisional* ranges. They are not probabilities or confidence intervals.
- Sensitivity indices describe the model within those ranges, not the real catchment.
- In factorial tables, Δ > 0 means the factor combination reduced flooding. Before naming a dominant factor, check the `interaction` and `pairwise_interaction` rows (P12).
- Every number comes from SWMM runs (P9). Until Gate 1 passes, all experiments are `B_synthetic` (P11).

## Assumptions and limitations
- Parameters are sampled independently: there are no correlations between them.
- Ranges are Role B's provisional v1. They aren't calibrated distributions, so a spread across these samples is a *scenario envelope*, not an interval with a stated probability.
- Imports from Role B are all in `_role_b.py` (shared contract and read-only config loaders). When `floodtwin.common` exists, only that file changes.
