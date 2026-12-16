"""Minimal read-only GeoPackage vector reader (stdlib ``sqlite3`` + ``struct``) -> GeoJSON.

Handles the geometry types the handoff uses (Point, LineString, Polygon and their Multi* forms),
and reprojects to EPSG:4326 at the API boundary (data-and-contracts.md: convert only there).
"""

from __future__ import annotations

import sqlite3
import struct
from pathlib import Path
from typing import Any

from floodtwin.common.crs import WEB_EPSG

Coords = Any  # nested lists of [x, y]

_ENVELOPE_DOUBLES = {0: 0, 1: 4, 2: 6, 3: 6, 4: 8}


class GpkgError(ValueError):
    """The file is not a readable GeoPackage or the layer is missing."""


def _read_wkb(buf: bytes, pos: int) -> tuple[dict[str, Any], int]:
    order = "<" if buf[pos] == 1 else ">"
    (wkb_type,) = struct.unpack_from(order + "I", buf, pos + 1)
    pos += 5
    base = wkb_type % 1000  # tolerate ISO Z/M offsets; only x, y are kept
    dims = 2 + (1 if wkb_type // 1000 in (1, 3) else 0) + (1 if wkb_type // 1000 in (2, 3) else 0)

    def pt(p: int) -> tuple[list[float], int]:
        vals = struct.unpack_from(order + "d" * dims, buf, p)
        return [vals[0], vals[1]], p + 8 * dims

    def ring(p: int) -> tuple[list[list[float]], int]:
        (n,) = struct.unpack_from(order + "I", buf, p)
        p += 4
        pts = []
        for _ in range(n):
            xy, p = pt(p)
            pts.append(xy)
        return pts, p

    if base == 1:
        xy, pos = pt(pos)
        return {"type": "Point", "coordinates": xy}, pos
    if base == 2:
        pts, pos = ring(pos)
        return {"type": "LineString", "coordinates": pts}, pos
    if base == 3:
        (nr,) = struct.unpack_from(order + "I", buf, pos)
        pos += 4
        rings = []
        for _ in range(nr):
            r, pos = ring(pos)
            rings.append(r)
        return {"type": "Polygon", "coordinates": rings}, pos
    if base in (4, 5, 6):
        (n,) = struct.unpack_from(order + "I", buf, pos)
        pos += 4
        parts = []
        for _ in range(n):
            g, pos = _read_wkb(buf, pos)
            parts.append(g["coordinates"])
        name = {4: "MultiPoint", 5: "MultiLineString", 6: "MultiPolygon"}[base]
        return {"type": name, "coordinates": parts}, pos
    raise GpkgError(f"unsupported WKB geometry type {wkb_type}")


def decode_geometry(blob: bytes | None) -> dict[str, Any] | None:
    """Decode a GeoPackageBinary blob to a GeoJSON-style geometry (source CRS), or ``None``."""
    if blob is None:
        return None
    if blob[:2] != b"GP":
        raise GpkgError("geometry blob lacks the GeoPackage 'GP' magic")
    flags = blob[3]
    if flags & 0b10000:  # empty geometry
        return None
    env = (flags >> 1) & 0b111
    if env not in _ENVELOPE_DOUBLES:
        raise GpkgError(f"invalid GeoPackage envelope indicator {env}")
    start = 8 + 8 * _ENVELOPE_DOUBLES[env]
    geom, _ = _read_wkb(blob, start)
    return geom


def _map_coords(c: Coords, fn: Any) -> Coords:
    if c and isinstance(c[0], (int, float)):
        return fn(c)
    return [_map_coords(x, fn) for x in c]


def reproject(geom: dict[str, Any], src_epsg: int, dst_epsg: int = WEB_EPSG) -> dict[str, Any]:
    """Reproject a GeoJSON-style geometry (lon/lat output for EPSG:4326). Needs ``pyproj``."""
    if src_epsg == dst_epsg:
        return geom
    try:
        from pyproj import Transformer
    except ImportError as exc:  # pragma: no cover
        raise ImportError("the API needs pyproj: pip install 'floodtwin[api]'") from exc
    tr = Transformer.from_crs(src_epsg, dst_epsg, always_xy=True)

    def conv(xy: list[float]) -> list[float]:
        x, y = tr.transform(xy[0], xy[1])
        return [round(x, 7), round(y, 7)]

    return {"type": geom["type"], "coordinates": _map_coords(geom["coordinates"], conv)}


def list_layers(path: Path | str) -> list[str]:
    """Names of the feature/attribute tables in a GeoPackage."""
    con = _open(path)
    try:
        return [
            r[0] for r in con.execute("SELECT table_name FROM gpkg_contents ORDER BY table_name")
        ]
    finally:
        con.close()


def _open(path: Path | str) -> sqlite3.Connection:
    p = Path(path)
    if not p.is_file():
        raise GpkgError(f"{p}: file not found")
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def read_layer(
    path: Path | str, layer: str, *, to_epsg: int | None = WEB_EPSG
) -> tuple[list[dict[str, Any]], int | None]:
    """Read a layer as GeoJSON features.

    Returns:
        ``(features, source_epsg)``. Geometries are reprojected to ``to_epsg`` (``None`` keeps the
        source CRS). Attribute-only tables return features with ``geometry = None``.
    """
    con = _open(path)
    try:
        q = '"' + layer.replace('"', '""') + '"'
        known = {r[0] for r in con.execute("SELECT table_name FROM gpkg_contents")}
        if layer not in known:
            raise GpkgError(f"{layer!r} is not a layer of {path}; available: {sorted(known)}")
        geo = con.execute(
            "SELECT column_name, srs_id FROM gpkg_geometry_columns WHERE table_name = ?", (layer,)
        ).fetchone()
        gcol = geo["column_name"] if geo else None
        src = int(geo["srs_id"]) if geo else None
        feats: list[dict[str, Any]] = []
        for row in con.execute(f"SELECT * FROM {q}"):
            props = {k: row[k] for k in row.keys() if k != gcol and k != "fid"}
            geom = decode_geometry(row[gcol]) if gcol else None
            if geom is not None and src is not None and to_epsg is not None:
                geom = reproject(geom, src, to_epsg)
            feats.append({"type": "Feature", "geometry": geom, "properties": props})
        return feats, src
    finally:
        con.close()
