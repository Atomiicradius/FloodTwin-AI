# Phase 5 — GNN surrogate benchmark (Role C, B_synthetic)

**Experiment class: B_synthetic.** Synthetic storms (`20260101_domlur_syn_mod`, 80 mm;
`20260102_domlur_syn_ext`, 130 mm) and Role B's provisional `ranges.yaml`. This tests whether
the *method* works on this network. It is not validation, and it says nothing about real floods
(P11). Gate 1 (KSNDMC 15-min rainfall) is still not met.

**Status: preliminary.** All runs were made from a working tree with uncommitted changes
(`git_dirty: true`, base commit `ef02fc1`). They must be re-run from a clean commit before any
number here is quoted in a deliverable.

**P9 applies throughout.** The GNN is a screening tool. Every conclusion still comes from SWMM.

## 1. Set-up

| Item | Value |
|---|---|
| Graph | `network_v2` (version `686ff654f522c87f`), mapped links only: 69 nodes, 62 links, 124 directed edges (each link used both ways) |
| Topology | Fixed: connectors off, no unblocking (Role B `mapped_only`). Topology-changing scenarios are **out of scope** |
| Inputs | Node: elevation, log upstream area, sink depth, outfall flag, degree. Edge: log length, DEM drop, slope, hierarchy and evidence-status one-hots, direction. Global: 12 parameters scaled to [0, 1], scaled rainfall total and peak |
| Targets | Per-node `log1p(flood volume)` and surcharge flag |
| Model | 4 message-passing layers, 64 hidden units, softplus volume head (so volume can never be negative). One fixed setting; no hyper-parameter search |
| Variants | **baseline**: prediction loss only. **physics**: + flooded⇒surcharged consistency + "less rain ⇒ no more total flooding" (justified in `src/floodtwin/gnn/README.md`) |
| Data | c007: 2,000 SWMM runs (LHS, 1,000 per storm). Split (seed 20261221): 200 test, 200 validation, up to 1,600 training |
| Screening pool | c009: 400 new SWMM runs, moderate storm, separate seed |
| Machine | Windows 11 laptop. SWMM run 12 at a time; PyTorch 2.15 CPU, 12 threads |

Every model is one training run with one seed (20261222). Differences smaller than seed-to-seed
noise (not measured) mean nothing.

## 2. Accuracy (random split, 200 test scenarios = 13,800 node values)

| n_train | variant | node MAE (m³) | MAE on flooded nodes (m³) | total-volume error, median | total-volume error, p90 | flooded-node F1 | train time (s) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 200 | baseline | 5,116 | 7,320 | 7.8 % | 20.5 % | 0.983 | 26 |
| 200 | physics | 4,559 | 6,522 | 7.6 % | 19.8 % | 0.985 | 74 |
| 500 | baseline | 3,374 | 4,829 | 6.0 % | 14.8 % | 0.989 | 95 |
| 500 | physics | 3,236 | 4,631 | 6.3 % | 15.3 % | 0.990 | 141 |
| 1,000 | baseline | 2,576 | 3,687 | 5.1 % | 11.6 % | 0.992 | 170 |
| 1,000 | physics | 2,096 | 3,000 | 4.2 % | 8.9 % | 0.992 | 426 |
| 1,600 | baseline | **1,892** | 2,708 | **3.5 %** | 8.4 % | 0.993 | 241 |
| 1,600 | physics | 2,168 | 3,103 | 4.4 % | 9.8 % | 0.993 | 458 |

Mean true total flood volume on the test set is 2.04 million m³.

- Error keeps falling with more data. The curve has not flattened at 1,600 scenarios.
- **The physics terms give no consistent gain.** Physics is ahead at 200 and 1,000, behind at
  1,600, and costs 1.5–2.7× the training time. Single seeds cannot separate the two.
- The terms are almost never needed. The baseline already predicts "less rain, more total
  flooding" in 0 % of test scenarios. It predicts "flooded but not surcharged" for 0.07–0.5 % of
  node values; the physics term cuts that to 0.02–0.09 %.

## 3. Extrapolation (what it cannot do)

| Test | variant | n_train | n_test | total-volume error, median | node MAE (m³) |
|---|---|---:|---:|---:|---:|
| Unseen storm: train on 80 mm, test on 130 mm | baseline | 812 | 1,000 | **33.3 %** | 12,135 |
| Unseen storm | physics | 812 | 1,000 | 32.2 % | 11,557 |
| Unseen rainfall level: train `rainfall_scale ≤ 1.2`, test > 1.2 | baseline | 1,334 | 332 | 5.7 % | 3,560 |
| Unseen rainfall level | physics | 1,334 | 332 | 3.6 % | 2,597 |

- **The surrogate does not transfer to a storm it has not seen.** Error is six to ten times higher than in-distribution.
  With only two storms, the rainfall-total and peak inputs barely vary, so the model cannot
  learn how storm shape matters. A real use needs training data from every storm it will be
  asked about. Realistically, that means one surrogate per design event.
- Going 10 % beyond the trained rainfall range costs little (3.6–5.7 %). Here, the physics
  variant did better, but this is one seed.

## 4. Cost and break-even (P10)

Costs are wall-clock time on this laptop, with SWMM run 12 in parallel as in every ensemble. One
SWMM run takes 6.9 s alone (median), or **0.56 s per run** with 12 in parallel (measured on c009
while nothing else ran). GNN inference takes **0.2 ms per scenario**, about 3,000× faster.

Break-even is the smallest N where GNN total time beats SWMM:
T_GNN(N) = training-data runs (n_train + 200 validation) + training + N × inference + SWMM
re-verification of max(20, 2 % of N) scenarios.

| n_train | variant | training data (s) | training (s) | **break-even N\*** |
|---:|---|---:|---:|---:|
| 200 | baseline | 224 | 26 | 467 |
| 500 | baseline | 392 | 95 | 890 |
| 1,000 | baseline | 672 | 170 | 1,535 |
| 1,600 | baseline | 1,008 | 241 | **2,278** |
| 1,600 | physics | 1,008 | 458 | 2,672 |

The test-set scenarios are not counted as training cost, which slightly favours the GNN.

**What this means here.** All of Phases 3–4 (c002–c006) used about 1,500 SWMM runs, below
break-even for any GNN accurate to within 5 %. Most of those runs changed topology (c005) or
needed exact Sobol/Morris designs, which the surrogate cannot do in v1. **For the current
workload the GNN does not pay off.** It would pay off only for a single-storm, fixed-topology
study needing more than about 2,300 scenarios. One example is a dense Sobol design (around
3,600 runs) for one design storm, and even then every finding is re-checked in SWMM.

## 5. Screening check against SWMM (c009, 400 scenarios not used in training)

Model: physics variant, 1,600 training scenarios. The SWMM results for all 400 pool scenarios
already exist, so every GNN pick is checked against SWMM directly.

| Check | Result |
|---|---|
| Rank correlation of total flood volume (Spearman) | 0.979 |
| Of the 20 worst scenarios by GNN, how many are among SWMM's worst 20 | 15 (75 %) |
| Total-volume error on those 20, median | 3.0 % |
| GNN time to screen 400 scenarios | 0.10 s |

The GNN finds most of the worst cases but misses a quarter of them. Used as a screen, it should
pass on a wider set (for example the top 50) for SWMM to rank, never its own top 20.

## 6. Verdict for the GNN go/no-go decision

- **Earns its place?** Only conditionally. It is fast and accurate in-distribution (3.5 % median
  total-volume error, F1 0.99 for which nodes flood). But break-even is about 2,300 scenarios,
  it fails on an unseen storm, and it cannot represent the topology counterfactuals that carry
  the project's main questions.
- **Recommendation:** keep it as an optional screening tool for large single-storm,
  fixed-topology studies, and do not build later phases on it. If Phase 6 has no such study,
  drop it and report these numbers as the reason (P10).
- **Physics-guided variant:** no demonstrated benefit. Report it as "no consistent difference
  at one seed", not as an improvement.

## 7. Assumptions and limitations

| Label | Item |
|---|---|
| ASSUMED | Parameter ranges are Role B's provisional `ranges.yaml` (see `c_ranges_review.md`) |
| ASSUMED | Synthetic storms only; real 15-min rainfall not available (Gate 1) |
| ASSUMED | Verification share 2 % of screened scenarios, minimum 20 (`c008` config) |
| LIMITATION | One seed per model; no confidence intervals on GNN errors |
| LIMITATION | Fixed topology; per-node totals only (no hydrographs, no extents; P5) |
| LIMITATION | Timings are for one laptop; break-even scales with the SWMM/inference cost ratio |
| LIMITATION | Dirty working tree; clean re-run needed |

Prior art (Zhang 2024, Li 2025 and others in `context/reference/prior-art-note.md`) already uses
GNN surrogates for urban drainage. Nothing here is claimed as new (P15).

## 8. Reproduce

```powershell
$env:PYTHONPATH="src"
python -m floodtwin.uncertainty.experiment --config experiments/c007_gnn_dataset/config.yaml --results-dir <dir outside OneDrive>
python -m floodtwin.uncertainty.experiment --config experiments/c009_gnn_screen_pool/config.yaml --results-dir <same dir>
python -m floodtwin.gnn.run --config experiments/c008_gnn_benchmark/config.yaml   # point *_dir at <same dir>
```

The full run folders (about 1.2 GB) live outside the repository. `results/` keeps only the
tables, manifests and `nodes.parquet` files.
