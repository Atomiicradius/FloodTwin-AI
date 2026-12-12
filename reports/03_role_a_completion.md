# 03 — Role A Completion Report (GIS & Data Lead)

**Date:** 2026-12-11 · **Owner:** Role A · **RQ:** RQ1, with inputs to RQ3/RQ4/RQ6
**Experiment class:** real-data products (class C). Unit tests are class A, on hand-built fixtures.
**Rule followed throughout:** real data only. No synthetic, placeholder or invented values. Every source is in `data/MANIFEST.yaml` (hash-locked and independently verified, report 02), in a cited curated file, or in a cached service response whose hash is recorded in the run manifest.

**Reproduce everything:**
```bash
pip install -r src/floodtwin/geo/requirements.txt
PYTHONPATH=src python -m floodtwin.geo.fetch            # 17 raw sources, hash-checked
PYTHONPATH=src python -m floodtwin.geo.pipeline         # ~90 s: all Role A products
PYTHONPATH=src python -m floodtwin.geo.validate         # 74 checks
PYTHONPATH=src python -m pytest tests/geo tests/evidence  # 36 tests
# optional, slow, network-bound:
PYTHONPATH=src python -m floodtwin.evidence.make_imagery_panels   # imagery review panels
PYTHONPATH=src python -m floodtwin.geo.sentinel1                  # Sentinel-1 analysis (~1 h)
```

---

## 1. Status against the team plan

| # | Role A responsibility (team-plan §4) | Status | Where |
|---|---|---|---|
| 1 | Data acquisition and register | **Done.** 17 sources with URL, licence, CRS, SHA-256. Independently verified (report 02). The downloader now records HTTP status and headers | `data/MANIFEST.yaml`, `.lock.yaml`, report 02 |
| 2 | Drainage data audit (§5.1 checklist) | **Done**, including the 30-segment imagery check (29 assessable) | report 01 §2, `data/curated/imagery_review.csv` |
| 3 | Network cleaning and graph | **Done.** City network v1, plus catchment `network_v2` for SWMM (one outlet, validated) | `data/processed/*/network_*.gpkg` |
| 4 | Terrain analysis | **Done** | `data/interim/terrain/`, catchment `terrain/` |
| 5 | Catchment selection | **Done.** 75 candidates ranked; recommendation in D-002 | report 01 §5 |
| 6 | Evidence engine | **v1 done**: terrain plus imagery indicators, sensitivity, agreement analysis. VERIFIED stays 0, because no field observations exist | §3 below |
| 7 | Flood observation dataset | **Done as far as real data allow**: 29 cited reports, 5 events; Sentinel-1 per-event verdicts plus a full scene analysis | §4–5 below |
| 8 | Terrain support for Role B | **Done**: conditioned DEM, depressions, flow direction, upstream area, catchment mask | `data/processed/domlur_a25_b13/terrain/` |
| — | Phase 4: disputed/unverified list and candidate factors | **Done** | `candidate_factors.csv` |
| — | Phase 5: node/edge features; graph-vs-SWMM QA | **Features done**; QA function ready (runs once Role B has an `.inp`) | `gnn_*_features.parquet`, `deliverables.graph_qa` |
| — | Definition of done: schema validation, CRS documented, reproducible, READMEs | **Done**: `floodtwin.geo.validate` (74/74), READMEs in every output folder | — |

**What real data cannot provide, so it stays open, honestly:**
- **KSNDMC 15-minute rainfall for the events.** It isn't openly published, so it has to be requested from KSNDMC. Per team-plan §4 the rainfall series is Role B's pipeline; Role A's part (the station register) is done.
- **Field or citizen audits of drains.** Only these can make a drain VERIFIED.
- **Gate 1's "≥ 3 events × ≥ 5 located observations".** Openly readable sources give the selected catchment 4 reports across 3 events (§4).

## 2. Network delivered to Role B (`network_v2`)

`data/processed/domlur_a25_b13/network_v2.gpkg`, network_version `686ff654f522c87f`, deterministic:
- 69 nodes and 62 mapped links. One outlet, where primary drain P35 leaves the basin. Every node drains to it, and there are no cycles.
- 5 terrain-traced connectors, kept in a separate layer as INFERRED / PROPOSED.
- Directions are INFERRED. 49 links agree with the DSM, 8 are flat and 5 conflict; the conflicts are flagged.
- All 30 network checks pass, with and without connectors.

See `data/processed/domlur_a25_b13/README.md` and figure `01_network_v2.png`. **The source data contain no hydraulic attributes.** Sizes, inverts and roughness are Role B ranges.

## 3. Evidence layer v1 (technical-specs §5.3)

### 3.1 New indicator: imagery — **Inferred evidence**
**Data:**
- Esri World Imagery, checked per window from the service's own metadata: 223 windows of WorldView-2 at 0.5 m (2026-01-08) and 16 of Legion-1 at 0.34 m (2025-12-25). Stated positional accuracy: 8.47 m.
- 239 windows in all, covering 91 links: the 62 `network_v2` links and 29 city spot-check segments.

**Method:**
- For each link, plain and overlaid panels at up to 3 points along it.
- Each link labelled VISIBLE (open channel on the line), UNCLEAR (canopy, road edge, possibly covered) or CONTRADICTED (the line crosses continuous buildings or plots with no corridor).
- Labels and notes: `data/curated/imagery_review.csv`. Rules: `src/floodtwin/evidence/imagery.py`.

**Labeller:** AI-assisted visual interpretation, **not field-verified**. A person should re-check at least the 7 + 3 CONTRADICTED and the 10 + 7 VISIBLE links before any claim rests on them.

| Set | VISIBLE | CONTRADICTED | UNCLEAR |
|---|---|---|---|
| `network_v2` (62) | 10 | 7 | 45 |
| City spot-check (29) | 7 | 3 | 19 |

**Positional check (§5.1 spot-check):**
- In the 7 VISIBLE spot-check segments, the channel lies within roughly 10–20 m of the mapped line, close to the imagery's stated accuracy (8.5 m) plus digitising error.
- Most links are UNCLEAR: dense housing, canopy and covered drains hide channels.
- **CONTRADICTED does not mean "drain absent"** (P3). A built-over (encroached) drain looks the same as a mapping error.

### 3.2 Status rule v1 — **Model assumption**
- Imagery counts as one independent source. A VISIBLE label plus the official map makes 2 agreeing sources → SUPPORTED. A CONTRADICTED label → DISPUTED.
- Index weight 0.5 (ASSUMED), so the index stays an index, not a probability.
- VERIFIED still needs a field observation.

| Scope | SUPPORTED | DISPUTED | UNVERIFIED | VERIFIED |
|---|---|---|---|---|
| City, 1,299 primary + secondary links | 722 | 237 | 340 | 0 |
| `network_v2`, 62 links | 29 | 18 | 15 | 0 |

### 3.3 Agreement analysis — **Uncertainty**
- Links with both a decisive terrain verdict and an imagery label: **23**.
- Terrain and imagery agree on **14 of 23 (61 %)**. Table: `reports/tables/01_terrain_vs_imagery.csv`.
- This is agreement between two independent, imperfect sources on a small sample. It is not accuracy.
- With no verified labels, precision, recall and F1 are **not** reported (§5.3 iii).

### 3.4 Sensitivity — **Uncertainty**
One-at-a-time variants (`reports/tables/01_evidence_sensitivity_city.csv`):
- Weights and thresholds: 5–20 % of statuses change.
- "Official map not a source": 54.7 %.
- "Terrain decisive for primary only": 48.2 %.
- "Imagery not used": 0.7 %, because only 27 city links carry a decisive imagery label.

The two structural choices dominate and need a team decision (D-003).

## 4. Flood observation dataset — **Observed fact / Inferred evidence**

`data/processed/bengaluru/flood_observations.parquet` (contract §6.4) holds 29 reports from 7 cited articles:
- Every place name is quoted from the article, and every article was read in full.
- Pages that blocked automated reading were **not** used, though they may hold more reports.
- 25 reports are geocoded (OSM Nominatim, locality level, confidence low).

| Event | Reports | Geocoded | In selected catchment |
|---|---|---|---|
| 20170815 | 1 | 1 | 0 |
| 20220905 | 11 | 9 | 2 (Indiranagar, from two independent articles) |
| 20241021 | 7 | 6 | 0 |
| 20250518 | 9 | 8 | 1 (Indiranagar) |
| **20261005** (new) | 1 | 1 | 1 (Halasuru, "waterlogged roads") |

Other items:
- **Undated official flood locations:** 398, kept separately.
- **Depth statements:** re-checked against the article text. The 6 ft Kendriya Vihar quote is attributed to the BBMP Chief Commissioner, and "4 ft" is tied to Vidyaranyapura.
- **IMD monthly context:** each event month was 1.7–2.4× the 1991–2020 normal. October 2026 is not yet in the IMD file.

**Gate 1 check (unchanged in kind):** 3 events have reports inside the catchment, but each has only 1–2 locality-level reports. **Gate 1 is still not met**, and the data don't support pretending otherwise.

## 5. Sentinel-1 (P14) — **Simulation result / Uncertainty**

**Acquisitions per event** (ASF, confirmed by ESA's catalogue):

| Event | Sentinel-1 pass |
|---|---|
| 2017 | pre-event only |
| **2022** | **+12 h** |
| 2024 | +60 h |
| 2025 | none |
| 2026-10-05 | none in window |

**Full analysis for 2022-09-05:**
- **Data:** Sentinel-1 RTC from Microsoft Planetary Computer, all orbit 165:
  - event: 2022-09-05;
  - pre-event: 2022-08-12;
  - dry reference: 2023-02-20.
- **Method:** new water = VV < −18 dB on the event date, AND not water on the dry date, AND darkened by ≥ 3 dB since the pre-event pass. The verdict rule was fixed in code before the run: *usable only if ≥ 50 % of located reports have new water within 100 m*.
- **Result:**
  - BBMP: 0.46 km² of new water (0.064 % of the area).
  - Catchment: 0.004 km².
  - Reports with new water nearby: **1 of 9**.
  - Official flood places with new water nearby: 4 of 398.
- **Verdict: NOT USABLE for street-flood validation.**
- **Robustness:**
  - The new-water area shrinks further with speckle filtering.
  - The scene as a whole is about 1.5 dB brighter than the pre-event pass, which fits wetter surfaces after rain. It is not attributable to flooding, and double-bounce cannot be separated out.

Details: `data/processed/bengaluru/sentinel1_analysis_20220905.json` (copy in `reports/tables/`).

## 6. Limitations — **Limitation**

1. No hydraulic attributes, and no mapped flow direction, in any source.
2. 30 m surface DEM. The terrain evidence is one source and cannot resolve roadside or covered drains.
3. Imagery labels are AI-assisted interpretation, mostly UNCLEAR. CONTRADICTED is not proof of absence. They need human spot-checking.
4. Event observations are few, locality-level and low confidence. Some news sites could not be read automatically.
5. There is no open 15-minute rainfall, so Gate 1 is open.
6. The OpenCity files cannot be traced past OpenCity to the originating agencies (report 02).
7. The working folder is not a git repository yet: manifests have `git_commit: null`, and the `data-v1` tag is pending (Role D).
8. Contract additions (D-003, D-004, D-005) await Role B/D approval.

## 7. Outstanding actions that need people, not code

| Action | Who |
|---|---|
| Request KSNDMC 15-minute series for the 5 events and the 13 gauges near the catchment | Role A/B, with the faculty contact |
| Human re-check of the 27 decisive imagery labels; any field visit turns drains VERIFIED | Role A team member |
| Approve or reject D-002 (catchment), D-003/D-004/D-005 (contract and evidence rule) | Team (Roles A–D) |
| Choose the connector option per run, and record it in run manifests | Role B |
| Init git, commit, tag `data-v1` | You / Role D |
