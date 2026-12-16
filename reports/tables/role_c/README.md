# Role C summary tables (small copies of `results/`)

`results/` is gitignored, so these are copies of the small summary files from Role C's runs, laid out like
`results/<exp_id>/`. Copy a folder into `results/` to use it the same way.

**Every number here is `B_synthetic`** (two synthetic design storms, provisional parameter ranges). They test the
method only. They are not validation and not a statement about real flooding (P11).

| Folder | What it is | Main file |
|---|---|---|
| `c002_envelope` | Scenario envelope, 64 LHS scenarios x 2 storms | `ensemble_summary_<event>.json` (§6.7) |
| `c003_morris` | Morris screening, 12 parameters | `morris_*.csv` |
| `c005_factorial` | 2^5 factorial interactions, 8 members | `ensemble_summary_20260101_domlur_syn_mod.json` (§6.7, `interactions[]`, `counterfactuals[]`) |
| `c008_gnn_benchmark` | GNN accuracy, extrapolation, cost, break-even | `gnn_benchmark.json` (§6.8) |
| `c010_gnn_ablation`, `c010b_no_graph_long` | GNN ablations over 3 seeds | `ablation_summary.csv` |
| `c012_gnn_learning_curve` | GNN learning curve to 4,600 scenarios, one storm | `gnn_metrics.csv`, `break_even.csv` |
| `c013_sobol_n256` | Sobol indices, N = 256 (3,584 runs) | `sobol_*.csv` |

The §6.7 and §6.8 files pass `python -m floodtwin.common.validate ensemble|gnn <file>`.
Full write-ups: `reports/c_phase3_uncertainty_synthetic.md` and `reports/05_gnn_benchmark.md`.

**Edit made to the copies:** in `c008_gnn_benchmark/gnn_manifest.json`, the dataset paths pointed at a
local scratch folder; they were replaced with `results/<exp_id>/...`. Nothing else differs from the originals.
