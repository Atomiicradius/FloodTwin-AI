# `floodtwin.swmm` — SWMM Builder, Rainfall, Subcatchments & Runner (Role B)

## Purpose
Programmatically translates Role A's `network_v2.gpkg` and terrain rasters into deterministic, content-hashed EPA SWMM 5 `.inp` files, executes them via `pyswmm`, checks `.rpt` continuity errors (`|error| < 5%`), and writes contract-compliant outputs (`node_summary.parquet`, optional `node_timeseries.parquet`, optional `inundation.tif`, and `manifest.json`).

## Units, CRS & Time
- **CRS:** strictly `EPSG:32643` (metres); loaders raise `ValueError` on mismatch.
- **Units:** SI only (`m`, `m3`, `s`, `m3/s`, `mm` for rainfall).
- **Time:** strictly UTC timezone-aware timestamps (ISO 8601).

## CLI
```bash
PYTHONPATH=src python -m floodtwin.swmm.run --scenario <spec.yaml> --out-dir <dir> [--use-connectors] [--spread]
```

## Key Assumptions & Limitations
- Public drainage KMLs contain zero hydraulic attributes; conduit diameters, burial depths, roughness, blockage, imperviousness, and infiltration come from `configs/params/ranges.yaml` with explicit provenance tags (`ASSUMED` or `ESTIMATED`).
- `nodes.elev_m` is conditioned Copernicus GLO-30 DSM surface elevation (`ESTIMATED`), converted to SWMM invert via `elev_m - burial_depth_m + invert_elevation_offset_m`.
- Role A's 5 `inferred_connections` are off by default (`mapped_only`) and exposed via `use_connectors` or `Modification(kind="connection", ...)`.
- Continuity errors are parsed directly from the SWMM `.rpt` file (working around the `pyswmm` 2.2.0 zero-return quirk on `Simulation.runoff_error`).
