# Windows setup: installs what's missing and puts "Grab Video" on the Desktop.
$ErrorActionPreference = 'Stop'

function Update-SessionPath {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Find-Python {
    $known = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\pythonw.exe",
                           "$env:ProgramFiles\Python3*\pythonw.exe" -ErrorAction SilentlyContinue |
             Sort-Object FullName | Select-Object -Last 1
    if ($known) { return $known.FullName }
    $onPath = Get-Command pythonw.exe -ErrorAction SilentlyContinue |
              Where-Object Source -notlike '*\WindowsApps\*' | Select-Object -First 1
    if ($onPath) { return $onPath.Source }
}

Update-SessionPath
if (-not (Find-Python)) {
    winget install --id Python.Python.3.13 --exact --source winget
}
if (-not (Get-Command yt-dlp -ErrorAction SilentlyContinue)) {
    # Brings FFmpeg and Deno with it.
    winget install --id yt-dlp.yt-dlp --exact --source winget
}
Update-SessionPath

$python = Find-Python
if (-not $python) { throw 'Python was not found. Install it from https://python.org and run this again.' }

$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Grab Video.lnk'))
$shortcut.TargetPath = $python
$shortcut.Arguments = '-m grab_video'
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.IconLocation = Join-Path $PSScriptRoot 'grab_video\assets\icon.ico'
$shortcut.Save()

Write-Host 'Done. Open "Grab Video" from your Desktop.' -ForegroundColor Green
