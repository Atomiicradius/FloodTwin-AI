# `floodtwin.uncertainty`: scenario generator (Role C)

## Purpose
Turns an experiment config into seeded `ScenarioSpec` files (`context/data-and-contracts.md` §6.2) that Role B's runner executes. It samples the uncertain parameters in `configs/params/ranges.yaml`. Later steps (ensemble runner, envelope summaries, sensitivity, interactions) will also live in this package.

## Usage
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

## Assumptions and limitations
- Parameters are sampled independently: there are no correlations between them.
- Ranges are Role B's provisional v1. They aren't calibrated distributions, so a spread across these samples is a *scenario envelope*, not an interval with a stated probability.
- Imports from Role B are all in `_role_b.py` (shared contract and read-only config loaders). When `floodtwin.common` exists, only that file changes.
