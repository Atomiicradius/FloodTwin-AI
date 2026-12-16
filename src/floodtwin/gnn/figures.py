"""Static report figures for the GNN benchmark and ablations (PNG, light background).

    PYTHONPATH=src python -m floodtwin.gnn.figures --exp-dir results/c008_gnn_benchmark

Draws whatever the folder holds: learning curves and extrapolation (``gnn_metrics.csv``),
cost curves with break-even (``cost_curves.csv``, ``break_even.csv``), the screening check
(``screening_pool.csv``) and ablations (``ablation_runs.csv``). The report carries the same
numbers as tables.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from floodtwin.uncertainty.figures import CONTEXT, SERIES, TEXT, TEXT2, _save, _title, plt, style

VARIANT_COLOR = {"baseline": SERIES[0], "physics": SERIES[1]}


def _exp_class(exp: Path) -> str:
    for name in ("gnn_manifest.json", "ablation_manifest.json"):
        if (exp / name).exists():
            return json.loads((exp / name).read_text(encoding="utf-8"))["exp_class"]
    return "B_synthetic"


def fig_learning_curve(exp: Path, cls: str) -> Path:
    """Node MAE and total-volume error against training-set size (random split)."""
    m = pd.read_csv(exp / "gnn_metrics.csv")
    r = m[m.split == "random"]
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.2))
    panels = [
        ("node_volume_mae_m3", "node flood volume MAE (m³)", 1.0),
        ("total_volume_rel_error_median", "total-volume error, median (%)", 100.0),
    ]
    for ax, (col, label, k) in zip(axes, panels, strict=True):
        for v, d in r.groupby("variant"):
            d = d.sort_values("n_train")
            ax.plot(
                d["n_train"],
                d[col] * k,
                marker="o",
                ms=6,
                color=VARIANT_COLOR.get(v, TEXT2),
                markeredgecolor="white",
                markeredgewidth=1.5,
                label=v,
            )
        ax.set_xscale("log")
        ticks = sorted(r["n_train"].unique())
        ax.set_xticks(ticks, [f"{t:,}" for t in ticks])
        ax.minorticks_off()
        ax.set_ylim(bottom=0)
        ax.set_xlabel("training scenarios")
        ax.set_title(label, loc="left", color=TEXT2)
    axes[0].legend(fontsize=8)
    n_test = int(r["n_scenarios"].iloc[0])
    _title(fig, f"GNN learning curve (test set: {n_test} scenarios, one seed per point)", cls)
    fig.tight_layout(rect=(0, 0, 1, 0.84))
    return _save(fig, exp / "figures", "learning_curve")


def fig_extrapolation(exp: Path, cls: str) -> Path | None:
    """Total-volume error in-distribution vs on held-out storm / rainfall region."""
    m = pd.read_csv(exp / "gnn_metrics.csv")
    ext = m[m.split != "random"]
    if ext.empty:
        return None
    rnd = m[m.split == "random"]
    rows = []
    for split, d in ext.groupby("split", sort=False):
        for _, row in d.iterrows():
            ref = rnd[rnd.variant == row.variant]
            ref = ref.iloc[(ref["n_train"] - row.n_train).abs().argmin()]
            rows.append(
                (
                    split,
                    row.variant,
                    ref.total_volume_rel_error_median,
                    row.total_volume_rel_error_median,
                    int(ref.n_train),
                    int(row.n_train),
                )
            )
    names = {
        s: s.replace("heldout_event:", "unseen storm: ").replace(
            "rainfall_scale>", "rainfall scale > "
        )
        for s in ext["split"].unique()
    }
    fig, ax = plt.subplots(figsize=(7.6, 0.9 * len(rows) + 1.4))
    for i, (_split, v, a, b, _na, _nb) in enumerate(rows):
        c = VARIANT_COLOR.get(v, TEXT2)
        ax.plot([a * 100, b * 100], [i, i], color=c, lw=2, alpha=0.5)
        ax.scatter([a * 100], [i], s=40, facecolor="white", edgecolor=c, linewidth=2, zorder=3)
        ax.scatter([b * 100], [i], s=55, color=c, edgecolor="white", linewidth=1.5, zorder=4)
        ax.annotate(
            f"{b * 100:.1f} % (random split: {a * 100:.1f} %)",
            (max(a, b) * 100, i),
            xytext=(10, 0),
            textcoords="offset points",
            va="center",
            color=TEXT2,
        )
    ax.set_yticks(range(len(rows)), [f"{names[r[0]]}\n{r[1]} (train n={r[5]:,})" for r in rows])
    ax.set_xlabel("total-volume error, median (%)   ○ random split of similar size   ● held out")
    ax.set_xlim(0, max(max(r[2], r[3]) for r in rows) * 100 * 1.45)
    ax.grid(axis="y", visible=False)
    _title(fig, "Extrapolation: error outside the training data", cls)
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    return _save(fig, exp / "figures", "extrapolation")


def fig_cost(exp: Path, cls: str) -> Path:
    """T_SWMM(N) and T_GNN(N) for the most accurate model, with break-even marked."""
    be = pd.read_csv(exp / "break_even.csv")
    cc = pd.read_csv(exp / "cost_curves.csv")
    best = be.sort_values("total_volume_rel_error_median").iloc[0]
    d = cc[(cc.variant == best.variant) & (cc.n_train == best.n_train)]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    ax.plot(d["n_scenarios"], d["t_swmm_s"] / 3600, color=SERIES[0], label="direct SWMM")
    ax.plot(
        d["n_scenarios"],
        d["t_gnn_s"] / 3600,
        color=SERIES[1],
        label="GNN (data + training + inference + SWMM checks)",
    )
    if pd.notna(best.break_even_n):
        n = int(best.break_even_n)
        t = (n * best.t_swmm) / 3600
        ax.scatter([n], [t], s=60, color=TEXT, zorder=4)
        ax.annotate(
            f"break-even N* ≈ {n:,}",
            (n, t),
            xytext=(-10, 12),
            ha="right",
            textcoords="offset points",
            color=TEXT,
        )
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("scenarios to evaluate (N)")
    ax.set_ylabel("wall-clock time (hours)")
    ax.legend(fontsize=8, loc="upper left")
    _title(
        fig,
        f"Cost curves: {best.variant} GNN, {int(best.n_train):,} training scenarios "
        f"(SWMM {best.t_swmm:.2f} s/run, GNN {best.t_inference * 1e3:.2f} ms)",
        cls,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    return _save(fig, exp / "figures", "cost_curves")


def fig_screening(exp: Path, cls: str) -> Path | None:
    """GNN-predicted vs SWMM total flood volume on the independent pool."""
    p = exp / "screening_pool.csv"
    if not p.exists():
        return None
    s = pd.read_csv(p)
    man = json.loads((exp / "gnn_manifest.json").read_text(encoding="utf-8"))["screening"]
    k = int(man["top_k"])
    x, y = s["swmm_total_m3"] / 1e6, s["pred_total_m3"] / 1e6
    top_true = set(np.argsort(-s["swmm_total_m3"].to_numpy())[:k])
    top_pred = set(np.argsort(-s["pred_total_m3"].to_numpy())[:k])
    both = np.array(sorted(top_true & top_pred))
    missed = np.array(sorted(top_true - top_pred))
    fig, ax = plt.subplots(figsize=(5.0, 4.4))
    ax.scatter(x, y, s=12, color=CONTEXT, linewidths=0, label="pool scenario")
    lim = [0, max(x.max(), y.max()) * 1.05]
    ax.plot(lim, lim, color=TEXT2, lw=1, ls="--")
    if len(both):
        ax.scatter(
            x[both],
            y[both],
            s=40,
            color=SERIES[0],
            edgecolor="white",
            linewidth=1.5,
            label=f"in SWMM's and GNN's top {k} ({len(both)})",
            zorder=3,
        )
    if len(missed):
        ax.scatter(
            x[missed],
            y[missed],
            s=40,
            color=SERIES[1],
            marker="s",
            edgecolor="white",
            linewidth=1.5,
            label=f"SWMM top {k}, missed by GNN ({len(missed)})",
            zorder=3,
        )
    ax.set_xlim(lim)
    ax.set_ylim(lim)
    ax.set_xlabel("SWMM total flood volume (million m³)")
    ax.set_ylabel("GNN prediction (million m³)")
    ax.legend(fontsize=8, loc="upper left")
    _title(
        fig,
        f"Screening check: {man['pool_size']} unseen scenarios, "
        f"Spearman {man['spearman_total_volume']:.3f}",
        cls,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    return _save(fig, exp / "figures", "screening")


def fig_ablation(exp: Path, cls: str) -> Path | None:
    """Per-variant total-volume error: one dot per seed, mean marked."""
    p = exp / "ablation_runs.csv"
    if not p.exists():
        return None
    r = pd.read_csv(p)
    names = list(dict.fromkeys(r["name"]))
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 0.55 * len(names) + 1.8), sharey=True)
    panels = [
        ("total_volume_rel_error_median", "total-volume error, median (%)", 100.0),
        ("node_volume_mae_m3", "node flood volume MAE (m³)", 1.0),
    ]
    for ax, (col, label, k) in zip(axes, panels, strict=True):
        for i, nm in enumerate(names):
            v = r.loc[r.name == nm, col].to_numpy() * k
            ax.scatter(v, np.full(len(v), i), s=26, color=CONTEXT, zorder=2)
            ax.scatter(
                [v.mean()], [i], s=60, color=SERIES[0], edgecolor="white", linewidth=1.5, zorder=3
            )
        ax.set_xlim(left=0)
        ax.set_title(label, loc="left", color=TEXT2)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(names)), names)
    axes[0].invert_yaxis()
    n_seeds = r.groupby("name").size().max()
    n_train = int(r["n_train"].iloc[0])
    _title(
        fig,
        f"GNN ablations: grey = one seed, blue = mean (up to {n_seeds} seeds, "
        f"{n_train:,} training scenarios)",
        cls,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.84))
    return _save(fig, exp / "figures", "ablation")


def make_figures(exp_dir: Path) -> list[Path]:
    """Draw every figure the experiment folder has data for."""
    exp = Path(exp_dir)
    style()
    cls = _exp_class(exp)
    out: list[Path | None] = []
    if (exp / "gnn_metrics.csv").exists():
        out += [fig_learning_curve(exp, cls), fig_extrapolation(exp, cls)]
    if (exp / "cost_curves.csv").exists():
        out.append(fig_cost(exp, cls))
    out += [fig_screening(exp, cls), fig_ablation(exp, cls)]
    return [p for p in out if p is not None]


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Role C: GNN report figures.")
    ap.add_argument("--exp-dir", required=True, type=Path, nargs="+")
    args = ap.parse_args(argv)
    for d in args.exp_dir:
        for p in make_figures(d):
            sys.stdout.write(f"{p}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
