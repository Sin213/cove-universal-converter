<#
.SYNOPSIS
    Build Cove Universal Converter into a Windows Setup installer and a
    single-file portable executable. Both artifacts bundle ffmpeg and pandoc.

.DESCRIPTION
    Runs locally on Windows (PowerShell 5.1+ or PowerShell 7) and inside the
    GitHub Actions windows-latest runner. Creates a private venv, installs
    build deps, generates the .ico from the PNG, downloads the GyanD/codexffmpeg
    essentials build and a pandoc Windows release, then runs
    PyInstaller twice:
      * --onedir  for the Inno Setup installer (Setup.exe)
      * --onefile for the standalone Portable.exe

.EXAMPLE
    .\build.ps1
    .\build.ps1 -Version 1.2.0
#>

[CmdletBinding()]
param(
    [string]$Version
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Single source of truth: pyproject.toml. Pass -Version to override.
if (-not $Version) {
    $pyproject = Join-Path $PSScriptRoot 'pyproject.toml'
    if (Test-Path $pyproject) {
        $match = Select-String -Path $pyproject -Pattern '^version\s*=\s*"([^"]+)"' |
                 Select-Object -First 1
        if ($match) { $Version = $match.Matches[0].Groups[1].Value }
    }
    if (-not $Version) { $Version = '1.0.0' }
}

$versionArgs = @(
    (Join-Path $PSScriptRoot 'cove_converter\version.py'),
    '--version', $Version,
    '--project', (Join-Path $PSScriptRoot 'pyproject.toml')
)
if ($env:RELEASE_TAG) { $versionArgs += @('--tag', $env:RELEASE_TAG) }
$Version = (& python @versionArgs | Select-Object -Last 1).Trim()
if ($LASTEXITCODE -ne 0 -or -not $Version) { throw "Release version validation failed" }

$App         = "cove-universal-converter"
$ReleaseDir  = "release"
# Pinned, versioned URLs + SHA-256 (matching the Linux build's policy).
# The rolling release-essentials URL is mutable - whatever it serves at
# build time would get bundled unverified.
# MAINTAINER NOTE: to bump ffmpeg, pick a version from
# https://github.com/GyanD/codexffmpeg/releases and take the hash from sha256sum
# of the asset or its published checksum; for pandoc, sha256sum the release zip.
$FfmpegVer    = "8.1.2"
$FfmpegUrl    = "https://github.com/GyanD/codexffmpeg/releases/download/$FfmpegVer/ffmpeg-$FfmpegVer-essentials_build.zip"
$FfmpegSha256 = "db580001caa24ac104c8cb856cd113a87b0a443f7bdf47d8c12b1d740584a2ec"
$PandocVer    = "3.1.13"
$PandocUrl    = "https://github.com/jgm/pandoc/releases/download/$PandocVer/pandoc-$PandocVer-windows-x86_64.zip"
$PandocSha256 = "347b250e855d0cb4bf9e7dcda3b55a2b5bdae588e637a363810008b75be5ca81"

function Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }

function Download-File([string]$url, [string]$dest) {
    & curl.exe --silent --show-error --fail --location --output $dest $url
    if ($LASTEXITCODE -ne 0) { throw "Download failed: $url" }
}

function Assert-Sha256([string]$file, [string]$expected, [string]$label) {
    $actual = (Get-FileHash -Algorithm SHA256 -Path $file).Hash.ToLower()
    if ($actual -ne $expected.ToLower()) {
        throw "$label sha256 mismatch: expected $expected, got $actual"
    }
}

function Write-Sha256Sidecar([string]$file) {
    # Match Linux `sha256sum <file>` output exactly: lowercase hex, two spaces,
    # bare relative filename. Same format the updater's _parse_sidecar accepts.
    if (-not (Test-Path $file)) { throw "Sidecar source missing: $file" }
    $hash = (Get-FileHash -Algorithm SHA256 -Path $file).Hash.ToLower()
    $name = [System.IO.Path]::GetFileName($file)
    $line = "{0}  {1}`n" -f $hash, $name
    [System.IO.File]::WriteAllText("$file.sha256", $line, [System.Text.UTF8Encoding]::new($false))
}

Step "Building $App v$Version"

# --- 1. Build environment ----------------------------------------------------
Step "[1/8] Creating build venv"
if (Test-Path .buildenv) { Remove-Item -Recurse -Force .buildenv }
python -m venv .buildenv
& .\.buildenv\Scripts\python.exe -m pip install --quiet --require-hashes -r requirements-runtime.lock
if ($LASTEXITCODE -ne 0) { throw "Pinned runtime dependency installation failed" }
& .\.buildenv\Scripts\python.exe -m pip install --quiet -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "Pinned build dependency installation failed" }

# --- 2. Generate .ico from the PNG ------------------------------------------
Step "[2/8] Generating cove_icon.ico"
& .\.buildenv\Scripts\python.exe -c @"
from PIL import Image
Image.open('cove_icon.png').save(
    'cove_icon.ico',
    sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)],
)
"@

# --- 3. Download ffmpeg ------------------------------------------------------
Step "[3/8] Downloading ffmpeg (GyanD/codexffmpeg essentials)"
$ffTmp = Join-Path ([IO.Path]::GetTempPath()) ("ffmpeg-" + [Guid]::NewGuid())
New-Item -ItemType Directory -Path $ffTmp | Out-Null
$ffZip = Join-Path $ffTmp "ffmpeg.zip"
Download-File $FfmpegUrl $ffZip
Assert-Sha256 $ffZip $FfmpegSha256 "ffmpeg"
Expand-Archive -Path $ffZip -DestinationPath $ffTmp -Force

$ffRoot = Get-ChildItem -Path $ffTmp -Directory |
          Where-Object { $_.Name -like 'ffmpeg-*' } |
          Select-Object -First 1
if (-not $ffRoot) { throw "Could not locate extracted ffmpeg folder under $ffTmp" }

$ffmpegExe     = Join-Path $ffRoot.FullName "bin\ffmpeg.exe"
$ffmpegLicense = Join-Path $ffRoot.FullName "LICENSE"
if (-not (Test-Path $ffmpegExe)) { throw "ffmpeg.exe missing from downloaded archive" }

# --- 4. Download pandoc ------------------------------------------------------
Step "[4/8] Downloading pandoc $PandocVer"
$pdTmp = Join-Path ([IO.Path]::GetTempPath()) ("pandoc-" + [Guid]::NewGuid())
New-Item -ItemType Directory -Path $pdTmp | Out-Null
$pdZip = Join-Path $pdTmp "pandoc.zip"
Download-File $PandocUrl $pdZip
Assert-Sha256 $pdZip $PandocSha256 "pandoc"
Expand-Archive -Path $pdZip -DestinationPath $pdTmp -Force
$pandocExe = Get-ChildItem -Path $pdTmp -Filter pandoc.exe -Recurse |
             Select-Object -First 1 -ExpandProperty FullName
if (-not $pandocExe) { throw "pandoc.exe missing from downloaded archive" }

# --- 5. PyInstaller: one-dir (installer input) -------------------------------
Step "[5/8] PyInstaller (one-dir for installer)"
if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path dist)  { Remove-Item -Recurse -Force dist  }
New-Item -ItemType Directory -Path build -Force | Out-Null
$versionFile = (Resolve-Path build).Path + '\cove-build-version.txt'
[IO.File]::WriteAllText($versionFile, "$Version`n", [Text.UTF8Encoding]::new($false))

$commonArgs = @(
    '--noconfirm', '--clean', '--log-level', 'WARN',
    '--windowed',
    '--name', $App,
    '--icon', 'cove_icon.ico',
    '--paths', '.',
    '--add-data', ("cove_icon.png" + [IO.Path]::PathSeparator + "."),
    '--add-data', ($versionFile + [IO.Path]::PathSeparator + "."),
    '--collect-all', 'xhtml2pdf',
    '--collect-all', 'reportlab',
    '--collect-all', 'html5lib',
    '--collect-all', 'svglib',
    '--hidden-import', 'pillow_heif',
    '--hidden-import', 'pypdf',
    '--collect-all', 'pypdfium2',
    '--hidden-import', 'openpyxl',
    '--hidden-import', 'yaml',
    '--hidden-import', 'scripts.smoke_conversions',
    '--exclude-module', 'PySide6.QtWebEngineCore',
    '--exclude-module', 'PySide6.QtWebEngineWidgets',
    '--exclude-module', 'PySide6.QtQml',
    '--exclude-module', 'PySide6.QtQuick',
    '--exclude-module', 'PySide6.QtPdf',
    '--exclude-module', 'PySide6.Qt3DCore',
    '--exclude-module', 'PySide6.QtCharts',
    '--exclude-module', 'PySide6.QtDataVisualization',
    '--exclude-module', 'tkinter',
    '--add-binary', ($ffmpegExe + [IO.Path]::PathSeparator + '.'),
    '--add-binary', ($pandocExe + [IO.Path]::PathSeparator + '.'),
    'packaging\launcher.py'
)

& .\.buildenv\Scripts\pyinstaller.exe @commonArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (onedir) failed" }

$dirAppDir = Join-Path 'dist' $App
Copy-Item cove_icon.png $dirAppDir -Force
if (Test-Path README.md) { Copy-Item README.md $dirAppDir -Force }
if (Test-Path LICENSE)   { Copy-Item LICENSE   $dirAppDir -Force }
if (Test-Path $ffmpegLicense) {
    Copy-Item $ffmpegLicense (Join-Path $dirAppDir "FFMPEG-LICENSE.txt") -Force
}

Step "Validating packaged startup, version, and representative conversions"
$smokeProcess = Start-Process -FilePath (Join-Path $dirAppDir "$App.exe") `
    -ArgumentList @('--smoke-test', '--expect-version', $Version) -Wait -PassThru
if ($smokeProcess.ExitCode -ne 0) { throw "Packaged onedir smoke test failed" }

# --- 6. PyInstaller: one-file (portable) -------------------------------------
Step "[6/8] PyInstaller (one-file portable)"
$portableName = "$App-portable"
& .\.buildenv\Scripts\pyinstaller.exe `
    --noconfirm --clean --log-level WARN `
    --onefile --windowed `
    --name $portableName `
    --icon cove_icon.ico `
    --paths . `
    --add-data ("cove_icon.png" + [IO.Path]::PathSeparator + ".") `
    --add-data ($versionFile + [IO.Path]::PathSeparator + '.') `
    --collect-all xhtml2pdf `
    --collect-all reportlab `
    --collect-all html5lib `
    --collect-all svglib `
    --hidden-import pillow_heif `
    --hidden-import pypdf `
    --collect-all pypdfium2 `
    --hidden-import openpyxl `
    --hidden-import yaml `
    --hidden-import scripts.smoke_conversions `
    --exclude-module PySide6.QtWebEngineCore `
    --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtQml `
    --exclude-module PySide6.QtQuick `
    --exclude-module PySide6.QtPdf `
    --exclude-module PySide6.Qt3DCore `
    --exclude-module PySide6.QtCharts `
    --exclude-module PySide6.QtDataVisualization `
    --exclude-module tkinter `
    --add-binary ($ffmpegExe + [IO.Path]::PathSeparator + '.') `
    --add-binary ($pandocExe + [IO.Path]::PathSeparator + '.') `
    packaging\launcher.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (onefile) failed" }

# --- 7. Build installer + stage portable -------------------------------------
Step "[7/8] Building Setup installer with Inno Setup"
New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null

$iscc = $null
foreach ($candidate in @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)) {
    if ($candidate -and (Test-Path $candidate)) { $iscc = $candidate; break }
}
if (-not $iscc) {
    $inPath = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($inPath) { $iscc = $inPath.Source }
}
if (-not $iscc) { throw "Inno Setup (iscc.exe) not found. Install Inno Setup 6." }

$absSource  = (Resolve-Path $dirAppDir).Path
$absRelease = (Resolve-Path $ReleaseDir).Path
$absIcon    = (Resolve-Path cove_icon.ico).Path

& $iscc `
    "/DAppVersion=$Version" `
    "/DSourceDir=$absSource" `
    "/DOutputDir=$absRelease" `
    "/DIconFile=$absIcon" `
    packaging\installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup build failed" }

Step "Staging portable exe"
$portableSrc  = Join-Path 'dist' "$portableName.exe"
$portableDest = Join-Path $ReleaseDir ("{0}-{1}-Portable.exe" -f $App, $Version)
if (Test-Path $portableDest) { Remove-Item -Force $portableDest }
Copy-Item $portableSrc $portableDest -Force

Step "Validating portable executable"
$smokeProcess = Start-Process -FilePath (Resolve-Path $portableDest).Path `
    -ArgumentList @('--smoke-test', '--expect-version', $Version) -Wait -PassThru
if ($smokeProcess.ExitCode -ne 0) { throw "Portable executable smoke test failed" }

Step "Writing SHA-256 sidecars"
# Cove Nexus mandates `<asset>.sha256` sidecars next to every shipped binary
# so the in-app updater's checksum verification path can succeed on Windows.
$setupDest = Join-Path $ReleaseDir ("{0}-{1}-Setup.exe" -f $App, $Version)
if (-not (Test-Path $setupDest)) {
    throw "Expected Inno Setup output not found: $setupDest"
}
Write-Sha256Sidecar $setupDest
Write-Sha256Sidecar $portableDest

# --- 8. Cleanup --------------------------------------------------------------
Step "[8/8] Cleaning up"
Remove-Item -Recurse -Force .buildenv, build, dist, cove_icon.ico -ErrorAction SilentlyContinue
Get-ChildItem -Filter *.spec | Remove-Item -Force -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $ffTmp, $pdTmp -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "Done:" -ForegroundColor Green
Get-ChildItem $ReleaseDir -Filter "*$Version*" | ForEach-Object {
    Write-Host ("  {0}" -f $_.FullName)
}
