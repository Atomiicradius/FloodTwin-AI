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

Needs Git, Python 3.11 and Node 20+ (npm).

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

Open **http://localhost:4173/** (landing) and **http://localhost:4173/#/domlur** (the data view). Use `localhost`, not `127.0.0.1`: the preview server listens on `localhost` only. Stop each terminal with Ctrl+C.

Checked against a fresh clone with `core.autocrlf=true`: `python -m floodtwin.geo.fetch --verify` is clean (17 raw files match the lock) and `python -m floodtwin.geo.validate` gives 74/74.

## If the 3D scene is slow or the GPU is weak

Add `?lite` to the landing page: **http://localhost:4173/?lite**. It swaps the 3D scene for a flat contour background. The data view (`#/domlur`) looks the same with or without it.

## Numbers on screen (all class B, synthetic)

Landing page: "Prototype / synthetic demo data". Data view `#/domlur`, network_version `686ff654f522c87f`:

- Network: 69 nodes, 62 mapped links (18 disputed, 29 supported, 15 unverified), 5 proposed connectors.
- 80 mm design storm: 1,346,724 m³ node flooding on the mapped network (52 of 69 nodes), 1,425,369 m³ with the proposed connectors (57 of 69); max ponded depth 2.91 m and 3.01 m; spread area 77.0 ha; routing continuity error 0.019 %.
- Counterfactuals (3 sampled scenarios, few samples): rainfall -25 %: 917,762 m³ less flooding (median); doubling disputed capacity: 5,787 m³ less, downstream worse by 6,605 m³.
- Official vs reconciled network, held-out synthetic storm (circular, not validation): CSI 0.910 vs 0.985, F1 0.953 vs 0.992, depth MAE 0.346 m vs 0.240 m.
- **Interactions (n = 8 members):** switching on the 5 proposed connectors made flooding worse in 8 of 8 members (median 99,640 m³ more; downstream nodes worse in 8 of 8 members, 37 nodes). Other single changes: clear blockage 6,553 m³ less, restore capacity 4,474 m³ less, clean conduits 16,658 m³ less, rainfall back to reference 4,309 m³ less (flooding fell in 50 % of members). Sum of single effects -34,472 m³, interaction -29,391 m³, combined -63,863 m³: the factors interact. No single dominant cause is named.
- **GNN benchmark (screening only):** median error on total flood volume 3.7 % on seen storms and **33.3 % on a storm it has not seen**; 3,098× faster per scenario (0.56 s SWMM vs 0.18 ms GNN); break-even 2,307 to 2,631 scenarios (training data 1,007 s, training 272 s); 20 screened scenarios re-checked in SWMM agreed in 75 %.

## Known empty or limited items in this checkout

- **Run registry table is empty** and the map shows no red flood discs: `results/` is gitignored, so a fresh clone has no run manifests. The scenario numbers above come from the tracked `reports/tables/b_synthetic_verification.json` instead.
- Interactions and GNN panels read `reports/tables/role_c/` (tracked) through the result validators; a file that fails validation is refused with HTTP 502 rather than shown.
