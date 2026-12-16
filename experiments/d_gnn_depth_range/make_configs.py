"""Write the ensemble configs for this experiment (one per data set). Fixed before any training.

Run from the repo root:  python experiments/d_gnn_depth_range/make_configs.py
Depth (mm) = event total (80 mm for syn_mod) x rainfall_scale. Hyetograph shape is the same for
every run (Role B's make_synthetic_hyetograph); only depth changes.
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

log = logging.getLogger(__name__)
OUT = Path("experiments/d_gnn_depth_range")
MOD, EXT = "20260101_domlur_syn_mod", "20260102_domlur_syn_ext"
BASE = {
    "exp_class": "B_synthetic",
    "catchment_id": "domlur_a25_b13",
    "model_version": "role_b_v1",
    "network_version": "686ff654f522c87f",  # network_v2, as c007/c011
    "method": "lhs",
    "fixed_topology": True,
}

# name -> (event, n_samples, seed, ranges file, fixed rainfall_scale or None)
SETS = {
    "d001_train": (MOD, 1850, 20270101, "train", None),  # depth 40-200 mm, uniform
    "d002_ho110": (MOD, 150, 20270111, "test", 110 / 80),
    "d003_ho130eq": (MOD, 150, 20270112, "test", 130 / 80),  # 130 mm, consistent rain features
    "d004_ho130orig": (EXT, 150, 20270113, "test", 1.0),  # original syn_ext storm at scale 1
    "d005_ho150": (MOD, 150, 20270114, "test", 150 / 80),
    "d006_ho230": (MOD, 150, 20270115, "test", 230 / 80),
    "d007_curve": (MOD, 600, 20270121, "test", None),  # depth 40-240 mm, new parameter draws
}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for name, (event, n, seed, rng, fixed) in SETS.items():
        gen = {
            "exp_id": name,
            **BASE,
            "event_ids": [event],
            "n_samples": n,
            "seed": seed,
            "ranges_path": f"experiments/d_gnn_depth_range/ranges_wide_{rng}.yaml",
        }
        if fixed is not None:
            gen["fixed"] = {"rainfall_scale": round(fixed, 6)}
        cfg = {
            "generator": gen,
            "runner": {"use_connectors": False, "apply_evidence_status": True},
            "analysis": {"type": "envelope", "n_workers": 18},
        }
        (OUT / f"{name}.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        log.info("wrote %s", name)


if __name__ == "__main__":
    main()
