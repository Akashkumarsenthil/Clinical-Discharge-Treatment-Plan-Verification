<#
Run the benchmark chain on a Windows GPU machine that has Docker Desktop but no local Python or Ollama.

    Model A (one plan per case)  ->  Model C (Z3 repair loop, round 0 = Model A)  ->  scoring of A and C rounds 0..N

Real data (validation split only; the 100 test cases are never touched):
    .\scripts\run_local_gpu.ps1 -MimicDir C:\mimic
Synthetic stand-in (random values, no patients; plumbing check, never report as performance):
    .\scripts\run_local_gpu.ps1 -Synthetic -MimicDir C:\clinverify_synthetic -Limit 20

MimicDir must contain mimic-iv-ext-cdm-1.1\ (the 17 MB working set). It is mounted read-only into the container.
Ollama runs in the clinverify-ollama container on 127.0.0.1:11434 only (nothing is exposed to the network).
Runs resume: rerunning the same command continues where it stopped.
#>
param(
    [Parameter(Mandatory)] [string] $MimicDir,
    [string] $Model = "qwen2.5:14b",              # the reported Model A; another model is a new run, not Model A
    [int] $Seed = 298,
    [int] $MaxRounds = 3,
    [int] $Limit = 0,
    [switch] $Synthetic
)
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo

function Invoke-Py([string[]] $PyArgs) {
    docker run --rm -v "${Repo}:/work" -v "${MimicDir}:/data/mimic:ro" -e MIMIC_DIR=/data/mimic `
        --add-host host.docker.internal:host-gateway clinverify-py python @PyArgs
    if ($LASTEXITCODE -ne 0) { throw "step failed (exit $LASTEXITCODE): python $($PyArgs -join ' ')" }
}

# ---- preflight: every check before any model call
if (-not (Test-Path (Join-Path $MimicDir "mimic-iv-ext-cdm-1.1"))) { throw "$MimicDir\mimic-iv-ext-cdm-1.1 not found" }
$IsSynth = Test-Path (Join-Path $MimicDir "SYNTHETIC")
# data_demo.py writes the real data/splits file when the SYNTHETIC marker is missing: never let the two modes mix.
if ($Synthetic -and -not $IsSynth) { throw "-Synthetic given but $MimicDir has no SYNTHETIC marker (is this real data?)" }
if (-not $Synthetic -and $IsSynth) { throw "$MimicDir is synthetic data; add -Synthetic" }
docker image inspect clinverify-py *> $null
if ($LASTEXITCODE -ne 0) { docker build -f docker/local.Dockerfile -t clinverify-py . ; if ($LASTEXITCODE) { throw "image build failed" } }
$state = docker ps -a --filter name=^clinverify-ollama$ --format "{{.State}}"
if (-not $state) {
    docker run -d --gpus all --name clinverify-ollama --restart unless-stopped -v clinverify-ollama:/root/.ollama `
        -p 127.0.0.1:11434:11434 ollama/ollama:0.40.18 | Out-Null
    Start-Sleep 5
} elseif ($state -ne "running") { docker start clinverify-ollama | Out-Null; Start-Sleep 5 }
if (-not (docker exec clinverify-ollama ollama list | Select-String -SimpleMatch $Model)) { docker exec clinverify-ollama ollama pull $Model }

$Host_ = "http://host.docker.internal:11434"
$Out = if ($Synthetic) { "results/synthetic/model_runs" } else { "results/model_runs" }
$Common = @("--seed", "$Seed", "--ollama-model", $Model, "--ollama-host", $Host_, "--out", $Out)
$Split = @()
if ($Synthetic) {
    $SplitPath = "results/synthetic/splits/ext_cdm_splits_v2.json"
    if (-not (Test-Path $SplitPath)) { Invoke-Py @("scripts/data_demo.py", "splits") }
    $Split = @("--split-file", $SplitPath)
}
if ($Limit -gt 0) { $Common += @("--limit", "$Limit") }
$Tag = ($Model -replace '[^A-Za-z0-9_.-]', '_')
$A = "$Out/model_a_${Tag}_val_seed$Seed"
$C = "$Out/model_c_${Tag}_val_seed$Seed"
$Cohort = if ($Synthetic) { "pilot" } else { "validation" }   # synthetic IDs are not the frozen split

Write-Host "`n=== 1/3 Model A ($Model) ===" -ForegroundColor Cyan
Invoke-Py (@("scripts/generate_model_a_plans.py", "--cohort", "validation") + $Common + $Split)

Write-Host "`n=== 2/3 Model C (repair loop, up to $MaxRounds rounds) ===" -ForegroundColor Cyan
Invoke-Py (@("scripts/generate_model_c_plans.py", "--initial-plans", "$A.jsonl", "--max-rounds", "$MaxRounds") + $Common + $Split)

Write-Host "`n=== 3/3 Scoring (aggregates only) ===" -ForegroundColor Cyan
$Score = @("scripts/verify_model_plans.py", "--cohort", $Cohort, "--out", $Out)
if ($Limit -gt 0 -and -not $Synthetic) { $Score[2] = "pilot" }    # a partial cohort cannot be scored as the fixed split
Invoke-Py ($Score + @("--plans", "$A.json", "--generation-metadata", "$A.metadata.json"))
foreach ($k in 0..$MaxRounds) { Invoke-Py ($Score + @("--plans", "${C}_round$k.json")) }
Write-Host "`nDone. Per-run summaries: $Out\run_*.json  (Model C round 0 must equal Model A.)" -ForegroundColor Green
