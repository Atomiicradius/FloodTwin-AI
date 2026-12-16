"""FastAPI application. Read-only: GET endpoints only; every response is an envelope with
``exp_class`` and ``provenance``. Interactive docs at ``/docs``."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from floodtwin.api import data_room, replay, role_c, scenario_library
from floodtwin.api import envelope as env
from floodtwin.api.envelope import Envelope, Provenance, wrap
from floodtwin.api.repo import NotFound, Repo
from floodtwin.common import vocab
from floodtwin.common.paths import repo_root
from floodtwin.common.registry import find_runs_by_manifest_field, get_run, list_runs

API_VERSION = "0.1.0"
DEFAULT_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173"]


def _mixed(classes: set[str]) -> str | None:
    return next(iter(classes)) if len(classes) == 1 else ("mixed" if classes else None)


def create_app(root: Path | str | None = None) -> FastAPI:
    """Create the app (use ``uvicorn --factory floodtwin.api.app:create_app``) for the checkout at ``root`` (default: ``$FLOODTWIN_ROOT`` or this repo)."""
    base = Path(root or os.environ.get("FLOODTWIN_ROOT") or repo_root())
    repo = Repo(base)
    app = FastAPI(
        title="FloodTwin-AI read-only API",
        version=API_VERSION,
        description=(
            "Read-only access to the run registry and repo outputs. Physics-based flood simulation "
            "framework; not a live digital twin. Results are tagged with exp_class (A_unit, "
            "B_synthetic, C_historical); only C supports predictive-performance claims."
        ),
    )
    origins = os.environ.get("FLOODTWIN_CORS_ORIGINS")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins.split(",") if origins else DEFAULT_ORIGINS,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    @app.exception_handler(NotFound)
    async def _nf(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    def prov(**kw: Any) -> Provenance:
        return Provenance(**kw)

    # ------------------------------------------------------------------ service
    @app.get("/v1/health", response_model=Envelope, tags=["service"])
    def health() -> dict[str, Any]:
        """Service status (not an experiment result, so ``exp_class`` is null)."""
        return wrap(
            {
                "status": "ok",
                "api_version": API_VERSION,
                "read_only": True,
                "exp_class_vocabulary": sorted(vocab.EXP_CLASS_VALUES),
            },
            None,
            prov(source="service", producer="floodtwin.api"),
        )

    # ------------------------------------------------------------------ catchments / network
    @app.get("/v1/catchments", response_model=Envelope, tags=["network"])
    def catchments() -> dict[str, Any]:
        """Catchments that have a network handoff, with their proposal status."""
        rows, classes = [], set()
        for cid in repo.catchment_ids():
            m = repo.data_manifest(cid) or {}
            if m.get("exp_class"):
                classes.add(m["exp_class"])
            rows.append(
                {
                    "catchment_id": cid,
                    **repo.catchment_meta(cid),
                    "versions": sorted(repo.network_files(cid)),
                }
            )
        return wrap(
            rows,
            _mixed(classes),
            prov(
                source=repo.rel(repo.processed),
                producer="Role A (geo)",
                caveats=[env.CAVEAT_PROPOSED],
            ),
        )

    @app.get("/v1/catchments/{catchment_id}", response_model=Envelope, tags=["network"])
    def catchment(catchment_id: str, version: int | None = None) -> dict[str, Any]:
        """Network summary: layer sizes and the evidence-status counts of the mapped links."""
        path = repo.network_path(catchment_id, version)
        m = repo.data_manifest(catchment_id) or {}
        meta = repo.catchment_meta(catchment_id)
        data = {
            "catchment_id": catchment_id,
            **meta,
            "network_file": repo.rel(path),
            "network_version": repo.network_version(path),
            "layers": repo.layer_counts(path),
            "link_evidence_status": repo.status_counts(path),
        }
        return wrap(
            data,
            m.get("exp_class"),
            prov(
                source=repo.rel(path),
                sha256=repo.sha(path),
                producer="Role A (geo)",
                catchment_id=catchment_id,
                catchment_status=meta["status"],
                network_version=repo.network_version(path),
                caveats=[env.CAVEAT_PROPOSED, env.CAVEAT_EVIDENCE],
            ),
        )

    @app.get(
        "/v1/catchments/{catchment_id}/layers/{layer}", response_model=Envelope, tags=["network"]
    )
    def layer(catchment_id: str, layer: str, version: int | None = None) -> dict[str, Any]:
        """A network layer as GeoJSON (EPSG:4326). ``links`` carries ``evidence_status`` and
        ``evidence_score``; ``inferred_connections`` are proposed connectors, never mapped drains.
        """
        feats, path = repo.layer(catchment_id, layer, version)
        m = repo.data_manifest(catchment_id) or {}
        meta = repo.catchment_meta(catchment_id)
        caveats = [env.CAVEAT_PROPOSED]
        if layer in ("links", "inferred_connections", "rejected"):
            caveats.append(env.CAVEAT_EVIDENCE)
        if layer == "inferred_connections":
            caveats.append(
                "Connectors are terrain-traced and INFERRED; do not describe them as mapped or verified drains."
            )
        return wrap(
            {"type": "FeatureCollection", "crs": "EPSG:4326", "layer": layer, "features": feats},
            m.get("exp_class"),
            prov(
                source=repo.rel(path),
                sha256=repo.sha(path),
                producer="Role A (geo)",
                catchment_id=catchment_id,
                catchment_status=meta["status"],
                network_version=repo.network_version(path),
                caveats=caveats,
            ),
        )

    # ------------------------------------------------------------------ runs (registry)
    @app.get("/v1/runs", response_model=Envelope, tags=["runs"])
    def runs(
        exp_class: str | None = None,
        catchment_id: str | None = None,
        event_id: str | None = None,
        limit: int = Query(200, ge=1, le=2000),
    ) -> dict[str, Any]:
        """Indexed runs, newest first."""
        if exp_class is not None and exp_class not in vocab.EXP_CLASS_VALUES:
            raise HTTPException(422, f"exp_class must be one of {sorted(vocab.EXP_CLASS_VALUES)}")
        con = repo.open_registry()
        try:
            rows = list_runs(
                con, exp_class=exp_class, catchment_id=catchment_id, event_id=event_id, limit=limit
            )
        finally:
            con.close()
        classes = {r["exp_class"] for r in rows}
        caveats = [env.CAVEAT_SYNTHETIC] if "B_synthetic" in classes else []
        if len(classes) > 1:
            caveats.append(
                f"exp_class is 'mixed': rows span {sorted(classes)}; read each row's exp_class."
            )
        return wrap(
            rows,
            _mixed(classes) if rows else exp_class,
            prov(
                source="registry",
                producer="floodtwin.common.registry",
                run_ids=[r["run_id"] for r in rows],
                caveats=caveats,
            ),
        )

    def _run_or_404(run_id: str) -> dict[str, Any]:
        con = repo.open_registry()
        try:
            r = get_run(con, run_id)
        finally:
            con.close()
        if r is None:
            raise NotFound(f"unknown run {run_id!r}")
        return r

    @app.get("/v1/runs/{run_id}", response_model=Envelope, tags=["runs"])
    def run(run_id: str) -> dict[str, Any]:
        """One run: its full manifest and output files."""
        r = _run_or_404(run_id)
        caveats = [env.CAVEAT_SYNTHETIC] if r["exp_class"] == "B_synthetic" else []
        return wrap(
            r,
            r["exp_class"],
            prov(
                source=r["manifest_path"],
                sha256=r["manifest_sha256"],
                producer="Role B (swmm)",
                run_ids=[run_id],
                network_version=r["network_version"],
                catchment_id=r["catchment_id"],
                git_commit=r["git_commit"],
                git_dirty=bool(r["git_dirty"]) if r["git_dirty"] is not None else None,
                caveats=caveats,
            ),
        )

    @app.get("/v1/runs/{run_id}/nodes", response_model=Envelope, tags=["runs"])
    def run_nodes(run_id: str, flooded_only: bool = False) -> dict[str, Any]:
        """Per-node SWMM results (``node_summary.parquet``): max depth, flood volume and duration.
        These are node flooding volumes, not a flood map."""
        r = _run_or_404(run_id)
        pq = repo.run_dir(r["manifest_path"]) / "node_summary.parquet"
        if not pq.is_file():
            raise NotFound(f"run {run_id!r} has no node_summary.parquet")
        import pandas as pd

        df = pd.read_parquet(pq)
        if flooded_only and "flood_volume_m3" in df:
            df = df[df["flood_volume_m3"] > 0]
        rows = df.where(df.notna(), None).to_dict(orient="records")
        return wrap(
            rows,
            r["exp_class"],
            prov(
                source=repo.rel(pq),
                sha256=repo.sha(pq),
                producer="Role B (swmm)",
                run_ids=[run_id],
                network_version=r["network_version"],
                catchment_id=r["catchment_id"],
                git_commit=r["git_commit"],
                caveats=[env.CAVEAT_NODE_FLOODING]
                + ([env.CAVEAT_SYNTHETIC] if r["exp_class"] == "B_synthetic" else []),
            ),
        )

    # ------------------------------------------------------------------ Role B synthetic results
    def _report(kind: str) -> tuple[dict[str, Any], Provenance, str]:
        rep, path = repo.verification_report()
        cls = str(rep.get("exp_class"))
        cav = [rep.get("caveat", env.CAVEAT_SYNTHETIC), env.CAVEAT_SYNTHETIC, env.CAVEAT_PROPOSED]
        if kind == "counterfactual":
            cav.append(env.CAVEAT_ENVELOPE)
            cav.append(
                "Counterfactual conclusions come from SWMM runs only; the GNN is never used for them (P9)."
            )
        if kind == "scenario":
            cav.append(env.CAVEAT_NODE_FLOODING)
        return (
            rep,
            prov(
                source=repo.rel(path),
                sha256=repo.sha(path),
                producer="Role B (swmm verify_pipeline)",
                catchment_id=rep.get("catchment_id"),
                catchment_status=repo.catchment_meta(str(rep.get("catchment_id"))).get("status"),
                network_version=rep.get("network_version"),
                caveats=cav,
            ),
            cls,
        )

    @app.get("/v1/scenarios", response_model=Envelope, tags=["results"])
    def scenarios() -> dict[str, Any]:
        """Vertical-slice scenario results (mapped-only vs with proposed connectors)."""
        rep, p, cls = _report("scenario")
        scenarios = {k: dict(v) for k, v in rep.get("vertical_slice", {}).items()}
        con = repo.open_registry()
        try:
            for mode, sc in scenarios.items():
                # link each scenario to its registry run: same connector mode and flood volume
                sc["run_id"] = None
                for rid in find_runs_by_manifest_field(con, "connector_mode", mode):
                    vol = (get_run(con, rid) or {}).get("manifest", {}).get("total_flood_volume_m3")
                    if vol is not None and abs(vol - sc.get("total_flood_volume_m3", -1.0)) < 0.01:
                        sc["run_id"] = rid
                        p.run_ids.append(rid)
                        break
        finally:
            con.close()
        return wrap({"seed": rep.get("seed"), "scenarios": scenarios}, cls, p)

    @app.get("/v1/counterfactuals", response_model=Envelope, tags=["results"])
    def counterfactuals() -> dict[str, Any]:
        """Single-factor counterfactual results from SWMM (scenario envelopes, not bounds)."""
        rep, p, cls = _report("counterfactual")
        cf = rep.get("counterfactuals_synthetic", {})
        slim = {
            k: {kk: vv for kk, vv in v.items() if kk != "member_results"} for k, v in cf.items()
        }
        return wrap({"seed": rep.get("seed"), "counterfactuals": slim}, cls, p)

    @app.get("/v1/counterfactuals/{name}", response_model=Envelope, tags=["results"])
    def counterfactual(name: str) -> dict[str, Any]:
        """One counterfactual, including per-scenario member results."""
        rep, p, cls = _report("counterfactual")
        cf = rep.get("counterfactuals_synthetic", {})
        if name not in cf:
            raise NotFound(f"unknown counterfactual {name!r}; available: {sorted(cf)}")
        return wrap(cf[name], cf[name].get("exp_class", cls), p)

    @app.get("/v1/calibration", response_model=Envelope, tags=["results"])
    def calibration() -> dict[str, Any]:
        """Fair-comparison (official vs reconciled network) and identifiability, class B only.
        The held-out score is circular for a synthetic truth and is not validation."""
        rep, p, cls = _report("calibration")
        p.caveats.append(
            "Held-out scores compare against a synthetic truth from the same model family; they are not validation (P6, P11)."
        )
        data = {
            "budget_n": rep.get("budget_n"),
            "seed": rep.get("seed"),
            **rep.get("fair_comparison_synthetic", {}),
        }
        return wrap(data, cls, p)

    # ------------------------------------------------------------------ Role C results (class B, tracked tables)
    def _role_c(path: Path, build: Any, caveats: list[str]) -> dict[str, Any]:
        if not path.is_file():
            raise NotFound(f"{repo.rel(path)} not found")
        try:
            data = build()
        except role_c.InvalidResult as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        raw = json.loads(path.read_text(encoding="utf-8"))
        return wrap(
            data,
            str(raw.get("exp_class")),
            prov(
                source=repo.rel(path),
                sha256=repo.sha(path),
                producer="Role C (floodtwin.uncertainty / floodtwin.gnn)",
                catchment_id=raw.get("catchment_id"),
                catchment_status=repo.catchment_meta(str(raw.get("catchment_id"))).get("status"),
                network_version=raw.get("network_version"),
                git_commit=raw.get("source_git_commit"),
                git_dirty=raw.get("source_git_dirty"),
                caveats=[env.CAVEAT_SYNTHETIC, env.CAVEAT_PROPOSED, *caveats],
            ),
        )

    @app.get("/v1/interactions", response_model=Envelope, tags=["results"])
    def interactions() -> dict[str, Any]:
        """Factorial interaction analysis (2^5, 8 members) and per-factor counterfactual summary. Class B."""
        path = repo.role_c_tables / role_c.FACTORIAL_FILE
        return _role_c(
            path,
            lambda: role_c.interactions_view(path),
            [
                env.CAVEAT_ENVELOPE,
                "n = 8 ensemble members: this shows the mechanics, not an uncertainty result (P13). Interaction means are "
                "over members and do not name a single dominant cause (P12). Counterfactual conclusions come from SWMM only (P9).",
            ],
        )

    @app.get("/v1/gnn-benchmark", response_model=Envelope, tags=["results"])
    def gnn_benchmark() -> dict[str, Any]:
        """GNN surrogate benchmark: error on seen and unseen storms, speed-up, break-even. Class B."""
        path = repo.role_c_tables / role_c.GNN_FILE
        return _role_c(
            path,
            lambda: role_c.gnn_view(path, repo.role_c_tables / role_c.BREAK_EVEN_FILE),
            [
                "The GNN only screens scenarios; SWMM decides every counterfactual and engineering conclusion (P9, P10). "
                "Error on an unseen storm is about 8 times the error on seen storms.",
            ],
        )

    @app.get("/v1/real-rain-replay", response_model=Envelope, tags=["results"])
    def real_rain_replay() -> dict[str, Any]:
        """Baseline network forced with hourly reanalysis rainfall for historical events. Class C, plausibility only."""
        path = repo.root / "reports" / "tables" / "real_rain_replay.json"
        if not path.is_file():
            raise NotFound(
                f"{repo.rel(path)} not found; run `python -m floodtwin.replay.real_rain`"
            )
        try:
            data = replay.replay_view(path)
        except replay.InvalidReplay as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        return wrap(
            data,
            str(data["exp_class"]),
            prov(
                source=repo.rel(path),
                sha256=repo.sha(path),
                producer="Role D (floodtwin.replay.real_rain, via Role B run_scenario)",
                run_ids=[e["run"]["run_id"] for e in data["events"]],
                network_version=data.get("network_version"),
                catchment_id=data.get("catchment_id"),
                catchment_status=repo.catchment_meta(str(data.get("catchment_id"))).get("status"),
                caveats=[env.CAVEAT_PROPOSED, *data["caveats"]],
            ),
        )

    # ------------------------------------------------------------------ scenario library (explorer)
    def _library() -> tuple[Path, dict[str, Any]]:
        path = repo.root / "reports" / "tables" / "scenario_library.json"
        if not path.is_file():
            raise NotFound(
                f"{repo.rel(path)} not found; run `python -m floodtwin.scenarios.library`"
            )
        try:
            return path, scenario_library.load(path)
        except scenario_library.InvalidLibrary as e:
            raise HTTPException(status_code=502, detail=str(e)) from e

    def _library_env(
        path: Path, d: dict[str, Any], data: Any, run_ids: list[str]
    ) -> dict[str, Any]:
        return wrap(
            data,
            str(d["exp_class"]),
            prov(
                source=repo.rel(path),
                sha256=repo.sha(path),
                producer="Role D (floodtwin.scenarios.library, via Role B run_scenario)",
                run_ids=run_ids,
                network_version=d["network_version"],
                catchment_id=d["catchment_id"],
                catchment_status=repo.catchment_meta(str(d["catchment_id"])).get("status"),
                caveats=[env.CAVEAT_PROPOSED, env.CAVEAT_NODE_FLOODING, *d["caveats"]],
            ),
        )

    @app.get("/v1/scenario-library", response_model=Envelope, tags=["results"])
    def scenario_library_list() -> dict[str, Any]:
        """The 36 precomputed class B explorer scenarios (summary rows). ``/v1/scenarios`` is unchanged."""
        path, d = _library()
        return _library_env(
            path, d, scenario_library.list_view(d), [s["run_id"] for s in d["scenarios"]]
        )

    @app.get("/v1/scenario-library/{scenario_id}", response_model=Envelope, tags=["results"])
    def scenario_library_one(scenario_id: str) -> dict[str, Any]:
        """One library scenario with its per-node flood volumes."""
        path, d = _library()
        data = scenario_library.one_view(d, scenario_id)
        if data is None:
            raise NotFound(f"scenario {scenario_id!r} not in the library")
        return _library_env(path, d, data, [data["scenario"]["run_id"]])

    # ------------------------------------------------------------------ data room (inputs, read-only)
    def _room(key: str, build: Any, srcs: list[str], caveats: list[str]) -> dict[str, Any]:
        try:
            data = build(repo.root)
        except data_room.Refused as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        except replay.InvalidReplay as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        paths = [repo.root / data_room.ALLOWED[k] for k in srcs]
        return wrap(
            data,
            "C_historical",
            prov(
                source=", ".join(repo.rel(p) for p in paths),
                sha256=repo.sha(paths[0]),
                producer="Role A (inputs) served by Role D (floodtwin.api.data_room)",
                caveats=[
                    "Input data and their provenance, not an experiment result.",
                    "Only small tracked files are served; the held-out event is never served.",
                    *caveats,
                ],
            ),
        )

    @app.get("/v1/data-room/rainfall", response_model=Envelope, tags=["data-room"])
    def data_room_rainfall() -> dict[str, Any]:
        """Hourly reanalysis rainfall of the two replay events, reported IMD figures and sources."""
        return _room("rainfall", data_room.rainfall_view, ["replay", "manifest", "lock"], [])

    @app.get("/v1/data-room/stations", response_model=Envelope, tags=["data-room"])
    def data_room_stations() -> dict[str, Any]:
        """Tracked KSNDMC rain gauge list and the located gauges."""
        return _room("stations", data_room.stations_view, ["stations", "aws_list"], [])

    @app.get("/v1/data-room/flood-reports", response_model=Envelope, tags=["data-room"])
    def data_room_flood_reports() -> dict[str, Any]:
        """Curated press flood reports (held-out event excluded)."""
        return _room("flood", data_room.flood_reports_view, ["news", "observations"], [])

    @app.get("/v1/data-room/provenance", response_model=Envelope, tags=["data-room"])
    def data_room_provenance() -> dict[str, Any]:
        """Every data/MANIFEST.yaml entry with licence, retrieval date and hash."""
        return _room("provenance", data_room.provenance_view, ["manifest", "lock"], [])

    return app
