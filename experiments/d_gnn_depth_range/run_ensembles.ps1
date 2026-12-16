# Generate every SWMM ensemble for this experiment (resumable; re-running reuses finished runs).
# Usage (repo root): powershell -File experiments/d_gnn_depth_range/run_ensembles.ps1 -Python <python.exe> -Results <dir>
param([string]$Python, [string]$Results = "D:\FloodTwin-gnn-results", [int]$Workers = 18)
$env:PYTHONPATH = "src"
foreach ($n in "d006_ho230","d003_ho130eq","d004_ho130orig","d002_ho110","d005_ho150","d007_curve","d001_train") {
  & $Python -m floodtwin.uncertainty.experiment --config "experiments/d_gnn_depth_range/$n.yaml" --results-dir $Results --workers $Workers
  if ($LASTEXITCODE -ne 0) { Write-Error "$n failed"; exit 1 }
}
