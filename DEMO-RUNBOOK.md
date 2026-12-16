# DEMO-RUNBOOK

Branch `demo/integrated` = `d/dashboard-api` + `noyonika` + `suhas` + `d/scaffold` + `Person-C` + `d/dashboard-results`.

## What this is, and is not

| This is | This is not |
|---|---|
| A physics-based (EPA SWMM) flood simulation and decision-support framework, shown through a read-only API and dashboard | A live digital twin. Nothing here is connected to sensors or runs in real time |
| Results from **synthetic design storms** on **one proposed catchment** (Domlur, decision D-002, Gate 1 not met), experiment **class B** | Validated against real flood events. No class C (historical) result exists yet, so no predictive-performance claim is made |
| A way to see how incomplete drainage maps change simulated flooding, with evidence categories | A claim that terrain proves a drain is missing or blocked, or that "0.64 functional". Evidence status is a category, not a probability |
| A GNN tested only as a speed-up that screens scenarios | A flood predictor. SWMM makes every counterfactual and engineering conclusion; the GNN fails on an unseen storm (see below) |

Node flooding volumes are SWMM outputs, not a flood map. Intervals are scenario envelopes, not guaranteed bounds.

## Run it from scratch (PowerShell)

Needs Git, Python 3.10 or newer (CI uses 3.11; a clean run with Python 3.13 and Node 24 also worked) and Node with npm. `make` is not needed, and is not installed on a default Windows machine.

The `pip install` step took about 7 minutes on a cold cache (it downloads the geo and SWMM stack); the rest is quick.

```powershell
git clone --branch demo/integrated https://github.com/Atomiicradius/FloodTwin-AI.git FloodTwin-demo
cd FloodTwin-demo
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[all]"
cd web
npm ci
npm run build
cd ..
```

Terminal 1, the API (http://127.0.0.1:8000, docs at /docs):

```powershell
.\.venv\Scripts\python.exe -m uvicorn --factory floodtwin.api.app:create_app --port 8000
```

Terminal 2, the built dashboard (proxies `/v1` to the API):

```powershell
cd web
npm run preview -- --port 4173 --strictPort
```

Running the tests is separate from the demo and needs the `ml` extra (SALib and torch; without it 4 uncertainty tests fail and the GNN tests skip): `.\.venv\Scripts\python.exe -m pip install -e ".[all,ml]" --extra-index-url https://download.pytorch.org/whl/cpu`, then `.\.venv\Scripts\python.exe -m pytest -q -ra tests` (250 passed, 0 skipped).

Open **http://localhost:4173/** (landing), **http://localhost:4173/#/present** (the presentation view, for the talk) and **http://localhost:4173/#/domlur** (the audit view: every panel with its class and provenance badges, the run registry and file hashes). Use `localhost`, not `127.0.0.1`: the preview server listens on `localhost` only. Stop each terminal with Ctrl+C.

Checked against a fresh clone with `core.autocrlf=true`: `python -m floodtwin.geo.fetch --verify` is clean (17 raw files match the lock) and `python -m floodtwin.geo.validate` gives 74/74.

## Fill the run registry and the flood discs (optional, about 90 seconds)

A fresh clone has no `results/` folder, so the **Run registry** table is empty and the map shows no red flood discs. Populate them with Role B's synthetic verification (this is what `make slice` runs; `make` is not available on Windows, so call it directly). From the repo root:

```powershell
.\.venv\Scripts\python.exe -m floodtwin.swmm.verify_pipeline
```

Checked on Windows: it exits 0 in about 90 seconds, prints some harmless `rasterio` warnings, and writes about 26 MB under `results/` (gitignored). Best run it **before** starting the API (I checked it that way round); if the API is already running and the registry stays empty after a reload, restart it. The registry then lists 12 runs and both scenarios show red node-flooding discs.

It also rewrites the tracked file `reports/tables/b_synthetic_verification.json` (only new run ids and timestamps). Do not commit it: run `git checkout reports/tables/b_synthetic_verification.json` when you are done.

**If it fails or you are short of time, skip it.** Everything else on the page works without it (the baseline and counterfactual numbers come from the tracked JSON); the Run registry table is simply empty and the map has no discs. Say so rather than hiding it.

## Real-rainfall replay (class C, plausibility check only)

The **Real-rainfall replay** panel on `#/domlur` is served from the tracked `reports/tables/real_rain_replay.json`, so it works on a fresh clone with no extra step. To regenerate it (about 90 seconds on Windows; also adds the two class C runs to the registry):

```powershell
.\.venv\Scripts\python.exe -m floodtwin.replay.real_rain
git checkout reports/tables/real_rain_replay.json   # optional: it rewrites a timestamp
```

What it does: the baseline (mapped-only) network, untuned, midpoint parameters, seed 20261217, forced with **hourly Open-Meteo reanalysis rainfall** (CC BY 4.0, "Weather data by Open-Meteo.com"; reanalysis, not a gauge; provenance ESTIMATED) for the two historical events that have a flood report inside the catchment: 2022-09-05 and 2025-05-18, each with the 24 h before. The held-out event 20261005_bengaluru is refused in code and tests and was never fetched.

What it showed (node flooding from SWMM, not a flood map):

| Event | Rain in window + 24 h before | Peak hour | Flooded nodes | Node flooding volume | Reported locality |
|---|---|---|---|---|---|
| 2022-09-05 | 22.6 mm | 7.1 mm | 36 of 69 | 329,272 m³ | Indiranagar, 2 reports: 9 of 11 nodes within 1 km flood; nearest flooded node 90 m |
| 2025-05-18 | 30.0 mm | 3.3 mm | 25 of 69 | 428,243 m³ | Indiranagar, 1 report: 6 of 11 nodes within 1 km flood; nearest flooded node 615 m |

**Reported rainfall (provenance DOCUMENTED, quoted from IMD via news reports):** 2022-09-05: 131 mm overnight, Bengaluru City ([The News Minute](https://www.thenewsminute.com/article/bengaluru-flooded-again-after-rains-marathahalli-orr-under-water-167535); the article does not state the accumulation window). 2025-05-18: 105.5 mm as of 08:30 IST on 19 May, Bengaluru City, and 78.3 mm at HAL, the station nearest the catchment ([Deccan Herald](https://www.deccanherald.com/india/karnataka/bengaluru/flooding-in-many-parts-of-bengaluru-after-torrential-overnight-rain-3546886)). Compared with the reanalysis over the same 24 h ending 08:30 IST: 22.1 mm (about 17 %) and 12.7 mm (about 12 %; 16 % of the HAL figure). Say plainly that the reanalysis captured only a small fraction of the reported rain, so the replay is a plausibility check only. Rainfall windows were checked against the events in UTC and IST and needed no change: the overnight rain ends by about 03:30 IST on 19 May, inside the window that runs to 11:30 IST.

**How to say it:** this is a plausibility check, not validation. No skill score, no calibration, no tuning. The model floods a third to a half of its nodes even for this modest hourly rainfall, so "flooding near a report" is close to certain and does not tell us the model is right. Hourly reanalysis smooths sub-hourly bursts, so the real peak intensities were probably higher. Reports are low-confidence news items geocoded to a locality, not to the flooded spot. Do not call this a validated reproduction of either event.

## Presentation view (#/present)

**http://localhost:4173/#/present** is the projector-ready story: eight full-screen sections (seven if the real-rainfall endpoint is unavailable), each with one headline, one main visual, at most three big numbers and one line of context. Every number comes from the read-only API; nothing is recomputed or typed in. **`#/domlur` is the audit view** and stays as it was; the two views link to each other (top right). The run registry and file hashes live only in the audit view.

A fixed chip on every screen says "Synthetic experiments · not validated against real floods". Each screen has a **Details** button (bottom right) that reveals the class and provenance badges, limitations, `network_version` and source files for that screen, plus any table.

| Key | Action |
|---|---|
| Right arrow, Down arrow, Space, PageDown | Next screen |
| Left arrow, Up arrow, Shift+Space, PageUp | Previous screen |
| Home / End | First / last screen |
| Esc | Close Details if open, otherwise return to the landing page |

The dots on the right edge also jump to a screen. Screens: 1 title, 2 the incomplete map (evidence bar, mapped-only / with-connectors toggle), 3 an 80 mm storm (node flooding, not a flood map), 4 what changes the flooding (counterfactuals and interactions in one chart; the proposed connectors worsen flooding in 8 of 8 members), 5 what the data can pin down, 6 the GNN as a screen, 7 real-rainfall replay (plausibility, not validation), 8 what is next. If a result file is refused by its validator (HTTP 502), that screen says so instead of showing a number. Check the screens at 1920x1080 on the projector before the talk; the page is sized for it (body text 20 px or more, big numbers 56 px or more).

## Explorer and Data room (#/explore, #/data)

Every URL (use port 4173, or the port you chose for `npm run preview`):

| URL | What it is | Default? |
|---|---|---|
| `http://localhost:4173/` | Landing page (scrollytelling story). New secondary link under the headline: "Open the explorer" | unchanged default |
| `http://localhost:4173/#/present` | Presentation view, eight screens | unchanged default |
| `http://localhost:4173/#/present?fx` | Same screens with the landing page's water behind them and a page transition. Opt-in only | optional |
| `http://localhost:4173/#/explore` | **Domlur Flood Explorer**: pick a storm depth (40 to 160 mm), proposed connectors on or off and a capacity action; compare two scenarios; inspect a node | new |
| `http://localhost:4173/#/data` | **Data room**: six tabs (rainfall, stations, drainage network, flood reports, scenario library, provenance). `#/data?tab=stations` opens a tab directly | new |
| `http://localhost:4173/#/domlur` | Audit view (run registry, file hashes) | unchanged default |
| `http://localhost:4173/?lite` | Flat background instead of the 3D water, for the landing page and for `#/explore`, `#/data`, `#/present?fx` | optional |

The five views share one top bar (Story, Present, Explore, Data, Audit) and the chip "Synthetic scenarios · not validated against real floods". Reduced-motion settings in the operating system turn the transitions and animations off.

**Explorer.** The 36 scenarios are precomputed, so nothing runs while you click. They come from `reports/tables/scenario_library.json` (class B, midpoint parameters that are not calibrated, network_v2, seed 20261213). Left and right arrow keys step the storm depth. Discs show SWMM node flooding volumes, not a flood map. To regenerate the library (about 90 seconds), run `.\.venv\Scripts\python.exe -m floodtwin.scenarios.library`; the 80 mm / mapped only / no action scenario must reproduce 1,346,724 m3 and 52 of 69 nodes (a test checks it).

**Data room.** Every table is tagged REAL INPUT, DERIVED or SYNTHETIC RESULT and has a client-side "Download CSV" of the rows shown. The API serves only small tracked files (at most 200 KB), and the held-out event is never served.

New read-only endpoints: `GET /v1/scenario-library`, `GET /v1/scenario-library/{id}`, `GET /v1/data-room/rainfall`, `/stations`, `/flood-reports`, `/provenance`. The older `GET /v1/scenarios` (used by `#/domlur` and `#/present`) is unchanged.

**Fallback.** If anything in the new views misbehaves on the day, the last version before the explorer work (it already has `#/present` and `#/domlur`) is the git tag `demo-stable-1`:

```powershell
git checkout demo-stable-1
cd web
npm ci
npm run build
```

`#/present` and `#/domlur` are unchanged by the new views, so they work on either version.

## If the 3D scene is slow or the GPU is weak

Add `?lite` to the landing page: **http://localhost:4173/?lite**. It swaps the 3D scene for a flat contour background. The data view (`#/domlur`) looks the same with or without it. The same flag works on `#/explore`, `#/data` and `#/present?fx`.

## Numbers on screen (all class B, synthetic)

Landing page: "Prototype / synthetic demo data". Data view `#/domlur`, network_version `686ff654f522c87f`:

- Network: 69 nodes, 62 mapped links (18 disputed, 29 supported, 15 unverified), 5 proposed connectors.
- 80 mm design storm: 1,346,724 m³ node flooding on the mapped network (52 of 69 nodes), 1,425,369 m³ with the proposed connectors (57 of 69); max ponded depth 2.91 m and 3.01 m; spread area 77.0 ha; routing continuity error 0.019 %.
- Counterfactuals (3 sampled scenarios, few samples): rainfall -25 %: 917,762 m³ less flooding (median); doubling disputed capacity: 5,787 m³ less, downstream worse by 6,605 m³.
- Official vs reconciled network, held-out synthetic storm (circular, not validation): CSI 0.910 vs 0.985, F1 0.953 vs 0.992, depth MAE 0.346 m vs 0.240 m.
- **Real-rainfall replay:** see the table in its own section above (class C, plausibility only).
- **Interactions (n = 8 members):** switching on the 5 proposed connectors made flooding worse in 8 of 8 members (median 99,640 m³ more; downstream nodes worse in 8 of 8 members, 37 nodes). Other single changes: clear blockage 6,553 m³ less, restore capacity 4,474 m³ less, clean conduits 16,658 m³ less, rainfall back to reference 4,309 m³ less (flooding fell in 50 % of members). Sum of single effects -34,472 m³, interaction -29,391 m³, combined -63,863 m³: the factors interact. No single dominant cause is named.
- **GNN benchmark (screening only):** median error on total flood volume 3.7 % on seen storms and **33.3 % on a storm it has not seen**; 3,098× faster per scenario (0.56 s SWMM vs 0.18 ms GNN); break-even 2,307 to 2,631 scenarios (training data 1,007 s, training 272 s); 20 screened scenarios re-checked in SWMM agreed in 75 %.

## Known empty or limited items in this checkout

- **Run registry table is empty** and the map shows no red flood discs until you run the optional step above: `results/` is gitignored, so a fresh clone has no run manifests. The scenario numbers above come from the tracked `reports/tables/b_synthetic_verification.json` either way.
- Interactions and GNN panels read `reports/tables/role_c/` (tracked) through the result validators; a file that fails validation is refused with HTTP 502 rather than shown.
