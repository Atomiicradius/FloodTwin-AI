# floodtwin.gnn — GNN surrogate for SWMM (Role C, Phase 5)

A speed-up surrogate that must earn its place (P10). It is reported with runtime,
error, training cost and break-even count, or it is dropped. **It never replaces SWMM for
counterfactual or engineering conclusions (P9):** every scenario it screens is re-run in
SWMM before anyone reads the result.

| Module | What it does |
|---|---|
| `graph.py` | Fixed graph from Role A's `gnn_*_features.parquet` (mapped links only, both directions) and per-scenario arrays from a Role C ensemble (`nodes.parquet`, `run_specs.csv`). No torch. |
| `model.py` | `FloodGNN`: edge-conditioned message passing in plain PyTorch on the fixed graph; softplus volume head (so volume can never be negative) and a surcharge head. `loss_terms` adds optional physics terms. |
| `train.py` | Seeded training with early stopping; `predict` (timed inference); `evaluate` (errors, sizes, physics-violation rates). |
| `benchmark.py` | Cost model and exact break-even scenario count N*, verification runs included. |
| `run.py` | Phase 5 driver: learning curves, extrapolation tests (optional), break-even, SWMM re-verification of screened scenarios. |
| `ablation.py` | Ablations over repeated seeds: each named run changes one loss term or removes message passing (`n_layers: 0`). |
| `provenance.py` | Manifest fields shared by both drivers (git, versions, input-file hashes, hardware, peak memory) and `resolve_dir`. |
| `figures.py` | Report figures: learning curve, extrapolation, cost curves with break-even, screening scatter, ablation. |
| `result_files.py` | Writes `gnn_benchmark.json` (data-and-contracts §6.8), validated with `floodtwin.common.result_schemas`; called at the end of `run.py`. See `reports/c_d008_schema_review.md` for how the fields map. |

## Physics terms (physics-guided variant only)

Each term is justified by this model's behaviour, not by general hydraulics:

- **consistency**: Role B's runner marks every flooding node as surcharged, so the model is
  penalised for predicting "flooded but not surcharged".
- **monotone_rain**: in c004 the *catchment total* rose with rainfall in 16/16 sweeps, so
  lowering rainfall by 10 % (in every rain input together) must not raise the predicted total.
  This is not imposed per node, because one node was non-monotonic.

## Scope (v1)

- Topology is fixed: `network_v2` mapped links, connectors off (Role B's `mapped_only`).
  Scenarios that change topology (unblocking, connectors) are **out of scope**; use SWMM.
- Targets: per-node flood volume and surcharge flag. There are no hydrographs and no flood
  extents (P5: those need surface spreading, which works on SWMM output only).
- One fixed architecture and setting; no hyper-parameter sweep (the fallback in the plan).

## Running

```powershell
$env:PYTHONPATH="src"
python -m floodtwin.uncertainty.experiment --config experiments/c007_gnn_dataset/config.yaml
python -m floodtwin.uncertainty.experiment --config experiments/c009_gnn_screen_pool/config.yaml
python -m floodtwin.gnn.run --config experiments/c008_gnn_benchmark/config.yaml --data-root <dir>
python -m floodtwin.gnn.ablation --config experiments/c010_gnn_ablation/config.yaml --data-root <dir>
python -m floodtwin.gnn.figures --exp-dir results/c008_gnn_benchmark
```

`--data-root <dir>` reads every config path `results/<exp>` from `<dir>/<exp>`, so the committed
configs work unchanged when the large ensembles live outside the repository.

Run c009 with nothing else on the machine: its run timestamps are SWMM's cost per run in the
benchmark. Keep `results/` out of OneDrive-synced folders (`--results-dir`), because syncing
thousands of small run files slowed SWMM down noticeably.

Requires `torch` (CPU build is enough). The tests skip themselves if torch is missing.
