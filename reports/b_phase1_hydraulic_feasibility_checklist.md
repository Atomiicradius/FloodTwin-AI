# Role B Phase 1 — Hydraulic Feasibility Review (`domlur_a25_b13`, `network_v2`)

**Status:** Assessed against Role A's completed audit and `network_v2` handoff (`reports/01_data_audit.md`, `reports/03_role_a_completion.md`, `data/processed/domlur_a25_b13/README.md`)
**Date:** 2026-12-13
**Owner:** Role B (Hydraulic Modelling Lead)
**Experiment class:** Real-data audit review (no predictive-performance claim)
**Catchment reviewed:** `domlur_a25_b13` (provisional rank 1 per Decision Log D-002)

---

## Checklist — `domlur_a25_b13` (`network_v2`, version `686ff654f522c87f`)

| # | Check | Pass criterion | Cited Role A artifact | Verdict |
|---|---|---|---|---|
| 1 | Network connectivity | Most links reach a plausible outfall; dangling ends and rejected features documented, not silently deleted | `reports/01_data_audit.md`, `data/processed/domlur_a25_b13/network_v2_validation.json` (30/30 checks pass; 69 nodes, 62 mapped links, 7 tree pieces, 5 proposed D8 connectors in `inferred_connections`, 1 rejected feature logged) | **`PASS`** |
| 2 | Hydraulic attributes | Audit states explicitly what exists and what is missing; every missing attribute maps to `configs/params/ranges.yaml` | `reports/01_data_audit.md` §2, `domlur_a25_b13/README.md` (explicitly confirms **zero** diameter, width, depth, invert, roughness, capacity, or mapped flow-direction attributes; all mapped to `configs/params/ranges.yaml` v1) | **`PASS`** |
| 3 | Outlet and invert plausibility | At least one plausible outfall; downstream drops non-negative after tolerance; exceptions flagged | `domlur_a25_b13/README.md`, `network_v2_validation.json` (main outlet `N786783_1434008` where primary drain `P35` exits basin; 49 links agree with DSM, 8 flat, **5 conflict** by 1.0–3.9 m and are explicitly flagged in `dem_agreement`; `elev_m` is DSM surface, not invert) | **`PASS` (with caveats)** |
| 4 | Network size | Tens to a few hundred nodes (target 10–500) | `domlur_a25_b13/network_v2_validation.json` (69 nodes, 62 mapped links, 27.49 km² basin) | **`PASS`** |
| 5 | Rainfall-station proximity & 15-min completeness | ≥ 1 station within documented distance with usable 15-min data for candidate events | `data/processed/bengaluru/rain_stations.gpkg` (13 KSNDMC gauge locations within 2 km), `reports/03_role_a_completion.md` §1 & §6 (**no open 15-min rainfall series available**) | **`FAIL` (data pending KSNDMC request)** |
| 6 | Conceptual SWMM feasibility | Most links map to standard conduits/open channels without inventing topology; uncertainties bounded | `domlur_a25_b13/README.md`, `data/curated/imagery_review.csv` (62 primary/secondary links map cleanly to SWMM `[CONDUITS]`; 5 dead-end pieces handled via explicit `use_connectors` switch without silently inventing drains; tertiary drains excluded from hydraulic network) | **`PASS`** |
| 7 | Terrain support for runoff & surface spreading | Conditioned DEM, watershed boundary, depression/flow-connectivity products usable at terrain scale; 30 m limit stated | `data/processed/domlur_a25_b13/terrain/` (`dem_conditioned.tif`, `sink_depth.tif`, `flowdir_d8.tif`, `acc_d8_km2.tif`, `catchment_mask.tif`, Copernicus GLO-30 ~30 m EPSG:32643) | **`PASS`** |
| 8 | Event and observation availability (Gate 1) | ≥ 2 calibration events + ≥ 1 held-out event, each with ≥ 5 geolocated observations | `reports/03_role_a_completion.md` §4–5 (`flood_observations.parquet`: 4 low-confidence locality-level reports across 3 events; Sentinel-1 for 2022-09-05 ruled `NOT USABLE`) | **`FAIL` (Gate 1 not met)** |

---

## Role B Verdict & Modelling Decisions

### Observed fact
- `domlur_a25_b13` (`network_v2`, 69 nodes, 62 mapped links, 27.49 km²) passes all topological, terrain, and conceptual SWMM feasibility checks (Rows 1–4, 6, 7).
- Zero hydraulic attributes exist in the public KSRSAC/OpenCity KMLs; every geometric and hydraulic parameter must be drawn from `configs/params/ranges.yaml` with explicit provenance (`ASSUMED` or `ESTIMATED`).
- Rows 5 and 8 (`FAIL`) confirm that **Gate 1 is not met**: 15-min KSNDMC rainfall series are not yet acquired and event observations are too sparse (4 locality-level reports across 3 events).

### Model assumption & Builder decisions
1. **Surface vs. invert elevation:** `nodes.elev_m` is conditioned DSM *surface* elevation (`ESTIMATED`). The SWMM builder converts it via `invert_m = elev_m - burial_depth_m + invert_elevation_offset_m`, with junction `MaxDepth = burial_depth_m` (both bounded in `configs/params/ranges.yaml`).
2. **Connectors toggle (D-004):** Role B exposes `use_connectors` (default `False` = mapped-only using `nodes.node_type`, vs `True` = mapped + 5 `inferred_connections` using `nodes.node_type_if_connected`), plus per-connector `Modification(kind="connection", target=conn_id, value=bool)` for uncertainty and counterfactual runs. Connectors are never described as mapped drains.
3. **DSM-conflicting links:** The 5 links flagged `dem_agreement == "conflicts"` (`P35_0.5`, `S356_0`, `S359_0`, `S364_0`, `S477_0`) are kept with their network-oriented direction and simulated under SWMM `DYNWAVE` (which natively handles adverse conduit slopes), while remaining in `candidate_factors.csv` for sensitivity analysis.
4. **Role B sign-off on Role A proposals:** Role B endorses **D-002** (provisional use of `domlur_a25_b13` for event-independent / Class B synthetic pipeline development only), **D-003** (additive columns), and **D-004** (`network_v2` handoff).

### Limitation
- Passing Rows 1–4, 6, and 7 means the SWMM builder, surface spreader, calibration harness, and counterfactual engine can be built and verified on **Class A (unit)** and **Class B (synthetic)** runs immediately.
- **No Class C historical calibration, held-out validation, or Bengaluru predictive claims** may be made until Rows 5 and 8 are resolved (KSNDMC 15-min rainfall acquired and Gate 1 formally passed or revised in the Decision Log).
