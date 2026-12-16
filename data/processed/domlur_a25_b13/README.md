# domlur_a25_b13: Role A → Role B handoff

**Use `network_v2.gpkg`.** `network_v1.gpkg` is kept only for traceability: its links were oriented one at a time, so the main network had no path to the catchment outlet, and it fails the SWMM-readiness checks.

**Status:** the catchment is a provisional choice (Decision Log D-002; Gate 1 not yet met). Every raw input is verified (`reports/02_source_provenance_audit.md`).

## network_v2 at a glance

| Item | Value |
|---|---|
| network_version | `686ff654f522c87f` (deterministic; derived from v1 `60466023aaac0ce1`; evidence v1). These are content hashes of the node/link attributes and geometry (`pipeline.content_hash`), **not** file checksums: `sha256sum network_v2.gpkg` gives a different value, because GeoPackage files also store timestamps |
| CRS / units | EPSG:32643, metres |
| Catchment | DEM-derived basin, 27.49 km² (Copernicus GLO-30, D8; 25 km² head-cell rule) |
| `nodes` | 69 (66 from v1 + 3 created where proposed connectors meet a drain) |
| `links` | 62 mapped drains (59 from v1; 3 drains split in two: `P35_0.7`, `P35_0.8`, `S447_0`, see `id_map`) |
| `inferred_connections` | 5 terrain-traced connectors, **INFERRED / PROPOSED**, not mapped drains |
| `rejected`, `catchment`, `id_map` | removed features with reasons; basin polygon; v1 → v2 link ids |
| Validation | `network_v2_validation.json`: 15 checks with and 15 without connectors, **all pass** |
| Map | `reports/figures/01_network_v2.png` |
| Evidence status (v1, terrain + imagery) | SUPPORTED 29 · DISPUTED 18 · UNVERIFIED 15 · VERIFIED 0 |
| Imagery labels (`imagery_evidence`) | 10 VISIBLE, 7 CONTRADICTED, 45 UNCLEAR. AI-assisted reading of 0.5 m WorldView-2 imagery (Jan 2026); not field-verified (`data/curated/imagery_review.csv`) |
| `candidate_factors.csv` | Phase 4 list: 62 capacity_factor, 18 blockage, 5 invert_slope_direction, 5 connection (factors only; no values) |
| `gnn_node_features.parquet`, `gnn_edge_features.parquet` | Phase 5 static graph features; connectors included as `is_inferred = 1` edges |
| Graph QA | `floodtwin.geo.deliverables.graph_qa(<model>.inp, nodes, links, connectors)` checks that a built SWMM model has exactly these ids |

## What Role B can rely on
- **One outlet.** Every node drains to an outfall, and there are no directed cycles. The catchment outlet is `N786783_1434008`, where primary drain `P35` leaves the basin; it continues downstream as `P35_0.4` outside the catchment.
- **Consistent direction.** Each connected piece of the mapped network is a tree (checked), so every link points toward its piece's outlet along the network.
  - 49 links fall ≥ 1 m downhill (`dem_agreement = agrees`).
  - 8 are on flat ground (`flat`).
  - **5 conflict** with the DSM by 1.0–3.9 m (`conflicts`: `P35_0.5`, `S356_0`, `S359_0`, `S364_0`, `S477_0`). The DSM includes buildings; treat these as uncertain, not wrong.
- **Contract columns** (data-and-contracts §6.1) are present, IDs are unique, link ends match their nodes, and there are no zero-length links.

## The one modelling choice Role B must make: connectors on or off
The mapped network has 7 pieces. One drains to the outlet. Another (`N787697_1436924`) leaves the catchment itself. The other 5 end inside the basin with no mapped drain onward. Two options:

| Option | Use | Meaning |
|---|---|---|
| **Mapped only** | `nodes.node_type` and `links`; ignore `inferred_connections` | The 5 dead ends become outfalls, so water reaching them leaves the model. This probably **under**-states flooding downstream |
| **With connectors** | `nodes.node_type_if_connected`, `links` + `inferred_connections` | Each dead end is joined to the main network along its D8 terrain flow path. This **assumes** a flow path that isn't on the map: a culvert, an unmapped drain, or overland flow |

Connector lengths: C02 204 m, C04 602 m, C05 674 m, C01 1,017 m, C03 2,213 m. The two long ones (C01, C03) are better read as overland flow paths than as pipes. Technical-specs §5.5 lets this be a sampled binary "connection" variable in uncertainty runs. Please record which option is used in each run's manifest.

## What the data do NOT contain (unchanged from v1)
- No diameter, width, depth, invert, roughness, capacity or material for any drain. These must come from `configs/params/ranges.yaml` with provenance.
- Node `elev_m` is the conditioned DSM **surface** elevation (`ESTIMATED`), not an invert.
- Flow direction is not in the source data; every direction is `INFERRED` (`direction_basis = network_path_to_outlet`).
- Tertiary drains are not in the model network (see report 01 §2.3). They are in `data/processed/bengaluru/network_city_v1.gpkg`, layer `tertiary_evidence_only`.

## Other files here
- `terrain/`: conditioned DEM, sink depth (depression map), D8 flow direction, D8/D-inf upstream area, catchment mask, clipped to catchment + 500 m (for subcatchments and surface spreading).
- `flood_observations.parquet`: 2 low-confidence news reports.
- `flood_locations.gpkg`: 31 undated official flood places within 500 m.
- `manifest.json`: v1 run manifest with input hashes.

## Reproduce
```bash
PYTHONPATH=src python -m floodtwin.geo.fetch --verify
PYTHONPATH=src python -m floodtwin.geo.pipeline
```
Validate everything with `PYTHONPATH=src python -m floodtwin.geo.validate` (74 checks).
Settings: `configs/geo.yaml` → `handoff:` (`flat_m`, `connector_reach_m`, `snap_to_node_m`, `max_trace_m`). Code: `src/floodtwin/geo/handoff.py`; tests: `tests/geo/test_handoff.py`.
