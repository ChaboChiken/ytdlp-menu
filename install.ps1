# Installs the "Download with yt-dlp" Firefox extension and its helper for the current Windows user.
# Needs no administrator rights. Start it through install.bat.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$signed = Get-ChildItem -Filter '*signed*.xpi' | Where-Object Name -notlike '*unsigned*' | Select-Object -First 1
if (-not $signed) {
    Write-Host 'This package has no signed copy of the extension, and Firefox on Windows needs one. Nothing was installed.'
    exit 1
}
$firefox = foreach ($root in 'HKCU:', 'HKLM:') {
    $key = "$root\Software\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe"
    if (Test-Path $key) { (Get-ItemProperty $key).'(default)' }
}
$firefox = $firefox | Select-Object -First 1
if (-not $firefox) { Write-Host 'Firefox was not found. Nothing was installed.'; exit 1 }

function Update-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
        [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Find-Python {
    # Skips the Microsoft Store placeholder, which is not a real Python.
    $found = @(Get-Command python.exe -All -ErrorAction SilentlyContinue | ForEach-Object Source) +
        @(Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
            ForEach-Object FullName)
    $found | Where-Object { $_ -and $_ -notlike '*\WindowsApps\*' } | Select-Object -First 1
}
function Add-Program($id) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw 'winget is missing. Install "App Installer" from the Microsoft Store, then try again.'
    }
    winget install --exact --id $id --source winget
    Update-Path
}

Update-Path
if (-not (Find-Python)) { Add-Program 'Python.Python.3.13' }
$python = Find-Python
if (-not $python) { throw 'Python could not be installed.' }
# This package also brings ffmpeg and Deno.
if (-not (Get-Command yt-dlp -ErrorAction SilentlyContinue)) { Add-Program 'yt-dlp.yt-dlp' }
foreach ($tool in 'yt-dlp', 'ffmpeg', 'deno') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue) -and
        -not (Test-Path "$env:LOCALAPPDATA\Microsoft\WinGet\Links\$tool.exe")) {
        Write-Warning "$tool was not found; some downloads will fail without it."
    }
}

$target = "$env:LOCALAPPDATA\ytdlp-menu"
New-Item -ItemType Directory -Force $target | Out-Null
Copy-Item ytdlp_menu.py $target -Force
# Firefox cannot start Python scripts directly on Windows. The folder variable keeps user names with
# special characters out of the file.
$launcher = $python.Replace($env:LOCALAPPDATA, '%LOCALAPPDATA%')
[IO.File]::WriteAllText("$target\ytdlp_menu.bat", "@echo off`r`n`"$launcher`" -X utf8 `"%~dp0ytdlp_menu.py`"`r`n")
$manifest = [ordered]@{
    name = 'ytdlp_menu'
    description = 'Download videos with yt-dlp'
    path = "$target\ytdlp_menu.bat"
    type = 'stdio'
    allowed_extensions = @('ytdlp-menu@local')
}
[IO.File]::WriteAllText("$target\ytdlp_menu.json", ($manifest | ConvertTo-Json))
$key = 'HKCU:\Software\Mozilla\NativeMessagingHosts\ytdlp_menu'
New-Item -Path $key -Force | Out-Null
Set-Item -Path $key -Value "$target\ytdlp_menu.json"

Write-Host 'Done. Firefox now asks whether to add the extension.'
Start-Process $firefox -ArgumentList "`"$($signed.FullName)`""
