# Experiments index (Role C)

Every experiment has a folder `experiments/<exp_id>/` with one `config.yaml`. That config alone is enough to re-run it. Outputs go to `results/<exp_id>/` (not committed), and every step writes a manifest (seed, git commit, config hash, input hashes, software versions).

Experiment classes (P11): **A** = unit test, **B** = synthetic, **C** = historical. Only class C supports claims about predictive performance. Class C needs Gate 1 (KSNDMC 15-min rainfall) first. **Every experiment below is B_synthetic: it tests the method on Role B's synthetic storms and provisional ranges. None of it is validation.**

All runs use `domlur_a25_b13` `network_v2` (version `686ff654f522c87f`), Role B model builder `role_b_v1`, the reconciled model (`apply_evidence_status: true`), and Role A's inferred connectors switched off unless a factor turns them on.

| exp_id | Class | Phase | Purpose | Runs |
|---|---|---|---|---|
| `c001_generator_smoke` | B_synthetic | 1 | Generator smoke test: 32 Sobol samples × 2 storms (specs only) | 0 |
| `c002_envelope` | B_synthetic | 3 | Scenario envelope, flood frequency and robustness per node: 64 LHS samples × 2 storms | 128 |
| `c003_morris` | B_synthetic | 3 | Morris screening of all 12 parameters (12 trajectories), moderate storm | 156 |
| `c004_sweep_rainfall` | B_synthetic | 3 | Monotonicity test: `rainfall_scale` 0.70→1.30 in 5 steps around 8 base samples × 2 storms | 80 |
| `c005_factorial` | B_synthetic | 4 | 2^5 factorial interactions of 5 **provisional** factors on 8 members, moderate storm | 256 |
| `c006_sobol` | B_synthetic | 3 | Sobol indices (S1, ST, S2) for the 6 parameters Morris ranked influential; Saltelli base N = 64, moderate storm | 896 |
| `c007_gnn_dataset` | B_synthetic | 5 | GNN training/test data: LHS of all 12 parameters, fixed topology (connectors off), 1,000 × 2 storms | 2,000 |
| `c009_gnn_screen_pool` | B_synthetic | 5 | Independent screening pool (moderate storm) and clean SWMM timing for the benchmark | 400 |
| `c008_gnn_benchmark` | B_synthetic | 5 | GNN learning curves (baseline vs physics-guided), extrapolation tests, break-even, screening check. No SWMM runs of its own; run with `python -m floodtwin.gnn.run` | 0 |
| `c010_gnn_ablation` | B_synthetic | 5 | GNN ablations over 3 seeds on c007: each physics term alone, both, and no message passing. Run with `python -m floodtwin.gnn.ablation` | 0 |
| `c011_gnn_dataset_large` | B_synthetic | 5 | Larger GNN data set: LHS of all 12 parameters, fixed topology, moderate storm only | 5,000 |
| `c012_gnn_learning_curve` | B_synthetic | 5 | Learning curve to 4,600 training scenarios on c011, break-even, screening on c009. Run with `python -m floodtwin.gnn.run` | 0 |
| `c013_sobol_n256` | B_synthetic | 3 | c006 repeated at base N = 256 (new seed) for tighter Sobol confidence intervals | 3,584 |

Findings are written up in `reports/c_phase3_uncertainty_synthetic.md` (c002–c006) and
`reports/05_gnn_benchmark.md` (c007–c012). Figures: `python -m floodtwin.uncertainty.figures`
and `python -m floodtwin.gnn.figures` write PNGs to `results/<exp_id>/figures/`.

## Re-run
```powershell
$env:PYTHONPATH="src"
python -m floodtwin.uncertainty.experiment --config experiments/<exp_id>/config.yaml
```
Finished runs are reused, so re-running a config only fills in what's missing.
