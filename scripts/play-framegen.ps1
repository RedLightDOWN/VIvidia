# Preset launcher for VIvidia (DLSS Super Resolution + DLSS Frame Generation).
# PLAY_FRAMEGEN.cmd invokes this script. Steps performed:
#   1. Locate the external executable (-Exe, VICTORY_GAME_EXE, VICTORY_GAME_DIR, victory.toml, or game_dir.txt)
#   2. Back up save data under %LOCALAPPDATA%\victory\data with per-file SHA-256 verification
#   3. Fetch NVIDIA Streamline/DLSS redistributables once if missing (scripts\get-nvidia-sdks.ps1)
#   4. Launch scripts\play-rtx.ps1 (building target\release\victory.exe on first run)
# Modes: 1 Series X 1440p + DLSS Quality + frame generation 2x (default)
#        2 Series X 1440p + DLSS Quality, no frame generation
#        3 Series S + DLSS Quality + frame generation 2x (lower internal resolution)
#        4 Series X 1440p + DLSS Performance + frame generation 2x
#        5 Extreme Series S profile with wide CPU thread pools + High process priority
#        6 Extreme Series X profile with wide CPU thread pools + High process priority
param(
    [ValidateSet('1', '2', '3', '4', '5', '6')][string]$Mode = '1',
    [string]$GameDir = '',
    [string]$Exe = '',
    [switch]$Check,
    [switch]$NoBackup
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent

function Resolve-ExternalExe([string]$dir, [string]$explicitExe) {
    if ($explicitExe -and (Test-Path -LiteralPath $explicitExe)) {
        return (Resolve-Path -LiteralPath $explicitExe).Path
    }
    if ($env:VICTORY_GAME_EXE -and (Test-Path -LiteralPath $env:VICTORY_GAME_EXE)) {
        return (Resolve-Path -LiteralPath $env:VICTORY_GAME_EXE).Path
    }
    if ($dir -and (Test-Path -LiteralPath $dir)) {
        $exes = @(Get-ChildItem -LiteralPath $dir -Filter '*.exe' -File -ErrorAction SilentlyContinue | Sort-Object Name)
        if ($exes.Count -eq 1) { return $exes[0].FullName }
        $primary = @($exes | Where-Object { $_.BaseName -notmatch '^(unins|crash|vc_redist|dxsetup)' })
        if ($primary.Count -ge 1) { return $primary[0].FullName }
    }
    return $null
}

function Find-ExternalDir {
    if ($env:VICTORY_GAME_DIR -and (Test-Path -LiteralPath $env:VICTORY_GAME_DIR)) { return $env:VICTORY_GAME_DIR }
    $toml = Join-Path $repo 'victory.toml'
    if (Test-Path -LiteralPath $toml) {
        foreach ($line in Get-Content -LiteralPath $toml -Encoding UTF8) {
            if ($line -match '^\s*game_dir\s*=\s*[''"]([^''"]+)[''"]') {
                if (Test-Path -LiteralPath $Matches[1]) { return $Matches[1] }
            }
        }
    }
    $txt = Join-Path $repo 'game_dir.txt'
    if (Test-Path -LiteralPath $txt) {
        $d = (Get-Content -LiteralPath $txt -Encoding UTF8 -TotalCount 1).Trim().Trim('"')
        if ($d -and (Test-Path -LiteralPath $d)) { return $d }
    }
    return $null
}

if (-not $GameDir) { $GameDir = Find-ExternalDir }
$targetExe = Resolve-ExternalExe $GameDir $Exe
if (-not $targetExe) {
    Write-Host 'External executable not found. Pass -Exe <path>, set VICTORY_GAME_EXE/VICTORY_GAME_DIR, configure victory.toml, or put the folder path in game_dir.txt.'
    exit 1
}
if (-not $GameDir) { $GameDir = Split-Path $targetExe -Parent }

switch ($Mode) {
    '1' { $opts = @{ FrameGen = $true }; $what = 'Series X 2560x1440, DLSS Quality, frame generation 2x' }
    '2' { $opts = @{}; $what = 'Series X 2560x1440, DLSS Quality, no frame generation' }
    '3' { $opts = @{ SeriesS = $true; FrameGen = $true }; $what = 'Series S, DLSS Quality, frame generation 2x' }
    '4' { $opts = @{ Dlss = 'performance'; FrameGen = $true }; $what = 'Series X 2560x1440, DLSS Performance, frame generation 2x' }
    '5' { $opts = @{ SeriesS = $true; Dlss = 'performance'; FrameGen = $true; Fps = 1000 }; $what = 'EXTREME: Series S, DLSS Performance, frame generation 2x, no cap, wide pools, High priority' }
    '6' { $opts = @{ Dlss = 'performance'; FrameGen = $true; Fps = 1000 }; $what = 'EXTREME: Series X 2560x1440, DLSS Performance, frame generation 2x, no cap, wide pools, High priority' }
}
$sl = Join-Path $repo 'nvidia-sdk\Streamline\bin\x64'
$victory = Join-Path $repo 'target\release\victory.exe'
$hags = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers' -Name HwSchMode -ErrorAction SilentlyContinue).HwSchMode
$isWin11 = [Environment]::OSVersion.Version.Build -ge 22000
$hagsOff = ($hags -eq 1) -or ($null -eq $hags -and -not $isWin11)
$hagsText = if ($hags -eq 2) {
    'on'
} elseif ($null -eq $hags -and $isWin11) {
    'default (on in Windows 11)'
} else {
    'off: frame generation needs it (Settings > Display > Graphics)'
}

if ($Check) {
    Write-Host "repo:    $repo"
    Write-Host "target:  $targetExe"
    Write-Host "mode:    $Mode ($what)"
    Write-Host "DLSS:    $(if (Test-Path (Join-Path $sl 'sl.interposer.dll')) { 'present' } else { 'not yet (downloaded at first start)' })"
    Write-Host "built:   $(if (Test-Path $victory) { 'yes' } else { 'no (built at first start)' })"
    Write-Host "HAGS:    $hagsText"
    exit 0
}
if (Get-Process victory -ErrorAction SilentlyContinue) { Write-Host 'An instance of victory.exe is already running. Close it first.'; exit 1 }

# 2. Save data backup, verified file by file.
if (-not $NoBackup) {
    $dataRoot = if ($env:VICTORY_DATA_DIR) { $env:VICTORY_DATA_DIR } else { Join-Path $env:LOCALAPPDATA 'victory\data' }
    if (Test-Path -LiteralPath $dataRoot) {
        $backupRoot = Join-Path $env:LOCALAPPDATA 'victory\save-backups'
        $dst = Join-Path $backupRoot ('data-{0:yyyyMMdd-HHmmss}' -f (Get-Date))
        New-Item -ItemType Directory -Force $backupRoot | Out-Null
        Copy-Item -LiteralPath $dataRoot -Destination $dst -Recurse -Force
        $files = @(Get-ChildItem -LiteralPath $dataRoot -Recurse -File)
        $bad = 0
        foreach ($f in $files) {
            $t = Join-Path $dst $f.FullName.Substring($dataRoot.Length)
            try {
                if (-not (Test-Path -LiteralPath $t) -or (Get-FileHash $f.FullName).Hash -ne (Get-FileHash $t).Hash) { $bad++ }
            } catch { $bad++ }
        }
        if ($bad) { Write-Host "Save backup check failed ($bad of $($files.Count) files). Not starting."; exit 1 }
        if ($files.Count -gt 0) { Write-Host "Saves backed up and checked: $dst ($($files.Count) files)" }
    }
}

# 3. NVIDIA DLSS and Frame Generation DLLs (fetched directly from NVIDIA GitHub once if absent).
if (-not (Test-Path (Join-Path $sl 'sl.interposer.dll'))) {
    Write-Host 'Getting NVIDIA Streamline files (about 70 MB, once) ...'
    try { & (Join-Path $PSScriptRoot 'get-nvidia-sdks.ps1') }
    catch { Write-Host "Could not fetch Streamline SDK ($($_.Exception.Message)): running without DLSS and frame generation." }
}
if ($hagsOff) { Write-Host 'Hardware-accelerated GPU scheduling is off: frame generation will not activate until enabled.' }

# 4. Launch via scripts\play-rtx.ps1 (builds target\release\victory.exe on first start).
if (-not (Test-Path -LiteralPath $victory)) { Write-Host 'First start: building runtime (a few minutes) ...' }
Write-Host "Starting VIvidia: $what"
Write-Host 'Hotkeys: F1 settings overlay, F3 telemetry panel. Keep this console open while running.'
$env:VICTORY_GAME_DIR = $GameDir
$ErrorActionPreference = 'Continue'
$cpus = [Environment]::ProcessorCount
$more = @{ VICTORY_PLACED_ORDER = '1' }
if ($cpus -ge 24) { $more.VICTORY_THIN_THREADS = '12'; $more.VICTORY_UNDER_THREADS = '8'; $more.VICTORY_LAND_THREADS = '8' }
elseif ($cpus -ge 16) { $more.VICTORY_THIN_THREADS = '12'; $more.VICTORY_UNDER_THREADS = '8'; $more.VICTORY_LAND_THREADS = '6' }
if (($Mode -in @('5', '6')) -and $cpus -ge 24) { $more.VICTORY_LAND_THREADS = '12'; $more.VICTORY_PIPELINE_WORKERS = '4' }
if ($env:VIVIDA_NO_TUNE -eq '1' -or $env:VICTORY_NO_TUNE -eq '1') {
    $more = @{}
    Write-Host 'VICTORY_NO_TUNE=1: using baseline play-rtx defaults without extra pool tuning.'
} else {
    Write-Host ("Tuning for {0} logical CPUs: {1}" -f $cpus, (($more.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Value)" }) -join ' '))
}
$opts.More = $more

$gpuName = (Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'NVIDIA' } | Select-Object -First 1).Name
if ($opts.FrameGen) {
    if ($env:VICTORY_FRAMEGEN_X -match '^[2-6]$') { $opts.FrameGenX = [int]$env:VICTORY_FRAMEGEN_X }
    elseif ($gpuName -match 'RTX\s*50\d\d') { $opts.FrameGenX = 4 }
    $fgx = if ($opts.FrameGenX) { $opts.FrameGenX } else { 2 }
    Write-Host ('GPU: {0}; frame generation {1}x' -f $gpuName, $fgx)
}
if ($Mode -in @('5', '6')) {
    $null = Start-Job -ArgumentList $repo -ScriptBlock {
        param($r)
        $end = (Get-Date).AddMinutes(15)
        while ((Get-Date) -lt $end) {
            $p = Get-Process victory -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$r*" }
            if ($p) { $p | ForEach-Object { $_.PriorityClass = 'High' }; break }
            Start-Sleep -Seconds 2
        }
    }
    Write-Host 'Extreme preset: setting victory.exe process priority to High once running.'
}
& (Join-Path $PSScriptRoot 'play-rtx.ps1') -Exe $targetExe -Build release @opts
