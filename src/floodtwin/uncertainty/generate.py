"""Command-line entry point: write an experiment's scenario specs to disk.

    PYTHONPATH=src python -m floodtwin.uncertainty.generate --config experiments/<exp_id>/config.yaml

Reads the ``generator:`` block of the experiment config and writes, under
``results/<exp_id>/scenarios/`` (``results/`` is not committed):

- ``specs/<scenario_id>.yaml``: one ``ScenarioSpec`` each, loadable with
  ``ScenarioSpec.from_yaml`` and runnable with ``python -m floodtwin.swmm.run``;
- ``scenarios.csv``: one row per scenario (ids, seed and every parameter value);
- ``manifest.json``: run manifest (``context/data-and-contracts.md``, run manifests).
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import platform
import sys
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import yaml

from floodtwin.uncertainty._role_b import (
    ScenarioSpec,
    get_git_info,
    get_software_versions,
    load_events_config,
    load_parameter_ranges,
    sha256_file,
    sha256_json,
)
from floodtwin.uncertainty.generator import GeneratorConfig, generate_scenarios, varied_names

log = logging.getLogger(__name__)


def load_generator_config(path: Path) -> tuple[GeneratorConfig, dict]:
    """Read ``path`` and return ``(GeneratorConfig, raw generator mapping)``."""
    with Path(path).open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    if not isinstance(raw, dict) or "generator" not in raw:
        raise ValueError(f"{path} must be a mapping with a 'generator:' block")
    return GeneratorConfig.from_dict(raw["generator"]), raw["generator"]


def resolve_network_version(cfg: GeneratorConfig) -> str:
    """Use the configured hash, or compute it the way Role B does (first 16 hex of SHA-256)."""
    if cfg.network_version:
        return cfg.network_version
    assert cfg.network_path is not None  # guaranteed by GeneratorConfig
    if not cfg.network_path.exists():
        raise FileNotFoundError(f"network GeoPackage not found: {cfg.network_path}")
    return sha256_file(cfg.network_path)[:16]


def write_scenarios(
    specs: Sequence[ScenarioSpec],
    out_dir: Path,
    *,
    cfg: GeneratorConfig,
    raw_config: dict,
    varied: Sequence[str],
    start_utc: datetime,
    runtime_s: float,
) -> Path:
    """Write spec YAMLs, the scenario index and the manifest; return ``out_dir``."""
    out_dir = Path(out_dir)
    spec_dir = out_dir / "specs"
    if spec_dir.exists() and any(spec_dir.iterdir()):
        raise FileExistsError(
            f"{spec_dir} already has specs; delete it or use a new exp_id so old and new "
            f"scenarios never mix"
        )
    spec_dir.mkdir(parents=True, exist_ok=True)

    for spec in specs:
        with (spec_dir / f"{spec.scenario_id}.yaml").open("w", encoding="utf-8") as fh:
            yaml.safe_dump(spec.to_dict(), fh, sort_keys=False)

    param_names = sorted(specs[0].params) if specs else []
    with (out_dir / "scenarios.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["scenario_id", "event_id", "seed", *param_names])
        for spec in specs:
            writer.writerow(
                [spec.scenario_id, spec.event_id, spec.seed, *(spec.params[p] for p in param_names)]
            )

    git_commit, git_dirty = get_git_info()
    manifest = {
        "run_id": f"{start_utc.strftime('%Y%m%dT%H%M%SZ')}_{sha256_json(raw_config)[:8]}",
        "exp_id": cfg.exp_id,
        "exp_class": cfg.exp_class,
        "step": "scenario_generation",
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "config_hash": sha256_json(raw_config),
        "config": raw_config,
        "network_version": specs[0].network_version if specs else cfg.network_version,
        "model_version": cfg.model_version,
        "input_file_hashes": {
            str(cfg.ranges_path): sha256_file(cfg.ranges_path),
            str(cfg.events_path): sha256_file(cfg.events_path),
        },
        "seed": cfg.seed,
        "method": cfg.method,
        "n_samples": cfg.n_samples,
        "n_scenarios": len(specs),
        "varied_parameters": list(varied),
        "scenario_set_hash": sha256_json([s.to_dict() for s in specs]),
        "software_versions": get_software_versions(),
        "hardware": {"platform": platform.platform(), "processor": platform.processor()},
        "start_time_utc": start_utc.isoformat(),
        "end_time_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_s": round(runtime_s, 4),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    return out_dir


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description="Generate seeded ScenarioSpec files (Role C).")
    ap.add_argument("--config", required=True, type=Path, help="experiments/<exp_id>/config.yaml")
    ap.add_argument("--results-dir", type=Path, default=Path("results"))
    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    start = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    cfg, raw = load_generator_config(args.config)
    ranges = load_parameter_ranges(cfg.ranges_path)
    events = load_events_config(cfg.events_path)
    network_version = resolve_network_version(cfg)
    specs = generate_scenarios(cfg, ranges, events, network_version)
    varied = varied_names(cfg, ranges)
    out = write_scenarios(
        specs,
        args.results_dir / cfg.exp_id / "scenarios",
        cfg=cfg,
        raw_config=raw,
        varied=varied,
        start_utc=start,
        runtime_s=time.perf_counter() - t0,
    )
    log.info("wrote %d specs to %s", len(specs), out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
