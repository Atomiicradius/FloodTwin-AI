# Role C review of `configs/params/ranges.yaml` (v1.0.0-provisional)

**Date:** 2026-12-13 · **Reviewer:** Role C · **For:** Role B (owner of `ranges.yaml`)
**Why:** the `ranges.yaml` header says "Role C must review sampling ranges and interaction with ScenarioSpec" before ensembles. This is that review. **No change was made to `ranges.yaml`:** every point below is a suggestion for Role B to accept or reject (cross-role review rule, code-standards).
**Evidence class:** B_synthetic. Points backed by runs cite Morris screening `c003_morris` (12 trajectories, 156 SWMM runs, synthetic moderate storm `20260101_domlur_syn_mod`, `network_v2` `686ff654f522c87f`, reconciled model). These show how sensitive the *model* is within the provisional ranges, not anything about the real catchment.

## Summary

| # | Parameter | Finding | Suggestion | Priority |
|---|---|---|---|---|
| 1 | `invert_elevation_offset_m` | **Zero effect** (Morris μ* = 0.000 for total flood volume and flooded-node count). One value shifts every invert, rim and outfall stage together, so nothing relative changes. | Make it per node (each node gets its own offset, e.g. derived from the scenario seed), or remove it from sampling so it doesn't suggest uncertainty is covered when it isn't | High |
| 2 | `status_capacity_factor` + `blockage_fraction` | Both reduce the same effective diameter on DISPUTED links: `D_eff = D·sqrt(cap·(1−blk))`. Only the product `cap·(1−blk)` reaches SWMM, so the two **cannot be identified separately** by calibration (P7). Combined, they can remove up to 92 % of a DISPUTED link's area. | Report them as one "effective capacity of disputed links" in the identifiability table, or document why both are needed | High |
| 3 | `infiltration_green_ampt_conductivity_mm_per_hr` | Range spans 100× (0.3–29.9) with a uniform distribution, so ~90 % of samples are > 3 mm/hr and clay-like soils are barely sampled. Third most influential parameter for flood volume (μ* = 0.35 of the top one). | Use `distribution: loguniform` (now supported by the Role C generator) so each factor of 10 gets equal weight | High |
| 4 | Green-Ampt `conductivity` vs `suction` | Sampled independently, so physically odd pairs occur (sand-like conductivity with clay-like suction). | Sample a soil-texture class and read both values from the Rawls et al. table, or rank-correlate them | Medium |
| 5 | `conduit_diameter_m` | One value for all 62 links per scenario (a primary drain and a tertiary drain get the same diameter). It dominates *which nodes flood* (μ* for flooded-node count 4× the next parameter). | Ranges per `hierarchy` (primary / secondary / tertiary), or a global value times a per-class multiplier | Medium |
| 6 | `outlet_condition_stage_m` | Small effect (μ* = 0.018 of the top one for volume; μ* conf larger than μ*). | Fine to keep; could be fixed at its midpoint in large designs to save runs | Low |
| 7 | `infiltration_green_ampt_suction_mm` | Small effect (μ* = 0.021; conf ≈ μ*). | Same as 6 | Low |
| 8 | `rainfall_scale` | Most influential for flood volume (μ* rank 1). Range 0.7–1.3 is a placeholder until gauge data. | Keep; revisit once KSNDMC 15-min data allow a station-vs-catchment bias check | — |

## Two model behaviours worth checking (not range issues)

These came out of the Role C ensemble runs. They belong to the SWMM build, so they're flagged for Role B rather than changed.

1. **About 60 % of rainfall leaves as node flooding.** In `c002_envelope`, the synthetic moderate storm puts 80 mm × 27.49 km² ≈ 2.2 million m³ of rain on the catchment. The median total flood volume is 1.38 million m³ (scenario envelope 0.70–2.14 million m³, 64 scenarios). This may be right for the assumed drain sizes, but it is worth a sanity check against the continuity report and the subcatchment runoff totals.
2. **`max_depth_m` saturates at `burial_depth_m`.** With `allow_ponding: NO`, a flooded node's depth stops at its maximum depth, so `max_depth_m` is the same for both storms (median 2.28 m) and carries no information once a node floods. For ensembles, flood volume and duration are the useful outputs. Depth needs ponding or the surface-spreading step (P5).

## Interaction with `ScenarioSpec`
- The generator puts **every** parameter in `ScenarioSpec.params` (non-sampled ones at their midpoint, the same rule as `sample_lhs`), so manifests always record the full parameter set.
- The Role C generator refuses `connection` and `invert_slope_direction` modifications by default (fixed topology for the GNN). Counterfactual experiments switch this off on purpose.
- With uniform ranges and the same seed, the Role C Latin hypercube gives values identical to `sample_lhs` (tested in `tests/uncertainty/test_generator.py`).
