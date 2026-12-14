"""Repository paths and project settings from ``configs/project.yaml`` (no hardcoded paths)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJECT_CONFIG = Path("configs") / "project.yaml"


def repo_root(start: Path | None = None) -> Path:
    """Walk up from ``start`` (default: this file) to the directory containing ``configs/project.yaml``.

    Raises:
        FileNotFoundError: If no such directory exists above ``start``.
    """
    here = Path(start).resolve() if start is not None else Path(__file__).resolve()
    for parent in [here, *here.parents]:
        if (parent / PROJECT_CONFIG).is_file():
            return parent
    raise FileNotFoundError(
        f"could not find {PROJECT_CONFIG} above {here}; run from inside the repository"
    )


def load_project_config(root: Path | None = None) -> dict[str, Any]:
    """Load ``configs/project.yaml`` as a dict."""
    base = repo_root() if root is None else Path(root)
    with (base / PROJECT_CONFIG).open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    if not isinstance(cfg, dict):
        raise ValueError(f"{base / PROJECT_CONFIG} must be a YAML mapping")
    return cfg


@dataclass(frozen=True)
class Paths:
    """Resolved absolute paths for the repository directories named in ``project.yaml``."""

    root: Path
    data_raw: Path
    data_interim: Path
    data_processed: Path
    data_curated: Path
    data_manifest: Path
    results: Path
    registry_db: Path
    reports: Path
    configs: Path

    def catchment_dir(self, catchment_id: str) -> Path:
        """``data/processed/<catchment_id>`` (does not check that it exists)."""
        return self.data_processed / catchment_id


def get_paths(root: Path | None = None) -> Paths:
    """Build ``Paths`` from ``configs/project.yaml``."""
    base = repo_root() if root is None else Path(root)
    p = load_project_config(base)["paths"]
    return Paths(
        root=base,
        data_raw=base / p["data_raw"],
        data_interim=base / p["data_interim"],
        data_processed=base / p["data_processed"],
        data_curated=base / p["data_curated"],
        data_manifest=base / p["data_manifest"],
        results=base / p["results"],
        registry_db=base / p["registry_db"],
        reports=base / p["reports"],
        configs=base / p["configs"],
    )
