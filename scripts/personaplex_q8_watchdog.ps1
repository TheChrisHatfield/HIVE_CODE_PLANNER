# PersonaPlex q8 export watchdog (operator machine).
#
# Polls the pod until ``personaplex_q8_pod_finish.py`` wrote ``.download_complete.json``,
# then downloads ``model.q8.safetensors`` + ``config.json`` (+ manifest), verifies locally,
# and terminates the pod with ``runpodctl remove pod``.
#
# Pod-side contract (after export succeeds):
#   py -3.11 scripts/personaplex_q8_pod_finish.py --root /workspace/q8-out --pod-id <PodId>
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\personaplex_q8_watchdog.ps1 `
#     -PodId <podid> `
#     -SshTarget "<podid>-<hash>@ssh.runpod.io" `
#     -RemoteRoot "/workspace/q8-out" `
#     -LocalDir "models\personaplex\q8-export-20261122"
#
# Dry run (download + verify, no terminate):
#   ... -NoTerminate

param(
    [Parameter(Mandatory = $true)][string]$PodId,
    [Parameter(Mandatory = $true)][string]$SshTarget,
    [Parameter(Mandatory = $true)][string]$RemoteRoot,
    [Parameter(Mandatory = $true)][string]$LocalDir,
    [int]$IntervalSec = 120,
    [double]$MaxHours = 6.0,
    [switch]$NoTerminate
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$hiveDir = Join-Path $repoRoot ".hive\personaplex-q8"
$logFile = Join-Path $hiveDir "watchdog.log"
New-Item -ItemType Directory -Force -Path $hiveDir | Out-Null

$deadline = (Get-Date).AddHours($MaxHours)
$wd = Join-Path $repoRoot "scripts\pod_download_watchdog.py"
$marker = "$RemoteRoot/.download_complete.json"

function Write-Log([string]$msg) {
    $line = "{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $msg
    Add-Content -Path $logFile -Value $line
    Write-Host $line
}

function Notify([string]$title, [string]$text) {
    Write-Log "NOTIFY: $title - $text"
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $n = New-Object System.Windows.Forms.NotifyIcon
        $n.Icon = [System.Drawing.SystemIcons]::Information
        $n.Visible = $true
        $n.ShowBalloonTip(8000, $title, $text, [System.Windows.Forms.ToolTipIcon]::Info)
        Start-Sleep -Seconds 9
        $n.Dispose()
    } catch {
        Write-Log "balloon tip unavailable: $($_.Exception.Message)"
    }
}

Write-Log "personaplex q8 watchdog start pod=$PodId ssh=$SshTarget remote=$RemoteRoot interval=${IntervalSec}s maxHours=$MaxHours"

while ($true) {
    if ((Get-Date) -gt $deadline) {
        Notify "PP q8 watchdog timeout" "No completion marker on pod $PodId after $MaxHours h. Pod NOT terminated."
        exit 3
    }
    & py -3.11 $wd check --ssh-target $SshTarget --marker $marker 2>&1 | ForEach-Object { Write-Log $_ }
    $code = $LASTEXITCODE
    if ($code -eq 0) { break }
    if ($code -eq 3) {
        Notify "PP q8 marker error" "SSH or marker JSON error on pod $PodId. Inspect before retry."
        exit 3
    }
    Start-Sleep -Seconds $IntervalSec
}

Write-Log "export marked complete; fetching and verifying..."
$fv = Join-Path $repoRoot "scripts\personaplex_q8_fetch_verify.ps1"
& powershell -ExecutionPolicy Bypass -File $fv -SshTarget $SshTarget -RemoteRoot $RemoteRoot -LocalDir $LocalDir
if ($LASTEXITCODE -ne 0) {
    Notify "PP q8 NOT verified" "Download/verify failed for pod $PodId. Pod left running."
    exit 5
}

if ($NoTerminate) {
    Write-Log "verified; -NoTerminate set — pod $PodId left running"
    Notify "PP q8 verified" "Artifacts downloaded. Terminate pod $PodId manually."
    exit 0
}

$rp = Get-Command runpodctl -ErrorAction SilentlyContinue
if (-not $rp) {
    Write-Log "runpodctl not found; verified but pod $PodId NOT terminated"
    Notify "PP q8 verified" "Install runpodctl to auto-terminate pod $PodId."
    exit 6
}

Write-Log "terminating pod $PodId..."
& runpodctl remove pod $PodId
if ($LASTEXITCODE -ne 0) {
    Notify "PP q8 terminate failed" "Artifacts verified but runpodctl remove failed for $PodId."
    exit 7
}

Set-Content -Path (Join-Path $hiveDir "last-success.txt") -Value ("pod=$PodId terminated at " + (Get-Date -Format o) + " local=$LocalDir")
Notify "PP q8 done" "Verified download complete. Pod $PodId terminated."
exit 0