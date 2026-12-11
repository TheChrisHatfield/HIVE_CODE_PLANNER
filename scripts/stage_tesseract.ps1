# Stage portable Tesseract OCR into vendor/tesseract (and optionally dist folder).
param(
    [string]$TargetDir = "",
    [string]$SourceExe = "",
    [switch]$ScanDDrive,
    [switch]$NoDownload
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $TargetDir) {
    $TargetDir = Join-Path $RepoRoot "vendor\tesseract"
}

function Test-TesseractInstall {
    param([string]$ExePath)
    if (-not (Test-Path $ExePath)) { return $false }
    $root = Split-Path -Parent $ExePath
    $tessdata = Join-Path $root "tessdata"
    if (-not (Test-Path (Join-Path $tessdata "eng.traineddata"))) { return $false }
    return $true
}

function Find-TesseractExe {
    param([string]$Hint)
    if ($Hint -and (Test-TesseractInstall $Hint)) { return (Resolve-Path $Hint).Path }

    $envHint = $env:HIVE_TESSERACT_EXE
    if ($envHint -and (Test-TesseractInstall $envHint)) { return (Resolve-Path $envHint).Path }

    $candidates = @(
        "D:\Program Files\Tesseract-OCR\tesseract.exe",
        "D:\Tesseract-OCR\tesseract.exe",
        "D:\tools\Tesseract-OCR\tesseract.exe",
        "C:\Program Files\Tesseract-OCR\tesseract.exe",
        "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"
    )
    foreach ($path in $candidates) {
        if (Test-TesseractInstall $path) { return $path }
    }

    $which = Get-Command tesseract -ErrorAction SilentlyContinue
    if ($which -and (Test-TesseractInstall $which.Source)) { return $which.Source }

    if ($ScanDDrive -and (Test-Path "D:\")) {
        Write-Host "Scanning D: for tesseract.exe (may take a minute)..."
        $found = Get-ChildItem -Path "D:\" -Filter "tesseract.exe" -Recurse -ErrorAction SilentlyContinue |
            Where-Object { Test-TesseractInstall $_.FullName } |
            Select-Object -First 1
        if ($found) { return $found.FullName }
    }

    return $null
}

# Pinned installer: version and SHA-256 match the winget manifest for
# UB-Mannheim.TesseractOCR v5.3.0.20221214 (x64). To upgrade, change both.
$TesseractSetupName = "tesseract-ocr-w64-setup-v5.3.0.20221214.exe"
$TesseractSetupUrl = "https://digi.bib.uni-mannheim.de/tesseract/$TesseractSetupName"
$TesseractSetupSha256 = "175A326853F87474132C284072A821DD819C63B707B01879B309F80BD6C0AB1E"

function Get-TesseractFromDownload {
    # Download the pinned installer, refuse it unless the SHA-256 matches, then
    # run it silently into a scratch folder, and copy the files out of there.
    # The installer is an NSIS setup that asks for administrator rights (a UAC
    # prompt) and may add an uninstall entry; the files it drops are removed
    # after staging. Where that is not possible, install Tesseract by hand or
    # set HIVE_TESSERACT_EXE instead.
    $work = Join-Path ([System.IO.Path]::GetTempPath()) ("hive-tesseract-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force -Path $work | Out-Null
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = "SilentlyContinue"  # the progress bar makes a 50 MB download crawl in PowerShell 5.1
        Write-Host "Tesseract not found locally; downloading $TesseractSetupName"
        $setup = Join-Path $work $TesseractSetupName
        # The host answers 403 to PowerShell's default agent, so name this tool.
        Invoke-WebRequest -UseBasicParsing -UserAgent "HivePlanner-build" -Uri $TesseractSetupUrl -OutFile $setup
        $actual = (Get-FileHash -Algorithm SHA256 -Path $setup).Hash
        if ($actual -ne $TesseractSetupSha256) {
            throw "checksum mismatch (got $actual, expected $TesseractSetupSha256); not running it"
        }
        $dest = Join-Path $work "install"
        # NSIS: /S is silent, /D sets the folder and must be the last argument.
        $proc = Start-Process -FilePath $setup -ArgumentList @("/S", "/D=$dest") -Wait -PassThru
        $candidate = Join-Path $dest "tesseract.exe"
        if (-not (Test-TesseractInstall $candidate)) {
            throw "installer exit $($proc.ExitCode) did not produce a usable Tesseract at $dest"
        }
        return @{ Exe = $candidate; Work = $work }
    } catch {
        Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
        Write-Warning "Tesseract download failed: $($_.Exception.Message)"
        return $null
    }
}

$downloadWork = $null
$exe = Find-TesseractExe -Hint $SourceExe
if (-not $exe -and -not $NoDownload) {
    $got = Get-TesseractFromDownload
    if ($got) { $exe = $got.Exe; $downloadWork = $got.Work }
}
if (-not $exe) {
    Write-Warning "Tesseract not found. OCR will use system install at runtime if available."
    Write-Warning "Install to D:\Program Files\Tesseract-OCR or set HIVE_TESSERACT_EXE, then re-run."
    exit 0
}

$sourceRoot = Split-Path -Parent $exe
$tessdata = Join-Path $sourceRoot "tessdata"
Write-Host "Staging Tesseract from: $exe"
Write-Host "Target: $TargetDir"

New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
Copy-Item -Force $exe (Join-Path $TargetDir "tesseract.exe")

$destTess = Join-Path $TargetDir "tessdata"
if (Test-Path $destTess) { Remove-Item -Recurse -Force $destTess }
Copy-Item -Recurse -Force $tessdata $destTess

# Copy common DLL dependencies next to tesseract.exe when present.
Get-ChildItem -Path $sourceRoot -Filter "*.dll" -ErrorAction SilentlyContinue | ForEach-Object {
    Copy-Item -Force $_.FullName (Join-Path $TargetDir $_.Name)
}

@"
Hive Planner bundled Tesseract OCR
==================================
Auto-staged from: $exe

Used for image-only PDF conversion during Load Sources ingest.
Override with HIVE_TESSERACT_EXE if needed.
"@ | Set-Content -Path (Join-Path $TargetDir "README.txt") -Encoding UTF8

if ($downloadWork) { Remove-Item -Recurse -Force $downloadWork -ErrorAction SilentlyContinue }
Write-Host "Tesseract staged successfully."
