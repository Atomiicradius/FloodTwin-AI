# Decisions & Progress

> Anything affecting scientific claims, catchment choice, event split, parameter ranges, schemas or scope goes in the Decision Log. Update the status table weekly.

## Status

| Gate | Due | Status | Notes |
|---|---|---|---|
| Gate 1 — Data go/no-go | End of week 2 | Audit done; criteria NOT met | See reports/01_data_audit.md §5.3 and D-002 (proposed) |
| Gate 2 — Vertical slice works | End of week 5 | Synthetic (`B_synthetic`) verified; `C_historical` pending Gate 1 | Role B pipeline runs end-to-end on `domlur_a25_b13` `network_v2` (see `reports/b_role_b_completion.md`) |
| Gate 3 — Validated physical core | End of week 8 | Not started | |
| Gate 4 — GNN verdict | End of week 12 | `B_synthetic` benchmark done; verdict provisional | Conditional keep as optional screening tool, see `reports/05_gnn_benchmark.md` and D-009 (proposed); `C_historical` re-check pending Gate 1 |

| Role | Owner | Current focus | Blockers |
|---|---|---|---|
| A — GIS & Data | TBD | Role A deliverables complete (reports 01–03): network_v2, evidence v1, observations, Sentinel-1 verdict, Phase 4/5 handoffs | No open KSNDMC 15-min series; too few event observations for Gate 1; imagery labels await human re-check |
| B — Hydraulic Modelling | Suhas | Role B code & `B_synthetic` verification complete (`swmm/`, `surface/`, `calib/`, `cf/`, `ranges.yaml` v1, `events.yaml`, `reports/b_role_b_completion.md`) | Gate 1 not met (no KSNDMC 15-min rainfall series; too few catchment flood observations for Class C calibration/validation); Role D `common/` pending |
| C — ML, Uncertainty & Experiments | TBD | Phases 3–5 toolchain and `B_synthetic` method tests complete (`uncertainty/`, `gnn/`, experiments c001–c013, `reports/c_phase3_uncertainty_synthetic.md`, `reports/05_gnn_benchmark.md`, `reports/c_ranges_review.md`) | Gate 1 not met (no `C_historical` ensembles); real counterfactual factor set and target locations need agreeing with Role B; `ranges.yaml` review awaits Role B |
| D — Platform & Dashboard | Sam | Repo scaffold: `pyproject.toml`, Makefile, pre-commit, CI, PR template, `configs/project.yaml`, `common/` v0 + validators + toy-network fixture (D-007); dashboard prototype in `web/` (synthetic data, separate branch) | Role C absent; ~250 MB of data files and `.pyc` are tracked in git despite the rule (see D-007) |

## Decision Log

Template:

```
## D-<number>: <short title>   (date, owner)
Context:
Options considered:
Decision:
Reason:
Impact on scope/claims:
Reversible? (Y/N):
```

### D-001: Adopt `context/` folder layout   (2026-11-04, TBD)
Context: The spec and team plan were split into a context/ folder for agent and teammate use.
Options considered: Keep two monolithic files; split by topic.
Decision: Split by topic; UI rules/tokens/registry and library docs deferred until decided.
Reason: Agents can load only what they need; the interface file (data-and-contracts.md) can be guarded separately.
Impact on scope/claims: None.
Reversible? Y

### D-002: Provisional catchment for Phase 2 terrain/network work — PROPOSED by Role A, needs Gate 1 approval   (2026-11-11, Role A)
Context: Phase 1 audit (reports/01_data_audit.md) ranked 75 terrain-defined candidate basins (4/10/25 km² head-area scales) with the technical-specs §5.2 criteria. No candidate meets Gate 1: no openly available KSNDMC 15-min series; at most 2 events with 1 locality-level report each per candidate.
Options considered: (a) stop until data arrive; (b) proceed provisionally on rank 1 for event-independent work only; (c) pick a larger basin to capture more reports (rejected: more nodes, more guessed parameters, P16).
Decision (proposed): (b). domlur_a25_b13 (27.5 km², 66 nodes / 59 links, 13 gauge locations within 2 km, 25 official flood-location clusters, reports for events 20220905 and 20250518, Sentinel-1 S1A pass +12 h after the 2022-09-04/05 night). No calibration, validation or event modelling until Gate 1 passes. Runner-up for fallback: dodda_nekkundi_a25_b12.
Reason: terrain/network/evidence work does not depend on event data; delaying it gains nothing.
Impact on scope/claims: none on claims; Gate 1 remains open. Actions: request KSNDMC series for the four candidate events; extend event curation; inspect 2022-09-05 S1 scene.
Reversible? Y

### D-003: Additive columns in the A → B network contract and observation table — PROPOSED by Role A, needs Role D + B review   (2026-11-11, Role A)
Context: data-and-contracts.md §6.1/§6.4 define minimum columns. Role A outputs extra, additive columns so that evidence stays traceable.
Decision (proposed): links add `direction_basis`, `dz_m`, the six indicator columns, `historical_count`, `terrain_index`, `snap_shift_m`, `source_id`, `src_objectid`; nodes add `degree`, `elev_note`, `node_type_note`; flood_observations keeps timestamp precision in `quality_notes` (`publication_time_upper_bound` / `date_only`). Evidence settings in configs/evidence.yaml: official map counts as a source; terrain decisive for primary+secondary only (both structural; see report §6.3 sensitivity: 56 % / 49 % of statuses depend on them).
Reason: P2 (provenance) and reproducibility. No existing column changes meaning.
Impact on scope/claims: none. Role D to fold into data-and-contracts.md if accepted.
Reversible? Y

### D-004: network_v2 handoff for Role B (outlet-consistent directions, proposed connectors) — PROPOSED by Role A, needs Role B + D review   (2026-11-27, Role A)
Context: network_v1 (domlur_a25_b13) met the column contract but was not SWMM-ready. Links were oriented one at a time, so on flat ground the main network had 4 internal dead ends and no path to the catchment outlet; 6 more mapped pieces ended inside the basin.
Options considered: (a) hand-edit v1 (forbidden, hard rule 11); (b) snap gaps with a large tolerance (invents connections silently); (c) regenerate as v2 with network-level orientation and separately labelled terrain-traced connectors that Role B can switch on or off.
Decision (proposed): (c), implemented in src/floodtwin/geo/handoff.py and run by the pipeline.
- Each mapped piece (all are trees) is oriented toward its outlet. The main outlet is where primary drain P35 leaves the basin (N786783_1434008), not the lowest node, which would have reversed P35 on a ~1 m DSM difference.
- 5 dead-end pieces get D8-traced connectors (provenance INFERRED, status PROPOSED) in layer `inferred_connections`. 3 mapped drains are split where connectors meet them (layer `id_map`).
- Nodes carry `node_type` (mapped only) and `node_type_if_connected`.
- 5 links conflict with the DSM by >= 1 m and are flagged in `dem_agreement`.
- All 30 validation checks pass. network_version 555afa9e3f4681a1, deterministic.
Reason: Role B needs one outlet and a path from every node to an outfall. Whether unmapped connections exist is uncertain, so it is exposed as a switch (technical-specs §5.5 "connection"), not assumed.
Impact on scope/claims: contract additions for Role D to fold into data-and-contracts.md §6.1: layers `inferred_connections` and `id_map`; columns `node_type_if_connected`, `piece_outlet`, `created_by`, `dem_agreement`. No existing column changes meaning. Connectors must never be described as mapped or verified drains.
Reversible? Y

### D-005: Evidence layer v1 (imagery indicator), Sentinel-1 verdict, new event — PROPOSED by Role A, needs team review   (2026-12-11, Role A)
Context: Evidence v0 had terrain only; imagery and observations were null. Sentinel-1 had a timing check only.
Decision (proposed):
- Add `imagery_evidence` from AI-assisted visual interpretation of Esri World Imagery (0.5 m WorldView-2, Jan 2026), labels VISIBLE / UNCLEAR / CONTRADICTED in data/curated/imagery_review.csv (91 links), counted as one independent source in the status rule (configs/evidence.yaml, weight 0.5 in the index).
- Record the Sentinel-1 verdict for 2022-09-05: NOT USABLE for street-flood validation (1 of 9 located reports near SAR new water; rule fixed before the run).
- Add event 20261005_bengaluru (one cited report, Halasuru) and a second source for Indiranagar 2022-09-05.
Reason: technical-specs §5.3 allows manual/assisted imagery checks; P14 requires a per-event SAR verdict.
Impact on scope/claims: imagery labels are not field verification; VERIFIED stays 0; CONTRADICTED is never reported as "drain absent". Gate 1 remains unmet.
Reversible? Y (set status_rule.use_imagery: false)

### D-006: Role B review of D-002/D-003/D-004, SWMM ERROR 141 virtual outfall handling, and provisional event split   (2026-12-13, Role B / Suhas)
Context: Role B completed the Phase 1 hydraulic feasibility review of `domlur_a25_b13` (`network_v2`, `reports/b_phase1_hydraulic_feasibility_checklist.md`) and built the SWMM builder, volume-fill surface spreader, calibration/fair-comparison harness, and single-factor counterfactual engine. During testing on `network_v2`, mapped-only dead-end outfall `N785411_1438075` was found to have 3 incoming mapped links (`in_deg = 3`), which triggers EPA SWMM 5 `ERROR 141` (outfalls may have at most 1 inlet link).
Options considered: (a) drop 2 mapped links (violates no-silent-deletion rule); (b) require `use_connectors=True` always (prevents testing mapped-only official baseline); (c) keep `N785411_1438075` as a `[JUNCTIONS]` node in `mapped_only` mode and attach a short 10 m virtual outlet conduit (`VOUT_L_N785411_1438075`) to a virtual outfall (`VOUT_N785411_1438075`), logging it in `manifest.json` and excluding `VOUT_*` from `node_summary.parquet`.
Decision:
- Role B endorses **D-002** (provisional `domlur_a25_b13` for event-independent / `B_synthetic` pipeline development only), **D-003** (additive columns), and **D-004** (`network_v2` with toggleable `inferred_connections`).
- Adopt option (c) for any outfall with `in_deg > 1` in `mapped_only` mode (`with_all_connectors` needs zero virtual outfalls and passes Role A's `graph_qa` with `match=True`).
- Record provisional historical event split in `configs/events.yaml` (`20220905_bengaluru`, `20250518_bengaluru` as `calibration`; `20261005_bengaluru` frozen as `heldout` per P6) with `rainfall_available: false`, plus `B_synthetic` test events strictly for pipeline verification (P11).
Reason: Preserves all mapped drains without altering Role A's topology, keeps `mapped_only` vs. `with_all_connectors` fairly comparable (P8), and locks the held-out event before any Class C runs (P6).
Impact on scope/claims: None on Class C claims; Gate 1 remains unmet until KSNDMC 15-min rainfall and observation criteria are resolved. Role C/D to review `configs/params/ranges.yaml` v1 and `configs/events.yaml`.
Reversible? Y

### D-007: Role D scaffold: tooling, `common/` v0, lint scope, Python version, data-in-git   (2026-12-14, Role D / Sam)
Context: Roles A and B delivered code and tests but the repo had no `pyproject.toml`, Makefile, CI, PR template, `configs/project.yaml` or `common/`. Role B's `swmm/contracts.py` explicitly waits for `floodtwin.common`. Roles A and B developed on Python 3.10, code-standards says 3.11. About 250 MB of rasters, KMLs and `.pyc` files are tracked under `data/` and `src/`, contrary to "data files are never committed".
Decision:
- `pyproject.toml` (extras `geo`, `swmm`, `dev`), `Makefile` (targets from code-standards), `.pre-commit-config.yaml`, GitHub Actions (`common` job required; `full` job informational until it is green on a clean runner; `web` job when `web/` exists), PR template with the code-standards checklist, label list.
- `floodtwin.common` v0: vocabularies, id rules, seeding (`make_rng`, `spawn_seeds`), hashing, UTC/IST helpers, units, CRS assertions, logging setup, project paths from `configs/project.yaml`, `ScenarioSpec`/`Modification`/`RunResult` (identical API to `swmm/contracts.py`), run manifests with `require_clean_tree`, and validators for network handoffs, `ranges.yaml` and `events.yaml`. Only `numpy` and `pyyaml` are needed at import time.
- Requires-Python stays `>=3.10` until A and B have run their suites on 3.11; CI uses 3.11, so 3.11 compatibility is tested on every PR.
- Lint scope: ruff/black/mypy are enforced on Role D code only. Role A/B directories are excluded in `pyproject.toml` and opt in by deleting their entries in one reformat-only PR each (not done here: it would rewrite their files).
- Data in git: not fixed here. The pre-commit hook blocks new data/bytecode files. Removing the existing files (`git rm --cached`, plus history rewrite if the repo size matters) is a team decision, because a history rewrite on shared branches affects everyone. Proposed: untrack going forward and recreate via `make data` from `data/MANIFEST.yaml`.
- Contract additions D-003/D-004 folded into data-and-contracts.md §6.1 as additive and still marked proposed.
Reason: unblock B and C, make "clone to toy pipeline" reproducible, and keep schema changes visible.
Impact on scope/claims: none. No scientific parameter or threshold is introduced.
Reversible? Y

### D-008: Result schemas for ensemble summaries and the GNN benchmark — PROPOSED by Role D, needs Role C review   (2026-12-14, Role D)
Context: Role C has not delivered, and the dashboard and API need a stable shape to read. technical-specs §5.8–5.9 and team-plan §4 Role C define the content (median, interval, fraction of scenarios improved, interactions; runtime, error, training cost, break-even) but not the file format.
Options considered: (a) wait for Role C; (b) define the contract now from the specs and let Role C amend it; (c) have the dashboard read ad-hoc JSON (rejected: silent interface, hard rule 8).
Decision (proposed): (b). data-and-contracts.md §6.7 (ensemble summary) and §6.8 (GNN benchmark), with validators in `floodtwin.common.result_schemas` (also run by `make validate` for any `results/**/ensemble_summary*.json` and `gnn_benchmark*.json`). Encoded rules: `exp_class` mandatory; intervals are scenario envelopes (field names with "bound" rejected); fractions only if computed; downstream nodes always reported; `final_claims_source` must be `SWMM`; a random-only test split is rejected; the reported break-even must match the reported timings or be `null` with the "no break-even in tested range" note.
Reason: P9, P10, P13 become machine-checked, and Role C can build against a fixed target. Role C may change field names through a PR that touches §6.7/§6.8 and approval from Role D.
Impact on scope/claims: none. No result exists yet; the schemas contain no numbers.
Reversible? Y

### D-009: Role C Phase 3–5 results on `B_synthetic` runs, GNN verdict, and skipping Phase 6 — PROPOSED by Role C, needs team review   (2026-12-13, Role C)
Context: Gate 1 is not met, so every Role C experiment uses Role B's synthetic storms (`20260101_domlur_syn_mod`, `20260102_domlur_syn_ext`) and provisional `ranges.yaml` v1 (class `B_synthetic`, P11). Role C built the scenario generator, ensemble runner, envelopes, Morris/Sobol sensitivity, monotonicity sweeps, 2^k factorial interactions with Shapley values, and the GNN surrogate with its break-even benchmark. Every experiment was re-run from a clean commit; c002–c007 and c009 reproduced bit for bit.
Options considered: (a) keep the GNN as a core component; (b) drop the GNN now; (c) keep it only as an optional screening tool for large single-storm, fixed-topology studies, with every result re-checked in SWMM (P9). For Phase 6: (i) start intervention optimization; (ii) skip Phase 6 as team-plan §8 requires when Gates 1–3 are not passed.
Decision (proposed):
- GNN: option (c). On `B_synthetic` data it reaches about 4 % median error on total flood volume (1.5 % with 4,600 single-storm training scenarios), about 3,000× faster than SWMM per scenario. Break-even is about 2,300 scenarios at 4 % error and about 6,300 at 1.5 %, including training-data cost. It fails on an unseen storm (about 33 % error), and it cannot represent topology counterfactuals (connectors, unblocking). Physics-loss terms give no accuracy gain beyond seed-to-seed spread. Message passing clearly beats a per-node model.
- Phase 6: option (ii), skip. Gates 1 and 3 are not passed, so team-plan §8 says skip it entirely.
- Role C findings for Role B to review (not acted on): `reports/c_ranges_review.md` (the invert offset has no effect; `status_capacity_factor` and `blockage_fraction` are confounded; conductivity should be log-uniform; `max_depth_m` saturates). Switching on the inferred connectors increased total flooding in 8 of 8 factorial members (affects P8 framing).
Reason: P10 (the GNN must earn its place with measured costs), P9, P16, and the team-plan §8 gate.
Impact on scope/claims: No `C_historical` or predictive claims. The GNN is never used for counterfactual conclusions. Every Role C number must be re-run on the calibrated ensemble once Gate 1 and Gate 3 pass.
Reversible? Y
