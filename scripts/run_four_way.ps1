<#
Four-way comparison in one command: for each ~8B model, base / +RAG / +FT / +RAG+FT on the validation split.

    prep (records, facts, guideline passages)  ->  per model: train adapter if missing, serve on vLLM, 4 variants
    ->  score  ->  (optional) judge with -JudgeModel, then score again

Real data (after the FT targets are signed off and the training bundle is prepared):
    .\scripts\run_four_way.ps1 -MimicDir C:\mimic -Bundle C:\clinverify_training\plan-bundle-v1
Without -Bundle the +FT variants are skipped (base and +RAG still run).
Synthetic plumbing check (random data; never report as performance):
    .\scripts\run_four_way.ps1 -Synthetic -MimicDir C:\clinverify_synthetic -Limit 10 `
        -Bundle C:\clinverify_training\smoke-bundle -TrainSteps 5

Everything is resumable: rerun the same command to continue. GPU phases never overlap (Ollama embeds and judges,
vLLM generates, training runs alone). Servers listen on 127.0.0.1 only.
#>
param(
    [string] $MimicDir = "",
    [switch] $Structured,                                  # labs-only ablation records (run_structured_only.py build)
    [string] $StructuredDir = "C:\clinverify_work",
    [string[]] $Models = @("Qwen3.5-9B", "Llama-3.1-8B-Instruct", "granite-4.2-8b", "Ministral-3-8B-Instruct-2512-BF16"),
    [string] $Bundle = "",
    [int] $TrainSteps = -1,
    [int] $Limit = 0,
    [string] $JudgeModel = "",
    [string] $WorkDir = "",
    [string] $AdapterRoot = "C:\clinverify_training",
    [string] $ModelsDir = "C:\hf_models",
    [switch] $Synthetic
)
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
# Keep Windows awake while this script runs (ES_CONTINUOUS | ES_SYSTEM_REQUIRED); no admin rights needed. A long
# unattended run otherwise stops when the PC sleeps. Released automatically when the script's process ends.
Add-Type -Namespace Win32 -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
[Win32.Power]::SetThreadExecutionState([uint32]"0x80000003") | Out-Null   # + ES_DISPLAY_REQUIRED: no Modern Standby
Set-Location $Repo
$Tag = if ($Synthetic) { "fourway-synth" } elseif ($Structured) { "fourway-structured" } else { "fourway" }
if ($Limit -gt 0) { $Tag += "-limit$Limit" }                          # smoke runs never share files with full runs
if (-not $WorkDir) { $WorkDir = "C:\clinverify_work\$Tag" }          # real and synthetic caches never share a folder

# ---- preflight: all checks before any GPU work
if ($Structured) {
    if ($Synthetic -or $Bundle) { throw "-Structured runs base and +RAG only (no -Synthetic, no -Bundle)" }
    if (-not (Test-Path (Join-Path $StructuredDir "structured_inputs.json"))) { throw "run scripts/run_structured_only.py build first" }
    $MimicDir = $StructuredDir                                       # mounted read-only; not read by four_way.py
} else {
    if (-not $MimicDir -or -not (Test-Path (Join-Path $MimicDir "mimic-iv-ext-cdm-1.1"))) { throw "-MimicDir with mimic-iv-ext-cdm-1.1 required" }
    $IsSynth = Test-Path (Join-Path $MimicDir "SYNTHETIC")
    if ($Synthetic -ne $IsSynth) { throw "-Synthetic must match the data: SYNTHETIC marker present = $IsSynth" }
}
foreach ($m in $Models) { if (-not (Test-Path (Join-Path $ModelsDir $m))) { throw "model folder $ModelsDir\$m missing" } }
if ($Bundle -and -not (Test-Path (Join-Path $Bundle "manifest.json"))) { throw "$Bundle is not a prepared training bundle" }
foreach ($img in "clinverify-py", "clinverify-train") {
    docker image inspect $img *> $null; if ($LASTEXITCODE) { throw "docker image $img missing (docker/local.Dockerfile, docker/train.Dockerfile)" }
}
New-Item -ItemType Directory -Force $WorkDir, $AdapterRoot | Out-Null
$state = docker ps -a --filter name=^clinverify-ollama$ --format "{{.State}}"
if (-not $state) {
    docker run -d --gpus all --name clinverify-ollama --restart unless-stopped -v clinverify-ollama:/root/.ollama `
        -p 127.0.0.1:11434:11434 ollama/ollama:0.40.18 | Out-Null; Start-Sleep 5
} elseif ($state -ne "running") { docker start clinverify-ollama | Out-Null; Start-Sleep 5 }

$Split = @()
if ($Synthetic) { $Split = @("--split-file", "results/synthetic/splits/ext_cdm_splits_v2.json") }
$OutDir = if ($Synthetic) { "results/synthetic/four_way" } elseif ($Structured) { "results/model_runs/four_way_structured" } `
          else { "results/model_runs/four_way" }                    # never mixed
if ($Limit -gt 0) { $OutDir += "_limit$Limit" }
if ($Structured) { $Split = @("--structured-dir", "/data/mimic") }  # StructuredDir is mounted at /data/mimic
$Lim = @(); if ($Limit -gt 0) { $Lim = @("--limit", "$Limit") }

function Restore-Docker {
    # Docker Desktop's WSL engine died twice during long runs (2026-11-29). Restart the app when the engine is down.
    docker info *> $null
    if (-not $LASTEXITCODE) { return }
    Write-Host "Docker engine down at $(Get-Date -Format HH:mm); restarting Docker Desktop"
    Get-Process "Docker Desktop", "com.docker.backend" -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep 5
    Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    for ($i = 0; $i -lt 60; $i++) { Start-Sleep 5; docker info *> $null; if (-not $LASTEXITCODE) { break } }
    docker start clinverify-ollama *> $null; Start-Sleep 10
}
function Invoke-FourWay([string[]] $StepArgs) {
    # Every step is resumable, so a step that died with the Docker engine is simply run again.
    for ($try = 1; $try -le 4; $try++) {
        Restore-Docker
        docker run --rm -v "${Repo}:/work" -v "${MimicDir}:/data/mimic:ro" -e MIMIC_DIR=/data/mimic -v "${WorkDir}:/fw" `
            -v "${ModelsDir}:/models:ro" -v "${AdapterRoot}:/adapters:ro" --add-host host.docker.internal:host-gateway `
            clinverify-py python -u scripts/four_way.py @StepArgs --out $OutDir
        $code = $LASTEXITCODE
        if (-not $code) { return }
        docker info *> $null
        if (-not $LASTEXITCODE) { break }                  # engine fine: a real error, do not retry
        Write-Host "attempt $try lost the Docker engine; retrying"
    }
    throw "four_way.py $($StepArgs -join ' ') failed (exit $code)"
}
function Stop-OllamaModels { docker exec clinverify-ollama sh -c "ollama ps | tail -n +2 | cut -d' ' -f1 | xargs -r -n1 ollama stop" | Out-Null }

Write-Host "`n=== prep ===" -ForegroundColor Cyan
docker exec clinverify-ollama ollama pull nomic-embed-text | Out-Null
Invoke-FourWay (@("prep") + $Split + $Lim)
Stop-OllamaModels

foreach ($m in $Models) {
    $adapter = Join-Path $AdapterRoot "$Tag-$m\adapter"
    if (-not (Test-Path $adapter) -and $Bundle) {
        Write-Host "`n=== train $m ===" -ForegroundColor Cyan
        docker rm -f clinverify-vllm 2>$null | Out-Null
        $len = if ($Synthetic) { 2048 } else { 8192 }
        $train = @("python3", "scripts/train_model_a_adapter.py", "--bundle", "/bundle", "--model-dir", "/models/$m",
                   "--load-in-4bit", "--max-length", "$len", "--max-steps", "$TrainSteps", "--out", "/ct/$Tag-$m")
        if (-not $Synthetic) { $train += "--i-confirm-team-decision" }
        docker run --rm --gpus all --ipc=host -v "${Repo}:/work" -v "${ModelsDir}:/models:ro" -v "${Bundle}:/bundle:ro" `
            -v "${AdapterRoot}:/ct" clinverify-train @train 2>&1 | Select-Object -Last 2
        if (-not (Test-Path $adapter)) { throw "training $m produced no adapter" }
    }
    $hasFt = Test-Path $adapter
    Write-Host "`n=== serve $m (adapter: $hasFt) ===" -ForegroundColor Cyan
    if ($hasFt) { .\scripts\serve_vllm.ps1 -Model $m -ModelsDir $ModelsDir -Adapters @{ "$m-ft" = $adapter } }
    else { .\scripts\serve_vllm.ps1 -Model $m -ModelsDir $ModelsDir }
    $variants = if ($hasFt) { "base", "rag", "ft", "rag_ft" } else { "base", "rag" }
    foreach ($v in $variants) {
        $extra = if ($v -in "ft", "rag_ft") { @("--adapter-dir", "/adapters/$Tag-$m/adapter") } else { @() }
        Invoke-FourWay (@("generate", "--model", $m, "--variant", $v) + $extra)
    }
    docker rm -f clinverify-vllm | Out-Null
}

if ($JudgeModel) {
    Write-Host "`n=== score (before judging: accuracy and Z3 metrics are ready now) ===" -ForegroundColor Cyan
    Invoke-FourWay (@("score", "--models") + $Models)
    Write-Host "`n=== judge ($JudgeModel) ===" -ForegroundColor Cyan
    docker exec clinverify-ollama ollama pull $JudgeModel | Out-Null
    Invoke-FourWay (@("judge", "--judge-model", $JudgeModel, "--models") + $Models + $Lim)
    Stop-OllamaModels
}
Write-Host "`n=== score ===" -ForegroundColor Cyan
Invoke-FourWay (@("score", "--models") + $Models)
Write-Host "`nTable: $OutDir\summary.md" -ForegroundColor Green
