"""Write the two wider-prior ranges files for this experiment from configs/params/ranges.yaml.

Only the ``rainfall_scale`` block changes (min/max and its source note). Every other
parameter is copied byte for byte, so the 11 other priors stay Role B's v1 values.
Run from the repo root:  python experiments/d_gnn_depth_range/make_ranges.py
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)
SRC = Path("configs/params/ranges.yaml")
OUT = Path("experiments/d_gnn_depth_range")
BLOCK = re.compile(r"(?ms)^rainfall_scale:\n.*?(?=^\S|\Z)")

NOTE = (
    "Experiment d_gnn_depth_range only. On the 80 mm storm event, rainfall_scale x 80 mm is the "
    "storm depth, so this range spans {lo_mm:.0f} to {hi_mm:.0f} mm. It is a depth axis for a "
    "method test (class B_synthetic), not a gauge-bias estimate and not a calibrated multiplier."
)
TEMPLATE = """rainfall_scale:
  unit: "fraction"
  min: {lo:.2f}
  max: {hi:.2f}
  distribution: uniform
  provenance: ASSUMED
  source_note: >-
    {note}
  scope: all_events

"""


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    text = SRC.read_text(encoding="utf-8")
    if not BLOCK.search(text):
        raise SystemExit("rainfall_scale block not found")
    for name, lo, hi in (("train", 0.5, 2.5), ("test", 0.5, 3.0)):
        note = NOTE.format(lo_mm=lo * 80, hi_mm=hi * 80)
        text_new = TEMPLATE.format(lo=lo, hi=hi, note=note)
        new = BLOCK.sub(lambda _m, t=text_new: t, text, count=1)
        (OUT / f"ranges_wide_{name}.yaml").write_text(new, encoding="utf-8")
        log.info("wrote %s", OUT / f"ranges_wide_{name}.yaml")


if __name__ == "__main__":
    main()
