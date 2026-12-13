"""Validation and calibration metrics (technical-specs.md §5.7).

Every metric returns its sample size ``n`` so reports never hide small-sample uncertainty.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask as rasterio_mask


def classification_metrics(
    observed_flooded: np.ndarray | list[bool],
    simulated_flooded: np.ndarray | list[bool],
) -> dict[str, float | int]:
    """Compute flooded/non-flooded precision, recall, F1, and CSI at observed locations.

    Args:
        observed_flooded: Boolean array of observed flood presence.
        simulated_flooded: Boolean array of simulated flood presence (same length).

    Returns:
        Dict with ``tp, fp, fn, tn, n, precision, recall, f1, csi``.
    """
    obs = np.asarray(observed_flooded, dtype=bool)
    sim = np.asarray(simulated_flooded, dtype=bool)
    if obs.shape != sim.shape:
        raise ValueError(f"Shape mismatch: observed {obs.shape} vs simulated {sim.shape}")
    n = int(obs.size)
    tp = int(np.sum(obs & sim))
    fp = int(np.sum((~obs) & sim))
    fn = int(np.sum(obs & (~sim)))
    tn = int(np.sum((~obs) & (~sim)))

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    csi = tp / (tp + fp + fn) if (tp + fp + fn) > 0 else 0.0
    return {
        "n": n,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1": round(float(f1), 4),
        "csi": round(float(csi), 4),
    }


def extent_iou(observed_mask: np.ndarray, simulated_mask: np.ndarray) -> dict[str, float | int]:
    """Compute intersection-over-union (IoU) on aligned binary flood extent rasters."""
    obs = np.asarray(observed_mask, dtype=bool)
    sim = np.asarray(simulated_mask, dtype=bool)
    if obs.shape != sim.shape:
        raise ValueError(f"Mask shape mismatch: observed {obs.shape} vs simulated {sim.shape}")
    inter = int(np.sum(obs & sim))
    union = int(np.sum(obs | sim))
    iou = inter / union if union > 0 else 1.0
    return {
        "intersection_cells": inter,
        "union_cells": union,
        "n_cells": int(obs.size),
        "iou": round(float(iou), 4),
    }


def depth_metrics(
    observed_depth_m: np.ndarray | list[float],
    simulated_depth_m: np.ndarray | list[float],
) -> dict[str, float | int]:
    """Compute depth MAE (m), RMSE (m), and bias (m) where depth observations exist."""
    obs = np.asarray(observed_depth_m, dtype=np.float64)
    sim = np.asarray(simulated_depth_m, dtype=np.float64)
    if obs.shape != sim.shape:
        raise ValueError(f"Shape mismatch: observed {obs.shape} vs simulated {sim.shape}")
    valid = np.isfinite(obs) & np.isfinite(sim)
    n = int(np.sum(valid))
    if n == 0:
        return {"n": 0, "mae_m": float("nan"), "rmse_m": float("nan"), "bias_m": float("nan")}
    diff = sim[valid] - obs[valid]
    return {
        "n": n,
        "mae_m": round(float(np.mean(np.abs(diff))), 4),
        "rmse_m": round(float(np.sqrt(np.mean(diff**2))), 4),
        "bias_m": round(float(np.mean(diff)), 4),
    }


def timing_error_min(observed_peak_min: float, simulated_peak_min: float) -> float:
    """Signed peak/onset timing error in minutes (``simulated - observed``)."""
    return round(float(simulated_peak_min - observed_peak_min), 3)


def composite_objective(
    *,
    csi: float,
    depth_mae_m: float | None,
    volume_rel_error: float | None,
    weights: dict[str, float],
) -> float:
    """Lower-is-better composite calibration objective defined by ``configs/swmm.yaml``.

    Formula:
        ``L = w_csi * (1 - CSI) + w_depth * depth_mae_m + w_vol * volume_rel_error``
    Missing terms (e.g., when no depth observations exist) are re-normalized across
    available terms so the objective remains well-scaled.
    """
    terms: list[tuple[float, float]] = [(float(weights.get("csi_weight", 0.6)), 1.0 - float(csi))]
    if depth_mae_m is not None and np.isfinite(depth_mae_m):
        terms.append((float(weights.get("depth_mae_weight", 0.3)), float(depth_mae_m)))
    if volume_rel_error is not None and np.isfinite(volume_rel_error):
        terms.append((float(weights.get("volume_rel_weight", 0.1)), float(volume_rel_error)))
    w_sum = sum(w for w, _ in terms)
    if w_sum <= 0.0:
        raise ValueError("Composite objective weights must sum to > 0")
    return round(float(sum(w * v for w, v in terms) / w_sum), 6)


def ensemble_summary(values: list[float] | np.ndarray) -> dict[str, float | int]:
    """Summarize a metric across an accepted parameter ensemble (scenario envelope, not bounds)."""
    arr = np.asarray(values, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return {"n_ensemble": 0, "median": float("nan"), "p05": float("nan"), "p95": float("nan")}
    return {
        "n_ensemble": int(arr.size),
        "median": round(float(np.median(arr)), 4),
        "p05": round(float(np.percentile(arr, 5)), 4),
        "p95": round(float(np.percentile(arr, 95)), 4),
    }


def summarize_metric_dicts(rows: list[dict[str, Any]], keys: list[str]) -> dict[str, dict[str, float | int]]:
    """Compute ensemble summaries for each numeric metric key across run evaluations."""
    return {
        k: ensemble_summary([float(r[k]) for r in rows if k in r and r[k] is not None])
        for k in keys
    }


def evaluate_inundation_against_observations(
    inundation_tif: Path,
    observations_gdf: gpd.GeoDataFrame,
    *,
    buffer_m: float = 60.0,
    flood_depth_threshold_m: float = 0.05,
    expected_crs: str = "EPSG:32643",
) -> dict[str, Any]:
    """Compare surface-spread ``inundation.tif`` against geolocated flood observations (§6.4, P5).

    Enforces Principle P5: historical flood observations (Points or Polygons in EPSG:32643)
    are evaluated against the surface-spread inundation raster, never raw SWMM node flooding.

    Args:
        inundation_tif: Path to ``inundation.tif`` (metres, EPSG:32643, ``nodata = -9999``).
        observations_gdf: GeoDataFrame matching §6.4 (``obs_id, geometry, depth_m``) in EPSG:32643.
            Optional boolean column ``observed_flooded`` (defaults to ``True`` for flood reports).
        buffer_m: Search buffer around Point observations (metres, default 60 m = ~2 DEM cells).
        flood_depth_threshold_m: Simulated depth (m) above which a location counts as flooded.
        expected_crs: Required metric CRS (default ``EPSG:32643``).

    Returns:
        Dict with classification metrics (``n, precision, recall, f1, csi``), depth metrics
        (where ``depth_m`` is non-null), per-observation simulated max depths, and the
        mandatory 30 m DEM resolution caveat.
    """
    if observations_gdf.crs is None or observations_gdf.crs.to_string() != expected_crs:
        raise ValueError(f"observations_gdf CRS must be {expected_crs}, got {observations_gdf.crs}")
    if len(observations_gdf) == 0:
        raise ValueError("observations_gdf is empty; cannot evaluate against zero observations")

    with rasterio.open(inundation_tif) as src:
        if src.crs is None or src.crs.to_string() != expected_crs:
            raise ValueError(f"inundation_tif CRS must be {expected_crs}, got {src.crs}")
        nodata = src.nodata
        sim_depths: list[float] = []
        for geom in observations_gdf.geometry:
            query_geom = geom.buffer(buffer_m) if geom.geom_type == "Point" else geom
            try:
                clipped, _ = rasterio_mask(src, [query_geom], crop=True, filled=False)
                arr = np.ma.filled(clipped[0], np.nan).astype(np.float64)
                if nodata is not None:
                    arr[arr == nodata] = np.nan
                max_d = float(np.nanmax(arr)) if np.any(np.isfinite(arr)) else 0.0
            except ValueError:
                max_d = 0.0
            sim_depths.append(max(max_d, 0.0))

    sim_arr = np.asarray(sim_depths, dtype=np.float64)
    if "observed_flooded" in observations_gdf.columns:
        obs_flooded = observations_gdf["observed_flooded"].astype(bool).to_numpy()
    else:
        obs_flooded = np.ones(len(observations_gdf), dtype=bool)
    sim_flooded = sim_arr >= float(flood_depth_threshold_m)

    cls_m = classification_metrics(obs_flooded, sim_flooded)
    if "depth_m" in observations_gdf.columns:
        obs_depths = pd.to_numeric(observations_gdf["depth_m"], errors="coerce").to_numpy(dtype=np.float64)
        dep_m = depth_metrics(obs_depths, sim_arr)
    else:
        dep_m = {"n": 0, "mae_m": float("nan"), "rmse_m": float("nan"), "bias_m": float("nan")}

    return {
        "classification": cls_m,
        "depth": dep_m,
        "buffer_m": float(buffer_m),
        "flood_depth_threshold_m": float(flood_depth_threshold_m),
        "simulated_max_depths_m": [round(float(x), 4) for x in sim_arr],
        "resolution_caveat": (
            "Evaluated on 30 m DEM quasi-static volume-fill inundation raster; "
            "cannot resolve street-scale flooding or micro-topography (§5.4)."
        ),
    }
