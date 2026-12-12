"""Imagery evidence (technical-specs §5.3 `imagery_evidence`): prepare review panels and load labels.

Imagery: Esri World Imagery (export + identify REST endpoints). For each window the image
metadata (capture date, resolution, stated positional accuracy, sensor) is recorded from the
service's identify response. Images are cached under data/interim/imagery_review/ and are
NOT redistributed (Esri terms); only labels and metadata are tracked, in
data/curated/imagery_review.csv.

Labels (one per link), assigned by visual interpretation of the panels:
    VISIBLE       an open drain/channel is visible along the mapped line (within the stated
                  positional accuracy)                                  -> imagery_evidence = 1
    UNCLEAR       canopy, shadow, road edge or a possibly covered drain; cannot tell
                                                                        -> NaN (not assessed)
    CONTRADICTED  the line crosses continuous buildings/plots with no corridor at all
                                                                        -> imagery_evidence = 0
An absent visible channel is never read as "drain does not exist" (covered drains are common);
CONTRADICTED is used only when no corridor of any kind is present.
"""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from PIL import Image, ImageDraw

EXPORT = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export"
IDENTIFY = "https://services.arcgisonline.com/arcgis/rest/services/World_Imagery/MapServer/identify"
UA = {"User-Agent": "floodtwin-research/0.1 (academic drainage audit)"}
LABEL_VALUE = {"VISIBLE": 1.0, "CONTRADICTED": 0.0, "UNCLEAR": np.nan}


def window_centres(line, n_max: int = 3, min_len_m: float = 150.0) -> list:
    """Points along a line at 25/50/75 % (or the midpoint for short lines)."""
    fr = [0.5] if line.length < min_len_m else [0.25, 0.5, 0.75][:n_max]
    return [line.interpolate(f, normalized=True) for f in fr]


def fetch_window(x: float, y: float, half_m: float, px: int, epsg: int, cache: Path) -> tuple[Image.Image, dict]:
    """Fetch an image window (metric bbox) and its imagery metadata; cached on disk."""
    key = f"{int(x)}_{int(y)}_{int(half_m)}_{px}"
    img_p, meta_p = cache / f"{key}.png", cache / f"{key}.json"
    if img_p.exists() and meta_p.exists():
        return Image.open(img_p).convert("RGB"), json.loads(meta_p.read_text(encoding="utf-8"))
    cache.mkdir(parents=True, exist_ok=True)
    bbox = f"{x - half_m},{y - half_m},{x + half_m},{y + half_m}"
    for k in range(4):
        try:
            r = requests.get(EXPORT, timeout=90, headers=UA, params={
                "bbox": bbox, "bboxSR": epsg, "imageSR": epsg, "size": f"{px},{px}", "format": "png", "f": "image"})
            r.raise_for_status()
            img = Image.open(io.BytesIO(r.content)).convert("RGB")
            q = requests.get(IDENTIFY, timeout=90, headers=UA, params={
                "geometry": f"{x},{y}", "geometryType": "esriGeometryPoint", "sr": epsg, "layers": "top",
                "tolerance": 1, "mapExtent": bbox, "imageDisplay": f"{px},{px},96", "returnGeometry": "false",
                "f": "json"}).json()
            att = (q.get("results") or [{}])[0].get("attributes", {})
            meta = {"date": att.get("DATE (YYYYMMDD)") or att.get("SRC_DATE2"), "resolution_m": att.get("RESOLUTION (M)"),
                    "accuracy_m": att.get("ACCURACY (M)"), "sensor": att.get("DESCRIPTION"),
                    "source": att.get("SOURCE"), "release": att.get("ReleaseName")}
            img.save(img_p)
            meta_p.write_text(json.dumps(meta), encoding="utf-8")
            return img, meta
        except (requests.RequestException, OSError, ValueError):
            time.sleep(5 * (k + 1))
    raise RuntimeError(f"imagery fetch failed at {x},{y}")


def panel_for_link(line, half_m: float, px: int, epsg: int, cache: Path) -> tuple[Image.Image, list[dict]]:
    """Side-by-side panels (plain | with mapped line in red) for up to 3 windows along a link."""
    tiles, metas = [], []
    for c in window_centres(line):
        img, meta = fetch_window(c.x, c.y, half_m, px, epsg, cache)
        over = img.copy()
        d = ImageDraw.Draw(over)
        sx = px / (2 * half_m)
        pts = [((xx - (c.x - half_m)) * sx, ((c.y + half_m) - yy) * sx) for xx, yy in np.asarray(line.coords)]
        d.line(pts, fill=(255, 0, 0), width=2)
        tiles += [img, over]
        metas.append(meta)
    w = Image.new("RGB", (px * len(tiles) + 4 * (len(tiles) - 1), px), (255, 255, 255))
    for i, t in enumerate(tiles):
        w.paste(t, (i * (px + 4), 0))
    return w, metas


def load_labels(path: Path) -> pd.DataFrame:
    """Read data/curated/imagery_review.csv and map labels to indicator values."""
    df = pd.read_csv(path, dtype=str)
    bad = set(df["label"]) - set(LABEL_VALUE)
    if bad:
        raise ValueError(f"unknown imagery labels: {bad}")
    df["imagery_evidence"] = df["label"].map(LABEL_VALUE).astype(float)
    return df


def values_for_ids(link_ids, labels: pd.DataFrame) -> np.ndarray:
    """imagery_evidence per link id from loaded labels (NaN where not reviewed).

    A label for a pre-split id applies to its split children ("X" -> "X.0", "X.a"); a parent
    inherits its children's value when the known (non-NaN) child values agree.
    """
    val = dict(zip(labels["link_id"], labels["imagery_evidence"]))
    reviewed = list(val)
    out = []
    for lid in link_ids:
        if lid in val:
            out.append(val[lid]); continue
        parent = next((p for p in reviewed if lid.startswith(p + ".")), None)
        if parent is not None:
            out.append(val[parent]); continue
        known = {v for k, v in val.items() if k.startswith(lid + ".") and not np.isnan(v)}
        out.append(known.pop() if len(known) == 1 else np.nan)
    return np.asarray(out, dtype=float)
