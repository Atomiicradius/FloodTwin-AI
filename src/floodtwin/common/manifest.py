"""Run manifests (data-and-contracts.md, "Reproducibility and run manifests")."""

from __future__ import annotations

import json
import platform
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from floodtwin.common.contracts import ScenarioSpec
from floodtwin.common.hashing import sha256_json

_TRACKED_PACKAGES = (
    "pyswmm",
    "swmm.toolkit",
    "geopandas",
    "rasterio",
    "numpy",
    "scipy",
    "pandas",
    "torch",
)


class DirtyTreeError(RuntimeError):
    """Raised when a reportable experiment is started from a modified git tree."""


def get_git_info(repo_dir: Path | None = None) -> tuple[str | None, bool | None]:
    """Return ``(git_commit_sha, git_dirty)``, or ``(None, None)`` outside a git repository."""
    cwd = str(repo_dir) if repo_dir is not None else None
    try:
        commit = (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=cwd, stderr=subprocess.DEVNULL
            )
            .decode("utf-8")
            .strip()
        )
        status = (
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=cwd, stderr=subprocess.DEVNULL
            )
            .decode("utf-8")
            .strip()
        )
        return commit, bool(status)
    except (subprocess.SubprocessError, OSError):
        return None, None


def require_clean_tree(repo_dir: Path | None = None) -> str:
    """Return the current commit, or raise ``DirtyTreeError``.

    Anything that will be reported must run from a clean tree (data-and-contracts.md). Unknown git
    state (not a repository) also fails, because a result without a commit cannot be reproduced.
    """
    commit, dirty = get_git_info(repo_dir)
    if commit is None:
        raise DirtyTreeError("not a git repository: cannot record the commit for a reportable run")
    if dirty:
        raise DirtyTreeError(
            "git tree has uncommitted changes: commit them before a reportable run"
        )
    return commit


def get_software_versions() -> dict[str, str | None]:
    """Versions of the key scientific packages (``None`` if not installed)."""
    versions: dict[str, str | None] = {"python": platform.python_version()}
    for mod_name in _TRACKED_PACKAGES:
        try:
            mod = __import__(mod_name, fromlist=["__version__"])
            versions[mod_name] = str(getattr(mod, "__version__", "unknown"))
        except ImportError:
            versions[mod_name] = None
    return versions


def write_manifest(
    out_path: Path,
    *,
    run_id: str,
    spec: ScenarioSpec,
    config_hash: str,
    model_inp_hash: str,
    input_file_hashes: dict[str, str],
    continuity_errors: dict[str, float | None],
    start_utc: datetime,
    end_utc: datetime,
    runtime_s: float,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Write a contract-compliant ``manifest.json``.

    Args:
        out_path: Destination file (parent directories are created).
        run_id: Run identifier (see ``make_run_id``).
        spec: The ``ScenarioSpec`` that was executed.
        config_hash: SHA-256 of the configuration used.
        model_inp_hash: SHA-256 of the generated SWMM ``.inp``.
        input_file_hashes: Label -> SHA-256 of each input file.
        continuity_errors: SWMM runoff / routing continuity errors (percent).
        start_utc: Start time, timezone-aware.
        end_utc: End time, timezone-aware.
        runtime_s: Wall-clock seconds.
        extra: Additional keys merged on top (e.g. connector mode).

    Returns:
        ``out_path``.
    """
    git_commit, git_dirty = get_git_info()
    manifest: dict[str, Any] = {
        "run_id": run_id,
        "scenario_id": spec.scenario_id,
        "exp_class": spec.exp_class,
        "catchment_id": spec.catchment_id,
        "event_id": spec.event_id,
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "config_hash": config_hash,
        "network_version": spec.network_version,
        "model_version": spec.model_version,
        "model_inp_hash": model_inp_hash,
        "param_set_hash": sha256_json(spec.params),
        "params": dict(spec.params),
        "modifications": [asdict(m) for m in spec.modifications],
        "input_file_hashes": dict(input_file_hashes),
        "seed": int(spec.seed),
        "continuity_errors": dict(continuity_errors),
        "software_versions": get_software_versions(),
        "hardware": {"platform": platform.platform(), "processor": platform.processor()},
        "start_time_utc": start_utc.astimezone(timezone.utc).isoformat(),
        "end_time_utc": end_utc.astimezone(timezone.utc).isoformat(),
        "runtime_s": round(float(runtime_s), 4),
    }
    if extra:
        manifest.update(extra)
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return path
