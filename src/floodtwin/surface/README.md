# `floodtwin.surface` — Volume-Fill Surface Spreading (Role B)

## Purpose
Implements Principle P5 (`technical-specs.md` §5.4): converts SWMM node flood volumes (`m3`) into a terrain-based maximum inundation depth raster (`inundation.tif`, metres, `EPSG:32643`, `nodata = -9999.0`) on Role A's conditioned DEM.

## Method
1. Snap each flooding node to its nearest valid DEM cell inside `catchment_mask.tif`.
2. Run a min-heap priority-flood volume-fill outward over 8-connected cells until `sum((W - z_i) * cell_area) == V_node` (exact analytical water surface elevation `W`).
3. Iteratively merge any overlapping flooded footprints / adjacent depressions whose water levels exceed their spill height, re-solving the combined volume so total volume is conserved to `< 1%` (typically `< 1e-4%`).

## Limitations
- **Quasi-static approximation:** no momentum, no overland flow routing, and no surface infiltration during spreading.
- **Resolution limit:** Copernicus GLO-30 (~30 m) DSM cannot resolve street-scale curbs, roadside drains, or sub-30 m micro-topography. Always state this caveat beside every inundation figure.
