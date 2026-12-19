# Creates the "My Music Studio" shortcut on the desktop.
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Desktop = [Environment]::GetFolderPath("Desktop")
$Shell = New-Object -ComObject WScript.Shell
$lnk = $Shell.CreateShortcut((Join-Path $Desktop "My Music Studio.lnk"))
$lnk.TargetPath = Join-Path $Root "runtime\venv\Scripts\pythonw.exe"
$lnk.Arguments = '"' + (Join-Path $Root "studio\launcher.py") + '"'
$lnk.WorkingDirectory = Join-Path $Root "studio"
$icon = Join-Path $Root "studio\web\icon.ico"
if (Test-Path $icon) { $lnk.IconLocation = $icon }
$lnk.Description = "Make music with AI on your PC"
$lnk.Save()
Write-Host "     Shortcut created on your desktop."
