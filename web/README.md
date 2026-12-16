# FloodTwin-AI dashboard prototype (Role D, `web/`)

A front-end prototype of the "killer demonstration" flow from `context/team-plan.md` §9.2.
**Everything shown is synthetic** (experiment class B): an invented catchment, storms and flood reports.
It illustrates the workflow and the interface, not a real result, and it must not be presented as validation.

## Run

```bash
cd web
npm install
npm run dev      # http://localhost:5173
npm run build    # static build in web/dist (works offline, no backend)
```

## Presentation layer (scrollytelling)

One continuous scroll narrative: a pinned full-height stage behind, story panels scrolling over it.

- Stack: React + Vite, Tailwind v4, shadcn-style components (`src/components/ui`: Slider, Tabs, Sheet, Tooltip over Radix), GSAP + ScrollTrigger, Lenis.
- Motion system in `src/motion/`: `initSmoothScroll` (Lenis driven by the GSAP ticker), `Reveal`, `CountUp`, `ChartReveal` (draw-in lines, growing bars). All respect `prefers-reduced-motion` (Lenis off, content shown immediately).
- Story in `src/story/`: `Hero`, `sections1.jsx` (1-4), `sections2.jsx` (5-7), shared `kit.jsx`.
- Stage in `src/stage/` (pinned, behind the story, fed by `stageState` which `App` writes each render):
  - `Scene3D.jsx` (three + react-three-fiber, one Bloom pass): GLSL ambient water (rain ripples driven by the chapter, slow caustics),
    procedural terrain with shader contours, emissive drain tubes with flow particles, flood water at flooded nodes, step-4 baseline ring,
    step-6 ensemble ghost blooms, step-7 abstract graph, hero rain. `CameraRig.jsx` scrubs a camera path from the scroll position.
  - `LiteStage.jsx`: a 2D canvas version of the same stage. Open the page with `?lite` on a weak machine (also used automatically if WebGL is unavailable). It does not load three.js.
  - Reduced motion: static frame, no camera motion. Rendering pauses when the tab is hidden. DPR is capped at 2 (1.25 in lite).
- Fully offline: fonts are bundled (`@fontsource`), no CDN, no tiles. `MapView.jsx` and `legacy-map.css` are kept for reference only.

Sections: 1 Event & location - 2 Infrastructure evidence - 3 Baseline simulation - 4 Counterfactual -
5 Interactions - 6 Uncertainty - 7 AI scalability.

Keys: `<-` `->` previous/next section, `1`-`7` jump, `0` intro, `P` presenter mode (narration captions).
Each section has a "Limitations & assumptions" sheet.

## Domlur data view (reads the API)

`http://localhost:5173/#/domlur` (button "Domlur data (API)" in the top bar) shows the **Domlur class B outputs**
(proposed catchment, synthetic design storms) read from the read-only API: network coloured by evidence status,
SWMM node flooding for the mapped-only and with-connectors scenarios, single-factor counterfactual envelopes, the
official-vs-reconciled comparison and identifiability, and the run registry. Every panel carries the `exp_class`
and a "synthetic, not validation" badge from the API response, plus the API's own limitations.

```bash
make api                     # repo root: API on :8000 (needs `pip install -e ".[api]"` and generated outputs)
cd web && npm run dev        # /v1 is proxied to FLOODTWIN_API (default http://127.0.0.1:8000)
```

For a static build set `VITE_API_URL` at build time. The story view stays fully offline and uses an invented
network; it is separate from the Domlur view and says so. Interactions and the GNN benchmark have no API data
yet (Role C, D-008) and show an explicit "No data yet" card rather than invented numbers.

## How the demo numbers are produced

| Piece | What it is | Replaced by (real project) |
|---|---|---|
| `src/data/terrain.js` | Synthetic DEM, D8 flow accumulation after priority-flood | Real DEM + `geo` module |
| `src/data/network.js` | Invented drain network and evidence table; deterministic evidence-status rule | `evidence` module output |
| `src/model/sim.js` | Simplified 1D routing ("SWMM-lite"), **not EPA SWMM** | `swmm` module |
| `src/model/spread.js` | Volume-conserving local surface-spreading step (explicit, per P5) | `surface` module |
| `src/model/analysis.js` | Counterfactuals, 2³ interactions + Shapley, 300-scenario ensemble | `cf`, `uncertainty` modules |
| GNN page | **Illustrative placeholder timings**, nothing trained or measured | Phase 5 benchmark |

All randomness is seeded. Parameters carry provenance tags (all `assumed` or `sourced (synthetic)`).

## Principles the UI keeps visible

Evidence status, never a probability (P4) · DEM evidence is terrain-scale only (P3) ·
node flooding is not a flood map (P5) · SYN-3 is held out (P6) · scenario envelope, not bounds (P13) ·
GNN screens, SWMM decides (P9) · every view has a Limitations & assumptions drawer.
