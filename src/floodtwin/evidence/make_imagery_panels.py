"""Build imagery review panels for network_v2 links and the city spot-check sample.

    python -m floodtwin.evidence.make_imagery_panels

Writes data/interim/imagery_review/panels/<set>__<link_id>.png and a metadata table
data/interim/imagery_review/panel_metadata.csv. Labels are then recorded by a reviewer in
data/curated/imagery_review.csv (see floodtwin.evidence.imagery for the label rules).
"""

from __future__ import annotations

import logging
import sys

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString

from floodtwin.evidence.imagery import panel_for_link
from floodtwin.geo.config import REPO_ROOT, geo_config

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    g = geo_config()
    epsg = int(g["crs_metric"].split(":")[1])
    root = REPO_ROOT / "data/interim/imagery_review"
    cache, out = root / "tiles", root / "panels"
    out.mkdir(parents=True, exist_ok=True)
    sets = []
    v2 = gpd.read_file(REPO_ROOT / "data/processed/domlur_a25_b13/network_v2.gpkg", layer="links")
    sets.append(("network_v2", v2[["link_id", "hierarchy", "geometry"]]))
    sample = pd.read_csv(REPO_ROOT / "reports/tables/01_spot_check_sample.csv")
    city = gpd.read_file(REPO_ROOT / "data/processed/bengaluru/network_city_v1.gpkg", layer="links")
    # spot-check ids are pre-split seg_ids; take every city link derived from them
    rows = []
    for sid in sample["seg_id"]:
        sub = city[(city["link_id"] == sid) | city["link_id"].str.startswith(sid + ".")]
        if len(sub):
            geom = sub.geometry.union_all() if len(sub) > 1 else sub.geometry.iloc[0]
            if geom.geom_type != "LineString":
                geom = max(geom.geoms, key=lambda s: s.length)
            rows.append({"link_id": sid, "hierarchy": sub["hierarchy"].iloc[0], "geometry": geom})
    sets.append(("spot_check", gpd.GeoDataFrame(rows, geometry="geometry", crs=city.crs)))
    meta_rows = []
    for name, frame in sets:
        for r in frame.itertuples():
            p = out / f"{name}__{r.link_id}.png"
            img, metas = panel_for_link(LineString(r.geometry.coords), half_m=100, px=300, epsg=epsg, cache=cache)
            img.save(p)
            for i, m in enumerate(metas):
                meta_rows.append({"set": name, "link_id": r.link_id, "hierarchy": r.hierarchy,
                                  "length_m": round(r.geometry.length, 1), "window": i, **m})
            log.info("%s %s windows=%d", name, r.link_id, len(metas))
    pd.DataFrame(meta_rows).to_csv(root / "panel_metadata.csv", index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
