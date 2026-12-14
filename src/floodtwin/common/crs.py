"""CRS conventions: compute in EPSG:32643, convert to EPSG:4326 only at the API boundary."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

PROJECT_EPSG = 32643
WEB_EPSG = 4326


class CRSError(ValueError):
    """A dataset is not in the CRS the contract requires."""


def epsg_of(crs_like: Any) -> int | None:
    """Best-effort EPSG code of an int, ``"EPSG:xxxx"`` string, or an object with a ``crs`` / ``to_epsg``.

    Works for geopandas frames, rasterio datasets and pyproj CRS objects without importing them.

    Returns:
        The EPSG code, or ``None`` if the CRS is missing or has no EPSG code.
    """
    if crs_like is None:
        return None
    if isinstance(crs_like, bool):
        return None
    if isinstance(crs_like, int):
        return crs_like
    if isinstance(crs_like, str):
        text = crs_like.strip().upper()
        if text.startswith("EPSG:") and text[5:].isdigit():
            return int(text[5:])
        return None
    inner = getattr(crs_like, "crs", crs_like)
    if inner is None:
        return None
    to_epsg = getattr(inner, "to_epsg", None)
    if callable(to_epsg):
        code = to_epsg()
        return int(code) if code is not None else None
    return None


def assert_crs(crs_like: Any, expected_epsg: int = PROJECT_EPSG, what: str = "dataset") -> None:
    """Raise ``CRSError`` unless ``crs_like`` is the expected EPSG (default: the project CRS).

    Every loader calls this, so CRS are never mixed silently.
    """
    got = epsg_of(crs_like)
    if got != expected_epsg:
        raise CRSError(
            f"{what} is in EPSG:{got}, expected EPSG:{expected_epsg} (project metric CRS)"
        )


def transform_xy(
    xs: Sequence[float], ys: Sequence[float], src_epsg: int, dst_epsg: int
) -> tuple[list[float], list[float]]:
    """Transform coordinate lists between CRS (lon/lat order for EPSG:4326). Needs ``pyproj``."""
    try:
        from pyproj import Transformer
    except ImportError as exc:  # pragma: no cover - exercised only without pyproj
        raise ImportError("transform_xy needs pyproj: pip install 'floodtwin[geo]'") from exc
    tr = Transformer.from_crs(src_epsg, dst_epsg, always_xy=True)
    out_x, out_y = tr.transform(list(xs), list(ys))
    return list(out_x), list(out_y)


def to_web(xs: Sequence[float], ys: Sequence[float]) -> tuple[list[float], list[float]]:
    """Project coordinates (EPSG:32643) to lon/lat (EPSG:4326) for API output."""
    return transform_xy(xs, ys, PROJECT_EPSG, WEB_EPSG)
