"""Read-side access to repo outputs for the API. Nothing here writes to disk."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from floodtwin.api import gpkg
from floodtwin.common.hashing import sha256_file
from floodtwin.common.paths import load_project_config
from floodtwin.common.registry import RegistryError, connect, connect_readonly, index_directory

NETWORK_RE = re.compile(r"^network_v(\d+)\.gpkg$")
LAYERS = ("nodes", "links", "inferred_connections", "rejected", "catchment", "id_map")


class NotFound(LookupError):
    """The requested resource does not exist in this checkout."""


class Repo:
    """A checkout rooted at ``root`` (contains ``configs/project.yaml``)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.cfg = load_project_config(self.root)
        self.processed = self.root / self.cfg["paths"]["data_processed"]
        self.results = self.root / self.cfg["paths"]["results"]
        self.registry_db = self.root / self.cfg["paths"]["registry_db"]
        outputs = self.cfg.get("outputs") or {}
        self.role_c_tables = self.root / outputs.get("role_c_tables", "reports/tables/role_c")
        self.verification = self.root / outputs.get(
            "synthetic_verification", "reports/tables/b_synthetic_verification.json"
        )

    # ---- helpers
    def rel(self, p: Path) -> str:
        try:
            return p.resolve().relative_to(self.root).as_posix()
        except ValueError:
            return p.as_posix()

    def catchment_meta(self, cid: str) -> dict[str, Any]:
        meta = (self.cfg.get("catchments") or {}).get(cid, {})
        return {
            "label": meta.get("label", cid),
            "status": meta.get("status"),
            "decision": meta.get("decision"),
        }

    # ---- catchments and networks
    def network_files(self, cid: str) -> dict[int, Path]:
        d = self.processed / cid
        if not d.is_dir():
            raise NotFound(f"unknown catchment {cid!r}")
        out = {}
        for f in d.iterdir():
            m = NETWORK_RE.match(f.name)
            if m:
                out[int(m.group(1))] = f
        return out

    def catchment_ids(self) -> list[str]:
        if not self.processed.is_dir():
            return []
        return sorted(
            d.name
            for d in self.processed.iterdir()
            if d.is_dir() and any(NETWORK_RE.match(f.name) for f in d.iterdir())
        )

    def network_path(self, cid: str, version: int | None = None) -> Path:
        files = self.network_files(cid)
        if not files:
            raise NotFound(f"catchment {cid!r} has no network_v<N>.gpkg")
        v = max(files) if version is None else version
        if v not in files:
            raise NotFound(f"catchment {cid!r} has no network_v{v}.gpkg (have {sorted(files)})")
        return files[v]

    def network_version(self, network_path: Path) -> str | None:
        """Semantic ``network_version`` (content hash of the node/link/connector tables, Role A) read from
        ``network_v<N>_validation.json`` beside the GeoPackage. This, not the GeoPackage file hash, is the
        network identity. ``None`` when the validation file is missing: the manifest.json value is not
        used because it can describe a different network version."""
        m = NETWORK_RE.match(network_path.name)
        if not m:
            return None
        vf = network_path.with_name(f"network_v{m.group(1)}_validation.json")
        if not vf.is_file():
            return None
        data = json.loads(vf.read_text(encoding="utf-8"))
        v = data.get("network_version") if isinstance(data, dict) else None
        return str(v) if v else None

    def data_manifest(self, cid: str) -> dict[str, Any] | None:
        mp = self.processed / cid / "manifest.json"
        if not mp.is_file():
            return None
        data = json.loads(mp.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None

    def layer(
        self, cid: str, layer: str, version: int | None = None
    ) -> tuple[list[dict[str, Any]], Path]:
        if layer not in LAYERS:
            raise NotFound(f"unknown layer {layer!r}; choose one of {list(LAYERS)}")
        path = self.network_path(cid, version)
        try:
            feats, _ = gpkg.read_layer(path, layer)
        except gpkg.GpkgError as exc:
            raise NotFound(str(exc)) from exc
        return feats, path

    def status_counts(self, path: Path) -> dict[str, int]:
        feats, _ = gpkg.read_layer(path, "links", to_epsg=None)
        counts: dict[str, int] = {}
        for f in feats:
            s = str(f["properties"].get("evidence_status"))
            counts[s] = counts.get(s, 0) + 1
        return dict(sorted(counts.items()))

    def layer_counts(self, path: Path) -> dict[str, int]:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            out = {}
            for (t,) in con.execute("SELECT table_name FROM gpkg_contents"):
                out[t] = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            return dict(sorted(out.items()))
        finally:
            con.close()

    # ---- registry
    def open_registry(self) -> sqlite3.Connection:
        """Read-only registry if ``results/registry.sqlite`` exists, else an in-memory index of
        ``results/**/manifest.json`` built at call time (the service never writes files)."""
        try:
            return connect_readonly(self.registry_db)
        except RegistryError:
            con = connect(":memory:")
            if self.results.is_dir():
                index_directory(con, self.results)
            return con

    def run_dir(self, manifest_path: str) -> Path:
        p = Path(manifest_path)
        return (p if p.is_absolute() else self.root / p).parent

    # ---- Role B synthetic verification report
    def verification_report(self) -> tuple[dict[str, Any], Path]:
        if not self.verification.is_file():
            raise NotFound(
                f"{self.rel(self.verification)} not found; run `python -m floodtwin.swmm.verify_pipeline`"
            )
        return json.loads(self.verification.read_text(encoding="utf-8")), self.verification

    def sha(self, p: Path) -> str:
        return sha256_file(p)
