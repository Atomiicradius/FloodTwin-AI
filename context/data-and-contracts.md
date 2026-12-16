# Data, Contracts & Conventions

> The shared data/model specification. **A schema change requires a PR touching this file, approved by the producer and every consumer.** Role D is the contract guardian.

Role D owns `context/data-and-contracts.md`; the summaries below are authoritative until superseded there. **A schema change requires a PR touching `context/data-and-contracts.md`, approved by the producer and every consumer.**

### 6.1 Network handoff (A → B)

File: `data/processed/<catchment_id>/network_v<N>.gpkg` with layers:

- `nodes`: `node_id` (str, unique), `geometry` (Point), `elev_m` (float, nullable), `node_type` (`junction|outfall|storage`), `provenance_elev`
- `links`: `link_id` (str, unique), `from_node`, `to_node`, `geometry` (LineString), `hierarchy` (`primary|secondary|tertiary|other`), `length_m`, `evidence_score` (float), `evidence_status` (enum), `direction_provenance` (`DOCUMENTED|INFERRED`), `evidence_notes`
- `rejected`: removed/merged features with `reason_code`
- `catchment`: boundary polygon

**Additive columns and layers (D-003, D-004; PROPOSED, pending Role B review of D-003 and Role A/B review of D-004; Role B has endorsed both in D-006).** These do not change the meaning of any column above. Validators treat the list above as a minimum and accept extras.

- `links` also carries: `direction_basis`, `dz_m`, the six indicator columns (`terrain_alignment`, `terminal_plausibility`, `connectivity_consistency`, `historical_evidence`, `imagery_evidence`, `observation_evidence`), `historical_count`, `terrain_index`, `snap_shift_m`, `source_id`, `src_objectid`; `network_v2` adds `dem_agreement`, `piece_outlet`, `created_by`.
- `nodes` also carries: `degree`, `elev_note`, `node_type_note`; `network_v2` adds `node_type_if_connected`. `elev_m` is the conditioned DSM *surface* elevation (`provenance_elev = ESTIMATED`), not an invert.
- Optional layers (`network_v2`): `inferred_connections` (terrain-traced connectors, provenance `INFERRED`, status `PROPOSED`; never a mapped or verified drain) and `id_map` (v1 to v2 link ids for split links).
- `flood_observations` keeps timestamp precision in `quality_notes` (`publication_time_upper_bound` / `date_only`).

Machine check: `python -m floodtwin.common.validate network <file.gpkg>` (also run by `make validate` and CI). It checks layers, minimum columns, vocabularies, unique ids, link endpoints, and EPSG:32643.

All CRS = project metric CRS (data-and-contracts.md §7.4).

### 6.2 Scenario specification (B ↔ C ↔ D)

> Canonical implementation: `floodtwin.common.contracts` (`Modification`, `ScenarioSpec`, `RunResult`). `floodtwin.swmm.contracts` carries an identical copy that Role B can replace with a re-export (see D-007).

```python
@dataclass(frozen=True)
class Modification:
    kind: str               # e.g. "capacity_factor", "blockage", "rainfall_scale", "roughness", "connection"
    target: str             # link_id / node_id / "global"
    value: float | bool
    note: str = ""

@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    exp_class: str          # "A_unit" | "B_synthetic" | "C_historical"
    catchment_id: str
    event_id: str
    network_version: str    # semantic hash of the network tables (Role A content_hash), NOT the gpkg file hash
    model_version: str      # git tag / hash of model builder
    params: dict[str, float]  # fully sampled values, SI units
    modifications: list[Modification]
    seed: int
```

Runner signature (Role B provides, Roles C/D consume):

```python
def run_scenario(spec: ScenarioSpec, out_dir: Path) -> RunResult: ...
# RunResult: run_id, status, runtime_s, continuity_errors, paths to node_summary.parquet,
#            node_timeseries.parquet (optional), inundation.tif (optional), manifest.json
```

### 6.3 Output tables

`node_summary.parquet`: `run_id, node_id, max_depth_m, flood_volume_m3, flood_duration_min, surcharged (bool)`.
`inundation.tif`: max depth (m), same grid/CRS as the DEM used, nodata = -9999.

### 6.4 Flood observation table (A → B, C, D)

`flood_observations.parquet` / table `flood_observations`:
`obs_id, event_id, geometry (Point or Polygon), timestamp_utc, observation_type (complaint|news|photo|gauge|sar|survey), depth_m (nullable), source, source_url, confidence (low|medium|high), quality_notes`.

### 6.5 Rainfall events

`rainfall_events`: `event_id, station_id, timestamp_utc, rain_mm_per_interval, interval_min, quality_flag`. Events metadata in `configs/events.yaml`: `event_id, start_utc, end_utc, role (calibration|heldout|synthetic), notes`.

### 6.6 Identifier rules

`catchment_id`: lowercase slug, e.g. `koramangala_v`. `event_id`: `YYYYMMDD_<catchment>`; `run_id`: ULID or timestamp + short hash. Segment/node IDs never change between network versions unless the geometry changed; keep a `id_map` file when they must.

### 6.7 Ensemble summary (C → D; PROPOSED, D-008)

File: `results/<ensemble_id>/ensemble_summary.json`, written by Role C, read by the API and dashboard. Validator: `floodtwin.common.result_schemas.validate_ensemble_summary` (`python -m floodtwin.common.validate ensemble <file>`).

- Header (all results): `schema_version` (1 or 2; see `interactions[]`; version 1 is what Role C's writer stamps today), `exp_class` (6.x vocabulary), `catchment_id`, `network_version`, `model_version`, `seed`.
- `ensemble_id`, `event_id`, `n_scenarios` (int >= 1), `interval_pct` (e.g. `[5, 95]`), optional `run_ids` (length must equal `n_scenarios`), `limitations` (non-empty list).
- `outputs[]`: `name`, `unit`, `scope` (`total|node|downstream`), `node_id` (required unless `total`), `n` (<= `n_scenarios`), `median`, `p05`, `p95`, `envelope_min`, `envelope_max` with `envelope_min <= p05 <= median <= p95 <= envelope_max`, optional `fraction_flooded` in [0, 1].
- `counterfactuals[]` (optional): `modification` (as in 6.2), `n`, `delta_flood_m3` (same interval fields; `ΔFlood = baseline − counterfactual`), `fraction_decreased` and `fraction_downstream_worsened` (only if computed), `downstream_worsened_nodes` (required, may be empty). For a *global* factor (rainfall, roughness, connectors) there is no single downstream set: the list holds every node outside the factor's target (all nodes if the target is global) whose flood volume rose by more than `downstream_flood_threshold_m3` in at least one ensemble member. Optional detail: `downstream_flood_threshold_m3` (>= 0) and `downstream_worsened_counts` (one non-negative integer per member, `n` entries: how many such nodes worsened in that member). If given, the counts must agree with the list (no non-zero count when the list is empty; a non-empty list needs a non-zero count; no count above the list length) and `fraction_downstream_worsened` must equal the share of members with a non-zero count. (D-012)
- `interactions[]` (optional): `factors`, `design` (`full_factorial` for 1–6 factors, else `shapley_permutation`), `individual_effects_m3` (one entry per factor), `combined_effect_m3`, `interaction_effect_m3` (for a full factorial it must equal combined − sum of individual), `statistic`. The identity holds for means over members or a single member, not for medians, so `statistic` says which one the effects are: required from `schema_version` 2, one of `mean` | `single_member`. For version 1 it is optional and a mean is assumed; a free-text label is accepted unless it says median. Medians are not valid interaction values. (D-012)

Language: the interval is a *scenario envelope*. Field names containing "bound" are rejected (P13). A GNN may never produce these numbers (P9).

### 6.8 GNN benchmark result (C → D; PROPOSED, D-008)

File: `results/<benchmark_id>/gnn_benchmark.json`. Validator: `validate_gnn_benchmark` (`python -m floodtwin.common.validate gnn <file>`). Implements the mandatory benchmark of technical-specs §5.9 (P10).

- Header as in 6.7, plus `benchmark_id`, `final_claims_source` (must be `"SWMM"`, P9), `hardware` (CPU/GPU/memory notes), `limitations` (non-empty).
- `targets[]`: `name`, `unit`, `mae`, `rmse` (>= mae), `relative_error`, `n_test`, `split` (`random|heldout_event|heldout_param_region`). A `random` target is accepted next to at least one held-out target (in-distribution accuracy is the headline number of a surrogate and P10 wants it beside the extrapolation error); a benchmark whose targets are all `random` is rejected because extrapolation must be tested. (D-012)
- `timing` (seconds): `t_gen_setup_s`, `t_single_swmm_s`, `t_training_data_s`, `t_training_s`, `t_inference_s_per_scenario`, `t_verification_s`. `T_SWMM(N) = t_gen_setup_s + N·t_single_swmm_s`; `T_GNN(N) = t_training_data_s + t_training_s + N·t_inference_s_per_scenario + t_verification_s`. Optional `verify_fraction` in [0, 1) and `verify_min_runs` (integer >= 0), both or neither: verification then grows with N, `T_verification(N) = max(verify_min_runs, verify_fraction·N)·t_single_swmm_s` (a share of GNN-screened scenarios is re-run in SWMM, P9), and `t_verification_s` must equal `verify_min_runs·t_single_swmm_s`. Without the two keys the verification cost is the constant `t_verification_s`, as before. (D-012)
- `tested_n_range` `[min_n, max_n]`, `break_even_n` (smallest integer N >= 1 with `T_GNN(N) < T_SWMM(N)`, strictly, or `null`; with the verification keys the difference is piecewise linear and `compute_break_even` solves each piece exactly). The validator recomputes it from `timing`; `null` requires `break_even_note` to contain "no break-even in tested range" (also when the break-even lies above `max_n`).
- `reverification`: `n_sampled` (>= 1 GNN-screened scenarios re-run in SWMM), `agreement_fraction` in [0, 1].
- Optional `learning_curve[]` (`n_train`, `mae`) and `ablation_no_physics`.

---

## Geospatial and unit conventions

- **Storage and computation CRS:** EPSG:32643 (WGS 84 / UTM zone 43N) for Bengaluru metric work. **Web/API output:** EPSG:4326 (convert only at the API boundary). Never mix CRS silently: every loader asserts the CRS.
- Units: **SI only** (m, m³, s, m³/s, mm for rainfall depth). Put the unit in column/variable names where ambiguous (`depth_m`, `flow_cms`, `rain_mm`). Convert at the edges only.
- Time: store **UTC** (ISO 8601), display in IST (UTC+05:30) in the dashboard. Never store naive timestamps.
- Raster: GeoTIFF, nodata explicit, same grid as the conditioned DEM for model outputs.
- Tabular outputs: Parquet. Vector: GeoPackage (not shapefile).

## Provenance and evidence vocabulary (enforced by schema validators)

- `provenance` ∈ {`MEASURED`, `DOCUMENTED`, `ESTIMATED`, `ASSUMED`, `INFERRED`}
- `evidence_status` ∈ {`VERIFIED`, `SUPPORTED`, `DISPUTED`, `UNVERIFIED`}
- `exp_class` ∈ {`A_unit`, `B_synthetic`, `C_historical`}
- `identifiability` ∈ {`STRONGLY_CONSTRAINED`, `WEAKLY_CONSTRAINED`, `NON_IDENTIFIABLE`}

No free-text variants. Add new values only through the Decision Log.

## Reproducibility and run manifests

- **Seeds:** every stochastic function takes an explicit `seed` argument or a `numpy.random.Generator`; no use of the global RNG. Record seeds in the manifest.
- **Run manifest (`manifest.json`)** written by every run/experiment: `run_id, exp_class, git_commit, git_dirty (bool), config_hash, network_version, model_version, param_set_hash, input_file_hashes, seed, software_versions (swmm, pyswmm, torch, gdal), hardware (CPU/GPU), start/end times, runtime_s`.
- **Network identity:** `network_version` is the semantic hash of the network tables (Role A `content_hash` of nodes, links and connectors; recorded in `network_v<N>_validation.json`). Raw file hashes of the GeoPackage vary by machine and are never used as identity; where shown they are labelled "file hash (varies by machine)".
- Experiments must not run from a dirty git tree for anything that is reported.
- Data files are never committed. `data/MANIFEST.yaml` (URL, access date, licence, SHA-256, CRS) is the source of truth. Use DVC or a simple download script; either way `make data` must recreate `data/` from the manifest (or document manual download steps for gated sources).
