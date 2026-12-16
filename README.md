# FloodTwin-AI

Uncertainty-aware, physics-based urban flood simulation and decision-support framework (EPA SWMM
core, explicit surface-spreading step, counterfactual runs, GNN tested only as a speed-up
surrogate). It is **not** a live digital twin and not an ML-first flood predictor.

**Before you change anything, read [`context/AGENTS.md`](context/AGENTS.md)** (principles P1-P16,
hard rules, reading order) and [`context/code-standards.md`](context/code-standards.md).

## Quick start

```powershell
python -m venv .venv ; .venv\Scripts\Activate.ps1      # Python 3.10+ (CI uses 3.11)
pip install -e ".[dev]"                                 # tooling + common/ (numpy, pyyaml)
pip install -e ".[all]"                                 # add the geospatial + SWMM stack (Roles A/B)
pip install -e ".[all,ml]" --extra-index-url https://download.pytorch.org/whl/cpu   # plus SALib/torch/psutil (Role C)
pre-commit install
make test        # pytest + coverage          (no make on Windows? run: python -m pytest --cov)
make lint        # ruff + black --check + mypy
make validate    # checks configs and every network_v*.gpkg under data/processed
```

Work on a branch named with your role letter (`a/...`, `b/...`, `c/...`, `d/...`), use conventional
commits, keep PRs under ~400 lines, and fill in the PR template.

## Layout

| Path | Owner | Purpose |
|---|---|---|
| `context/` | D (guardian) | spec, plan, contracts, standards, decision log |
| `configs/` | per file | all thresholds and ranges; `project.yaml` holds CRS and paths |
| `src/floodtwin/common/` | D | vocabularies, seeds, hashing, time/unit/CRS helpers, paths, scenario contract, manifests, validators |
| `src/floodtwin/{geo,evidence}/` | A | terrain, network, evidence status |
| `src/floodtwin/{swmm,surface,calib,cf}/` | B | SWMM builder/runner, surface spreading, calibration, counterfactuals |
| `src/floodtwin/{uncertainty,gnn,optim}/` | C | ensembles, surrogate, optimisation (call B only via `run_scenario`) |
| `src/floodtwin/api/`, `web/` | D | API and dashboard |
| `tests/fixtures/` | D | toy network (8 nodes) used by the contract tests |
| `data/` | | contents are not committed; `data/MANIFEST.yaml` is the source of truth |

## Using `common/`

```python
from floodtwin.common import ScenarioSpec, Modification, make_rng, make_run_id, write_manifest
from floodtwin.common.paths import get_paths
from floodtwin.common.crs import assert_crs
from floodtwin.common.validate import validate_network_gpkg
```

Conventions: SI units, EPSG:32643 internally (EPSG:4326 only at the API boundary), UTC timestamps,
explicit seeds (never the global RNG), every result tagged `exp_class` A_unit / B_synthetic /
C_historical. See `context/data-and-contracts.md`.

## Run registry and API

```powershell
make registry    # index results/**/manifest.json into results/registry.sqlite (rebuildable index)
make api         # read-only API on http://localhost:8000 (docs at /docs); needs `pip install -e ".[api]"`
```

Every API response is `{exp_class, provenance, data}`. `exp_class` is `null` only for `/v1/health`
and `"mixed"` for run lists that span classes. Serve another checkout with `FLOODTWIN_ROOT`.

## Status

Gate 1 (data go/no-go) is not met, so all event results are synthetic (`B_synthetic`). Read
`context/decisions-and-progress.md` for the current state.
