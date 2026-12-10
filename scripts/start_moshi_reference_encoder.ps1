# Start the RAG reference encoder (server_conditioner) on loopback :8011.
# GPU: cuda:1 so cuda:0 stays free for the speech child (PersonaPlex or q8).
# PYTHONPATH: personaplex_src when config speech_child is personaplex (PP0.3 / PP19);
# otherwise moshi-rag source + q8 stubs. Weight files stay the Moshi-RAG ARC checkpoint.

$ErrorActionPreference = "Stop"
function Test-LoopbackHttp([string]$Uri) {
    try {
        Invoke-WebRequest -Uri $Uri -UseBasicParsing -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return [bool]$_.Exception.Response
    }
}
function Wait-ChildHttp([System.Diagnostics.Process]$Proc, [string]$Uri, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if ($Proc.HasExited) {
            Write-Error "Reference encoder exited before ready (code $($Proc.ExitCode)). See $Log.err"
            exit 1
        }
        if (Test-LoopbackHttp $Uri) { return }
        Start-Sleep -Milliseconds 500
    }
    Write-Error "Reference encoder PID $($Proc.Id) did not answer $Uri within ${Seconds}s. See $Log.err"
    exit 1
}
$Root = "D:\DRIVE_DOWNLOADS"
$Stubs = Join-Path $Root "moshi-q8-spike\stubs"
$RagSrc = Join-Path $Root "moshi-rag-src\moshi"
$Bf16 = Join-Path $Root "MOSHI_RAG_WEIGHTS\moshika-rag-pytorch-bf16"
$Config = Join-Path $Bf16 "config.json"
$Weights = Join-Path $Bf16 "model.safetensors"
$LogDir = Join-Path $Root "HIVE_CODE_PLANNER\.hive\voice-bot"
$Log = Join-Path $LogDir "reference_encoder_8011.log"
$PidFile = Join-Path $LogDir "reference_encoder_8011.pid"
$CfgPath = Join-Path $LogDir "config.json"
$Py = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
$PyPath = "$Stubs;$RagSrc"
if (Test-Path $CfgPath) {
    $cfg = Get-Content -LiteralPath $CfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ([string]$cfg.speech_child -eq "personaplex") {
        $src = [string]$cfg.personaplex_src
        if ($src -and (Test-Path -LiteralPath $src)) {
            if (Test-Path -LiteralPath $Stubs) { $PyPath = "$Stubs;$src" } else { $PyPath = $src }
        }
    }
}

foreach ($p in @($Config, $Weights, $Py)) {
    if (-not (Test-Path $p)) { throw "Missing prerequisite: $p" }
}
foreach ($entry in ($PyPath -split ";")) {
    if ($entry -and -not (Test-Path -LiteralPath $entry)) { throw "Missing PYTHONPATH entry: $entry" }
}

$existing = Get-NetTCPConnection -LocalPort 8011 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    if (Test-LoopbackHttp "http://127.0.0.1:8011/") {
        Write-Host "Reference encoder already answering on 8011 (PID $($existing.OwningProcess)). Not replacing it. If PYTHONPATH is still moshi-rag-src, stop that PID then rerun this script."
        exit 0
    }
    Write-Error "Port 8011 is in use but http://127.0.0.1:8011/ did not answer. Not starting a second encoder."
    exit 1
}

$env:PYTHONPATH = $PyPath
$env:HF_HUB_ENABLE_HF_TRANSFER = "0"
$env:CUDA_DEVICE_ORDER = "PCI_BUS_ID"
Remove-Item Env:CUDA_VISIBLE_DEVICES -ErrorAction SilentlyContinue

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
# Start-Process -RedirectStandardOutput fails if the file already exists (Windows PowerShell 5.1).
foreach ($f in @($Log, ($Log + ".err"))) {
    if (Test-Path $f) { Remove-Item -LiteralPath $f -Force }
}
$encArgs = @(
    "-m", "moshi.server_conditioner",
    "--config", $Config,
    "--moshi-weight", $Weights,
    "--conditioner", "reference_with_time",
    "--cuda-device", "1",
    "--host", "127.0.0.1",
    "--port", "8011",
    "--log-level", "INFO"
)

$p = Start-Process -FilePath $Py -ArgumentList $encArgs -WorkingDirectory $LogDir `
    -RedirectStandardOutput $Log -RedirectStandardError ($Log + ".err") -PassThru -WindowStyle Hidden
Wait-ChildHttp $p "http://127.0.0.1:8011/" 180
$p.Id | Set-Content $PidFile
Write-Host "Started reference encoder PID $($p.Id); ready on 8011; log $Log"