# Role B Response to Role C's Review of `configs/params/ranges.yaml`

**Date:** 2026-12-16 · **Owner:** Role B (Suhas) · **In reply to:** `reports/c_ranges_review.md`
**Decision Log entry:** D-015 · **Config version:** `configs/params/ranges.yaml` v1.1.0-provisional

---

## 1. Item-by-item response (`reports/c_ranges_review.md`) — **Model assumption**

| # | Parameter | Role C finding | Role B decision | Action taken |
|---|---|---|---|---|
| 1 | `invert_elevation_offset_m` | Zero effect (Morris μ* = 0.000) because a single global shift moves all inverts, rims, and outfalls together | **Accepted** | Updated `src/floodtwin/swmm/builder.py` to apply a seeded per-node perturbation in `[-|offset|, +|offset|]` using `make_rng(spec.seed)` when `offset != 0.0` (0.0 at midpoint stays unperturbed for bit-for-bit compatibility with baseline/replay runs). |
| 2 | `status_capacity_factor` + `blockage_fraction` | Confounded on `DISPUTED` links (`D_eff = D·sqrt(cap·(1−blk))`); calibration cannot separate them (P7) | **Accepted (reporting + docs)** | Kept both keys in `ranges.yaml` so existing counterfactuals (`Modification(kind="blockage", ...)`) and Role C tests remain intact; documented confounding in `ranges.yaml` and added a derived `effective_disputed_capacity` (`cap * (1 - blk)`) row in `src/floodtwin/calib/identifiability.py`. |
| 3 | `infiltration_green_ampt_conductivity_mm_per_hr` | 100× range (`0.3–29.9 mm/hr`) starves clay soils under uniform sampling | **Accepted** | Switched to `distribution: loguniform` in `configs/params/ranges.yaml` v1.1 and added `loguniform` support to `src/floodtwin/swmm/params.py` (`sample_lhs`) matching Role C's `to_parameter_values`. |
| 4 | Green-Ampt `conductivity` vs `suction` | Independent sampling creates odd sand/clay pairs | **Deferred to Gate 1 / Class C** | Morris μ* for suction is 0.021 (negligible); keep independent in `B_synthetic` v1.1 and revisit with USDA soil-class coupling if real soil data arrive. |
| 5 | `conduit_diameter_m` | Single global value across primary and secondary links | **Deferred to Gate 1 / Class C** | Kept single global diameter in v1.1 to avoid breaking Role C's existing 11-parameter GNN feature schema and scenario library; per-`hierarchy` multipliers will be introduced if Class C calibration shows spatial bias between primary and secondary trunks. |
| 6–7 | `outlet_condition_stage_m`, `infiltration_green_ampt_suction_mm` | Small Morris effect (μ* ≤ 0.021) | **Acknowledged** | Kept in `ranges.yaml` for completeness; Role C may safely fix them at midpoint in large designs. |
| 8 | `rainfall_scale` | Rank 1 for flood volume; placeholder `0.7–1.3` | **Acknowledged** | Kept; will be revisited once KSNDMC 15-min gauge series arrive. |

---

## 2. Response to the two SWMM model behaviours flagged — **Simulation result / Limitation**

1. **~60% of synthetic storm rainfall exits as node flooding (`c002_envelope`):**
   - Verified against `.rpt` continuity reports (`runoff_pct = -0.004%`, `flow_routing_pct = +0.018–0.019%`). The high flooded fraction is physically consistent with the `B_synthetic` test configuration: an intense 80 mm / 6 h storm over 27.49 km² (~65% impervious → ~1.4M m³ runoff) routed through assumed `0.85 m` circular conduits (carrying capacity ~1–2 m³/s per trunk) with `ALLOW_PONDING = NO`. This confirms the need for per-hierarchy / surveyed primary trunk sizing before any Class C predictive claims.
2. **`max_depth_m` saturation at `burial_depth_m`:**
   - Confirmed and expected when `ALLOW_PONDING = NO` in SWMM 5: node water depth is capped at `MaxDepth = burial_depth_m` once flooding begins, and excess volume is recorded in `flood_volume_m3`. Per Principle P5 (`technical-specs.md` §5.4), raw SWMM `max_depth_m` must never be treated as surface flood depth; ensembles should use `flood_volume_m3` / `flood_duration_min` for node-level diagnostics and `inundation.tif` (via `floodtwin.surface.spread`) for surface depth and extent.
