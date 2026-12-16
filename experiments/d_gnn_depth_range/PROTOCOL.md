# Protocol (fixed before any training; not changed after seeing results)

Branch `d/gnn-depth-range`, Role D labels only, class **B_synthetic**. Nothing here is validation.
Role C's `gnn/` and `uncertainty/` code, Role B's code, existing configs and tables are untouched.

**Question.** The 33.3 % unseen-storm error (c008) was diagnosed as depth extrapolation: training
56-104 mm, test 91-169 mm, same hyetograph shape. Does widening the training depth range fix it?

## Data (SWMM via Role C's `floodtwin.uncertainty.experiment` CLI, network_v2, mapped_only)
Depth (mm) = 80 mm event total x `rainfall_scale`. Wider prior = new ranges files in this folder
(`make_ranges.py`); only `rainfall_scale` differs from Role B's v1 ranges (0.5-2.5 for training = 40-200 mm;
0.5-3.0 for test sets = 40-240 mm). Configs written by `make_configs.py`.

| Set | Runs | Depth | Seed | Use |
|---|---:|---|---:|---|
| d001_train | 1,850 LHS | 40-200 mm, continuous | 20270101 | training pool |
| d002_ho110 | 150 | 110 mm exactly | 20270111 | held out, inside range |
| d003_ho130eq | 150 | 130 mm exactly (syn_mod, scale 1.625) | 20270112 | held out, inside range |
| d004_ho130orig | 150 | the original `syn_ext` storm, scale 1.0 | 20270113 | reference (c008 inputs) |
| d005_ho150 | 150 | 150 mm exactly | 20270114 | held out, inside range |
| d006_ho230 | 150 | 230 mm exactly | 20270115 | held out, outside range |
| d007_curve | 600 LHS | 40-240 mm, new parameter draws | 20270121 | error-versus-depth curve |

The 11 other parameters are LHS-sampled in every set, with different seeds per set.

## Splits (seed 20270131)
- Training pool = d001 runs whose depth is **not within 5 mm of 110, 130 or 150 mm** (bands 105-115,
  125-135, 145-155 removed), so each held-out depth is never trained on and sits in a 10 mm gap.
- Validation = a random 15 % of the pool; training = the other 85 %. Validation therefore comes from
  training storms only. A model trained on a depth range R uses only training and validation runs in R.
- Test sets are never used for training, validation, early stopping or any choice.

## Training points (Role C's `FloodGNN`, `loss_terms` baseline, `train_model`, unchanged)
Config as c008: hidden 64, 4 layers, lr 0.002, batch 32, max 300 epochs, patience 30, surcharge weight 0.5,
baseline variant only (the physics variant showed no gain in c010). Features and scaling as Role C's
`graph.py`, with `rainfall_scale` scaled by the 0.5-2.5 range.

| Point | Training depth range | Note |
|---|---|---|
| narrow | 56-104 mm | the c008 range, as a control |
| wide_matched | 40-200 mm, randomly subsampled to the size of `narrow` | separates range from data size |
| mid | 40-140 mm | tests extrapolation to 150 and 230 mm |
| full (headline) | 40-200 mm, all | seeds 20270132 (point) and 20270133-35 (3 repeats) |

One seed (20270132) for every other point.

## Metrics (all per held-out set, from SWMM truth)
Median and p90 of |predicted - true| / true catchment-total flood volume; median signed error
(bias); node MAE; flooded-node F1; n. Pooled "in-range" = d002 + d003 + d005; "outside" = d006;
`d004` reported separately. Error-versus-depth curve: d007 in 20 mm bins, median error per model.
Reported whatever the outcome; no re-runs, no tuning, no changes to this protocol.

## Reading rule (fixed now)
"Widening fixes the failure" only if the full model's **median** error on the in-range held-out sets
and on d004 is **at most 10 %** (c008's random-split error was 3.7-4.5 %; the failure was 33.3 %).
The 230 mm result is an extrapolation check and is reported without a threshold.

## Cost control
Runs are resumable; SWMM run at up to 18 workers; time-box about 2 h. Anything unfinished is reported as such.
