# R49 fetch + verify. No RunPod key needed; reads the pod's public proxy (port 8998).
#
# Contract the pod must satisfy (written by the pod-side run script):
#   /workspace/out/STATUS                 -> "DONE <runId>" (single line)
#   /workspace/out/<runId>/MANIFEST.sha256 -> lines: "<sha256>  <size_bytes>  <relative/path>"
#   every file listed in the manifest is served at /<runId>/<relative/path>
#
# Output: VERIFIED only when STATUS names the run, the manifest lists >= 1 file,
# every listed file downloads, and size + SHA-256 match exactly.
# Any mismatch -> exit 1, nothing is marked verified, and the pod must NOT be terminated.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\r49-fetch-verify.ps1 -PodId <your-pod-id>

param(
    [Parameter(Mandatory = $true)][string]$PodId,
    [string]$ExpectRunId = ""
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$base = "https://$PodId-8998.proxy.runpod.net"

function Fail([string]$msg) {
    Write-Host "NOT VERIFIED: $msg" -ForegroundColor Red
    Write-Host "DO NOT TERMINATE the pod."
    exit 1
}

# 1) Status must name a finished run
$status = (Invoke-RestMethod -Uri "$base/STATUS" -TimeoutSec 30).ToString().Trim()
if ($status -notmatch '^DONE\s+(\S+)$') { Fail "status is '$status', not 'DONE <runId>'" }
$runId = $Matches[1]
if ($runId -match '[\\/]|\.\.') { Fail "run id '$runId' has path characters" }
if ($ExpectRunId -and $runId -ne $ExpectRunId) { Fail "status run '$runId' != expected '$ExpectRunId' (stale DONE?)" }

# 2) Manifest
$manifestText = (Invoke-RestMethod -Uri "$base/$runId/MANIFEST.sha256" -TimeoutSec 30).ToString()
$lines = @($manifestText -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" })
if ($lines.Count -lt 1) { Fail "manifest is empty" }

$outDir = Join-Path $repoRoot ".hive\voice-bot\r49-results\$runId"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$verified = 0
foreach ($line in $lines) {
    $parts = $line -split '\s+', 3
    if ($parts.Count -ne 3) { Fail "bad manifest line: $line" }
    $wantSha = $parts[0].ToLower(); $wantSize = [int64]$parts[1]; $rel = $parts[2]
    if ($rel -match '\.\.|^[\\/]') { Fail "unsafe path in manifest: $rel" }

    $local = Join-Path $outDir ($rel -replace '/', '\')
    New-Item -ItemType Directory -Force -Path (Split-Path $local) | Out-Null
    try {
        Invoke-WebRequest -Uri "$base/$runId/$rel" -OutFile $local -UseBasicParsing -TimeoutSec 600
    } catch {
        Fail "download failed for ${rel}: $($_.Exception.Message)"
    }

    $size = (Get-Item $local).Length
    if ($size -ne $wantSize) { Fail "size mismatch for ${rel}: got $size want $wantSize" }
    $gotSha = (Get-FileHash -Algorithm SHA256 -Path $local).Hash.ToLower()
    if ($gotSha -ne $wantSha) { Fail "sha256 mismatch for ${rel}" }
    $verified++
    Write-Host "ok  $rel  $size bytes"
}

# 3) The run must have produced evidence, not just an empty folder
$manifestRels = @($lines | ForEach-Object { ($_ -split '\s+', 3)[2] })
if ($manifestRels -notcontains "run.log") { Fail "manifest has no run.log (run did not write its log)" }
$wavOk = $false
foreach ($line in $lines) {
    $p = $line -split '\s+', 3
    if ($p[2] -like '*.wav' -and [int64]$p[1] -gt 0) { $wavOk = $true }
}
if (-not $wavOk) { Fail "manifest has no non-empty .wav output" }

$receipt = Join-Path $outDir "VERIFIED.txt"
Set-Content -Path $receipt -Value ("VERIFIED run=$runId files=$verified at " + (Get-Date -Format o))
Write-Host "VERIFIED: run $runId, $verified files match. Safe to terminate pod $PodId after your check." -ForegroundColor Green
exit 0
