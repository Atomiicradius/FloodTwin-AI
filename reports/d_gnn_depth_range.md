# Does widening the training depth range fix the GNN's unseen-storm error? (d/gnn-depth-range)

**Experiment class: B_synthetic. Role D labels only, not reviewed by Role C.** One hyetograph shape, one laptop,
provisional Role B parameter ranges. This tests a method. It is not validation and says nothing about real floods (P11).
The GNN is a screening surrogate; any engineering claim still comes from SWMM (P9). Protocol: `experiments/d_gnn_depth_range/PROTOCOL.md`,
committed before any data was generated or any model trained (commit `acae53a`). It was not changed afterwards.

## Result in one paragraph
Widening the training depth range to 40-200 mm brought the error on held-out storm depths **inside** that range from
5-7 % (model trained on 56-104 mm only) down to a **3.2-3.6 %** median (mean of 4 training seeds), and on a 230 mm storm
**outside** the range to a **4.0 %** median (2.3-6.6 % across seeds). **But by the reading rule fixed in advance, the
failure is not fixed:** on the original `syn_ext` inputs (130 mm, `rainfall_scale` 1.0, the c008 test storm) the headline
model still has a **17.1 %** median error (10.0-24.5 % across seeds, always an under-prediction), above the 10 % limit.
The same 130 mm depth with self-consistent rainfall inputs gives 3.2 %. So the depth-extrapolation diagnosis explains
part of c008's 33.3 %, but a second effect (how the `syn_ext` inputs are encoded) remains. See "Interpretation".

## What was run
- **SWMM data:** 3,200 runs through Role C's `floodtwin.uncertainty.experiment` CLI (`run_scenario`, network_v2 `686ff654f522c87f`, mapped only, `B_synthetic`),
  all `status: ok`, none dropped by the continuity filter. Depth = 80 mm event x `rainfall_scale`. Wider prior in new files `ranges_wide_*.yaml`
  (only `rainfall_scale` changed: 0.5-2.5 for training = 40-200 mm; 0.5-3.0 for test sets = 40-240 mm). Runtime 2,005 s of SWMM at 10 workers
  (a first launch at 18 workers failed on "paging file too small" before producing results, and was discarded and rerun).
- **Held-out depths, chosen before training:** 110, 130 and 150 mm (inside the range; runs within 5 mm of these depths were removed from training),
  230 mm (outside it), and the original `syn_ext` storm at scale 1.0 as reference. 150 runs each, 11 other parameters LHS-sampled with their own seeds.
- **Training:** Role C's `FloodGNN`, baseline loss, `train_model`, c008 hyper-parameters, unchanged. Pool 1,504 runs (346 removed in the depth bands),
  15 % validation drawn from the pool (training storms only): 1,278 train, 226 validation for the full range. Total training time 1,080 s for all 7 models.
- **Points:** `narrow` (56-104 mm, the c008 range; 474 runs), `wide_matched` (40-200 mm subsampled to the same 474), `mid` (40-140 mm; 788), `full`
  (40-200 mm; 1,278) with 4 seeds (20270132-35); one seed for the others. Error = |predicted - SWMM| / SWMM catchment-total flood volume per run.

## Results (n = 150 runs per held-out storm; ensemble size 1,850 training runs; all class B)
Median (p90) error, one seed per point:

| Training point | 110 mm | 130 mm (consistent) | 150 mm | 130 mm (original `syn_ext` inputs) | 230 mm (outside) |
|---|---:|---:|---:|---:|---:|
| narrow, 56-104 mm | 6.8 % (15.7) | 5.2 % (15.9) | 6.0 % (12.6) | 13.0 % (21.5) | 35.5 % (56.0) |
| wide_matched, 40-200 mm, same n | 7.2 % (15.2) | 6.6 % (14.3) | 5.7 % (12.6) | 14.5 % (21.1) | 14.7 % (21.7) |
| mid, 40-140 mm | 3.5 % (10.7) | 3.2 % (10.8) | 4.1 % (11.7) | 12.5 % (18.3) | 29.3 % (40.4) |
| full, 40-200 mm | 2.6 % (8.7) | 2.4 % (8.0) | 2.3 % (7.2) | 10.0 % (14.2) | 3.8 % (8.2) |

Headline (`full`, 4 seeds):

| Held-out storm | seed 1 | seed 2 | seed 3 | seed 4 | **mean median** | median bias |
|---|---:|---:|---:|---:|---:|---:|
| 110 mm | 2.6 | 3.5 | 3.5 | 4.9 | **3.6 %** | -1.6 % |
| 130 mm consistent | 2.4 | 2.9 | 3.2 | 4.4 | **3.2 %** | -1.2 % |
| 150 mm | 2.3 | 2.9 | 3.2 | 4.4 | **3.2 %** | -1.2 % |
| 130 mm original `syn_ext` inputs | 10.0 | 14.7 | 19.1 | 24.5 | **17.1 %** | -17.1 % |
| 230 mm (outside range) | 3.8 | 3.2 | 2.3 | 6.6 | **4.0 %** | +3.4 % |

Pooled in-range (110 + 130 consistent + 150, 450 runs): median 2.4 % (seed 1), 3.0-4.6 % for the other seeds; 230 mm: see above.
Error versus depth (600 new parameter draws, 60 per 20 mm bin; figure `experiments/d_gnn_depth_range/results/error_vs_depth.png`, table in `results_tables.md`):
the full model stays at 2.5-4.7 % from 40 to 240 mm. The narrow model is 5-7 % between 60 and 160 mm, then rises to 10.5 % at 160-180, 29.7 % at 200-220 and 37.2 % at 220-240 mm.

## Interpretation (what the numbers do and do not show)
1. **Wider training depth range removes the large errors at 230 mm** (35.5 % to 3.8 % for the same-seed pair; 14.7 % even when only the
   range, not the data size, is widened). A 230 mm storm is 15 % beyond the training maximum here and was handled well. This is mild extrapolation, so it does not show the model extrapolates far.
2. **The narrow model did not fail at 150 mm** (6.0 %), although that is 44 % past its 104 mm limit. So "depth extrapolation" alone does not reproduce c008's 33 %
   in this setup; it appears only at depths of roughly 160 mm and above (errors 10 % and more).
3. **The original `syn_ext` inputs stay hard** (10-25 %, all models, including `full`, always under-predicting) while the same 130 mm depth with consistent inputs is 3 %.
   In `syn_ext` runs the three rain inputs (depth feature 130 mm, scale 1.0, yaml peak 95 mm/h) disagree with the pattern in training data, where depth, scale and peak always move together.
   This is a hypothesis consistent with the pattern, **not tested** here (no run isolates it). The 10-25 % seed spread also shows this case is unstable.
4. Fixed reading rule: in-range median is at most 10 % (met, 3.2-3.6 %) and `d004` median at most 10 % (not met, 17.1 %). The failure is therefore **not fixed** as defined in the protocol.
   The rule was applied to the 4-seed mean; seed 1 alone (10.0 %) sits on the limit.

## Caveats and what could not be verified
- One hyetograph shape and duration (peak at 40 % of 6 h). Nothing here speaks to storm shape.
- `rainfall_scale` stands in for depth, so depth, scale, total and yaml peak are collinear in every training run. The model cannot separate them.
- Depths held out are 3 values (plus 230 and the reference); the 10 mm gaps around 110/130/150 are narrow, so those three are a mild interpolation test.
- Training pool excludes only the three depth bands; the 15 % validation share is drawn at random from the same continuous depth range, so it cannot flag extrapolation.
- Single laptop (20 logical cores, 10 SWMM workers). Timing is not benchmarked here and no break-even is claimed. CPU training is not bit-reproducible (c008 notes about +/-0.5 points); the seed spread here is larger.
- Run manifests record `git_dirty: true` for d001-d005 and d007 because the driver scripts were uncommitted while they ran. Their inputs (configs, ranges files) match the committed ones; I did not hash-check the regenerated ranges files against the first copy beyond the identical generator.
- Narrow and `wide_matched` results use a single training seed, so differences of a few points between them are not interpretable.
- Not reviewed by Role C. Nothing in `reports/tables/role_c/` or the dashboard was touched. No Role C or Role B code or config was edited.

## Files
`experiments/d_gnn_depth_range/`: `PROTOCOL.md`, `make_ranges.py`, `make_configs.py`, `d00*.yaml`, `ranges_wide_*.yaml`, `run_ensembles.ps1`, `train_eval.py`, `summarise.py`,
`results/` (metrics, curve, manifest, per-point info, figure). SWMM runs (several GB) live in `D:\FloodTwin-gnn-results\`, outside the repo.
Reproduce: `make_ranges.py`, `make_configs.py`, `run_ensembles.ps1 -Python <py> -Workers 10`, `train_eval.py --data-root <dir> --out <dir>`, `summarise.py`.
