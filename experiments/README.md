# Experiments index (Role C)

Every experiment has a folder `experiments/<exp_id>/` with one `config.yaml`. That config alone is enough to re-run it. Outputs go to `results/<exp_id>/` (not committed), and every step writes a `manifest.json` (seed, git commit, config hash, input hashes, software versions).

Experiment classes (P11): **A** = unit test, **B** = synthetic, **C** = historical. Only class C supports claims about predictive performance. Class C needs Gate 1 (KSNDMC 15-min rainfall) first.

| exp_id | Class | Phase | Purpose | Status |
|---|---|---|---|---|
| `c001_generator_smoke` | B_synthetic | 1 | Scenario generator: 32 Sobol samples × 2 synthetic storms on `domlur_a25_b13` `network_v2` | Specs generated; not run in SWMM yet (ensemble runner is the next step) |

## Re-run
```powershell
$env:PYTHONPATH="src"
python -m floodtwin.uncertainty.generate --config experiments/<exp_id>/config.yaml
```
