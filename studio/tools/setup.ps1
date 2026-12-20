# My Music Studio - install / repair script for AMD Radeon and NVIDIA GeForce RTX on Windows 11.
# Safe to run as many times as you like: anything already in place is skipped. Songs are never touched.
#
#   -Gpu auto|amd|nvidia   which graphics card to set up for (default: remembered, else auto-detect)
#   -Rebuild               rebuild the Python environment from scratch
#   -Retune                run the one-time graphics card tune-up again
#   -NoShortcut            don't create the desktop shortcut (the installer makes its own)
param([ValidateSet("auto", "amd", "nvidia", "")][string]$Gpu = "", [switch]$Rebuild, [switch]$Retune, [switch]$NoShortcut)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root    = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Runtime = Join-Path $Root "runtime"
$Engine  = Join-Path $Root "engine"
$Venv    = Join-Path $Runtime "venv"
$Py      = Join-Path $Venv "Scripts\python.exe"
$UvDir   = Join-Path $Runtime "uv"
$Uv      = Join-Path $UvDir "uv.exe"
$GpuFile = Join-Path $Runtime "gpu.json"
$Rocm    = "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1"
# The exact music-engine version this studio is built and tested against (ACE-Step 1.5).
$EngineCommit = "2e59c9d00d62c86ddb3d3b779203a20663f001f7"
$EngineZip    = "https://github.com/ACE-Step/ACE-Step-1.5/archive/$EngineCommit.zip"

function Default-Env($name, $value) { if (-not [Environment]::GetEnvironmentVariable($name)) { Set-Item "env:$name" $value } }
Default-Env UV_PYTHON_INSTALL_DIR (Join-Path $Runtime "python")
Default-Env UV_CACHE_DIR (Join-Path $Runtime "uv-cache")
Default-Env PIP_CACHE_DIR (Join-Path $Runtime "pip-cache")
Default-Env HF_HOME (Join-Path $Runtime "hf-cache")
Default-Env TORCH_HOME (Join-Path $Runtime "torch-cache")
$env:ROCM_SDK_TARGET_FAMILY = "custom"
$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
$env:PYTHONIOENCODING = "utf-8"

function Say($msg) { Write-Host ""; Write-Host "  >> $msg" -ForegroundColor Cyan }
$StepsTotal = 9
function Step([int]$n, [string]$what) {
  # the overall bar at the top of this window
  Write-Progress -Id 1 -Activity "Setting up My Music Studio" -Status "Step $n of ${StepsTotal}: $what" `
    -PercentComplete ([int](($n - 1) * 100 / $StepsTotal))
}
function Fetch([string]$Repo, [string]$Dir, [string]$Label, [string[]]$Allow = @(), [switch]$Optional) {
  # model downloads with a progress bar; resumes by itself if the connection drops
  $a = @((Join-Path $PSScriptRoot "fetch.py"), $Repo, $Dir, "--label", $Label)
  if ($Allow.Count) { $a += "--allow"; $a += $Allow }
  & $Py @a
  if ($LASTEXITCODE -ne 0) {
    if ($Optional) { Write-Host "     Skipped the $Label for now - it will be fetched next time." ; return }
    throw "Downloading the $Label didn't finish. Check the internet connection and run the installer (or fix-it.bat) again - it carries on from where it stopped."
  }
}
function Pip {
  # shows what's being fetched and installed (not the hundreds of "already there" lines)
  & $Py -m pip install --retries 10 --timeout 60 --progress-bar off --disable-pip-version-check @args |
    ForEach-Object { if ("$_" -match '^(Collecting|Downloading|Installing collected|Successfully installed)') { "     $_" } }
  if ($LASTEXITCODE -ne 0) { throw "A download failed. Check your internet connection and try again." }
}
function PipBig {
  # big downloads (graphics card support): pip's own progress bar
  & $Py -m pip install --retries 10 --timeout 60 --progress-bar on --disable-pip-version-check @args
  if ($LASTEXITCODE -ne 0) { throw "A download failed. Check your internet connection and try again." }
}

New-Item -ItemType Directory -Force $Runtime, (Join-Path $Root "My Songs") | Out-Null
try { Start-Transcript -Path (Join-Path $Runtime "install.log") -Force | Out-Null } catch {}

# 0. Which graphics card?
function Detect-Gpu {
  $names = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name })
  $nv  = $names | Where-Object { $_ -match "NVIDIA" } | Select-Object -First 1
  $amd = $names | Where-Object { $_ -match "Radeon (RX|PRO|AI)" } | Select-Object -First 1
  if ($nv)  { return @{ mode = "nvidia"; gpu = $nv } }   # Ryzen CPUs have built-in Radeon graphics too - a GeForce card wins
  if ($amd) { return @{ mode = "amd"; gpu = $amd } }
  return @{ mode = ""; gpu = ($names -join ", ") }
}
$saved = $null
if (Test-Path $GpuFile) { try { $saved = Get-Content $GpuFile -Raw | ConvertFrom-Json } catch {} }
$found = Detect-Gpu
if (-not $Gpu) { $Gpu = if ($saved -and $saved.mode) { $saved.mode } else { "auto" } }
if ($Gpu -eq "auto") {
  if (-not $found.mode) {
    throw "No supported graphics card was found (found: $($found.gpu)). The studio needs an AMD Radeon RX 7000/9000 or an NVIDIA GeForce RTX card."
  }
  $Gpu = $found.mode
}
$GpuName = if ($found.mode -eq $Gpu) { $found.gpu } else { $Gpu }
$ModeName = if ($Gpu -eq "nvidia") { "NVIDIA" } else { "AMD" }
Step 1 "Checking your graphics card"
Say "Setting up for $ModeName Mode ($GpuName)"
@{ mode = $Gpu; gpu = $GpuName; set_up = (Get-Date -Format "yyyy-MM-dd HH:mm") } | ConvertTo-Json | Set-Content -Encoding utf8 $GpuFile

# 1. Tools
Step 2 "Getting the installer tool"
if (-not (Test-Path $Uv)) {
  Say "Getting the installer tool..."
  $zip = Join-Path $env:TEMP "uv-studio.zip"
  Invoke-WebRequest https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip -OutFile $zip
  New-Item -ItemType Directory -Force $UvDir | Out-Null
  Expand-Archive $zip -DestinationPath $UvDir -Force
  Remove-Item $zip -ErrorAction SilentlyContinue
}

# 2. Music engine code (a fixed, tested version - no Git needed)
Step 3 "Getting the music engine"
if (-not (Test-Path (Join-Path $Engine "acestep"))) {
  Say "Downloading the music engine..."
  $zip = Join-Path $env:TEMP "acestep-$EngineCommit.zip"
  $tmp = Join-Path $env:TEMP "acestep-unpack"
  Invoke-WebRequest $EngineZip -OutFile $zip
  if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
  Expand-Archive $zip -DestinationPath $tmp -Force
  $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
  New-Item -ItemType Directory -Force $Engine | Out-Null
  foreach ($item in Get-ChildItem $src.FullName -Force) {   # keeps anything already there (e.g. downloaded models)
    if (-not (Test-Path (Join-Path $Engine $item.Name))) { Move-Item $item.FullName -Destination $Engine }
  }
  Remove-Item -Recurse -Force $tmp, $zip -ErrorAction SilentlyContinue
}

# 3. Python environment
Step 4 "Setting up Python"
if ($Rebuild -and (Test-Path $Venv)) { Say "Rebuilding from scratch..."; Remove-Item -Recurse -Force $Venv }
if (-not (Test-Path $Py)) {
  Say "Setting up Python..."
  # kept entirely inside the studio folder: no shortcuts in the user's profile, no registry entries
  & $Uv python install 3.12 --no-bin --no-registry
  & $Uv venv --python 3.12 --managed-python --seed $Venv
  if ($LASTEXITCODE -ne 0) { throw "Python couldn't be set up. Check your internet connection and try again." }
}

# 4. Graphics card support + PyTorch for the chosen card
Step 5 "Graphics card support (a few GB)"
$tv = ""
# read the installed version without importing torch (importing prints harmless warnings that
# PowerShell would treat as an error)
try { $tv = (& $Py -c "import importlib.metadata as m; print(m.version('torch'))" 2>$null) | Select-Object -Last 1 } catch {}
$want = if ($Gpu -eq "nvidia") { "cu12" } else { "rocm" }
if ("$tv" -notmatch $want) {
  if ($tv) {
    Say "Switching graphics support to $ModeName..."
    & $Py -m pip uninstall -y -q torch torchaudio torchvision rocm rocm-sdk-core rocm-sdk-devel rocm-sdk-libraries-custom 2>$null
  }
  if ($Gpu -eq "nvidia") {
    Say "Installing NVIDIA graphics card support (a few GB, please wait)..."
    PipBig torch==2.7.1+cu128 torchaudio==2.7.1+cu128 torchvision==0.22.1+cu128 --index-url https://download.pytorch.org/whl/cu128
  } else {
    Say "Installing AMD graphics card support (a few GB, please wait)..."
    PipBig "$Rocm/rocm_sdk_core-7.2.1-py3-none-win_amd64.whl" "$Rocm/rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl" `
        "$Rocm/rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl" "$Rocm/rocm-7.2.1.tar.gz" `
        "$Rocm/torch-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl" "$Rocm/torchaudio-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl" `
        "$Rocm/torchvision-0.24.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"
  }
}

# 5. Engine libraries
Step 6 "The studio's building blocks"
Say "Checking the studio's building blocks (a few minutes the first time)..."
if ($Gpu -eq "nvidia") {
  # the engine's own list, minus the PyTorch lines (installed above) so they can't be swapped out
  $req = Join-Path $Runtime "requirements-nvidia.txt"
  Get-Content (Join-Path $Engine "requirements.txt") | Where-Object { $_ -notmatch "^\s*(torch|torchaudio|torchvision)\s*(==|>=)" } | Set-Content -Encoding utf8 $req
  Pip -r $req
} else {
  Pip -r (Join-Path $Engine "requirements-rocm.txt")
}
Pip "vector-quantize-pytorch==1.27.20" "pywavelets>=1.9.0" "pytorch-wavelets>=1.3.0" diskcache toml "typer-slim>=0.21.1" pyloudnorm qrcode demucs faster-whisper jiwer
Push-Location $Engine; Pip --no-deps -e .; Pop-Location

# 6. Models
Step 7 "Downloading the music models (about 30 GB the first time)"
Say "Downloading the music models (about 30 GB the first time - this can take a while)..."
$Ckpt = Join-Path $Engine "checkpoints"
Write-Host "     1 of 3: music engine (10 GB)"
Fetch "ACE-Step/Ace-Step1.5" $Ckpt "music models"
Write-Host "     2 of 3: large music model (20 GB)"
Fetch "ACE-Step/acestep-v15-xl-turbo" (Join-Path $Ckpt "acestep-v15-xl-turbo") "large music model"
Write-Host "     3 of 3: lyricist (8 GB)"
Fetch "Qwen/Qwen3-4B-Instruct-2507" (Join-Path $Ckpt "songwriter-qwen3-4b") "lyricist" `
  -Allow "*.json", "*.safetensors", "*.txt", "tokenizer*", "LICENSE" -Optional
Write-Host "     Getting the stem separator and the vocal checker..."
& $Py -c "import sys; sys.path.insert(0, r'$Root\studio'); import engine_bridge, stems; stems._load(); print('     Stem separator ready.')" | ForEach-Object { "$_" }
& $Py (Join-Path $Root "studio\listen.py") --prepare | ForEach-Object { "     $_" }
& $Py -c "import sys; sys.path.insert(0, r'$Root\studio'); import engine_bridge, songwriter; print('     Lyricist ready.' if songwriter.available() else '     Lyricist missing - the studio will use its built-in songwriter.')" | ForEach-Object { "$_" }

# 7. Health check
Step 8 "Testing your graphics card"
Say "Testing your graphics card..."
& $Py -c "import torch; assert torch.cuda.is_available(); print('     Found:', torch.cuda.get_device_name(0))" | ForEach-Object { "$_" }
if ($LASTEXITCODE -ne 0) {
  if ($Gpu -eq "nvidia") { throw "Your NVIDIA card wasn't detected. Update your GeForce driver (version 572 or newer for RTX 50 cards), restart, and run this again." }
  throw "Your AMD card wasn't detected. Update your AMD Adrenalin driver (26.1.1 or newer), restart, and run this again."
}

# 8. One-time tune-up for this exact graphics card (skipped once done, unless the card changes or -Retune)
Step 9 "Tuning the studio for your graphics card (a few minutes, once)"
Say "Tuning the studio for your graphics card..."
$tuneArgs = @((Join-Path $Root "studio\tools\autotune.py"))
if ($Retune) { $tuneArgs += "--force" }
& $Py @tuneArgs | ForEach-Object { "$_" }   # piped so the result also lands in install.log
Remove-Item -Recurse -Force (Join-Path $Runtime "work\autotune") -ErrorAction SilentlyContinue

# 9. Desktop shortcut
if (-not $NoShortcut) {
  Say "Creating the desktop shortcut..."
  & (Join-Path $PSScriptRoot "make_shortcut.ps1")
}

Write-Progress -Id 1 -Activity "Setting up My Music Studio" -Completed
try { Stop-Transcript | Out-Null } catch {}
Write-Host ""
Write-Host "  All done! The studio is ready in $ModeName Mode." -ForegroundColor Green
