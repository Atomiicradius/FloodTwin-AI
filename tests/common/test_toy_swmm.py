"""Toy SWMM smoke test (exp_class A_unit): tests/fixtures/toy_network.inp through SWMM into the registry.

``floodtwin.swmm.runner.run_scenario`` always builds its own ``.inp`` from a GeoPackage and a ScenarioSpec,
so it cannot execute this prebuilt ``.inp``. This test runs the fixture directly in pyswmm, writes a
contract manifest with ``common.write_manifest`` and checks that the registry ingests it. Skipped when
pyswmm is not installed (the ``common`` CI job installs only the dev extras).
"""

from __future__ import annotations

import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from floodtwin.common import ScenarioSpec, make_run_id, write_manifest
from floodtwin.common.hashing import sha256_file
from floodtwin.common.registry import connect, get_run, index_manifest, validate_registry

pytestmark = pytest.mark.toy
Simulation = pytest.importorskip("pyswmm").Simulation

TOY_INP = Path(__file__).resolve().parents[1] / "fixtures" / "toy_network.inp"


def _continuity(rpt: Path) -> dict[str, float]:
    text = rpt.read_text(errors="ignore")
    runoff = re.search(
        r"Runoff Quantity Continuity.*?Continuity Error \(%\)\s*\.*\s*(-?[\d.]+)", text, re.S
    )
    routing = re.search(
        r"Flow Routing Continuity.*?Continuity Error \(%\)\s*\.*\s*(-?[\d.]+)", text, re.S
    )
    assert runoff and routing, "continuity errors not found in the .rpt"
    return {"runoff_pct": float(runoff.group(1)), "flow_routing_pct": float(routing.group(1))}


def test_toy_inp_runs_and_registry_ingests_the_manifest(tmp_path):
    spec = ScenarioSpec(
        scenario_id="toy_inp",
        exp_class="A_unit",
        catchment_id="toy",
        event_id="toy_event",
        network_version="toy_network_inp",
        model_version="fixture",
        params={},
        seed=0,
    )
    start = datetime.now(timezone.utc)
    rid = make_run_id(spec, start)
    out = tmp_path / "results" / rid
    out.mkdir(parents=True)
    inp = out / "model.inp"
    shutil.copy(TOY_INP, inp)
    t0 = time.perf_counter()
    with Simulation(
        str(inp), reportfile=str(out / "model.rpt"), outputfile=str(out / "model.out")
    ) as sim:
        for _ in sim:
            pass
    runtime = time.perf_counter() - t0
    cont = _continuity(out / "model.rpt")
    assert abs(cont["runoff_pct"]) < 0.1 and abs(cont["flow_routing_pct"]) < 0.1
    mp = write_manifest(
        out / "manifest.json",
        run_id=rid,
        spec=spec,
        config_hash="0" * 16,
        model_inp_hash=sha256_file(inp),
        input_file_hashes={"toy_network_inp": sha256_file(TOY_INP)},
        continuity_errors=cont,
        start_utc=start,
        end_utc=datetime.now(timezone.utc),
        runtime_s=runtime,
    )
    con = connect(tmp_path / "reg.sqlite")
    index_manifest(con, mp)
    run = get_run(con, rid)
    assert run["exp_class"] == "A_unit" and run["model_inp_hash"] == sha256_file(inp)
    assert abs(run["continuity_routing_pct"]) < 0.1 and run["runtime_s"] > 0
    assert validate_registry(con, tmp_path) == []
