# Copies BoothTimer into Live's User Library so it shows up as a Control Surface.
#   powershell -ExecutionPolicy Bypass -File install.ps1
#   powershell -ExecutionPolicy Bypass -File install.ps1 -UserLibrary "D:\Ableton\User Library"
param([string]$UserLibrary)

if (-not $UserLibrary) {
    # MyDocuments follows OneDrive folder redirection.
    $UserLibrary = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Ableton\User Library"
}
if (-not (Test-Path $UserLibrary)) {
    Write-Error "No User Library at '$UserLibrary'. Find yours in Live: Settings > Library > Location of User Library, then pass it with -UserLibrary."
    exit 1
}

$target = Join-Path $UserLibrary "Remote Scripts\BoothTimer"
New-Item -ItemType Directory -Force $target | Out-Null
Get-ChildItem (Join-Path $PSScriptRoot "BoothTimer") -Filter *.py | Copy-Item -Destination $target -Force
$deviceDir = Join-Path $UserLibrary "Booth Timer"
New-Item -ItemType Directory -Force $deviceDir | Out-Null
Copy-Item (Join-Path $PSScriptRoot "device\Booth Timer Display.amxd") -Destination $deviceDir -Force
Write-Host "Installed to $target"
Write-Host "Display device: browser > User Library > Booth Timer"
Write-Host "Restart Live, then Settings > Link, Tempo & MIDI > Control Surface: BoothTimer (Input/Output: None)."
