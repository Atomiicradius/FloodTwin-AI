"""Shared provenance for GNN experiment manifests (data-and-contracts.md, run manifests).

Fills the manifest fields required of every experiment that the GNN drivers do not get from
an ensemble directly: git state, network and model versions of the training data, hashes of
input files, software, hardware and memory use.
"""

from __future__ import annotations

import json
import os
import platform
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import torch

from floodtwin.uncertainty._role_b import get_git_info, get_software_versions, sha256_file


def resolve_dir(path: str | Path, data_root: Path | None) -> Path:
    """Map a config path ``results/<exp>`` onto ``data_root/<exp>`` when a root is given.

    Lets the committed config be used unchanged while large ensembles live outside the
    repository (for example outside a OneDrive-synced folder).
    """
    p = Path(path)
    if data_root is not None and p.parts and p.parts[0] == "results":
        return Path(data_root).joinpath(*p.parts[1:])
    return p


def dataset_provenance(dataset_dir: Path) -> dict[str, Any]:
    """Versions, seed and class of an ensemble, from its experiment manifest."""
    m = json.loads((Path(dataset_dir) / "experiment_manifest.json").read_text(encoding="utf-8"))
    return {
        k: m.get(k)
        for k in (
            "exp_id",
            "exp_class",
            "network_version",
            "model_version",
            "seed",
            "git_commit",
            "git_dirty",
            "config_hash",
        )
    }


def peak_memory_mb() -> float | None:
    """Peak resident memory of this process in MB (Windows: peak working set)."""
    try:
        import psutil
    except ImportError:  # pragma: no cover - psutil is optional
        return None
    mi = psutil.Process(os.getpid()).memory_info()
    peak = getattr(mi, "peak_wset", None) or mi.rss
    return round(peak / 2**20, 1)


def common_manifest(input_files: Iterable[Path], torch_threads: int) -> dict[str, Any]:
    """Git, software, hardware, memory and input-file hashes for a GNN manifest."""
    commit, dirty = get_git_info()
    return {
        "git_commit": commit,
        "git_dirty": dirty,
        "input_file_hashes": {str(p): sha256_file(Path(p)) for p in input_files},
        "software_versions": {**get_software_versions(), "torch": torch.__version__},
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "gpu": "none (CPU only)",
            "torch_threads": torch_threads,
            "peak_memory_mb": peak_memory_mb(),
        },
    }


def n_parameters(model: torch.nn.Module) -> int:
    """Number of trainable parameters."""
    return int(sum(p.numel() for p in model.parameters() if p.requires_grad))
