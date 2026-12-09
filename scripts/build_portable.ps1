# Build Hive Planner portable Windows distribution (PyInstaller onedir).
param(
    [string]$PythonExe = "",
    [switch]$Sign,
    [string]$CertificatePath = "",
    [SecureString]$CertificatePassword,
    [switch]$ClearOnly
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not $PythonExe) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $PythonExe = "py"
        $PythonArgs = @("-3.11")
    } else {
        $PythonExe = "python"
        $PythonArgs = @()
    }
} else {
    $PythonArgs = @()
}

function Run-Py {
    param([string[]]$CmdArgs)
    & $PythonExe @PythonArgs @CmdArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not ("HivePortableCwdFinder" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class HivePortableCwdFinder {
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool CloseHandle(IntPtr handle);
    [DllImport("ntdll.dll")]
    static extern int NtQueryInformationProcess(IntPtr process, int cls, ref PROCESS_BASIC_INFORMATION pbi, int size, out int returned);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool ReadProcessMemory(IntPtr process, IntPtr address, byte[] buffer, int size, out IntPtr read);

    [StructLayout(LayoutKind.Sequential)]
    struct PROCESS_BASIC_INFORMATION {
        public IntPtr Reserved1;
        public IntPtr PebBaseAddress;
        public IntPtr Reserved2_0;
        public IntPtr Reserved2_1;
        public IntPtr UniqueProcessId;
        public IntPtr InheritedFromUniqueProcessId;
    }

    public static string GetCwd(int pid) {
        IntPtr handle = OpenProcess(0x0410, false, pid);
        if (handle == IntPtr.Zero) { return null; }
        try {
            PROCESS_BASIC_INFORMATION pbi = new PROCESS_BASIC_INFORMATION();
            int returned;
            if (NtQueryInformationProcess(handle, 0, ref pbi, Marshal.SizeOf(pbi), out returned) != 0) {
                return null;
            }
            byte[] ptrBuf = new byte[8];
            IntPtr n;
            if (!ReadProcessMemory(handle, IntPtr.Add(pbi.PebBaseAddress, 0x20), ptrBuf, 8, out n)) {
                return null;
            }
            IntPtr procParams = (IntPtr)BitConverter.ToInt64(ptrBuf, 0);
            byte[] us = new byte[16];
            if (!ReadProcessMemory(handle, IntPtr.Add(procParams, 0x38), us, 16, out n)) {
                return null;
            }
            ushort len = BitConverter.ToUInt16(us, 0);
            IntPtr buf = (IntPtr)BitConverter.ToInt64(us, 8);
            if (len == 0 || buf == IntPtr.Zero) { return ""; }
            byte[] path = new byte[len];
            if (!ReadProcessMemory(handle, buf, path, len, out n)) { return null; }
            return Encoding.Unicode.GetString(path);
        } finally {
            CloseHandle(handle);
        }
    }
}
"@
}

function Test-PathUnderDist {
    param([string]$Candidate, [string]$DistPath)
    if (-not $Candidate) { return $false }
    $left = $Candidate.TrimEnd('\')
    $root = $DistPath.TrimEnd('\')
    return ($left -ieq $root) -or $left.StartsWith(($root + '\'), [System.StringComparison]::OrdinalIgnoreCase)
}

function Get-PortableDistLockers {
    # HivePlanner.exe plus children that keep DistPath as cwd (Moshi encoder pythonw)
    # or whose executable still lives under the onedir tree.
    param([Parameter(Mandatory = $true)][string]$DistPath)

    $exePath = Join-Path $DistPath "HivePlanner.exe"
    $rows = @()
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | ForEach-Object {
        $procId = $_.ProcessId
        $name = $_.Name
        $image = $_.ExecutablePath
        $cmd = $_.CommandLine
        $cwd = $null
        try { $cwd = [HivePortableCwdFinder]::GetCwd([int]$procId) } catch { $cwd = $null }
        $hitExe = $image -and ((Test-PathUnderDist $image $DistPath) -or ($image -ieq $exePath))
        $hitCwd = Test-PathUnderDist $cwd $DistPath
        $hitHive = $name -eq "HivePlanner.exe"
        if ($hitExe -or $hitCwd -or $hitHive) {
            $rows += [PSCustomObject]@{
                ProcessId = $procId
                Name      = $name
                Cwd       = $cwd
                Image     = $image
                Command   = $cmd
            }
        }
    }
    return $rows
}

function Stop-PortableDistLockers {
    param([Parameter(Mandatory = $true)][string]$DistPath)

    $skip = @(
        "explorer", "explorer.exe", "System", "Idle", "csrss", "csrss.exe",
        "dwm", "dwm.exe", "SearchIndexer", "SearchIndexer.exe", "MsMpEng", "MsMpEng.exe",
        "Cursor", "Cursor.exe"
    )
    $lockers = @(Get-PortableDistLockers -DistPath $DistPath)
    foreach ($row in $lockers) {
        $base = [IO.Path]::GetFileNameWithoutExtension([string]$row.Name)
        if ($skip -contains $row.Name -or $skip -contains $base) {
            Write-Host "Leaving $($row.Name) PID $($row.ProcessId) (cwd=$($row.Cwd)); close it if the rebuild still cannot clear dist."
            continue
        }
        Write-Host "Stopping dist locker $($row.Name) PID $($row.ProcessId) cwd=$($row.Cwd)"
        Stop-Process -Id $row.ProcessId -Force -ErrorAction SilentlyContinue
    }
}

function Format-PortableDistLockers {
    param($Lockers)
    if (-not $Lockers) { return "(none listed)" }
    ($Lockers | ForEach-Object {
        "PID $($_.ProcessId) $($_.Name) cwd=$($_.Cwd) cmd=$($_.Command)"
    }) -join [Environment]::NewLine
}

function Clear-PortableDist {
    # PyInstaller COLLECT deletes dist\HivePlannerPortable in place. On Windows that
    # fails with Access Denied when HivePlanner.exe (or another process) still holds
    # a DLL under _internal, or when Moshi's pythonw child keeps cwd under .hive\voice-bot.
    # Rename-aside clears the path name so COLLECT can proceed.
    param([Parameter(Mandatory = $true)][string]$DistPath)

    if (-not (Test-Path -LiteralPath $DistPath)) {
        return
    }

    Stop-PortableDistLockers -DistPath $DistPath
    Start-Sleep -Milliseconds 600

    try {
        Remove-Item -LiteralPath $DistPath -Recurse -Force -ErrorAction Stop
        Write-Host "Cleared previous dist: $DistPath"
        return
    } catch {
        Write-Host "Could not delete previous dist (file in use). Stopping lockers and renaming aside..."
    }

    Stop-PortableDistLockers -DistPath $DistPath
    Start-Sleep -Milliseconds 600

    $parent = Split-Path -Parent $DistPath
    $staleName = "HivePlannerPortable_stale_{0}" -f (Get-Date -Format "yyyyMMddHHmmss")
    $stalePath = Join-Path $parent $staleName
    try {
        Rename-Item -LiteralPath $DistPath -NewName $staleName -ErrorAction Stop
    } catch {
        $still = Format-PortableDistLockers (Get-PortableDistLockers -DistPath $DistPath)
        throw @"
Cannot clear '$DistPath' for rebuild (Access Denied).
Close HivePlanner.exe if it is running, close Explorer windows on that folder, then retry.
Stop leftover Moshi children (pythonw -m moshi.server_conditioner / moshi.server) whose cwd is under this folder.
If Cursor Computer Use is active, end that session or retry after it releases DLLs under _internal.
Lockers still seen:
$still
Original error: $($_.Exception.Message)
"@
    }
    Write-Host "Moved locked dist aside: $stalePath"
    Write-Host "(Delete that folder later when nothing is using it.)"
}

$Dist = Join-Path $RepoRoot "dist\HivePlannerPortable"
Write-Host "Preparing dist folder..."
Clear-PortableDist -DistPath $Dist
if ($ClearOnly) {
    Write-Host "Dist path is clear (ClearOnly). Not running PyInstaller."
    exit 0
}

Write-Host "Installing build dependencies..."
Run-Py @("-m", "pip", "install", "-q", "-e", ".[dev,portable,pdf]")

Write-Host "Generating Windows version metadata..."
Run-Py @("packaging/gen_version_info.py")

# A prior portable Hive Planner launch can leave these pointing at an incomplete
# dist/_internal/_tcl_data path, which makes PyInstaller skip Tcl/Tk data.
Remove-Item Env:TCL_LIBRARY -ErrorAction SilentlyContinue
Remove-Item Env:TK_LIBRARY -ErrorAction SilentlyContinue

Write-Host "Running PyInstaller (UPX off, Defender-friendly)..."
Run-Py @("-m", "PyInstaller", "packaging/hive_planner_portable.spec", "--noconfirm", "--clean")
if (-not (Test-Path $Dist)) {
    throw "Build output not found: $Dist"
}

$ExePath = Join-Path $Dist "HivePlanner.exe"
if (-not (Test-Path $ExePath)) {
    throw "HivePlanner.exe not found in $Dist"
}

$TclData = Join-Path $Dist "_internal\_tcl_data"
$TkData = Join-Path $Dist "_internal\_tk_data"
if (-not (Test-Path (Join-Path $TclData "init.tcl"))) {
    throw "Tcl data missing after build: $TclData (init.tcl). Clear TCL_LIBRARY/TK_LIBRARY and rebuild."
}
if (-not (Test-Path (Join-Path $TkData "pkgIndex.tcl"))) {
    throw "Tk data missing after build: $TkData. Clear TCL_LIBRARY/TK_LIBRARY and rebuild."
}
Write-Host "Verified Tcl/Tk data dirs under _internal."

if ($Sign) {
    if (-not $CertificatePath) {
        throw "Sign requires -CertificatePath to a .pfx Authenticode certificate"
    }
    $signtool = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if (-not $signtool) {
        throw "signtool.exe not found. Install Windows SDK or Visual Studio Build Tools."
    }
    Write-Host "Signing HivePlanner.exe..."
    $signArgs = @(
        "sign",
        "/fd", "SHA256",
        "/tr", "http://timestamp.digicert.com",
        "/td", "SHA256",
        "/f", $CertificatePath,
        $ExePath
    )
    if ($CertificatePassword) {
        $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
            [Runtime.InteropServices.Marshal]::SecureStringToBSTR($CertificatePassword)
        )
        $signArgs = @("sign", "/fd", "SHA256", "/tr", "http://timestamp.digicert.com", "/td", "SHA256", "/f", $CertificatePath, "/p", $plain, $ExePath)
    }
    & $signtool.Source $signArgs
    if ($LASTEXITCODE -ne 0) { throw "signtool sign failed" }
}

Copy-Item -Force (Join-Path $RepoRoot "packaging\PORTABLE_README.md") (Join-Path $Dist "README-PORTABLE.md")
Copy-Item -Force (Join-Path $RepoRoot "packaging\DEFENDER.md") (Join-Path $Dist "DEFENDER.md")

Write-Host "Staging portable Tesseract OCR (if installed)..."
$VendorTess = Join-Path $Dist "vendor\tesseract"
& (Join-Path $RepoRoot "scripts\stage_tesseract.ps1") -TargetDir $VendorTess -ScanDDrive

$CliBat = Join-Path $Dist "HivePlanner-cli.bat"
@'
@echo off
setlocal
"%~dp0HivePlanner.exe" --hive-cli %*
'@ | Set-Content -Path $CliBat -Encoding ASCII

$IconSrc = Join-Path $RepoRoot "scripts\assets\HivePlanner.ico"
if (Test-Path $IconSrc) {
    Copy-Item -Force $IconSrc (Join-Path $Dist "HivePlanner.ico")
}

$hashLines = @("# Hive Planner portable build - SHA256", "# Verify before running if Defender flagged the download", "")
Get-ChildItem -Path $Dist -File -Recurse | Sort-Object FullName | ForEach-Object {
    $hash = (Get-FileHash -Algorithm SHA256 -Path $_.FullName).Hash
    $rel = $_.FullName.Substring($Dist.Length + 1)
    $hashLines += "$hash  $rel"
}
$hashLines | Set-Content -Path (Join-Path $Dist "BUILD-SHA256.txt") -Encoding UTF8

$stampDir = Join-Path $Dist ".hive\launcher"
New-Item -ItemType Directory -Force -Path $stampDir | Out-Null
$gitSha = $null
try {
    $gitSha = (git -C $RepoRoot rev-parse HEAD 2>$null)
    if ($LASTEXITCODE -ne 0) { $gitSha = $null }
} catch {
    $gitSha = $null
}
$stamp = [ordered]@{
    git_sha      = $gitSha
    hive_version = "1.3.0"
    built_at     = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
}
$stamp | ConvertTo-Json | Set-Content -Path (Join-Path $stampDir "build-stamp.json") -Encoding UTF8

Write-Host ""
Write-Host "Portable build ready:"
Write-Host "  $Dist"
Write-Host ""
Write-Host "Defender: UPX disabled + version metadata embedded. See DEFENDER.md in the dist folder."
if (-not $Sign) {
    Write-Host "Tip: Authenticode signing (-Sign -CertificatePath ...) reduces SmartScreen warnings."
}
Write-Host "Zip that folder to distribute. Run HivePlanner.exe or HivePlanner-cli.bat."
