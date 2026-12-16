"""Summarise train_eval.py output: tables (markdown) and the error-versus-depth figure.

    python experiments/d_gnn_depth_range/summarise.py --out <train_eval output dir> --dest <dir>
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

log = logging.getLogger("d_gnn_depth_range")
FULL = ["full", "full_r1", "full_r2", "full_r3"]
ORDER = ["narrow", "wide_matched", "mid", "full"]
SETS = ["d002_ho110", "d003_ho130eq", "d005_ho150", "d004_ho130orig", "d006_ho230"]


def pct(x: float) -> str:
    return f"{100 * x:.1f} %"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--dest", type=Path, required=True)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    a.dest.mkdir(parents=True, exist_ok=True)
    m = pd.read_csv(a.out / "heldout_metrics.csv")
    per = pd.read_csv(a.out / "heldout_per_scenario.csv")
    cur = pd.read_csv(a.out / "depth_curve.csv")
    lines: list[str] = []

    # Table 1: per point (seed 20270132) x held-out set
    lines.append("### Median (p90) total-volume error, one seed per point\n")
    lines.append("| Training point | " + " | ".join(SETS) + " |")
    lines.append("|---|" + "---:|" * len(SETS))
    for p in ORDER:
        r = m[m.point == p].set_index("set")
        cells = [
            f"{pct(r.loc[s, 'median_rel_error'])} ({pct(r.loc[s, 'p90_rel_error'])})" for s in SETS
        ]
        lines.append(f"| {p} | " + " | ".join(cells) + " |")

    # Table 2: headline over 4 seeds
    lines.append("\n### Headline (`full`, 4 training seeds): median error per held-out storm\n")
    lines.append(
        "| Held-out set | seed 1 | seed 2 | seed 3 | seed 4 | mean | min-max | median signed bias (mean) | p90 (mean) |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---|---:|---:|")
    for s in SETS:
        v = m[(m.set == s) & m.point.isin(FULL)].set_index("point").loc[FULL]
        x = v["median_rel_error"].to_numpy()
        lines.append(
            f"| {s} | "
            + " | ".join(pct(t) for t in x)
            + f" | **{pct(x.mean())}** | {pct(x.min())}-{pct(x.max())} | "
            f"{100 * v['median_signed_error'].mean():+.1f} % | {pct(v['p90_rel_error'].mean())} |"
        )

    # Pooled in-range vs 230 for full (pooled scenarios per seed, then mean over seeds)
    lines.append(
        "\n### Pooled in-range (110 + 130 consistent + 150 mm, 450 runs) versus 230 mm, per model\n"
    )
    lines.append("| Point | in-range median | in-range p90 | 230 mm median | 230 mm p90 |")
    lines.append("|---|---:|---:|---:|---:|")
    for p in ORDER[:3] + FULL:
        d = per[per.point == p]
        i = d[d.set.isin(["d002_ho110", "d003_ho130eq", "d005_ho150"])]["rel_error"]
        o = d[d.set == "d006_ho230"]["rel_error"]
        lines.append(
            f"| {p} | {pct(i.median())} | {pct(i.quantile(.9))} | {pct(o.median())} | {pct(o.quantile(.9))} |"
        )

    # Curve table (full mean over seeds, narrow, mid)
    lines.append(
        "\n### Error versus depth (d007, 600 new parameter draws, median error per 20 mm bin)\n"
    )
    lines.append("| Depth bin (mm) | n | narrow | wide_matched | mid | full (mean of 4 seeds) |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    piv = cur.pivot_table(index="bin_lo_mm", columns="point", values="median_rel_error")
    n_bin = cur[cur.point == "narrow"].set_index("bin_lo_mm")["n"]
    for b in piv.index:
        fm = piv.loc[b, [c for c in FULL if c in piv.columns]].mean()
        lines.append(
            f"| {b}-{b + 20} | {int(n_bin.get(b, 0))} | {pct(piv.loc[b, 'narrow'])} | "
            f"{pct(piv.loc[b, 'wide_matched'])} | {pct(piv.loc[b, 'mid'])} | {pct(fm)} |"
        )
    (a.dest / "results_tables.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    x = piv.index.to_numpy() + 10
    for p, c in (("narrow", "#c0392b"), ("wide_matched", "#e67e22"), ("mid", "#2980b9")):
        ax.plot(x, 100 * piv[p], "o-", color=c, label=p, lw=1.5, ms=4)
    full = piv[[c for c in FULL if c in piv.columns]]
    ax.plot(
        x,
        100 * full.mean(axis=1),
        "o-",
        color="#27ae60",
        label="full (mean of 4 seeds)",
        lw=2.2,
        ms=4,
    )
    ax.fill_between(x, 100 * full.min(axis=1), 100 * full.max(axis=1), color="#27ae60", alpha=0.2)
    for lo, hi, lab in ((56, 104, "narrow range"), (40, 200, "full range")):
        ax.axvspan(
            lo, hi, ymin=0, ymax=0.02 if lab == "narrow range" else 0.045, color="grey", alpha=0.5
        )
    ax.axvline(200, color="#27ae60", ls=":", lw=1)
    ax.set_yscale("log")
    ax.set_xlabel("storm depth (mm; 80 mm event x rainfall_scale)")
    ax.set_ylabel("median total-volume error (%)")
    ax.set_title(
        "Error versus depth on 600 new runs (B_synthetic, one hyetograph shape)", fontsize=10
    )
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(a.dest / "error_vs_depth.png", dpi=130)
    log.info("wrote %s", a.dest)
    np.seterr(all="ignore")


if __name__ == "__main__":
    main()
