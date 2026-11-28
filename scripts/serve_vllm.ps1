<#
Serve one local Hugging Face checkpoint with vLLM on 127.0.0.1:8000 (never exposed to the network), optionally with
LoRA adapters, for the four-way comparison. Replaces any running clinverify-vllm container and waits until ready.

    .\scripts\serve_vllm.ps1 -Model granite-4.2-8b
    .\scripts\serve_vllm.ps1 -Model granite-4.2-8b -Adapters @{ "granite-4.2-8b-ft" = "C:\clinverify_training\granite-ft\adapter" }

Model folders live in C:\hf_models\<name>. Settings fit a 24 GB RTX 4090 with an 8-9B model in bf16:
10,240-token context (Model A record budget 8,192 + Model C repair turns), up to 8 concurrent requests,
prefix caching off (determinism).
The image is pinned by digest (vLLM 0.34.0, transformers 5.22.2, torch 2.14.0+cu130).
#>
param(
    [Parameter(Mandatory)] [string] $Model,
    [hashtable] $Adapters = @{},
    [string] $ModelsDir = "C:\hf_models",
    [int] $MaxModelLen = 10240,
    [string[]] $Extra = @()
)
$ErrorActionPreference = "Stop"
$Image = "vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1"
if (-not (Test-Path (Join-Path $ModelsDir $Model))) { throw "$ModelsDir\$Model not found" }
docker exec clinverify-ollama ollama stop qwen2.5:32b 2>$null | Out-Null       # free GPU memory if Ollama holds a model
docker rm -f clinverify-vllm 2>$null | Out-Null

$mounts = @("-v", "${ModelsDir}:/models:ro")
$lora = @()
$i = 0
foreach ($name in $Adapters.Keys) {
    # ${i}, not $i: "$i:ro" would parse as the scoped variable $i:ro and mount the adapter at the wrong path.
    $mounts += @("-v", "$($Adapters[$name]):/adapters/a${i}:ro")
    $lora += "$name=/adapters/a${i}"
    $i++
}
$args_ = @("--model", "/models/$Model", "--served-model-name", $Model, "--dtype", "bfloat16",
           "--max-model-len", "$MaxModelLen", "--gpu-memory-utilization", "0.95", "--max-num-seqs", "8",
           "--seed", "298", "--enable-lora", "--max-lora-rank", "16",
           # Prefix caching made repeated temperature-0 calls differ (Ministral: 5 vs 1 post-op days on the same
           # prompt). Off for reproducible runs; verified 5/5 identical outputs without it.
           "--no-enable-prefix-caching") + $Extra
if ($lora) { $args_ += @("--lora-modules") + $lora }

docker run -d --name clinverify-vllm --gpus all --ipc=host -p 127.0.0.1:8000:8000 @mounts $Image @args_ | Out-Null
foreach ($s in 1..90) {
    Start-Sleep 10
    try { $m = Invoke-RestMethod http://127.0.0.1:8000/v1/models -TimeoutSec 3; Write-Host "ready after $($s*10)s: $($m.data.id -join ', ')"; exit 0 } catch {}
    if (-not (docker ps -q --filter name=clinverify-vllm)) { break }
}
docker logs clinverify-vllm 2>&1 | Select-String -Pattern "Error|error" | Select-Object -Last 6
throw "vLLM did not start for $Model"
