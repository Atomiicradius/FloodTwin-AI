# FloodTwin-AI task runner (Role D). Targets follow context/code-standards.md "Starter Makefile targets".
# On Windows without GNU make, run the command shown after each target by hand.
#
#   make env      create the environment            (pip install -e ".[dev]")
#   make env-all  ... plus the geo + SWMM stack      (pip install -e ".[all]")
#   make lint     ruff + black --check + mypy (common/)
#   make test     pytest with coverage
#   make registry rebuild/refresh the run registry index from results/**/manifest.json
#   make api      serve the read-only API on :8000 (docs at /docs)
#   make validate check contracts, configs and any network handoff present
#   make toy      toy-network contract checks
#   make all      lint + test + validate

PY ?= python
export PYTHONPATH := src

.PHONY: api registry env env-all data lint format test validate toy slice calibrate report web all

env:
	$(PY) -m pip install -e ".[dev]"

env-all:
	$(PY) -m pip install -e ".[all]"

data:
	@echo "data/MANIFEST.yaml is the source of truth; geo.fetch recreates raw inputs (Role A):"
	$(PY) -m floodtwin.geo.fetch --verify

lint:
	$(PY) -m ruff check src tests
	$(PY) -m black --check src tests
	$(PY) -m mypy

format:
	$(PY) -m ruff check --fix src tests
	$(PY) -m black src tests

test:
	$(PY) -m pytest --cov --cov-report=term-missing

# Validates configs/params/ranges.yaml, configs/events.yaml and every network_v*.gpkg under data/processed.
validate:
	$(PY) -m floodtwin.common.validate all

# Toy-network contract checks (<= 10 nodes, seconds). The SWMM-level toy run joins this target once
# Role B adds a toy .inp fixture and marks tests with @pytest.mark.toy.
toy:
	$(PY) -m pytest tests/common -k toy -q

registry:
	$(PY) -m floodtwin.common.registry index
	$(PY) -m floodtwin.common.registry check
	$(PY) -m floodtwin.common.registry list

api:
	$(PY) -m uvicorn --factory floodtwin.api.app:create_app --port 8000

slice:
	$(PY) -m floodtwin.swmm.verify_pipeline

calibrate:
	@echo "Class C calibration is blocked until Gate 1 passes (see context/decisions-and-progress.md)."
	@exit 1

report:
	@echo "Reports are written by their owners (reports/); Role D assembles the final report."

web:
	cd web && npm ci && npm run build

all: lint test validate
