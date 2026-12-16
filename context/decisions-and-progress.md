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
| B — Hydraulic Modelling | Suhas | Role B code & `B_synthetic` verification complete (`swmm/`, `surface/`, `calib/`, `cf/`, `ranges.yaml` v1.1, `events.yaml`, `floodtwin.common` adopted, `reports/b_role_b_completion.md`, `reports/b_ranges_review_response.md`) | Gate 1 not met (no KSNDMC 15-min rainfall series; too few catchment flood observations for Class C calibration/validation) |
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


### D-010: Toy `.inp` runs go through pyswmm, not `run_scenario`   — PROPOSED by Role D, Role B to confirm   (2026-12-16, Role D / Sam)
Context: `run_scenario(spec, out_dir, network_path=...)` builds its own `.inp` from a network GeoPackage and a `ScenarioSpec` (`build_swmm_inp`); it has no entry point for an existing `.inp`. Role B added `tests/fixtures/toy_network.inp` (6 nodes, 5 conduits, `A_unit`) as the toy SWMM fixture, and Role D wants `make toy` to exercise SWMM and the run registry.
Options considered: (a) add a run-from-`.inp` entry to `run_scenario` (Role B code, not touched); (b) generate a toy GeoPackage that mirrors the `.inp` and run it through `run_scenario`; (c) run the `.inp` directly in pyswmm in a test, write the manifest with `common.write_manifest`, and index it in the registry.
Decision (proposed): (c), now. `tests/common/test_toy_swmm.py` (marker `toy`, skipped without pyswmm) runs the `.inp`, checks continuity, writes an `A_unit` manifest (`model_inp_hash` = hash of the `.inp`) and checks that the registry stores runtime, continuity errors, `model_inp_hash`, `param_set_hash` and `git_dirty`. `make toy` also runs Role B's own `run_scenario` toy test (`pytest tests/swmm -k run_scenario`). Role B may still choose (a) or (b); the test then switches to it.
Reason: keeps Role B's runner unchanged (role boundary) and still tests the manifest-to-registry path with a real SWMM run.
Impact on scope/claims: none. Class A only, no scientific parameter or claim.
Reversible? Y

### D-011: Tracked data files and repo hygiene: staged plan   — PROPOSED by Role D, needs team agreement   (2026-12-16, revised after the cleanup rehearsal, Role D / Sam)
Context: (1) 50 tracked files match `.gitignore`: 47 under `data/` (`raw` 17, `interim` 14, `processed` 16; about 263 MB) and 3 `.pyc` files under `src/`. They came in with the first import. code-standards says data files are never committed. (An earlier version of this entry said 57; that counted all 57 files under `data/`, including 10 small ones that are meant to be tracked.) **The list is exactly the output of `git ls-files -ci --exclude-standard` and nothing else; a glob such as `processed/**` must never be used to build it.** Role A's branch `noyonika` (13c9273) un-ignores and tracks the Role B handoff files `network_v2.gpkg`, `candidate_factors.csv`, `gnn_node_features.parquet`, `gnn_edge_features.parquet` (about 0.3 MB; `network_v2_validation.json`, `manifest.json` and the READMEs were already tracked). Those files, and any other file a `.gitignore` whitelist rule matches, are handoff products and are **never** untracked by this plan; they are not among the 50 and are not recreatable from raw data alone without a pipeline run. (2) Untracking does **not** shrink clones: history keeps every blob (the pack is about 178 MiB). Its only benefit is to stop future churn and make `git status` honest. Only a history rewrite would shrink clones, and that stays optional and deferred. (3) A rehearsal on 2026-12-16 (clone with the 50 files untracked, fresh clone of that, full test suite, `pytest -q -ra`) gave 176 passed, 1 skipped, 0 failed, identical to the baseline; the one skip (`network_v2.gpkg` not generated) is old. No test reads these files. (4) Whether `make data` can recreate each file differs by group (below). (5) `results/` is ignored, so no role's experiment output except Role B's report tables is in the repo. (6) `Person-C` is built on `d/dashboard-api`.
Recreation verdicts (from `data/MANIFEST.yaml`, `MANIFEST.lock.yaml` and the code; nothing was downloaded or run):
- **4 DEM files** (Copernicus N12/N13, SRTM N12/N13; 102 MB): recreatable. In the manifest and lock; the AWS URLs answer and their `Content-Length` equals the locked size.
- **12 files from `data.opencity.in`** (drain KMLs, flood-prone and low-lying KMLs, rain gauge KML and list, ward and zone KMLs, IMD monthly rain; 56.7 MB): **not recreatable today**. Each URL returned HTTP 403 on one attempt with `fetch.py`'s own user-agent, from one machine. Cause unknown (block, policy change or transient). 9 tracked copies are byte-identical to the lock; 3 are not (`ksndmc_aws_bengaluru_list.csv`, `bbmp_wards_2022.kml`, `imd_bengaluru_monthly_rain.csv`), because their line endings were normalised when committed; converting LF back to CRLF restores the locked hash. The lock is authoritative; Role A decides what to do with those 3 copies.
- **OSM waterways snapshot** (`osm_waterways.json`): doubtful. It is a live Overpass query pinned only by its hash, and the result can drift. Not tested.
- **29 derived files** (exact list: `interim/terrain/*` 11, `interim/tiles/*.hgt` 2, `processed/bengaluru/*` 7, `processed/domlur_a25_b13/{flood_locations.gpkg, flood_observations.parquet, network_v1.gpkg}` 3, `processed/domlur_a25_b13/terrain/*` 6): produced by `floodtwin.geo.pipeline` from the raw files, according to the code. Not executed. Byte-identical output is not guaranteed for GeoPackage and GeoTIFF.
- **`data/interim/pipeline.log`**: nothing in the code writes it (it looks like captured console output). It has no producer and no consumer.
Decision (proposed), staged; **no file is untracked by this entry**, each stage is its own PR:
- (a) Untrack the 3 `.pyc` files now. They are bytecode, with no source value and no recreation question.
- (b) Untrack the 4 DEMs after Noyonika (Role A) confirms that `geo.fetch` recreates them and that the locked hashes match.
- (c) Untrack the 12 opencity files and the OSM snapshot only after an archive copy exists (for example a GitHub release asset) and the archive's hash matches the lock, so that a fetch failure cannot lose the only copy. The 3 files with a different hash need Role A's decision first.
- (d) Untrack the 29 derived files and `pipeline.log` only after Noyonika has run `make data` from a clean checkout (`geo.fetch`, then `geo.pipeline`) and confirmed that the outputs are what the repo expects.
- Done with this entry: `.gitattributes` marks `data/` as not text (`-text`), so a Windows checkout with `core.autocrlf=true` keeps the exact bytes. Before it, `geo.fetch --verify` failed on a fresh Windows clone (hash mismatch from CRLF conversion on checkout).
- Other, unchanged: each role writes small result summaries (JSON/CSV, under 1 MB) to `reports/tables/`, and `results/` stays ignored; merge `d/scaffold` first, then the role branches on top of it with merge commits (no rebase of pushed branches), and `d/dashboard-api` is not a base for other roles.
- History rewrite (`git filter-repo`): optional, deferred, and the only step that would reduce clone size. It needs a force push to every shared branch and a fresh clone for everyone, so it waits for a freeze window after the open branches are merged. Role D does not force push; whoever the team names runs it from a fresh mirror clone.
Reason: remove only what is proven recreatable, keep the only copies safe, and avoid a history rewrite that affects everyone.
Impact on scope/claims: none.
Reversible? Stages (a) to (d) Y (`git add -f`); the history rewrite N (rewrites commit ids).

### D-012: D-008 amendments (result schemas 6.7 / 6.8)   — PROPOSED by Role D, needs Role C approval   (2026-12-16, Role D / Sam)
Context: Role C reviewed D-008 (`reports/c_d008_schema_review.md` on branch Person-C) and wrote both result files against it. Their review proposed four schema changes (the fifth, an `ml` extra, is in `pyproject.toml`). Role D reviewed them against the validators in `floodtwin.common.result_schemas`; neither the API nor the dashboard reads these files yet.
Options considered: accept as proposed; accept with compatibility rules; reject and keep v1.
Decision (proposed): accept all four, with compatibility rules so existing files stay valid.
- A (commit `65cde7d`): a `random` target is accepted next to a held-out target and rejected only when every target is random. `interactions[].statistic` (`mean` | `single_member`) is required from `schema_version` 2; version 1 assumes a mean, and a free-text label is accepted unless it says median. `downstream_worsened_nodes` is defined for global factors (every node outside the factor's target whose flood volume rose by more than a threshold in at least one member); optional `downstream_flood_threshold_m3` and per-member `downstream_worsened_counts`, cross-checked against the list and `fraction_downstream_worsened`.
- B (commit `2f86e88`, revertable on its own): optional `timing.verify_fraction` and `verify_min_runs` (both or neither); `compute_break_even` solves the piecewise-linear case and uses strict `T_GNN(N) < T_SWMM(N)` (project-context 21). Without the keys the result is the old one except at an exact tie (one scenario). This is why Role C's N* = 2,333 (verification 2 % of N) differs from the v1 figure 2,307 (constant 20 runs): the break-even lies above the kink at N = 1,000.
- Compatibility: `ENSEMBLE_SCHEMA_VERSION` and `GNN_SCHEMA_VERSION` stay 1, because Role C's writers stamp these constants. Version 2 is opt-in: a writer sets `schema_version: 2` and writes the v2 fields in the same change. The validator now refuses ensemble versions other than 1 and 2.
- Needs from Role C: approval of the field names and the v2 rule; then their writers can add `statistic`, the counts and the two timing keys (their `compute_break_even` call picks up the new keys without code changes). No Role C file was edited.
Reason: P9, P10, P13 stay machine-checked while the benchmark can report the cost it actually measured and in-distribution accuracy beside extrapolation.
Impact on scope/claims: none. The schemas contain no numbers.
Reversible? Y (A and B are separate commits)

### D-013: Exact-path allowlist for the no-data-or-bytecode pre-commit hook   — PROPOSED by Role D, needs Role A agreement   (2026-12-17, Role D / Sam)
Context: the hook `no-data-or-bytecode` rejects any commit that touches `data/raw/`, `data/interim/`, `.pyc`, or `.tif/.hgt/.gpkg/.parquet/.gz` under `data/processed/`. Two legitimate cases need it: (1) three raw files (`ksndmc_aws_bengaluru_list.csv`, `bbmp_wards_2022.kml`, `imd_bengaluru_monthly_rain.csv`) were committed with LF endings and no longer match `data/MANIFEST.lock.yaml`; restoring the byte-exact originals is a change under `data/raw/` (see D-011). (2) Role A's branch `noyonika` (13c9273) intentionally tracks the Role B handoff files `network_v2.gpkg`, `gnn_edge_features.parquet`, `gnn_node_features.parquet` under `data/processed/domlur_a25_b13/` (about 0.3 MB in total); merging it would otherwise trip the hook.
Decision (proposed): add those six paths to the hook's `exclude` as **exact paths** (each anchored, dots escaped). No directory-wide rule, no glob. The hook still blocks every other file in those folders, including a second copy under another name or another catchment. Any new data file still needs the hook to be changed in a reviewed PR that cites this entry, or a new D-entry; adding a file to the allowlist is a decision, not a convenience. The hook was checked on a throwaway `data/raw/x.csv` (rejected) before this entry was committed. `--no-verify` and `SKIP=` stay off limits.
Reason: keep the guard that stops data from drifting into git while letting two specific, small, reviewed cases through.
Impact on scope/claims: none.
Reversible? Y (remove the lines; the files stay tracked)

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

### D-014: Real-rainfall replay with Open-Meteo hourly reanalysis (class C, plausibility only)   — PROPOSED by Role D, needs Role A and Role B review   (2026-12-17, Role D / Sam)
Context: Gate 1 is not met (no KSNDMC 15-minute series; `rainfall_available: false` for the historical events), so no historical event can be run from a gauge. For a demo we want to show the baseline network responding to real rainfall, without any claim of validation.
Decision (proposed): (1) Register two hourly precipitation responses from the Open-Meteo archive API (CC BY 4.0, attribution to Open-Meteo.com; reanalysis, not a gauge; provenance `ESTIMATED`) as `openmeteo_archive_20220905` and `openmeteo_archive_20250518` in `data/MANIFEST.yaml` and the lock (written by `geo.fetch`), one per calibration-role event with an in-catchment flood report. Each covers the event window plus 24 h before. The held-out event `20261005_bengaluru` is **not** fetched and is refused in code (`floodtwin.replay.real_rain`) and in tests (P6). (2) Add the two raw JSON files to the pre-commit hook allowlist as exact paths only, and force-add them (`data/raw/` stays ignored): the API is a live query whose response carries a generation time, so a re-fetch is not byte-identical and the demo must run from a fresh clone. (3) A new Role D module `floodtwin.replay` converts each series to a §6.5 rainfall table (Open-Meteo stamps each hourly total at the END of the hour; SWMM needs the interval start, so timestamps are shifted back one hour) and calls the existing `run_scenario` on the baseline network (mapped network, midpoint parameters, fixed seed) with `exp_class=C_historical` and the event id. No Role B code is changed. (4) Results are compared only qualitatively with the reported flood localities: no skill score, no CSI, no calibration, no tuning. The replay is a plausibility check, not validation (P6, P11). Hourly reanalysis smooths sub-hourly bursts, so simulated flooding is likely underestimated. (5) Side effect: `geo.validate` has two more raw-hash checks (76 instead of 74).
Needs: Role A to accept the two manifest entries; Role B to confirm that running a calibration-role event forward once, untuned, is consistent with P6.
Reason: a visible, honest link between the model and real weather, with its limits stated, ahead of the demo.
Impact on scope/claims: none. No validation claim; the panel is badged "class C · historical event · coarse hourly reanalysis rainfall · not validation".
Reversible? Y (remove the sources, the allowlist paths and the module)

### D-015: Role B adoption of `floodtwin.common`, `ranges.yaml` v1.1 (response to Role C), and sign-off on D-009 & D-014   (2026-12-16, Role B / Suhas)
Context: Role D landed `floodtwin.common` v0 (D-007) and proposed Open-Meteo hourly real-rainfall replay (D-014); Role C completed Phases 3–5 on `B_synthetic` (D-009) and reviewed `configs/params/ranges.yaml` v1 (`reports/c_ranges_review.md`).
Decision:
- **Adopt `floodtwin.common`:** `src/floodtwin/swmm/contracts.py` now re-exports `Modification`, `ScenarioSpec`, `RunResult`, vocabularies, hashing, seeding, and `write_manifest` directly from `floodtwin.common` so Roles B, C, and D share one source of truth.
- **`ranges.yaml` v1.1 (`reports/b_ranges_review_response.md`):**
  1. Switched `infiltration_green_ampt_conductivity_mm_per_hr` to `distribution: loguniform` and added `loguniform` support to `floodtwin.swmm.params.sample_lhs` matching Role C's generator.
  2. Updated `floodtwin.swmm.builder` so non-zero `invert_elevation_offset_m` applies a seeded per-node perturbation in `[-|offset|, +|offset|]` via `make_rng(spec.seed)` (0.0 at midpoint remains unperturbed for backward compatibility with baseline/replay runs).
  3. Kept both `status_capacity_factor` and `blockage_fraction` for counterfactual/test compatibility, documented their confounding on `DISPUTED` links, and added a derived `effective_disputed_capacity` (`cap * (1 - blk)`) row in `floodtwin.calib.identifiability`.
- **Sign-off on D-014 (Role D):** Role B confirms that running calibration-role events (`20220905_bengaluru`, `20250518_bengaluru`) forward once, untuned, with Open-Meteo hourly reanalysis as a qualitative plausibility check is consistent with Principle P6, provided `20261005_bengaluru` remains untouched and refused in code and no calibration/validation skill claim is made.
- **Sign-off on D-009 (Role C):** Role B endorses keeping the GNN strictly as an optional screening tool (every conclusion re-verified in SWMM per P9) and skipping Phase 6 optimization while Gates 1–3 remain open.
Reason: Single-sourced contracts, physically meaningful sampling of conductivity and invert uncertainty, honest P7 confounding reporting, and formal cross-role sign-off.
Impact on scope/claims: None on Class C claims; Gate 1 remains open.
Reversible? Y
