"""Validate every Role A handoff product against data-and-contracts.md.

    python -m floodtwin.geo.validate          # exit code 1 if any check fails

Checks: raw files vs MANIFEST.lock (sha256); network_v2 (both connector options);
flood_observations (§6.4 columns, enums, UTC timestamps, CRS); flood_locations, rain_stations
(CRS, ids); candidate_factors and GNN feature tables reference real ids. Writes
reports/tables/role_a_validation.json.
"""

from __future__ import annotations

import json
import logging
import sys

import geopandas as gpd
import pandas as pd
import yaml

from floodtwin.geo import handoff
from floodtwin.geo.config import REPO_ROOT, geo_config, manifest, sha256_file

log = logging.getLogger(__name__)
OBS_COLS = ["obs_id", "event_id", "geometry", "timestamp_utc", "observation_type", "depth_m", "source",
            "source_url", "confidence", "quality_notes"]
OBS_TYPES = {"complaint", "news", "photo", "gauge", "sar", "survey"}
CONF = {"low", "medium", "high"}


def run() -> list[dict]:
    g = geo_config()
    crs = g["crs_metric"]
    res: list[dict] = []

    def chk(group, name, ok, detail=""):
        res.append({"group": group, "check": name, "passed": bool(ok), "detail": str(detail)})

    lock = yaml.safe_load((REPO_ROOT / "data/MANIFEST.lock.yaml").read_text(encoding="utf-8"))
    for s in manifest()["sources"]:
        p = REPO_ROOT / "data/raw" / s["id"] / s["filename"]
        chk("raw", f"{s['id']} sha256 matches lock", p.exists() and sha256_file(p) == lock[s["id"]]["sha256"])

    d = REPO_ROOT / "data/processed/domlur_a25_b13"
    gp = d / "network_v2.gpkg"
    N = gpd.read_file(gp, layer="nodes"); L = gpd.read_file(gp, layer="links")
    C = gpd.read_file(gp, layer="catchment"); X = gpd.read_file(gp, layer="inferred_connections")
    for label, conns, col in [("mapped only", None, "node_type"), ("with connectors", X, "node_type_if_connected")]:
        for c in handoff.validate_network(N, L, C, crs, conns, col):
            chk(f"network_v2 ({label})", c["check"], c["passed"], c["detail"])
    chk("network_v2", "connectors are INFERRED/PROPOSED", (X["provenance"] == "INFERRED").all() and (X["status"] == "PROPOSED").all())
    chk("network_v2", "direction_provenance INFERRED", (L["direction_provenance"] == "INFERRED").all())
    chk("network_v2", "provenance_elev valid", N["provenance_elev"].isin({"MEASURED", "DOCUMENTED", "ESTIMATED", "ASSUMED", "INFERRED"}).all())

    for path in [REPO_ROOT / "data/processed/bengaluru/flood_observations.parquet", d / "flood_observations.parquet"]:
        o = gpd.read_parquet(path)
        tag = f"observations ({path.parent.name})"
        miss = [c for c in OBS_COLS if c not in o.columns]
        chk(tag, "contract columns present", not miss, miss)
        chk(tag, "CRS is EPSG:32643", o.crs is not None and o.crs.to_epsg() == 32643, o.crs.to_epsg() if o.crs else None)
        chk(tag, "obs_id unique", o["obs_id"].is_unique)
        chk(tag, "observation_type enum", o["observation_type"].isin(OBS_TYPES).all())
        chk(tag, "confidence enum", o["confidence"].isin(CONF).all())
        chk(tag, "timestamps are UTC-aware", str(o["timestamp_utc"].dt.tz) == "UTC", o["timestamp_utc"].dt.tz)
        chk(tag, "every row cites a source URL", o["source_url"].str.startswith("http").all())

    for name in ["flood_locations.gpkg", "rain_stations.gpkg"]:
        f = gpd.read_file(REPO_ROOT / "data/processed/bengaluru" / name)
        idc = "loc_id" if "loc_id" in f.columns else "station_id"
        chk(name, "CRS is EPSG:32643", f.crs is not None and f.crs.to_epsg() == 32643, f.crs.to_epsg() if f.crs else None)
        chk(name, f"{idc} unique", f[idc].is_unique)
        chk(name, "no empty geometry", (~f.geometry.is_empty).all())

    cf = pd.read_csv(d / "candidate_factors.csv")
    known = set(L["link_id"]) | set(X["conn_id"])
    chk("candidate_factors", "targets exist", cf["target"].isin(known).all())
    nf = pd.read_parquet(d / "gnn_node_features.parquet"); ef = pd.read_parquet(d / "gnn_edge_features.parquet")
    chk("gnn_features", "node ids match network_v2", set(nf["node_id"]) == set(N["node_id"]))
    chk("gnn_features", "edge ids = links + connectors", set(ef["edge_id"]) == known)
    chk("gnn_features", "edge ends are nodes", set(ef["from_node"]) | set(ef["to_node"]) <= set(N["node_id"]))
    return res


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    res = run()
    out = REPO_ROOT / "reports/tables/role_a_validation.json"
    out.write_text(json.dumps({"checks": res, "passed": sum(r["passed"] for r in res), "total": len(res)}, indent=1),
                   encoding="utf-8")
    bad = [r for r in res if not r["passed"]]
    for r in bad:
        log.error("FAIL %s: %s %s", r["group"], r["check"], r["detail"])
    print(f"{len(res) - len(bad)}/{len(res)} checks passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
