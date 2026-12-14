from __future__ import annotations

import struct

import pytest

from floodtwin.api.gpkg import GpkgError, decode_geometry, read_layer, reproject


def _blob(wkb: bytes, flags: int = 1) -> bytes:
    return b"GP" + bytes([0, flags]) + struct.pack("<i", 32643) + wkb


def _pt(x, y):
    return struct.pack("<BIdd", 1, 1, x, y)


def _ls(pts):
    return struct.pack("<BII", 1, 2, len(pts)) + b"".join(struct.pack("<dd", *p) for p in pts)


def test_point_linestring_polygon():
    assert decode_geometry(_blob(_pt(1.0, 2.0))) == {"type": "Point", "coordinates": [1.0, 2.0]}
    g = decode_geometry(_blob(_ls([(0, 0), (1, 1)])))
    assert g == {"type": "LineString", "coordinates": [[0.0, 0.0], [1.0, 1.0]]}
    ring = [(0, 0), (1, 0), (1, 1), (0, 0)]
    poly = struct.pack("<BIII", 1, 3, 1, len(ring)) + b"".join(struct.pack("<dd", *p) for p in ring)
    assert decode_geometry(_blob(poly))["type"] == "Polygon"


def test_multilinestring_and_envelope():
    multi = struct.pack("<BII", 1, 5, 2) + _ls([(0, 0), (1, 0)]) + _ls([(2, 2), (3, 3)])
    g = decode_geometry(_blob(multi))
    assert g["type"] == "MultiLineString" and len(g["coordinates"]) == 2
    env = struct.pack("<4d", 0, 1, 0, 1)  # envelope indicator 1 -> 32 bytes
    assert decode_geometry(_blob(env + _pt(5, 6), flags=1 | (1 << 1))) == {
        "type": "Point",
        "coordinates": [5.0, 6.0],
    }


def test_empty_none_and_errors():
    assert decode_geometry(None) is None
    assert decode_geometry(_blob(b"", flags=1 | 0b10000)) is None
    with pytest.raises(GpkgError, match="magic"):
        decode_geometry(b"XX" + bytes(20))
    with pytest.raises(GpkgError, match="unsupported"):
        decode_geometry(_blob(struct.pack("<BI", 1, 17)))
    with pytest.raises(GpkgError, match="envelope"):
        decode_geometry(_blob(b"", flags=1 | (7 << 1)))


def test_reproject_utm_to_lonlat():
    g = reproject({"type": "Point", "coordinates": [786000.0, 1435000.0]}, 32643)
    lon, lat = g["coordinates"]
    assert 77.0 < lon < 78.0 and 12.5 < lat < 13.5  # Bengaluru
    assert reproject({"type": "Point", "coordinates": [1, 2]}, 4326)["coordinates"] == [1, 2]


def test_read_layer_errors(tmp_path):
    with pytest.raises(GpkgError, match="not found"):
        read_layer(tmp_path / "none.gpkg", "nodes")
