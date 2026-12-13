"""CLI entry point for reproducible SWMM scenario execution.

Usage (matches ``FLOODTWIN_TEAM_PLAN.md`` §4 Role B Definition of Done):
    python -m floodtwin.swmm.run --scenario <spec.yaml> --out-dir <dir>
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from floodtwin.swmm.contracts import ScenarioSpec
from floodtwin.swmm.runner import run_scenario

log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments, execute ``run_scenario``, and log summary."""
    parser = argparse.ArgumentParser(
        prog="python -m floodtwin.swmm.run",
        description="Run a deterministic FloodTwin-AI SWMM scenario from a YAML spec.",
    )
    parser.add_argument(
        "--scenario",
        type=Path,
        required=True,
        help="Path to ScenarioSpec YAML file.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory (defaults to results/<scenario_id>).",
    )
    parser.add_argument("--network", type=Path, default=None, help="Optional network_v2.gpkg path.")
    parser.add_argument("--dem", type=Path, default=None, help="Optional conditioned DEM GeoTIFF.")
    parser.add_argument("--mask", type=Path, default=None, help="Optional catchment_mask.tif.")
    parser.add_argument("--rainfall", type=Path, default=None, help="Optional rainfall Parquet/CSV.")
    parser.add_argument("--config", type=Path, default=None, help="Optional configs/swmm.yaml.")
    parser.add_argument(
        "--use-connectors",
        action="store_true",
        default=None,
        help="Enable Role A's inferred_connections layer.",
    )
    parser.add_argument(
        "--official-baseline",
        action="store_true",
        help="Disable evidence-status capacity scaling (official-network model, P8).",
    )
    parser.add_argument(
        "--spread",
        action="store_true",
        help="Run volume-fill surface spreading to produce inundation.tif.",
    )
    parser.add_argument(
        "--timeseries",
        action="store_true",
        help="Also write node_timeseries.parquet.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    spec = ScenarioSpec.from_yaml(args.scenario)
    out_dir = args.out_dir or Path("results") / spec.scenario_id

    res = run_scenario(
        spec=spec,
        out_dir=out_dir,
        network_path=args.network,
        dem_path=args.dem,
        mask_path=args.mask,
        rainfall_path=args.rainfall,
        config_path=args.config,
        use_connectors=args.use_connectors,
        apply_evidence_status=not args.official_baseline,
        record_timeseries=args.timeseries,
        run_surface_spreading=args.spread,
    )
    log.info(
        "Completed run %s | status=%s | runtime=%.2fs | model_hash=%s | continuity=%s",
        res.run_id,
        res.status,
        res.runtime_s,
        res.model_hash[:12],
        json.dumps(res.continuity_errors),
    )
    return 0 if res.status != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
