<#
  Make the TekSQL release set from a finished PyInstaller folder:
    TekSQL-<version>-win64-setup.exe     Windows Installer (updates in place, keeps shortcuts)
    TekSQL-<version>-win64-portable.zip  Portable: unzip anywhere and run TekSQL.exe
    SHA256SUMS.txt                       Checksums of both files

  Usage:  pwsh packaging/make_release.ps1 -AppDir dist\TekSQL -Version 1.2.3 -OutDir release
  Needs Inno Setup 6 (free, open source licence) for the installer. Pass -SkipInstaller to make only the zip.
  Writes only into -OutDir. Refuses C:\TekTribe and Proton Drive folders.
#>
param(
  [Parameter(Mandatory = $true)][string]$AppDir,
  [Parameter(Mandatory = $true)][string]$Version,
  [string]$OutDir = "release",
  [string]$Iscc = "",
  [switch]$SkipInstaller
)
$ErrorActionPreference = "Stop"
$Name = "TekSQL"
foreach ($p in @($AppDir, $OutDir)) {
  $full = [System.IO.Path]::GetFullPath($p).TrimEnd('\', '/')
  if ($full -like "C:\TekTribe" -or $full -like "C:\TekTribe\*" -or $full -match "(?i)proton ?drive") {
    throw "$p is inside C:\TekTribe or Proton Drive. Build somewhere else."
  }
}
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Version must look like 1.2.3, got '$Version'" }
if (-not (Test-Path (Join-Path $AppDir "$Name.exe"))) { throw "$Name.exe not found in $AppDir" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$OutDir = (Resolve-Path $OutDir).Path
$AppDir = (Resolve-Path $AppDir).Path

$Setup = Join-Path $OutDir "$Name-$Version-win64-setup.exe"
$Zip = Join-Path $OutDir "$Name-$Version-win64-portable.zip"
foreach ($f in @($Setup, $Zip, (Join-Path $OutDir "SHA256SUMS.txt"))) { if (Test-Path $f) { Remove-Item -Force $f } }

if (-not $SkipInstaller) {
  if (-not $Iscc) {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    $candidates = @("C:\Program Files (x86)\Inno Setup 6\ISCC.exe", "C:\Program Files\Inno Setup 7\ISCC.exe",
                    "C:\Program Files (x86)\Inno Setup 7\ISCC.exe", "C:\Program Files\Inno Setup 6\ISCC.exe")
    $Iscc = if ($cmd) { $cmd.Source } else { $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1 }
  }
  if (-not $Iscc -or -not (Test-Path $Iscc)) { throw "Inno Setup 6 or 7 not found. Install it (choco install innosetup) or pass -SkipInstaller." }
  $IssPath = Join-Path $PSScriptRoot "teksql.iss"
  & $Iscc "/DAppVersion=$Version" "/DSourceDir=$AppDir" "/DOutputDir=$OutDir" $IssPath
  if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed (exit $LASTEXITCODE)" }
  if (-not (Test-Path $Setup)) { throw "Installer not made: $Setup" }
}

# Portable zip: the TekSQL folder itself, so it unzips to TekSQL\TekSQL.exe
Compress-Archive -Path $AppDir -DestinationPath $Zip

Push-Location $OutDir
try {
  Get-ChildItem -File | Where-Object { $_.Name -like "$Name-$Version-win64-*" } | Sort-Object Name | ForEach-Object {
    "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name
  } | Set-Content -Path SHA256SUMS.txt -Encoding ascii
} finally { Pop-Location }
Get-Content (Join-Path $OutDir "SHA256SUMS.txt")
