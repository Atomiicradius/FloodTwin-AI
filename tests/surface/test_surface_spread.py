"""Class A unit tests for Role B volume-fill surface spreading (technical-specs.md §5.4)."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Point

from floodtwin.surface.spread import (
    priority_flood_fill,
    spread_node_flooding,
    spread_volumes_on_grid,
)


def test_priority_flood_conserves_volume_bowl() -> None:
    """Volume-fill on a parabolic bowl conserves volume to < 1e-6 relative error."""
    yy, xx = np.mgrid[0:21, 0:21]
    dem = 100.0 + 0.1 * ((yy - 10) ** 2 + (xx - 10) ** 2)
    valid = np.ones_like(dem, dtype=bool)
    cell_area = 900.0  # 30 m x 30 m
    target_vol = 25_000.0

    depths, wse = priority_flood_fill(dem, valid, [(10, 10)], target_vol, cell_area)
    spread_vol = sum(depths.values()) * cell_area
    assert abs(spread_vol - target_vol) / target_vol < 1e-6
    assert wse > 100.0
    assert all(d > 0.0 for d in depths.values())


def test_adjacent_depressions_merge_above_spill_height() -> None:
    """Two adjacent basins stay separate at low volume and merge with exact volume at high volume."""
    dem = np.full((11, 21), 110.0, dtype=np.float64)
    # Left depression centered at (5, 5), right depression at (5, 15), saddle at (5, 10) elev 102
    for r in range(3, 8):
        for c in range(3, 8):
            dem[r, c] = 100.0 + 0.5 * (abs(r - 5) + abs(c - 5))
        for c in range(13, 18):
            dem[r, c] = 100.0 + 0.5 * (abs(r - 5) + abs(c - 15))
    dem[5, 8:13] = 102.0  # saddle channel between basins

    valid = np.ones_like(dem, dtype=bool)
    cell_area = 100.0

    # Low volume: pools stay separate (merged_node_count == 1)
    d_low, _, summ_low = spread_volumes_on_grid(
        dem, valid, [("N_L", 5, 5, 50.0), ("N_R", 5, 15, 50.0)], cell_area
    )
    assert abs(d_low.sum() * cell_area - 100.0) < 1e-4
    assert (summ_low["merged_node_count"] == 1).all()

    # High volume: pools exceed saddle 102.0 and merge into one pool conserving total volume
    d_high, _, summ_high = spread_volumes_on_grid(
        dem, valid, [("N_L", 5, 5, 8_000.0), ("N_R", 5, 15, 8_000.0)], cell_area
    )
    assert abs(d_high.sum() * cell_area - 16_000.0) / 16_000.0 < 1e-6
    assert (summ_high["merged_node_count"] == 2).all()
    assert d_high[5, 10] > 0.0  # saddle cell is submerged


def test_spread_node_flooding_geotiff_crs_and_nodata(tmp_path: Path) -> None:
    """Output GeoTIFF matches DEM grid, CRS EPSG:32643, nodata -9999.0, and conserves volume."""
    dem = np.full((15, 15), 900.0, dtype=np.float32)
    yy, xx = np.mgrid[0:15, 0:15]
    dem += (0.2 * ((yy - 7) ** 2 + (xx - 7) ** 2)).astype(np.float32)

    transform = from_origin(785000.0, 1436000.0, 30.0, 30.0)
    dem_path = tmp_path / "dem.tif"
    with rasterio.open(
        dem_path,
        "w",
        driver="GTiff",
        height=15,
        width=15,
        count=1,
        dtype="float32",
        crs="EPSG:32643",
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(dem, 1)

    nodes = gpd.GeoDataFrame(
        [{"node_id": "N1", "geometry": Point(785000.0 + 7.5 * 30.0, 1436000.0 - 7.5 * 30.0)}],
        crs="EPSG:32643",
    )
    summary = pd.DataFrame([{"node_id": "N1", "flood_volume_m3": 12_000.0}])
    out_tif = tmp_path / "inundation.tif"

    res = spread_node_flooding(summary, nodes, dem_path, out_depth_path=out_tif)
    assert res.volume_rel_error < 0.01
    assert out_tif.exists()

    with rasterio.open(out_tif) as src:
        assert src.crs.to_string() == "EPSG:32643"
        assert src.nodata == -9999.0
        arr = src.read(1)
        assert arr.shape == (15, 15)
        assert float(np.sum(arr[arr > 0]) * 900.0) == pytest.approx(12_000.0, rel=1e-3)
