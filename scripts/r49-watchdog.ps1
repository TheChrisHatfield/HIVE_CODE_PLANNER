# R49 watchdog: no RunPod API key needed.
# Polls the pod's public proxy address for a STATUS file served from /workspace/out.
# When the pod reports DONE, it writes a signal file and shows a notification.
# It does NOT terminate the pod. The operator downloads and verifies outputs first,
# then terminates the pod.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\r49-watchdog.ps1 -PodId <your-pod-id>
#   powershell -File scripts\r49-watchdog.ps1 -PodId <your-pod-id> -IntervalSec 60 -MaxHours 3
#
# Pod side contract (set up in the pod, not here):
#   /workspace/out/STATUS contains one of: waiting-for-wav | running | DONE | error
#   served by a static file server on port 8998 (http.server --directory /workspace/out)

param(
    [Parameter(Mandatory = $true)][string]$PodId,
    [Parameter(Mandatory = $true)][string]$ExpectRunId,
    [int]$IntervalSec = 60,
    [double]$MaxHours = 3.0
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$voiceDir = Join-Path $repoRoot ".hive\voice-bot"
$logFile = Join-Path $voiceDir "r49-watchdog.log"
$signalFile = Join-Path $voiceDir "r49-DONE-SIGNAL.txt"
New-Item -ItemType Directory -Force -Path $voiceDir | Out-Null

$statusUrl = "https://$PodId-8998.proxy.runpod.net/STATUS"
$deadline = (Get-Date).AddHours($MaxHours)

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

Write-Log "watchdog start pod=$PodId url=$statusUrl interval=${IntervalSec}s maxHours=$MaxHours"

while ($true) {
    if ((Get-Date) -gt $deadline) {
        Notify "R49 watchdog timeout" "No DONE from pod $PodId after $MaxHours h. Pod NOT terminated."
        exit 3
    }

    $state = $null
    try {
        $state = (Invoke-RestMethod -Uri $statusUrl -TimeoutSec 20).ToString().Trim()
    } catch {
        $state = "unreachable"
    }
    Write-Log "pod state: $state"

    if ($state -match '^DONE\s+(\S+)$') {
        $runId = $Matches[1]
        if ($runId -ne $ExpectRunId) {
            Write-Log "ignoring DONE for run '$runId' (waiting for '$ExpectRunId')"
        } else {
            Set-Content -Path $signalFile -Value ("$state at " + (Get-Date -Format o) + " pod=" + $PodId)
            Write-Log "run finished: $state. Downloading and verifying."
            $fv = Join-Path $repoRoot "scripts\r49-fetch-verify.ps1"
            & powershell -ExecutionPolicy Bypass -File $fv -PodId $PodId -ExpectRunId $ExpectRunId
            if ($LASTEXITCODE -eq 0) {
                Set-Content -Path (Join-Path $voiceDir "r49-VERIFIED.txt") -Value ("VERIFIED $runId at " + (Get-Date -Format o))
                Notify "R49 verified" "Run $runId downloaded and verified. Pod $PodId can be terminated now."
                exit 0
            }
            Notify "R49 NOT verified" "Run $runId failed verification. DO NOT terminate pod $PodId."
            exit 5
        }
    }
    if ($state -match '^error(\s|$)') {
        Set-Content -Path $signalFile -Value ("$state at " + (Get-Date -Format o) + " pod=" + $PodId)
        Notify "R49 run error" "Pod $PodId reports '$state'. Inspect logs before terminating."
        exit 1
    }

    Start-Sleep -Seconds $IntervalSec
}
