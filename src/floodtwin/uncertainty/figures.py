"""Static report figures for Role C uncertainty experiments (PNG, light background).

    PYTHONPATH=src python -m floodtwin.uncertainty.figures --exp-dir results/c002_envelope

The figure type follows the experiment's ``analysis.type`` (from its manifest); figures go to
``<exp-dir>/figures/``. Every figure has a table of the same numbers in the report (colour is
never the only carrier of meaning), and every title states the experiment class.

Palette: the first three categorical slots of the dataviz reference palette (validated
all-pairs for colour-vision deficiency), grey for context marks.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

SERIES = ["#257de0", "#f47230", "#00b894"]
CONTEXT = "#b4b4b4"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
SHORT = {
    "infiltration_green_ampt_conductivity_mm_per_hr": "infiltration conductivity",
    "infiltration_green_ampt_suction_mm": "infiltration suction",
    "infiltration_green_ampt_initial_deficit": "infiltration initial deficit",
    "invert_elevation_offset_m": "invert offset",
    "outlet_condition_stage_m": "outlet stage",
    "status_capacity_factor": "status capacity factor",
    "conduit_diameter_m": "conduit diameter",
    "conduit_manning_n": "conduit Manning n",
    "burial_depth_m": "burial depth",
    "blockage_fraction": "blockage fraction",
    "rainfall_scale": "rainfall scale",
}
OUTPUT = {
    "total_flood_volume_m3": "total flood volume",
    "flooded_nodes": "flooded nodes",
    "max_node_depth_m": "max node depth",
}
EVENT_LABEL = {
    "20260101_domlur_syn_mod": "moderate storm (80 mm)",
    "20260102_domlur_syn_ext": "extreme storm (130 mm)",
}


def style() -> None:
    """Recessive axes and grid, readable text."""
    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "savefig.dpi": 150,
            "savefig.bbox": "tight",
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.labelsize": 9,
            "axes.edgecolor": CONTEXT,
            "axes.labelcolor": TEXT,
            "text.color": TEXT,
            "xtick.color": TEXT2,
            "ytick.color": TEXT2,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.6,
            "axes.axisbelow": True,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "lines.linewidth": 2.0,
        }
    )


def _title(fig: plt.Figure, text: str, exp_class: str) -> None:
    fig.suptitle(
        f"{text}\n{exp_class}: synthetic storms, provisional ranges; tests the " "method only",
        fontsize=10,
        x=0.01,
        ha="left",
        color=TEXT,
    )


def _save(fig: plt.Figure, out: Path, name: str) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def fig_envelope(exp: Path, cls: str) -> list[Path]:
    """Total flood volume across members per storm, and per-node flood frequency."""
    tot = pd.read_csv(exp / "scenario_totals.csv")
    freq = pd.read_csv(exp / "flood_frequency.csv")
    events = sorted(tot["event_id"].unique())
    paths = []

    fig, ax = plt.subplots(figsize=(6.4, 2.2 + 0.5 * len(events)))
    for i, ev in enumerate(events):
        v = tot.loc[tot.event_id == ev, "total_flood_volume_m3"].to_numpy() / 1e6
        q05, q50, q95 = np.quantile(v, [0.05, 0.5, 0.95])
        jitter = np.random.default_rng(i).uniform(-0.12, 0.12, len(v))
        ax.scatter(v, i + jitter, s=10, color=CONTEXT, linewidths=0, zorder=2)
        ax.plot([q05, q95], [i, i], color=SERIES[0], lw=3, solid_capstyle="round", zorder=3)
        ax.scatter([q50], [i], s=60, color=SERIES[0], edgecolor="white", linewidth=2, zorder=4)
        ax.annotate(
            f"median {q50:.2f}  (5–95 %: {q05:.2f}–{q95:.2f})",
            (q95, i),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
            color=TEXT2,
        )
    ax.set_yticks(range(len(events)), [EVENT_LABEL.get(e, e) for e in events])
    ax.set_ylim(-0.6, len(events) - 0.4)
    ax.set_xlabel("total node flood volume per member (million m³)")
    ax.grid(axis="y", visible=False)
    _title(fig, f"Scenario envelope of total flooding (n = {len(tot)} members)", cls)
    paths.append(_save(fig, exp / "figures", "envelope_total_volume"))

    labels = ["ROBUST_FLOODED", "UNCERTAIN", "ROBUST_DRY"]
    names = {
        "ROBUST_FLOODED": "floods in ≥ 90 %",
        "UNCERTAIN": "uncertain",
        "ROBUST_DRY": "floods in ≤ 10 %",
    }
    fig, axes = plt.subplots(
        len(events), 1, figsize=(8.4, 2.0 * len(events)), sharex=True, squeeze=False
    )
    for ax, ev in zip(axes[:, 0], events, strict=True):
        f = freq[freq.event_id == ev].sort_values("flood_frequency", ascending=False)
        x = np.arange(len(f))
        for lab, col in zip(labels, SERIES, strict=True):
            m = (f["robustness"] == lab).to_numpy()
            ax.bar(
                x[m],
                f["flood_frequency"].to_numpy()[m],
                width=0.8,
                color=col,
                label=f"{names[lab]} ({int(m.sum())} nodes)",
            )
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("share of members\nwhere node floods")
        ax.set_title(EVENT_LABEL.get(ev, ev), loc="left", color=TEXT2)
        ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=8)
        ax.set_xticks([])
        ax.grid(axis="x", visible=False)
    axes[-1, 0].set_xlabel("nodes, sorted by flood frequency")
    _title(fig, "Flood frequency per node (threshold 1 m³)", cls)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    paths.append(_save(fig, exp / "figures", "flood_frequency"))
    return paths


def _bar_panel(
    ax: plt.Axes, df: pd.DataFrame, value: str, err: str | None, title: str, color: str = SERIES[0]
) -> None:
    df = df.sort_values(value)
    y = np.arange(len(df))
    ax.barh(
        y,
        df[value],
        height=0.6,
        color=color,
        xerr=df[err] if err else None,
        error_kw={"ecolor": TEXT2, "elinewidth": 1},
    )
    ax.set_yticks(y, [SHORT.get(v, v) for v in df["parameter"]])
    ax.set_title(OUTPUT.get(title, title), loc="left", color=TEXT2)
    ax.grid(axis="y", visible=False)


def fig_morris(exp: Path, cls: str) -> list[Path]:
    """Morris μ* (with confidence) per output, normalised to the largest parameter."""
    files = sorted(exp.glob("morris_*.csv"))
    fig, axes = plt.subplots(1, len(files), figsize=(3.4 * len(files), 3.6), squeeze=False)
    for ax, f in zip(axes[0], files, strict=True):
        d = pd.read_csv(f)
        top = d["mu_star"].max() or 1.0
        d = d.assign(mu_rel=d["mu_star"] / top, conf_rel=d["mu_star_conf"] / top)
        _bar_panel(ax, d, "mu_rel", "conf_rel", d["output"].iloc[0])
        ax.set_xlabel("μ* / largest μ*")
    _title(fig, "Morris screening: which parameters move each output", cls)
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    return [_save(fig, exp / "figures", "morris_mu_star")]


def fig_sobol(exp: Path, cls: str) -> list[Path]:
    """First-order and total Sobol indices with 95 % bootstrap confidence."""
    files = sorted(p for p in exp.glob("sobol_*.csv") if not p.name.startswith("sobol_s2_"))
    fig, axes = plt.subplots(1, len(files), figsize=(4.4 * len(files), 3.4), squeeze=False)
    for ax, f in zip(axes[0], files, strict=True):
        d = pd.read_csv(f).sort_values("ST")
        y = np.arange(len(d))
        ax.barh(
            y + 0.18,
            d["ST"],
            height=0.34,
            color=SERIES[0],
            label="total (ST)",
            xerr=d["ST_conf"],
            error_kw={"ecolor": TEXT2, "elinewidth": 1},
        )
        ax.barh(
            y - 0.18,
            d["S1"],
            height=0.34,
            color=SERIES[1],
            label="first order (S1)",
            xerr=d["S1_conf"],
            error_kw={"ecolor": TEXT2, "elinewidth": 1},
        )
        ax.set_yticks(y, [SHORT.get(v, v) for v in d["parameter"]])
        ax.axvline(0, color=CONTEXT, lw=1)
        ax.set_title(OUTPUT.get(d["output"].iloc[0], d["output"].iloc[0]), loc="left", color=TEXT2)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("share of output variance")
    h, lab = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=2, fontsize=8, bbox_to_anchor=(0.5, -0.04))
    n = json.loads((exp / "experiment_manifest.json").read_text(encoding="utf-8"))["n_runs"]
    _title(fig, f"Sobol indices with 95 % confidence ({n} runs)", cls)
    fig.tight_layout(rect=(0, 0.04, 1, 0.86))
    return [_save(fig, exp / "figures", "sobol_indices")]


def fig_sweep(exp: Path, cls: str) -> list[Path]:
    """Catchment total along each one-at-a-time rainfall sweep."""
    mono = pd.read_csv(exp / "monotonicity_catchment_total.csv")
    specs = pd.read_csv(exp / "run_specs.csv")
    cfg = json.loads((exp / "experiment_manifest.json").read_text(encoding="utf-8"))["config"]
    p = cfg["analysis"]["param"]
    xs = np.sort(specs[p].unique())
    events = sorted(mono["event_id"].unique())
    fig, axes = plt.subplots(
        1, len(events), figsize=(3.6 * len(events), 3.0), sharey=True, squeeze=False
    )
    for ax, ev in zip(axes[0], events, strict=True):
        m = mono[mono.event_id == ev]
        vals = np.array([json.loads(v) for v in m["values"]]) / 1e6
        for row in vals:
            ax.plot(xs, row, color=CONTEXT, lw=1, marker="o", ms=3)
        ax.plot(xs, np.median(vals, 0), color=SERIES[0], marker="o", ms=5, label="median")
        shapes = m["shape"].value_counts().to_dict()
        ax.set_title(
            f"{EVENT_LABEL.get(ev, ev)}\n"
            + ", ".join(f"{k.lower()}: {v}" for k, v in shapes.items()),
            loc="left",
            color=TEXT2,
            fontsize=8,
        )
        ax.set_xlabel(p)
    axes[0, 0].set_ylabel("total node flood volume (million m³)")
    axes[0, 0].legend(loc="upper left", fontsize=8)
    _title(fig, f"Monotonicity: one-at-a-time sweeps of {p} (grey = one base member)", cls)
    fig.tight_layout(rect=(0, 0, 1, 0.82))
    return [_save(fig, exp / "figures", "sweep_catchment_total")]


def fig_factorial(exp: Path, cls: str) -> list[Path]:
    """Median ΔFlood per single factor, all factors together, the interaction, and Shapley."""
    s = pd.read_csv(exp / "factorial_effects_summary.csv")
    paths = []
    for (ev, out), d in s.groupby(["event_id", "output"]):
        ind = d[d.effect_type == "individual"].set_index("effect")
        shp = d[d.effect_type == "shapley"].set_index("effect").reindex(ind.index)
        comb = d[d.effect_type == "combined"].iloc[0]
        inter = d[d.effect_type == "interaction"].iloc[0]
        order = ind["median_delta"].sort_values().index
        labels = list(order) + ["all factors together", "interaction (together − Σ single)"]
        med = list(ind.loc[order, "median_delta"]) + [comb["median_delta"], inter["median_delta"]]
        lo = list(ind.loc[order, "q_lower"]) + [comb["q_lower"], inter["q_lower"]]
        hi = list(ind.loc[order, "q_upper"]) + [comb["q_upper"], inter["q_upper"]]
        k = 1e3 if "volume" in out else 1.0
        med, lo, hi = (np.asarray(v) / k for v in (med, lo, hi))
        y = np.arange(len(labels))
        fig, ax = plt.subplots(figsize=(7.2, 0.45 * len(labels) + 1.6))
        cols = [SERIES[0]] * len(order) + [SERIES[1], SERIES[2]]
        for yi, m, a, b, c in zip(y, med, lo, hi, cols, strict=True):
            ax.plot([a, b], [yi, yi], color=c, lw=3, solid_capstyle="round", alpha=0.45)
            ax.scatter([m], [yi], s=50, color=c, edgecolor="white", linewidth=2, zorder=3)
        sh = shp.loc[order, "median_delta"].to_numpy() / k
        ax.scatter(
            sh,
            y[: len(order)],
            marker="D",
            s=22,
            facecolor="white",
            edgecolor=TEXT,
            zorder=4,
            label="Shapley share (median)",
        )
        ax.axvline(0, color=TEXT2, lw=1)
        ax.set_yticks(y, labels)
        ax.grid(axis="y", visible=False)
        what = "total flood volume (thousand m³)" if k > 1 else out
        ax.set_xlabel(
            f"ΔFlood = baseline − counterfactual, {what}\n"
            "(> 0: less flooding; dot = median, bar = 5–95 % over members)"
        )
        ax.legend(loc="lower right", fontsize=8)
        n = int(d["n_members"].iloc[0])
        _title(fig, f"2^k factorial: {EVENT_LABEL.get(ev, ev)}, {n} members", cls)
        fig.tight_layout(rect=(0, 0, 1, 0.92))
        paths.append(_save(fig, exp / "figures", f"factorial_{out}"))
    return paths


FIGURES = {
    "envelope": fig_envelope,
    "morris": fig_morris,
    "sobol": fig_sobol,
    "sweep": fig_sweep,
    "factorial": fig_factorial,
}


def make_figures(exp_dir: Path) -> list[Path]:
    """Draw the figures matching the experiment's analysis type."""
    m = json.loads((Path(exp_dir) / "experiment_manifest.json").read_text(encoding="utf-8"))
    kind = m["config"]["analysis"]["type"]
    style()
    return FIGURES[kind](Path(exp_dir), m["exp_class"])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Role C: report figures for an experiment.")
    ap.add_argument("--exp-dir", required=True, type=Path, nargs="+")
    args = ap.parse_args(argv)
    for d in args.exp_dir:
        for p in make_figures(d):
            sys.stdout.write(f"{p}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
