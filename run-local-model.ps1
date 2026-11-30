param(
    [ValidateSet("pilot", "formal")]
    [string]$Suite = "pilot",
    [ValidateRange(1024, 65535)]
    [int]$Port = 18124,
    [ValidatePattern("^Vulkan[0-9]+$")]
    [string]$Device = "Vulkan0",
    [string]$OutputDirectory
)

$ErrorActionPreference = "Stop"
$modelId = "qwen2.5-coder-7b-instruct-q4-k-m"
$localUrl = "http://127.0.0.1:$Port"
$serverPath = Join-Path $PSScriptRoot ".tools/local-model/llama-b12359/llama-server.exe"
$modelPath = ".tools/local-model/qwen2.5-coder-7b-instruct-q4_k_m.gguf"
$out = "runs/$Suite-qwen25-coder-7b-v8"
if ($OutputDirectory) {
    $out = $OutputDirectory
}
$previousEndpoint = $env:REPAIR_API_BASE
$previousKey = $env:REPAIR_API_KEY
$server = $null

Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath $serverPath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $modelPath -PathType Leaf)) {
        throw "Install the pinned llama.cpp executable and GGUF weights described in README.md."
    }
    New-Item -ItemType Directory -Path $out -Force | Out-Null
    $settings = [ordered]@{
        server = "llama.cpp b12359 (b1b770d90), Windows x64 Vulkan"
        revision = "13fb94bfda8c8cf22497dc57b78f391a9acb426a"
        weights_sha256 = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
        device = $Device
        temperature = 0
        generation_seed = 1724
        context_tokens = 8192
        cache_prompt = $false
    }
    $settingsPath = Join-Path $out "local-model.json"
    $settingsJson = ($settings | ConvertTo-Json).Trim()
    if (Test-Path -LiteralPath $settingsPath) {
        if ((Get-Content -LiteralPath $settingsPath -Raw).Trim() -cne $settingsJson) {
            throw "The run folder already records different local model settings."
        }
    } else {
        Set-Content -LiteralPath $settingsPath -Value $settingsJson -Encoding utf8
    }

    $serverArgs = @(
        "--model", $modelPath, "--alias", $modelId, "--host", "127.0.0.1", "--port", "$Port",
        "--device", $Device, "--gpu-layers", "all", "--ctx-size", "8192", "--parallel", "1",
        "--temp", "0", "--seed", "1724", "--no-cache-prompt", "--cache-ram", "0",
        "--no-ui", "--cors-origins", "localhost"
    )
    $server = Start-Process -FilePath $serverPath -ArgumentList $serverArgs -WorkingDirectory $PSScriptRoot `
        -RedirectStandardOutput (Join-Path $out "model-server.stdout.log") `
        -RedirectStandardError (Join-Path $out "model-server.stderr.log") -WindowStyle Hidden -PassThru
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($server.HasExited) {
            throw "llama.cpp stopped during startup. See $out/model-server.stderr.log."
        }
        try {
            $health = Invoke-RestMethod "$localUrl/health" -TimeoutSec 2 -ErrorAction Stop
        } catch {
            Start-Sleep -Seconds 1
            continue
        }
        if ($health.status -eq "ok") {
            $ready = $true
            break
        }
    }
    if (-not $ready -or $server.HasExited) {
        throw "The model endpoint did not start. See $out/model-server.stderr.log."
    }
    $catalog = Invoke-RestMethod "$localUrl/v1/models" -TimeoutSec 3
    if ($catalog.data.id -cnotcontains $modelId) {
        throw "The local endpoint does not serve the expected model ID $modelId."
    }
    $env:REPAIR_API_BASE = "$localUrl/v1"
    $env:REPAIR_API_KEY = $null
    Write-Output "Model $modelId ready at $env:REPAIR_API_BASE"
    python -m repairlab run --suite $Suite --audit "results/$Suite-audit.json" --out $out --model $modelId
    if ($LASTEXITCODE -ne 0) {
        throw "The $Suite run stopped with exit code $LASTEXITCODE. Completed trials were saved in $out."
    }
} finally {
    if ($null -ne $server -and -not $server.HasExited) {
        Stop-Process -InputObject $server -ErrorAction SilentlyContinue
    }
    $env:REPAIR_API_BASE = $previousEndpoint
    $env:REPAIR_API_KEY = $previousKey
    Pop-Location
}
