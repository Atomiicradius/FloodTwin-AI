# `floodtwin.cf` — Single-Factor Counterfactual Engine (Role B)

## Purpose
Implements `technical-specs.md` §5.8 and Principles P9, P12, P13:
- Executes every baseline and counterfactual directly in EPA SWMM via `run_scenario` (never via a GNN surrogate).
- Computes `ΔFlood = Flood_baseline - Flood_counterfactual` (positive = flooding decreased) for total catchment volume, target node(s), and **all reachable downstream nodes**.
- Flags non-monotonic downstream worsening whenever a modification increases flooding at downstream nodes beyond the configured tolerance.
- Across an accepted ensemble (`run_counterfactual_ensemble`), reports median `ΔFlood`, 5–95% scenario envelope, and the exact fraction of sampled scenarios where flooding decreased.
