# Role C: uncertainty, sensitivity and interaction toolchain, synthetic tests (Phases 3–4)

**Date:** 2026-12-13 · **Owner:** Role C · **RQ:** RQ2 (support), RQ4 (support), RQ5
**Experiment class: B_synthetic for every number in this report.** Storms are Role B's synthetic design storms (`20260101_domlur_syn_mod` 80 mm, `20260102_domlur_syn_ext` 130 mm). Parameter ranges are Role B's provisional v1. **None of this is validation or a statement about real flooding in Domlur (P11).** It shows that the method works end to end and what it reveals about the model.
**Common setup:** `domlur_a25_b13` `network_v2` (`686ff654f522c87f`), builder `role_b_v1`, reconciled model (`apply_evidence_status: true`), Role A's inferred connectors off unless a factor switches them on. 1,516 SWMM runs in total, all `status: ok` (|continuity error| < 5 %), none failed. Median run time 8–9 s with 12 runs in parallel on a 16-thread laptop.
**Provenance:** every experiment was re-run from clean commit `b07f330` (`git_dirty: false`) on 2026-12-13, into a fresh results folder with no reused runs. Every output table of c002–c006 matched the first (dirty-tree) runs **bit for bit**, compared file by file. The numbers below are the clean ones.
**Figures:** `results/<exp_id>/figures/` (`python -m floodtwin.uncertainty.figures --exp-dir results/<exp_id>`): envelope and flood frequency (c002), Morris μ* (c003), rainfall sweeps (c004), factorial ΔFlood with Shapley shares (c005), Sobol indices (c006, c013).

## 1. What was built — **Model assumption**

| Module | What it does |
|---|---|
| `uncertainty/generator.py`, `sampling.py` | Seeded scenario generation (LHS, Sobol, Saltelli, Morris, random; uniform and log-uniform). Guards for P6, P11, Gate 1 and fixed topology |
| `uncertainty/ensemble.py` | Parallel, resumable execution through Role B's `run_scenario` |
| `uncertainty/summary.py` | Scenario envelope, flood frequency, robustness labels, sweep-based monotonicity test |
| `uncertainty/sensitivity.py` | Morris and Sobol indices (SALib) in the unit hypercube |
| `uncertainty/interactions.py` | 2^k factorial counterfactuals: individual, combined, interaction, pairwise, exact Shapley; permutation Shapley for k > 6; per-node effects |
| `uncertainty/experiment.py` | One config → generate, run, analyse, manifest |

Tests: 45 class A tests with known analytic answers (e.g. additive factors give zero interaction; Shapley values sum to the combined effect; Sobol recovers S1 = 0.43 for a function with a known variance split), plus 2 class B integration tests through SWMM.

## 2. Scenario envelope (`c002_envelope`, 64 LHS scenarios × 2 storms) — **Simulation result / Uncertainty**

| Storm | Output | Median | 5–95 % scenario envelope |
|---|---|---|---|
| Moderate (80 mm) | Total node flood volume | 1.38 million m³ | 0.70 – 2.14 million m³ |
| Moderate | Flooded nodes (of 69) | 45 | 22 – 62 |
| Extreme (130 mm) | Total node flood volume | 2.45 million m³ | 1.37 – 3.77 million m³ |
| Extreme | Flooded nodes | 51 | 27 – 63 |

Robustness per node (flood volume > 1 m³ in ≥ 90 % / ≤ 10 % of scenarios):

| Storm | ROBUST_FLOODED | UNCERTAIN | ROBUST_DRY |
|---|---|---|---|
| Moderate | 24 | 38 | 7 |
| Extreme | 32 | 31 | 6 |

**Reading:** within the provisional ranges, more than half the nodes (38 of 69 in the moderate storm) flood in some plausible parameter sets and not in others. Their flood status is a consequence of the assumed parameters, not a robust conclusion. These are spreads across scenarios, not probabilities (P13).

## 3. Sensitivity — **Simulation result / Uncertainty**

### 3.1 Morris screening (`c003_morris`, 12 parameters, 12 trajectories, 156 runs, moderate storm)

| Rank | Total flood volume (μ*, relative to top) | Flooded-node count (μ*, relative) |
|---|---|---|
| 1 | `rainfall_scale` 1.00 | `conduit_diameter_m` 1.00 |
| 2 | `imperviousness` 0.90 | `status_capacity_factor` 0.24 |
| 3 | infiltration conductivity 0.35 | `conduit_manning_n` 0.17 |
| 4 | `conduit_diameter_m` 0.23 | `imperviousness` 0.13 |
| last | `invert_elevation_offset_m` **0.00** | `invert_elevation_offset_m` **0.00** |

### 3.2 Sobol indices (`c006_sobol`, the 6 leading parameters, Saltelli base N = 64, 896 runs)

| Parameter | Volume S1 | Volume ST | Flooded nodes S1 | Flooded nodes ST |
|---|---|---|---|---|
| `imperviousness` | 0.52 | 0.55 | 0.03 | 0.04 |
| `rainfall_scale` | 0.39 | 0.47 | 0.00 | 0.03 |
| infiltration conductivity | 0.08 | 0.09 | 0.00 | 0.01 |
| `conduit_diameter_m` | 0.03 | 0.03 | **0.83** | **0.87** |
| `status_capacity_factor` | 0.00 | 0.00 | 0.07 | 0.07 |
| `conduit_manning_n` | 0.00 | 0.00 | 0.07 | 0.06 |

Bootstrap 95 % half-widths are large at N = 64 (up to ±0.25 on S1, ±0.27 on ST), and every second-order index S2 is smaller than its own confidence half-width. **The ranking is stable** (it agrees with Morris); **the decimals are not.**

**Tighter repeat (`c013_sobol_n256`, base N = 256, new seed 20261223, 3,584 runs, all `ok`, clean commit `721e965`):**

| Parameter | Volume S1 | Volume ST | Flooded nodes S1 | Flooded nodes ST |
|---|---|---|---|---|
| `imperviousness` | 0.44 ± 0.12 | 0.48 ± 0.09 | 0.03 ± 0.03 | 0.04 ± 0.01 |
| `rainfall_scale` | 0.42 ± 0.11 | 0.43 ± 0.08 | 0.02 ± 0.03 | 0.03 ± 0.01 |
| infiltration conductivity | 0.06 ± 0.05 | 0.08 ± 0.04 | 0.01 ± 0.01 | 0.01 ± 0.00 |
| `conduit_diameter_m` | 0.03 ± 0.03 | 0.03 ± 0.01 | **0.84 ± 0.15** | **0.89 ± 0.14** |
| `status_capacity_factor` | 0.00 ± 0.01 | 0.00 ± 0.00 | 0.06 ± 0.04 | 0.07 ± 0.02 |
| `conduit_manning_n` | 0.00 ± 0.01 | 0.00 ± 0.00 | 0.03 ± 0.04 | 0.05 ± 0.01 |

(± = bootstrap 95 % half-width.) The ranking is unchanged and the intervals are roughly halved. Imperviousness and rainfall now carry about equal weight for total volume (their intervals overlap), so neither should be called *the* driver. Interactions stay small (ST − S1 ≤ 0.05), and every S2 is again within its own confidence half-width.

**Reading:**
- **How much** water floods is set mostly by runoff generation (imperviousness, rainfall, infiltration), roughly additively (ST − S1 ≤ 0.09).
- **Where** it floods is set almost entirely by the assumed conduit size.
- Because no surveyed drain sizes exist (`ASSUMED`), the locations of flooding are the least constrained output. That matters for any comparison with observed flood locations, and for the official-vs-reconciled comparison (P8).

## 4. Monotonicity (`c004_sweep_rainfall`, rainfall_scale 0.70 → 1.30 in 5 steps, 8 base scenarios × 2 storms, 80 runs) — **Simulation result**

- **Catchment total flood volume rose with rainfall in all 16 sweeps.**
- Per node, 1,104 response sequences: 808 increasing, 293 flat, 1 decreasing, 2 non-monotonic. All 3 exceptions are one node (`N783444_1438516`) with volumes of 2–16 m³. Its 1–2 m³ swings are close to numerical noise in dynamic-wave routing, not a physical redistribution we can stand behind.
- So, for rainfall within ±30 % on this model, "more rain → more flooding" held. That was **tested, not assumed**, and it doesn't carry over to other factors. Section 5 shows capacity changes that *worsen* flooding elsewhere.

## 5. Interactions of counterfactual factors (`c005_factorial`, 2^5 = 32 combinations × 8 members, 256 runs, moderate storm) — **Simulation result / Uncertainty**

Factors are **provisional** (chosen to exercise the method; the real set is to be agreed with Role B, starting from Role A's `candidate_factors.csv`). Δ = flooding(baseline) − flooding(counterfactual); **positive means less flooding**.

| Factor | Median Δ total volume (m³) | Envelope | Members where flooding fell |
|---|---|---|---|
| Unblock 18 DISPUTED links | +6,600 | +700 – +21,400 | 8/8 |
| Restore DISPUTED capacity | +4,500 | +2,700 – +40,800 | 8/8 |
| Clean conduits (n = 0.013) | +16,700 | +7,200 – +38,300 | 8/8 |
| **Switch on 5 inferred connectors** | **−99,600** | −187,600 – −24,000 | **0/8** |
| Rainfall to reference (×1.0) | +4,300 | −408,500 – +512,800 | 4/8 |
| **All five together** | −115,300 | −493,200 – +430,400 | 3/8 |
| **Interaction (all − sum of singles)** | **−31,200** | −54,600 – −10,200 | — |

Findings:
1. **Connectors increase total flooding in every member.** In `mapped_only` mode the dead-end drain pieces drain freely out of the model through their own outfalls. With the connectors on, that water joins the main network and floods downstream. So the `mapped_only` baseline treats dead ends as free exits, which is the optimistic case. This affects the official-vs-reconciled comparison and should be discussed with Roles A and B.
2. **Effects are not additive.** The combined effect is 31,000 m³ (median) worse than the sum of the single effects. The largest pairwise terms all involve the connectors (with clean conduits: −9,700 m³; with unblocking: −6,000 m³). Restoring capacity upstream and connecting dead ends push more water into the same downstream reaches. Per P12, **no single dominant factor can be named.**
3. **Downstream worsening is common.** Unblocking DISPUTED links reduced total flooding in every member, yet made flooding worse at 26 nodes in at least one member (worst node median −3,500 m³). Restoring capacity worsened 28 nodes; connectors worsened 37. Reporting only the target node would hide this (technical-specs §5.8).
4. "Rainfall to reference" has a sign that depends on the member (sampled multipliers fall either side of 1.0). It works as a diagnostic, but it isn't a "fix" factor and shouldn't be summarised as one.

## 6. Limitations — **Limitation**

- Everything is B_synthetic: synthetic storms, provisional ranges, no observations. No claim about real flood locations or volumes.
- Envelopes and indices hold only within Role B's v1 ranges. The ranges review (`reports/c_ranges_review.md`) suggests changes (log-uniform conductivity, merging the confounded capacity parameters, per-node invert offsets) that would change these numbers.
- Parameters are sampled independently. Real correlations (soil texture; drain size vs hierarchy) aren't represented.
- Node flood volume is SWMM's water leaving the system (ponding off). It is not a flood map, and no depth/extent claims are made (P5). `max_depth_m` saturates at burial depth and isn't used.
- Ensemble sizes are small (8–64 members for envelopes and the factorial). Sobol intervals are about ±0.1 at base N = 256 (c013): enough for the ranking, not for precise shares.

## 7. Next steps (Role C)

1. Agree the real counterfactual factor set and the target flood locations with Role B (and Role A for candidate factors). Re-run the factorial with ≥ 32 members.
2. After Role B responds to the ranges review, re-run c002, c003 and c013 on the updated ranges, from a clean tree (base N = 256 is enough for the ranking).
3. Phase 5 is done as a method test; see `reports/05_gnn_benchmark.md`.
4. When Gate 1 passes, repeat c002/c005 on the frozen calibrated ensemble for the calibration events. The held-out event is used once only (P6).
