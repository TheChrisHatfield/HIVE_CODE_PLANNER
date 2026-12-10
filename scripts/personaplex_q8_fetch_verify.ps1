# PersonaPlex q8: download q8 artifacts from a RunPod pod and verify locally.
# Requires: SSH proxy target, runpodctl on PATH only if the caller will terminate the pod.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\personaplex_q8_fetch_verify.ps1 `
#     -SshTarget "<podid>-<hash>@ssh.runpod.io" `
#     -RemoteRoot "/workspace/q8-out" `
#     -LocalDir "models\personaplex\q8-run-20261122"

param(
    [Parameter(Mandatory = $true)][string]$SshTarget,
    [Parameter(Mandatory = $true)][string]$RemoteRoot,
    [Parameter(Mandatory = $true)][string]$LocalDir
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$local = Join-Path $repoRoot $LocalDir
New-Item -ItemType Directory -Force -Path $local | Out-Null

$wd = Join-Path $repoRoot "scripts\pod_download_watchdog.py"
$marker = "$RemoteRoot/.download_complete.json"

Write-Host "Checking export marker on pod..."
& py -3.11 $wd check --ssh-target $SshTarget --marker $marker
if ($LASTEXITCODE -ne 0) {
    Write-Host "Export not ready or marker invalid (exit $LASTEXITCODE). DO NOT terminate the pod." -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "Downloading manifest + artifacts..."
& py -3.11 $wd fetch --ssh-target $SshTarget --remote-root $RemoteRoot --local-dir $local
if ($LASTEXITCODE -ne 0) {
    Write-Host "Download failed. DO NOT terminate the pod." -ForegroundColor Red
    exit $LASTEXITCODE
}

$manifest = Join-Path $local "manifest.json"
& py -3.11 $wd verify-local --root $local --manifest $manifest
if ($LASTEXITCODE -ne 0) {
    Write-Host "Local verification failed. DO NOT terminate the pod." -ForegroundColor Red
    exit $LASTEXITCODE
}

$receipt = Join-Path $local "VERIFIED.txt"
Set-Content -Path $receipt -Value ("VERIFIED at " + (Get-Date -Format o) + " ssh=$SshTarget remote=$RemoteRoot")
Write-Host "VERIFIED: q8 artifacts under $local" -ForegroundColor Green
exit 0