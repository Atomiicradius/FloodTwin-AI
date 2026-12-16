## What / why

<!-- One or two sentences. Link the issue. Branch name should carry the role letter, e.g. `b/swmm-builder`. -->

## How tested

<!-- Commands run, tests added. -->

## Experiment class affected

- [ ] A (unit)  - [ ] B (synthetic)  - [ ] C (historical)  - [ ] none (docs / tooling)

## Assumptions introduced

<!-- New parameters need a range, a provenance tag and a source note (hard rule 7). -->

## Checklist (context/code-standards.md)

- [ ] Tests added/updated; CI green
- [ ] Units and CRS documented in docstrings
- [ ] No hardcoded paths or magic numbers (moved to config)
- [ ] Any new parameter has range + provenance + source note
- [ ] Experiment class (A/B/C) stated for new results
- [ ] No claim stronger than the evidence (checked against the principles in context/AGENTS.md)
- [ ] Contract/schema changes reflected in `context/data-and-contracts.md`
- [ ] Limitations or assumptions added to the relevant report
- [ ] No data files, rasters or `.pyc` committed (`data/MANIFEST.yaml` is the source of truth)
- [ ] I only edited my own role's directories, or I tagged the owner below

**Cross-role review** (`context/data-and-contracts.md`, `configs/params/ranges.yaml`, `configs/events.yaml`, `configs/evidence.yaml`): owner + one consumer must approve. Tag them here:
