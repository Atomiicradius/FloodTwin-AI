# Role B — Hydraulic Modelling Completion & Verification Report

**Date:** 2026-12-13 · **Owner:** Role B (Hydraulic Modelling Lead) · **Branch:** `suhas`
**Research questions addressed:** RQ2 (drainage uncertainty vs. simulated flooding), RQ3 (calibration & held-out validation framework), RQ4 (single-factor counterfactual diagnosis)
**Experiment classes reported here:**
- `A_unit`: unit tests on toy networks and synthetic DEMs (13 tests)
- `B_synthetic`: end-to-end verification on Role A's `domlur_a25_b13` (`network_v2`, 69 nodes, 62 mapped links, 5 proposed connectors) using synthetic design storms (`20260101_domlur_syn_mod`, `20260102_domlur_syn_ext`)
- **`C_historical`: NOT RUN (Gate 1 not met — KSNDMC 15-min rainfall series not yet acquired and catchment flood observations are below Gate 1's threshold).** Per Principle P11, zero historical predictive-performance claims are made in this report.

---

## 1. Status Against Team Plan (§4 Role B & §5.4–5.8) — **Observed fact**

| # | Role B responsibility (`team-plan.md` §4) | Status | Implementation / Artifact |
|---|---|---|---|
| 1 | Network → SWMM programmatic builder (content-hashed, never hand-edited) | **Done** | `src/floodtwin/swmm/builder.py` (exact `graph_qa` match in `with_all_connectors` mode; SWMM ERROR 141 virtual-outfall handling for `mapped_only`) |
| 2 | Parameter ranges with provenance (`configs/params/ranges.yaml`) | **Done (v1-provisional)** | `configs/params/ranges.yaml` (updated with `burial_depth_m` for DSM surface-to-invert conversion; all entries carry valid provenance and `source_note`) |
| 3 | Rainfall pipeline (UTC 15-min schema §6.5, completeness audit, `events.yaml`) | **Code done; KSNDMC data pending** | `src/floodtwin/swmm/rainfall.py`, `configs/events.yaml` (provisional historical split frozen per P6; synthetic storms tagged `B_synthetic`) |
| 4 | Subcatchments / runoff from Role A terrain products | **Done** | `src/floodtwin/swmm/subcatchments.py` (Voronoi assignment inside `catchment_mask.tif`, DEM-derived slope, Green-Ampt infiltration, `EPSG:32643`) |
| 5 | Surface spreading (volume-fill / priority-flood, §5.4, P5) | **Done** | `src/floodtwin/surface/spread.py` (8-connected priority-flood, explicit depression merging across spill heights, `inundation.tif` `nodata=-9999.0`, `0.0000%` volume error) |
| 6 | Calibration protocol & P8 fair comparison (§5.6) | **Code done & verified (`B_synthetic`); `C_historical` blocked by Gate 1** | `src/floodtwin/calib/protocol.py` (strict P6 held-out guardrail, seeded LHS, frozen ensemble JSON, P8 official-vs-reconciled runner) |
| 7 | Validation metrics & P7 identifiability analysis (§5.7) | **Done** | `src/floodtwin/calib/metrics.py`, `src/floodtwin/calib/identifiability.py` (precision/recall/F1/CSI, IoU, MAE/RMSE, timing error, strict `IDENTIFIABILITY_VALUES` table) |
| 8 | Counterfactual engine (§5.8, P9) | **Done** | `src/floodtwin/cf/engine.py` (SWMM-only single-factor `ΔFlood`, downstream-node tracking, non-monotonicity flag, ensemble scenario envelope) |
| 9 | Hydraulic sanity checks (`\|continuity error\| < 5%`) & CLI runner | **Done** | `src/floodtwin/swmm/runner.py`, `src/floodtwin/swmm/run.py` (`python -m floodtwin.swmm.run --scenario <spec.yaml>`, `.rpt` continuity parser, `manifest.json`) |

---

## 2. Inputs and Versions — **Observed fact**

- **Network handoff:** `data/processed/domlur_a25_b13/network_v2.gpkg` (69 nodes, 62 mapped links, 5 proposed `inferred_connections`, 27.49 km² basin, `EPSG:32643`, canonical semantic `network_version`: `686ff654f522c87f`).
- **Terrain rasters:** `data/processed/domlur_a25_b13/terrain/dem_conditioned.tif` and `catchment_mask.tif` (Copernicus GLO-30, 30 m × 30 m = 900 m²/cell, `EPSG:32643`).
- **Configs:** `configs/swmm.yaml`, `configs/params/ranges.yaml` (`1.0.0-provisional`), `configs/events.yaml` (`0.1.0-provisional`).
- **Verification script & machine-readable output:** `src/floodtwin/swmm/verify_pipeline.py` → `reports/tables/b_synthetic_verification.json` (seed `20261213`).

---

## 3. Method and Key Modelling Assumptions — **Model assumption**

1. **Surface-to-invert conversion:** Role A's `nodes.elev_m` is conditioned DSM surface elevation (`ESTIMATED`), not pipe invert. The builder computes `invert_m = elev_m - burial_depth_m + invert_elevation_offset_m` and sets junction `MaxDepth = burial_depth_m`.
2. **SWMM 5 ERROR 141 handling (`mapped_only` mode):** In `domlur_a25_b13`, dead-end piece outlet `N785411_1438075` receives 3 incoming mapped links (`in_deg = 3`). EPA SWMM 5 forbids `[OUTFALLS]` nodes from having >1 inlet conduit (`ERROR 141`). In `mapped_only` mode, the builder automatically keeps `N785411_1438075` as a `[JUNCTIONS]` node and attaches a short 10 m virtual outlet conduit (`VOUT_L_N785411_1438075`) to a virtual outfall (`VOUT_N785411_1438075`), logging it in `manifest.json`. In `with_all_connectors` mode, `N785411_1438075` drains through `C03_N785411_1438075`, so zero virtual outfalls are needed and Role A's `graph_qa` passes with `match = True`.
3. **Evidence-status capacity scaling:** In reconciled runs (`apply_evidence_status=True`), links with `evidence_status` in `{DISPUTED, UNVERIFIED}` scale effective circular conduit diameter by `sqrt(status_capacity_factor)` (preserving area scaling) and `DISPUTED` links additionally apply `sqrt(1 - blockage_fraction)`. In official-network baseline runs (`apply_evidence_status=False`, P8), evidence status is ignored.
4. **Surface spreading:** Quasi-static 8-connected priority-flood volume-fill on the 30 m conditioned DEM with iterative merging of overlapping pools across spill heights. **No momentum, no overland flow routing, no infiltration during spreading.**

---

## 4. Verification Results (`exp_class = B_synthetic`, `domlur_a25_b13`) — **Simulation result**

### 4.1 Vertical Slice & Surface Spreading (`20260101_domlur_syn_mod`, 80 mm synthetic storm)

| Mode | Runtime (s) | Runoff cont. error (%) | Routing cont. error (%) | `graph_qa` match | Flooded nodes | Total flood vol (m³) | Spread vol rel. error | Flooded area (m²) | Max depth (m) |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| `mapped_only` | 6.16 | -0.004 | +0.019 | Virtual outfall `VOUT_N785411_1438075` | 52 / 69 | 1,346,723.6 | 0.0000 | 770,400 | 2.908 |
| `with_all_connectors` | 2.66 | -0.004 | +0.018 | **`True`** (69 nodes, 62 links + 5 conns) | 57 / 69 | 1,425,369.2 | 0.0000 | 823,500 | 3.006 |

*Resolution caveat (§5.4):* Inundation depth and extent are derived on a 30 m Copernicus GLO-30 DSM using a quasi-static volume-fill approximation; this cannot resolve street-scale curbs, roadside drains, or micro-topography.

### 4.2 Fair Comparison Calibration & Held-Out Harness (`B_synthetic`, `N_cal = 12`, `n_ensemble = 3`, seed `20261213`)

Calibrated on synthetic storm `20260101_domlur_syn_mod` against a synthetic reconciled truth target, frozen, and evaluated once on held-out synthetic storm `20260102_domlur_syn_ext` (130 mm):

| Model (P8 identical budget & seed) | Held-out CSI median [p05, p95] | Held-out F1 median [p05, p95] | Held-out Depth MAE (m) median [p05, p95] | Held-out Objective median [p05, p95] |
|---|---|---|---|---|
| `official_network` (no evidence status, mapped only) | 0.9104 [0.8956, 0.9239] | 0.9531 [0.9449, 0.9604] | 0.3457 [0.3395, 0.3503] | 0.1804 [0.1704, 0.1921] |
| `reconciled_network` (evidence status + connectors) | 0.9848 [0.9848, 0.9985] | 0.9924 [0.9924, 0.9992] | 0.2401 [0.2368, 0.2439] | 0.0892 [0.0803, 0.0899] |

### 4.3 Parameter Identifiability (`B_synthetic`, reconciled model, `N_cal = 12`, `n_ensemble = 3`) — **Uncertainty**

| Parameter | Unit | Provenance | Prior [min, max] | Accepted [p05, med, p95] | Range ratio | Spearman ρ | Identifiability |
|---|---|---|---:|---:|---:|---:|---|
| `conduit_diameter_m` | m | `ASSUMED` | [0.30, 2.00] | [0.65, 0.84, 0.88] | 0.137 | +0.811 | `STRONGLY_CONSTRAINED` |
| `infiltration_green_ampt_conductivity_mm_per_hr` | mm/hr | `ESTIMATED` | [0.30, 29.90] | [21.71, 24.46, 28.84] | 0.241 | -0.287 | `WEAKLY_CONSTRAINED` |
| `rainfall_scale` | fraction | `ASSUMED` | [0.70, 1.30] | [1.02, 1.13, 1.27] | 0.414 | -0.280 | `WEAKLY_CONSTRAINED` |
| `imperviousness` | fraction | `ESTIMATED` | [0.40, 0.95] | [0.56, 0.79, 0.82] | 0.467 | +0.049 | `WEAKLY_CONSTRAINED` |
| `status_capacity_factor` | fraction | `ASSUMED` | [0.20, 1.00] | [0.32, 0.48, 0.77] | 0.558 | +0.182 | `WEAKLY_CONSTRAINED` |
| `conduit_manning_n` | s/m^(1/3) | `ESTIMATED` | [0.013, 0.035] | [0.017, 0.027, 0.030] | 0.597 | -0.294 | `WEAKLY_CONSTRAINED` |

### 4.4 Single-Factor Counterfactuals (`B_synthetic`, SWMM-only, `20260102_domlur_syn_ext`, `n_scenarios = 3`) — **Simulation result / Uncertainty**

| Modification | Median ΔFlood total (m³) [p05, p95] | Fraction of scenarios decreased | Median ΔFlood downstream (m³) | Non-monotonic downstream worsening |
|---|---:|---:|---:|---|
| Restore all `DISPUTED` links (`capacity_factor = 2.0`) | +5,787.2 [+3,630.0, +8,882.9] | 100% (3/3) | -6,605.3 | **Yes in 100% (3/3)** of scenarios (6–8 downstream nodes worsened) |
| Restore single `DISPUTED` link `S341_0` (`capacity_factor = 2.0`, 1 member) | +21.8 (target +2.6) | 100% (1/1) | -1.49 | **Yes** (`N786688_1434261` worsened) |
| Reduce rainfall 25% (`rainfall_scale = 0.75`) | +917,761.6 [+739,875.9, +929,887.1] | 100% (3/3) | 0.0 (global) | No (0/3) |

These synthetic runs confirm the framework detects non-monotonic downstream risk transfer (P13) directly in SWMM. All intervals are reported as **scenario envelopes**, not guaranteed bounds.

---

## 5. Limitations & Next Steps — **Limitation**

1. **No Class C historical validation yet:** Gate 1 is not met (`domlur_a25_b13` lacks KSNDMC 15-min rainfall series and has only 4 locality-level flood reports across 3 events). Once KSNDMC rainfall and Gate 1 approval arrive, re-run `calibrate_ensemble`, tag `model-v1` in git, and evaluate once on the frozen held-out event (`20261005_bengaluru`).
2. **All hydraulic attributes are `ASSUMED` or `ESTIMATED`:** No surveyed pipe diameters, inverts, or material data exist in the public KMLs.
3. **30 m DEM & quasi-static surface spreading:** `inundation.tif` cannot resolve street-scale flooding or overland momentum.
4. **Thin contract shim pending Role D `common/`:** `floodtwin.swmm.contracts` implements the exact §6.2/§7.5/§7.6 contract; once Role D creates `src/floodtwin/common/`, swap imports in one step.
5. **Reproduce everything:**
   ```powershell
   $env:PYTHONPATH="src"
   pytest tests/swmm tests/surface tests/calib tests/cf -v
   python -m floodtwin.swmm.verify_pipeline
   ```
