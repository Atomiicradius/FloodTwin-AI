# data/ (owner: Role A)

Only `MANIFEST.yaml`, `MANIFEST.lock.yaml`, `curated/` and this README are tracked. Everything
else is regenerated:

```bash
PYTHONPATH=src python -m floodtwin.geo.fetch      # raw/  (17 public sources, hash-locked)
PYTHONPATH=src python -m floodtwin.geo.pipeline   # interim/ and processed/
PYTHONPATH=src python -m floodtwin.geo.validate   # 74 handoff checks
```

| Path | Contents |
|---|---|
| `raw/<source_id>/` | untouched downloads listed in `MANIFEST.yaml` |
| `curated/news_flood_reports.yaml` | hand-curated, **cited** event reports (place names quoted from articles; 29 reports, 5 events) |
| `curated/imagery_review.csv` | imagery labels for 91 links (AI-assisted reading of Esri World Imagery; not field-verified) |
| `interim/terrain/` | AOI DEMs (Copernicus, SRTM) on the EPSG:32643 30 m grid, conditioned DEM, D8/D-inf routing, sink depth, candidate basins |
| `interim/geocode_cache.json`, `interim/sentinel1_availability.csv` | cached responses from external services (Nominatim, ASF) |
| `processed/bengaluru/` | city layers: `network_city_v1.gpkg`, `flood_locations.gpkg`, `rain_stations.gpkg`, `flood_observations.parquet`, `event_candidates.csv`, `sentinel1_availability.csv`, `sentinel1_analysis_20220905.json`, `candidate_catchments.gpkg` |
| `interim/imagery_review/`, `interim/sentinel1/` | imagery panels and tiles (not redistributable), Sentinel-1 dB rasters |
| `processed/<catchment_id>/` | Role B handoff: **`network_v2.gpkg`** (use this), `network_v1.gpkg` (traceability), `terrain/`, observations, `candidate_factors.csv`, `gnn_*_features.parquet`, `network_v2_validation.json`, `manifest.json`, `README.md` |

All vector and raster products use EPSG:32643 and SI units. Timestamps are UTC.
