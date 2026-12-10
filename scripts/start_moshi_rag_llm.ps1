# Start the Moshi-RAG chat LLM on loopback :8002 (R41 Profile A: llama.cpp CPU or GPU 1).
# Operator-run. Hive never starts this process. Spec: docs/specs/Voice_Bot/spec.md R41.
#
# Required env (set once per user, not in git):
#   LLAMA_SERVER_EXE   full path to llama-server.exe (native Windows build)
#   LLAMA_GGUF_PATH    full path to the Qwen2.5-1.5B-Instruct GGUF (Q4_0 or Q4_K_M)
# Optional:
#   LLM_MODEL_NAME     model id; must equal --alias (default Qwen/Qwen2.5-1.5B-Instruct)
#   LLAMA_THREADS      --threads (default: physical cores minus 2, capped at 32)
#   LLAMA_THREADS_BATCH --threads-batch (default: physical cores, capped at 32)
#   LLAMA_NGL          GPU layers (default 0 = CPU). >0 pins the child to CUDA_VISIBLE_DEVICES=1
#                      (encoder card). Never pin 0 (speech LM). Abort/operator-check encoder OOM.
#
# Profile B (remote /v1, e.g. RunPod vLLM): write the URL to $RemoteFile and skip this script.
# GPU 0 = speech child (PersonaPlex or q8). GPU 1 = encoder (+ llama.cpp when LLAMA_NGL > 0).
# Never pin llama.cpp to 0.

$ErrorActionPreference = "Stop"
# Ready = HTTP that is not 503 Loading model. 401 (api-key) counts. Process-exists does not.
function Get-LoopbackHttpCode([string]$Uri) {
    try {
        Invoke-WebRequest -Uri $Uri -UseBasicParsing -TimeoutSec 2 | Out-Null
        return 200
    } catch {
        $resp = $_.Exception.Response
        if (-not $resp) { return 0 }
        try { return [int]$resp.StatusCode } catch { return 1 }
    }
}
function Test-LoopbackHttp([string]$Uri) {
    $code = Get-LoopbackHttpCode $Uri
    if ($code -eq 0) { return $false }
    if ($code -eq 503) { return $false }
    return $true
}
function Wait-ChildHttp([System.Diagnostics.Process]$Proc, [string]$Uri, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if ($Proc.HasExited) {
            Write-Error "llama-server exited before ready (code $($Proc.ExitCode)). See $Log.err"
            exit 1
        }
        if (Test-LoopbackHttp $Uri) { return }
        Start-Sleep -Milliseconds 500
    }
    Write-Error "llama-server PID $($Proc.Id) did not answer $Uri within ${Seconds}s. See $Log.err"
    exit 1
}
$RepoRoot = Split-Path $PSScriptRoot -Parent
$LogDir = Join-Path $RepoRoot ".hive\voice-bot"
$Log = Join-Path $LogDir "rag_llm_8002.log"
$PidFile = Join-Path $LogDir "rag_llm_8002.pid"
$RemoteFile = Join-Path $LogDir "moshi_rag_llm_remote.txt"

$ModelsUri = "http://127.0.0.1:8002/v1/models"
$EncoderUri = "http://127.0.0.1:8011/"
$encoderWasUp = Test-LoopbackHttp $EncoderUri
# HTTP first: Get-NetTCPConnection often needs elevation and can miss a listener.
if (Test-LoopbackHttp $ModelsUri) {
    Write-Host "RAG LLM already answering on 8002"
    exit 0
}
$existing = Get-NetTCPConnection -LocalPort 8002 -State Listen -ErrorAction SilentlyContinue
$loading = ((Get-LoopbackHttpCode $ModelsUri) -eq 503)
if ($existing -or $loading) {
    # CUDA llama-server binds and 503s "Loading model" for a minute; wait, do not spawn a second.
    $deadline = (Get-Date).AddSeconds(180)
    while ((Get-Date) -lt $deadline) {
        if (Test-LoopbackHttp $ModelsUri) {
            Write-Host "RAG LLM finished loading on 8002"
            exit 0
        }
        Start-Sleep -Milliseconds 500
    }
    Write-Error "Port 8002 is in use or still 503 Loading model. Not starting a second llama.cpp."
    exit 1
}

if (Test-Path $RemoteFile) {
    $url = (Get-Content $RemoteFile -Raw).Trim()
    if ($url) {
        Write-Host "Remote LLM configured in $RemoteFile : $url"
        Write-Host "No local process started; set moshi_rag_env LLM_BASE_URL to that URL (+ /v1 if missing)."
        exit 0
    }
}

$Server = $env:LLAMA_SERVER_EXE
$Gguf = $env:LLAMA_GGUF_PATH
if (-not $Server -or -not (Test-Path $Server)) {
    Write-Error "LLAMA_SERVER_EXE is not set or not found. Point it at llama-server.exe (R41 Profile A)."
    exit 1
}
if (-not $Gguf -or -not (Test-Path $Gguf)) {
    Write-Error "LLAMA_GGUF_PATH is not set or not found. Point it at the Qwen2.5-1.5B-Instruct GGUF (R41)."
    exit 1
}

$Alias = $env:LLM_MODEL_NAME
if (-not $Alias) {
    $ConfigPath = Join-Path $LogDir "config.json"
    if (Test-Path $ConfigPath) {
        try {
            $cfg = Get-Content $ConfigPath -Raw | ConvertFrom-Json
            $fromCfg = $cfg.moshi_rag_env.LLM_MODEL_NAME
            if ($fromCfg) { $Alias = [string]$fromCfg }
        } catch {
            # Broken config.json: keep the Profile A default below.
        }
    }
}
if (-not $Alias) { $Alias = "Qwen/Qwen2.5-1.5B-Instruct" }

# Physical cores (not logical) for the thread split.
$cores = (Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum
if (-not $cores -or $cores -lt 1) { $cores = 4 }
function Get-PositiveInt([string]$Raw, [int]$Fallback) {
    if (-not $Raw) { return $Fallback }
    $n = [int]$Raw
    if ($n -lt 1) { return 1 }
    return $n
}
# Uncached retrieval-sized prefill on dense 1.5B prefers ~32 threads on a 36-core host.
# Identical-prompt "warm" POSTs look fast at 8 threads because cache_n covers the whole block;
# Moshi's next turn has a new tail, so score cold / mixed-tail prompt_ms, not that warm wall.
$Threads = Get-PositiveInt $env:LLAMA_THREADS ([Math]::Max(1, [Math]::Min($cores - 2, 32)))
$ThreadsBatch = Get-PositiveInt $env:LLAMA_THREADS_BATCH ([Math]::Max(1, [Math]::Min($cores, 32)))
$Ngl = 0
if ($env:LLAMA_NGL) {
    $Ngl = [int]$env:LLAMA_NGL
    if ($Ngl -lt 0) { $Ngl = 0 }
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
# Start-Process -RedirectStandardOutput fails if the file already exists (Windows PowerShell 5.1).
foreach ($f in @($Log, ($Log + ".err"))) {
    if (Test-Path $f) { Remove-Item -LiteralPath $f -Force }
}
$argList = @(
    "-m", $Gguf,
    "--host", "127.0.0.1", "--port", "8002",
    "--api-key", "dummy",
    "--alias", $Alias,
    "-ngl", "$Ngl",
    "--parallel", "1",
    "--cache-ram", "0",
    "--fit", "off",
    "--ctx-size", "4096",
    "--threads", "$Threads",
    "--threads-batch", "$ThreadsBatch"
)
# Flag names are from the R41 checklist. Confirm with `llama-server -h` on the installed build before first use.
# GPU 1 only when -ngl > 0. Inherited CUDA_VISIBLE_DEVICES=0 would steal Moshi's card.
$cudaSaved = [Environment]::GetEnvironmentVariable("CUDA_VISIBLE_DEVICES", "Process")
if ($Ngl -gt 0) {
    [Environment]::SetEnvironmentVariable("CUDA_VISIBLE_DEVICES", "1", "Process")
} else {
    [Environment]::SetEnvironmentVariable("CUDA_VISIBLE_DEVICES", $null, "Process")
}
try {
    $p = Start-Process -FilePath $Server -ArgumentList $argList -WorkingDirectory $LogDir `
        -RedirectStandardOutput $Log -RedirectStandardError ($Log + ".err") -PassThru -WindowStyle Hidden
} finally {
    [Environment]::SetEnvironmentVariable("CUDA_VISIBLE_DEVICES", $cudaSaved, "Process")
}
if (-not $p) {
    Write-Error "llama-server did not start. See $Log and $Log.err"
    exit 1
}
$readyWait = if ($Ngl -gt 0) { 180 } else { 90 }
Wait-ChildHttp $p $ModelsUri $readyWait
if ($p.HasExited) {
    Write-Error "llama-server PID $($p.Id) exited after the ready probe (code $($p.ExitCode)). See $Log.err"
    exit 1
}
if ($Ngl -gt 0 -and $encoderWasUp -and -not (Test-LoopbackHttp $EncoderUri)) {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    Write-Error "Encoder $EncoderUri dropped after GPU llama.cpp start (likely OOM). Aborted LL-T007. See $Log.err"
    exit 1
}
$p.Id | Set-Content $PidFile
Write-Host "Started llama-server PID $($p.Id) alias $Alias ngl $Ngl threads $Threads/$ThreadsBatch; ready on 8002; log $Log"
