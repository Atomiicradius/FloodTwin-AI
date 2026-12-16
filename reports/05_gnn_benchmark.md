# Phase 5 — GNN surrogate benchmark (Role C, B_synthetic)

**Date:** 2026-12-13 · **Owner:** Role C · **Gate 4 deliverable (provisional)**

**Experiment class: B_synthetic.** Synthetic storms (`20260101_domlur_syn_mod`, 80 mm;
`20260102_domlur_syn_ext`, 130 mm) and Role B's provisional `ranges.yaml` v1. This tests whether
the *method* works on this network. It is not validation, and it says nothing about real floods
(P11). Gate 1 (KSNDMC 15-min rainfall) is still not met.

**Provenance:** every number below comes from runs at clean commit `9081e1e` (`git_dirty: false`),
made from a separate worktree so that no edit could touch a running experiment. The SWMM
training data (c007) was made at clean commit `b07f330` and is bit-identical to the first run.
Figures: `results/<exp_id>/figures/` (`python -m floodtwin.gnn.figures --exp-dir …`).

**P9 applies throughout.** The GNN is a screening tool. Every conclusion still comes from SWMM.

## 1. Set-up — **Model assumption**

| Item | Value |
|---|---|
| Graph | `network_v2` (version `686ff654f522c87f`), mapped links only: 69 nodes, 62 links, 124 directed edges (each link used both ways) |
| Topology | Fixed: connectors off, no unblocking (Role B `mapped_only`). Topology-changing scenarios are **out of scope** |
| Inputs | Node: elevation, log upstream area, sink depth, outfall flag, degree. Edge: log length, DEM drop, slope, hierarchy and evidence-status one-hots, direction. Global: 12 parameters scaled to [0, 1], scaled rainfall total and peak |
| Targets | Per-node `log1p(flood volume)` and surcharge flag |
| Model | 4 message-passing layers, 64 hidden units, 118,594 parameters; softplus volume head (so volume can never be negative). One fixed setting; no hyper-parameter search |
| Variants | **baseline**: prediction loss only. **physics**: + flooded⇒surcharged consistency + "less rain ⇒ no more total flooding" (each justified in `src/floodtwin/gnn/README.md`) |
| Data | c007: 2,000 SWMM runs (LHS of all 12 parameters, 1,000 per storm). Split (seed 20261221): 200 test, 200 validation, up to 1,600 training. c011: 5,000 more runs, moderate storm only (§3) |
| Screening pool | c009: 400 new SWMM runs, moderate storm, separate seed, never used in training |
| Machine | Windows 11 laptop, AMD CPU with 16 logical cores, no GPU. SWMM run 12 at a time; PyTorch 2.15 CPU with 12 threads; peak memory about 0.8 GB |

**Run-to-run noise.** Training on CPU is not bit-reproducible: multithreaded scatter-adds sum in
varying order, and small differences grow over training. Three runs of the same c008 config
gave a median total-volume error of 3.5–3.7 % for the 1,600-scenario baseline and 4.2–5.1 % for
the 1,000-scenario baseline. **Differences between single runs smaller than about one
percentage point mean nothing.** c010 (§4) measures the seed spread directly.

## 2. Accuracy and learning curve (c008, random split, 200 test scenarios = 13,800 node values) — **Simulation result**

| n_train | variant | node MAE (m³) | MAE on flooded nodes (m³) | total-volume error, median | total-volume error, p90 | flooded-node F1 | train time (s) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 200 | baseline | 5,116 | 7,320 | 7.8 % | 20.5 % | 0.983 | 26 |
| 200 | physics | 4,559 | 6,522 | 7.6 % | 19.8 % | 0.985 | 77 |
| 500 | baseline | 3,374 | 4,829 | 6.0 % | 14.8 % | 0.989 | 93 |
| 500 | physics | 3,236 | 4,631 | 6.3 % | 15.3 % | 0.989 | 136 |
| 1,000 | baseline | 2,337 | 3,344 | 4.5 % | 10.5 % | 0.993 | 213 |
| 1,000 | physics | 2,057 | 2,945 | 4.1 % | 8.9 % | 0.992 | 348 |
| 1,600 | baseline | **1,918** | 2,746 | **3.7 %** | 8.6 % | 0.993 | 272 |
| 1,600 | physics | 2,244 | 3,212 | 4.5 % | 10.3 % | 0.993 | 435 |

Mean true total flood volume on the test set is 2.04 million m³.

- Error keeps falling with more data and has not flattened at 1,600 scenarios (§3 extends this).
- "Which nodes flood" is learned early: F1 is above 0.98 from 200 scenarios on. Volumes need
  much more data.

## 3. Learning curve to 4,600 scenarios on one storm (c011 data, c012) — **Simulation result**

c011: 5,000 new SWMM runs on the moderate storm only (LHS of all 12 parameters, seed 20261226,
all `status: ok`). c012: baseline variant, split seed 20261227, 200 test and 200 validation
scenarios, one training seed. Clean commit `721e965`.

| n_train | node MAE (m³) | MAE on flooded nodes (m³) | total-volume error, median | total-volume error, p90 | flooded-node F1 | train time (s) | break-even N\* |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 200 | 3,091 | 4,654 | 6.5 % | 17.8 % | 0.983 | 32 | 479 |
| 1,000 | 1,208 | 1,819 | 2.8 % | 8.2 % | 0.991 | 225 | 1,635 |
| 2,000 | 1,056 | 1,591 | 2.3 % | 6.0 % | 0.992 | 267 | 2,732 |
| 4,600 | **764** | 1,151 | **1.5 %** | 4.5 % | 0.995 | 748 | **6,264** |

Mean true total flood volume on this test set is 1.38 million m³ (moderate storm only).

- **Error keeps falling up to 4,600 scenarios** and has still not flattened.
- **One storm is easier than two.** At 1,000 training scenarios, the single-storm model reaches
  2.8 %, against 4.1–4.5 % for the two-storm data in §2. This supports training one surrogate
  per design storm (§5).
- **Accuracy costs break-even.** Each extra training scenario is a SWMM run, so the most
  accurate model only pays off past about 6,300 scenarios. Choose the training size from the
  accuracy the study needs, not the largest available.

## 4. Ablations over three seeds (c010, 1,000 training scenarios, same split) — **Simulation result**

Each row is the mean over 3 training seeds (± standard deviation, min–max in brackets).

| Variant | total-volume error, median | node MAE (m³) | "flooded but not surcharged" (share of node values) | train time (s) |
|---|---|---|---|---:|
| baseline | 4.3 ± 0.5 % (3.9–4.8) | 2,236 ± 211 | 0.10 % | 200 |
| physics (both terms) | 4.3 ± 0.4 % (3.9–4.8) | 2,169 ± 133 | 0.05 % | 310 |
| consistency term only | 4.5 ± 0.4 % (4.1–4.8) | 2,359 ± 73 | 0.07 % | 149 |
| rainfall term only | 4.8 ± 0.4 % (4.4–5.2) | 2,456 ± 364 | 0.16 % | 355 |
| no message passing (per-node model, 300-epoch cap) | 8.8 ± 1.2 % (7.4–9.8) | 8,605 ± 456 | 4.0 % | 38 |
| no message passing, trained to convergence (c010b, 750–832 epochs) | 6.7 ± 1.1 % (5.6–7.8) | 7,661 ± 594 | 3.3 % | 163 |

- **Physics terms: no accuracy gain.** Every physics variant lies within the baseline's seed
  spread. The consistency term halves the rare "flooded but not surcharged" predictions
  (0.10 % → 0.05 %) and costs about 1.5× the training time. The rainfall term never fires: no
  model, with or without it, predicted more total flooding for less rain in any test scenario.
  Report the physics-guided variant as "no measurable difference", never as an improvement.
- **The graph matters.** A per-node model that sees the same node and global inputs but not
  the drains has 3.4× the per-node error and about 1.6× the total-volume error, even trained to
  convergence. It also breaks the flooded⇒surcharged rule 30–40× more often. Message passing
  earns its cost (118,594 against 15,682 parameters).
- c010b was run from the same clean commit with a supplementary config (stored in its
  manifest), because the 300-epoch cap stopped every per-node run early.

## 5. Extrapolation (what it cannot do) — **Simulation result / Limitation**

| Test | variant | n_train | n_test | total-volume error, median | node MAE (m³) |
|---|---|---:|---:|---:|---:|
| Unseen storm: train on 80 mm, test on 130 mm | baseline | 812 | 1,000 | **33.3 %** | 12,134 |
| Unseen storm | physics | 812 | 1,000 | 32.2 % | 11,496 |
| Unseen rainfall level: train `rainfall_scale ≤ 1.2`, test > 1.2 | baseline | 1,334 | 332 | 5.3 % | 3,412 |
| Unseen rainfall level | physics | 1,334 | 332 | 4.2 % | 2,924 |

- **The surrogate does not transfer to a storm it has not seen.** Error is five to eight times
  the in-distribution error. With only two storms, the rainfall-total and peak inputs barely
  vary, so the model cannot learn how storm shape matters. A real use needs training data from
  every storm it will be asked about. Realistically, that means one surrogate per design event.
- Going 10 % beyond the trained rainfall range costs little (4–5 %, within run-to-run noise
  of the in-distribution error).

## 6. Cost and break-even (P10) — **Simulation result**

Costs are wall-clock time on this laptop, with SWMM run 12 in parallel as in every ensemble. One
SWMM run takes 6.9 s alone (median), or **0.56 s per run** with 12 in parallel (measured on c009
while nothing else ran: first run start to last run end, divided by 400). GNN inference takes
**0.17–0.18 ms per scenario**, about 3,000× faster.

Break-even is the smallest N where the GNN's total time beats SWMM:
T_GNN(N) = training-data runs (n_train + 200 validation) + training + N × inference + SWMM
re-verification of max(20, 2 % of N) scenarios; T_SWMM(N) = N × 0.56 s.

| n_train | variant | training data (s) | training (s) | **break-even N\*** |
|---:|---|---:|---:|---:|
| 200 | baseline | 224 | 26 | 468 |
| 500 | baseline | 392 | 93 | 888 |
| 1,000 | baseline | 672 | 213 | 1,613 |
| 1,600 | baseline | 1,007 | 272 | **2,333** |
| 1,600 | physics | 1,007 | 435 | 2,631 |

Single-storm models (c012, §3) give 1,635 (2.8 % error), 2,732 (2.3 %) and 6,264 (1.5 %).

The test-set scenarios are not counted as training cost, which slightly favours the GNN.

**What this means here.** All of Phases 3–4 (c002–c006) used 1,516 SWMM runs, below break-even
for any GNN accurate to within about 5 %. Most of those runs changed topology (c005) or needed
exact Sobol/Morris designs, which the surrogate cannot do in v1. **For the current workload the
GNN does not pay off.** It would pay off only for a single-storm, fixed-topology study needing
more than about 2,300 scenarios. One example is a dense Sobol design for one design storm (c013 is configured
with 3,584 runs), and even then every finding is re-checked in SWMM.

## 7. Screening check against SWMM (c009, 400 scenarios never used in training) — **Simulation result**

Model: physics variant, 1,600 training scenarios (c008). The SWMM results for all 400 pool
scenarios exist, so every GNN pick is checked against SWMM directly.

| Check | Result |
|---|---|
| Rank correlation of total flood volume (Spearman) | 0.978 |
| Of the 20 worst scenarios by GNN, how many are among SWMM's worst 20 | 15 (75 %) |
| Total-volume error on those 20, median | 3.4 % |
| GNN time to screen 400 scenarios | 0.08 s |

With more training data (c012, baseline, 4,600 single-storm scenarios) the same check gives a
rank correlation of 0.995, 19 of SWMM's worst 20 found (95 %), 2.4 % median error on those 20,
and 0.09 s to screen all 400.

The GNN finds most of the worst cases but can miss some. Used as a screen, it should pass on a
wider set (for example the top 50) for SWMM to rank, never its own top 20.

## 8. Verdict for Gate 4 — **Interpretation**

- **Earns its place?** Only conditionally. It is fast and accurate in-distribution (4 % median
  total-volume error with 1,600 two-storm scenarios, 1.5 % with 4,600 single-storm scenarios;
  F1 0.99 for which nodes flood), and message passing clearly helps. But break-even is about
  2,300 scenarios at 4 % error and about 6,300 at 1.5 %, it fails on an unseen storm, and it cannot
  represent the topology counterfactuals that carry the project's main questions.
- **Recommendation:** keep it as an optional screening tool for large single-storm,
  fixed-topology studies, and do not build later phases on it. Phase 6 (optimization) is
  skipped under team-plan §8 because Gates 1 and 3 are not passed, so no such study is
  planned. Unless one appears, the GNN stays out of the final pipeline and these numbers are
  the reason (P10). See D-009 (proposed).
- **Physics-guided variant:** no measurable accuracy difference across seeds. The consistency
  term only reduces a rare rule violation.

## 9. Assumptions and limitations — **Limitation**

| Label | Item |
|---|---|
| ASSUMED | Parameter ranges are Role B's provisional `ranges.yaml` v1 (see `c_ranges_review.md`) |
| ASSUMED | Synthetic storms only; real 15-min rainfall not available (Gate 1) |
| ASSUMED | Verification share 2 % of screened scenarios, minimum 20 (`c008` config) |
| LIMITATION | Three seeds for ablations, one per learning-curve point; CPU training not bit-reproducible (about ±0.5 percentage points) |
| LIMITATION | Fixed topology; per-node totals only (no hydrographs, no extents; P5) |
| LIMITATION | Global parameters only: per-segment interventions are not represented |
| LIMITATION | Timings are for one laptop; break-even scales with the SWMM/inference cost ratio |

Prior art (Zhang 2024, Li 2025 and others in `context/reference/prior-art-note.md`) already uses
GNN surrogates for urban drainage. Nothing here is claimed as new (P15).

## 10. Reproduce

```powershell
$env:PYTHONPATH="src"
$D="<dir outside OneDrive>"
python -m floodtwin.uncertainty.experiment --config experiments/c007_gnn_dataset/config.yaml --results-dir $D
python -m floodtwin.uncertainty.experiment --config experiments/c009_gnn_screen_pool/config.yaml --results-dir $D
python -m floodtwin.uncertainty.experiment --config experiments/c011_gnn_dataset_large/config.yaml --results-dir $D
python -m floodtwin.gnn.run --config experiments/c008_gnn_benchmark/config.yaml --results-dir $D --data-root $D
python -m floodtwin.gnn.ablation --config experiments/c010_gnn_ablation/config.yaml --results-dir $D --data-root $D
python -m floodtwin.gnn.run --config experiments/c012_gnn_learning_curve/config.yaml --results-dir $D --data-root $D
python -m floodtwin.gnn.figures --exp-dir $D/c008_gnn_benchmark $D/c010_gnn_ablation $D/c012_gnn_learning_curve
```

Run c009 with nothing else on the machine: its run timestamps set SWMM's cost per run. The full
run folders (several GB) live outside the repository. `results/` in the repository keeps only
the tables, manifests, figures and `nodes.parquet` files.
