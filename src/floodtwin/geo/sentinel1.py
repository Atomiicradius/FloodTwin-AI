"""Sentinel-1 usability check for a flood event (P14). Real data only; never forces SAR in.

    python -m floodtwin.geo.sentinel1                 # download scenes and analyse (~1 h on a slow link)
    python -m floodtwin.geo.sentinel1 --from-rasters  # recompute the speckle check from saved rasters

Data: Sentinel-1 RTC (radiometrically terrain-corrected gamma0, 10 m) from Microsoft Planetary
Computer, all from relative orbit 165 (descending):
    event      S1A 2022-09-05 00:40 UTC  (~12 h after the night of 4-5 Sep 2022)
    pre-event  S1A 2022-08-12 00:40 UTC  (previous same-orbit pass; Sentinel-1B had failed)
    dry ref.   S1A 2023-02-20 00:40 UTC  (dry season, for permanent water)

Method (standard open-water logic for C-band VV):
    water            VV gamma0 < water_db (smooth open water is dark)
    new water        water on the event date AND not water on the dry reference AND
                     VV_event - VV_pre <= -drop_db (darkening since the pre-event pass)
Then the share of new-water pixels inside BBMP and inside the selected catchment, and whether
any new water lies within `near_m` of each event-tagged observation (2022-09-05 reports) and
of the official flood locations.

Known physics limits (project-context §6.5): 10 m pixels, double-bounce in built-up areas
(flooded streets can look BRIGHTER, not darker), layover/shadow, and water that receded
before 06:10 IST. A negative result therefore means "SAR does not show it", not "no flooding".
"""

from __future__ import annotations

import json
import logging
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import requests
import shapely
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject
from rasterio.windows import from_bounds

from floodtwin.geo.config import REPO_ROOT, geo_config, raw_path
from floodtwin.geo.kml import read_kml

log = logging.getLogger(__name__)
UA = {"User-Agent": "floodtwin-research/0.1"}
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-1-rtc/items/"
SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"
SCENES = {
    "event_20220905": "S1A_IW_GRDH_1SDV_20220905T004028_20220905T004053_044862_055BB0_rtc",
    "pre_20220812": "S1A_IW_GRDH_1SDV_20220812T004026_20220812T004051_044512_054FD9_rtc",
    "dry_20230220": "S1A_IW_GRDH_1SDV_20230220T004024_20230220T004049_047312_05ADAE_rtc",
}
WATER_DB = -18.0
DROP_DB = 3.0
NEAR_M = 100.0


def read_vv(item_id: str, bounds_m, crs: str, transform, shape) -> np.ndarray:
    """Read VV gamma0 (linear) for an item and resample it onto the target 10 m grid."""
    it = requests.get(STAC + item_id, headers=UA, timeout=90).json()
    href = requests.get(SIGN, params={"href": it["assets"]["vv"]["href"]}, headers=UA, timeout=90).json()["href"]
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rasterio.open(href) as src:
            # read a generous window in the source CRS, then reproject onto our grid
            from rasterio.warp import transform_bounds
            b = transform_bounds(crs, src.crs, *bounds_m, densify_pts=21)
            win = from_bounds(*b, src.transform).round_offsets().round_lengths()
            arr = src.read(1, window=win, boundless=True, fill_value=0).astype("float32")
            wt = src.window_transform(win)
            out = np.zeros(shape, dtype="float32")
            reproject(arr, out, src_transform=wt, src_crs=src.crs, dst_transform=transform, dst_crs=crs,
                      resampling=Resampling.average, src_nodata=0, dst_nodata=0)
    return out


def to_db(lin: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(lin > 0, 10 * np.log10(lin), np.nan)


def speckle_robustness(ev: np.ndarray, pre: np.ndarray, dry: np.ndarray, sizes=(1, 3, 5)) -> dict:
    """Repeat the change statistics after k x k boxcar filtering (linear power) of all three scenes."""
    from scipy import ndimage

    def boxcar(db, k):
        if k == 1:
            return db
        lin = np.where(np.isfinite(db), 10 ** (db / 10), 0.0)
        w = np.isfinite(db).astype(float)
        m = ndimage.uniform_filter(lin, k) / np.maximum(ndimage.uniform_filter(w, k), 1e-9)
        return np.where(np.isfinite(db), 10 * np.log10(np.maximum(m, 1e-12)), np.nan)

    out = {}
    for k in sizes:
        e, p, d = boxcar(ev, k), boxcar(pre, k), boxcar(dry, k)
        v = np.isfinite(e) & np.isfinite(p) & np.isfinite(d)
        diff = e - p
        new = v & (e < WATER_DB) & ~(d < WATER_DB) & (diff <= -DROP_DB)
        out[f"{k}x{k}"] = {"brightening_ge3db_pct": round(100 * float((v & (diff >= DROP_DB)).sum()) / v.sum(), 2),
                           "darkening_le-3db_pct": round(100 * float((v & (diff <= -DROP_DB)).sum()) / v.sum(), 2),
                           "new_water_km2_whole_grid": round(float(new.sum()) * 1e-4, 3),
                           "median_diff_db": round(float(np.nanmedian(diff[v])), 2)}
    return out


def recheck_from_rasters() -> dict:
    """Recompute the speckle check from the saved dB rasters (no download) and update the JSON."""
    tdir = REPO_ROOT / "data/interim/sentinel1"

    def rd(n):
        with rasterio.open(tdir / n) as s:
            a = s.read(1).astype(float)
        a[a == -9999] = np.nan
        return a
    res = speckle_robustness(rd("vv_db_event_20220905.tif"), rd("vv_db_pre_20220812.tif"), rd("vv_db_dry_20230220.tif"))
    p = REPO_ROOT / "data/processed/bengaluru/sentinel1_analysis_20220905.json"
    r = json.loads(p.read_text(encoding="utf-8"))
    r["speckle_robustness_check"] = {"method": "boxcar mean in linear power, k x k pixels; whole analysis grid",
                                     "results": res, "reading": READING}
    p.write_text(json.dumps(r, indent=2), encoding="utf-8")
    return r


READING = ("Brightening persists after filtering and the whole scene is ~1.5 dB brighter (median) than the pre-event "
           "pass: a scene-wide shift consistent with wetter soil/surfaces after rain, which cannot be attributed to "
           "flooding or separated from urban double-bounce with these data. New-water area stays small and shrinks "
           "with filtering. Verdict unchanged: not usable for street-flood validation.")


def main() -> int:
    if "--from-rasters" in sys.argv:
        r = recheck_from_rasters()
        print(json.dumps(r["speckle_robustness_check"], indent=1))
        return 0
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    g = geo_config()
    crs = g["crs_metric"]
    zones = read_kml(raw_path("bbmp_zones_2022")).to_crs(crs)
    bbmp = shapely.union_all(zones.geometry.buffer(0).values)
    catch = gpd.read_file(REPO_ROOT / "data/processed/domlur_a25_b13/network_v2.gpkg", layer="catchment").geometry.iloc[0]
    xmin, ymin, xmax, ymax = bbmp.bounds
    res = 10.0
    transform = rasterio.transform.from_origin(np.floor(xmin), np.ceil(ymax), res, res)
    shape = (int(np.ceil((ymax - ymin) / res)), int(np.ceil((xmax - xmin) / res)))
    db = {k: to_db(read_vv(v, (xmin, ymin, xmax, ymax), crs, transform, shape)) for k, v in SCENES.items()}
    valid = np.isfinite(db["event_20220905"]) & np.isfinite(db["pre_20220812"]) & np.isfinite(db["dry_20230220"])
    water_ev = valid & (db["event_20220905"] < WATER_DB)
    water_dry = valid & (db["dry_20230220"] < WATER_DB)
    new = water_ev & ~water_dry & ((db["event_20220905"] - db["pre_20220812"]) <= -DROP_DB)
    brighten = valid & ((db["event_20220905"] - db["pre_20220812"]) >= DROP_DB)  # possible double-bounce
    m_bbmp = geometry_mask([bbmp], shape, transform, invert=True)
    m_cat = geometry_mask([catch], shape, transform, invert=True)
    px_km2 = res * res / 1e6

    def stats(mask):
        n = int((mask & valid).sum())
        return {"valid_px": n, "water_event_km2": round(float((water_ev & mask).sum()) * px_km2, 3),
                "water_dry_km2": round(float((water_dry & mask).sum()) * px_km2, 3),
                "new_water_km2": round(float((new & mask).sum()) * px_km2, 3),
                "new_water_share_pct": round(100 * float((new & mask).sum()) / max(n, 1), 3),
                "brightening_ge3db_share_pct": round(100 * float((brighten & mask).sum()) / max(n, 1), 2)}

    obs = gpd.read_parquet(REPO_ROOT / "data/processed/bengaluru/flood_observations.parquet")
    obs = obs[(obs["event_id"] == "20220905_bengaluru") & ~obs.geometry.is_empty]
    loc = gpd.read_file(REPO_ROOT / "data/processed/bengaluru/flood_locations.gpkg", layer="flood_locations")
    from rasterio.transform import rowcol

    def near_hits(points):
        out = []
        r = int(NEAR_M / res)
        for p in points:
            rr, cc = rowcol(transform, p.x, p.y)
            win = new[max(rr - r, 0): rr + r + 1, max(cc - r, 0): cc + r + 1]
            out.append(int(win.sum()))
        return out

    obs = obs.assign(new_water_px_within_100m=near_hits(obs.geometry))
    loc_hits = near_hits(loc.geometry)
    result = {
        "scenes": SCENES, "orbit": "relative orbit 165, descending", "source": "Microsoft Planetary Computer sentinel-1-rtc",
        "thresholds": {"water_vv_db": WATER_DB, "darkening_db": DROP_DB, "near_m": NEAR_M},
        "bbmp": stats(m_bbmp), "catchment_domlur_a25_b13": stats(m_cat),
        "event_reports_20220905": obs[["obs_id", "source", "new_water_px_within_100m"]].to_dict("records"),
        "event_reports_with_new_water_nearby": int((obs["new_water_px_within_100m"] > 0).sum()),
        "event_reports_total": int(len(obs)),
        "official_flood_locations_with_new_water_nearby": int(sum(h > 0 for h in loc_hits)),
        "official_flood_locations_total": int(len(loc_hits)),
    }
    # verdict rule, fixed before looking at the numbers: usable only if new water coincides with at
    # least half of the event's located reports
    share = result["event_reports_with_new_water_nearby"] / max(result["event_reports_total"], 1)
    result["verdict"] = ("USABLE_FOR_VALIDATION" if share >= 0.5 else "NOT_USABLE_FOR_STREET_FLOOD_VALIDATION")
    result["verdict_rule"] = "usable only if >= 50 % of located 2022-09-05 reports have SAR new water within 100 m"
    result["speckle_robustness_check"] = {"method": "boxcar mean in linear power, k x k pixels; whole analysis grid",
                                          "results": speckle_robustness(db["event_20220905"], db["pre_20220812"],
                                                                        db["dry_20230220"]),
                                          "reading": READING}
    out = REPO_ROOT / "data/processed/bengaluru/sentinel1_analysis_20220905.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    tdir = REPO_ROOT / "data/interim/sentinel1"
    tdir.mkdir(parents=True, exist_ok=True)
    prof = {"driver": "GTiff", "height": shape[0], "width": shape[1], "count": 1, "crs": crs, "transform": transform,
            "compress": "deflate"}
    with rasterio.open(tdir / "new_water_20220905.tif", "w", dtype="uint8", nodata=255, **prof) as d:
        d.write(np.where(valid, new.astype("uint8"), 255), 1)
    for k, a in db.items():
        with rasterio.open(tdir / f"vv_db_{k}.tif", "w", dtype="float32", nodata=-9999, **prof) as d:
            d.write(np.where(np.isfinite(a), a, -9999).astype("float32"), 1)
    log.info("verdict %s; %s", result["verdict"], json.dumps(result["bbmp"]))
    print(json.dumps({k: v for k, v in result.items() if k != "event_reports_20220905"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
