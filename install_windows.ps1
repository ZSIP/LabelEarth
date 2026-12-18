<#
.SYNOPSIS
    LabelEarth - Windows Installer

.DESCRIPTION
    Automated installer for LabelEarth on native Windows 10 / 11.
    Performs the following steps:
      1. Verifies the PowerShell and Windows versions.
      2. Finds Python >= 3.10 (py launcher, PATH, default install folders);
         if none is found installs Python 3.12 via winget, or from python.org
         when winget is unavailable.
      3. Creates (or reuses) the virtual environment .\labelEarth_env\.
      4. Installs the packages of the pyproject.toml [gui] extra.
      5. Compiles the Qt resources (resources.qrc -> resources.py).
      6. Optionally installs PyTorch, SAM2 and SAM-HQ (the [sam] extra).
      7. Creates .\launch_labelearth.bat and .\launch_labelearth.ps1.
      8. Verifies the installation and prints usage instructions.

    On native Windows, PySide6 uses the Windows platform plugin - no X11 server
    is required. If you are running inside WSL2, use install_linux.sh instead.

.PARAMETER Sam
    Also install SAM2 and SAM-HQ support (PyTorch download: ~0.3 GB CPU,
    ~3 GB CUDA). A CUDA build is chosen when an NVIDIA GPU is detected.

.PARAMETER CpuOnly
    Install SAM2 / SAM-HQ with CPU-only PyTorch (implies -Sam).

.PARAMETER TorchIndex
    Force a PyTorch wheel index: cpu, cu126, cu128 or cu130 (implies -Sam).

.PARAMETER SkipPython
    Skip Python installation: only use a Python >= 3.10 that is already present.

.PARAMETER Clean
    Delete and recreate .\labelEarth_env\ instead of reusing it.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File install_windows.ps1
    powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam
    powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam -CpuOnly
    powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam -TorchIndex cu126

.NOTES
    Run from the repository root directory (same folder as labelEarth.py).
    Internet access is required for package downloads.
#>

param (
    [switch]$Sam,
    [switch]$CpuOnly,
    [ValidateSet("cpu", "cu126", "cu128", "cu130")]
    [string]$TorchIndex = "",
    [switch]$SkipPython,
    [switch]$Clean
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# SAM2 is not published on PyPI by Meta; it is installed from GitHub at a
# fixed commit so that every installation gets the same code.
$Sam2Url        = "git+https://github.com/facebookresearch/sam2.git@2b90b9f5ceec907a1c18123530e92e794ad901a4"
$TorchIndexBase = "https://download.pytorch.org/whl"
# Fallback installer when winget is unavailable (last 3.12 release with a
# Windows installer).
$PythonFallbackVersion = "3.12.10"

if ($CpuOnly) { $Sam = $true; $TorchIndex = "cpu" }
if ($TorchIndex) { $Sam = $true }

# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
function Write-Header {
    param([string]$Text)
    Write-Host ""
    Write-Host ">>> $Text" -ForegroundColor Cyan
    Write-Host ("-" * 72) -ForegroundColor Cyan
}

function Write-Info    { param([string]$Msg) Write-Host "[INFO]    $Msg" -ForegroundColor Blue }
function Write-Ok      { param([string]$Msg) Write-Host "[OK]      $Msg" -ForegroundColor Green }
function Write-Warn    { param([string]$Msg) Write-Host "[WARN]    $Msg" -ForegroundColor Yellow }
function Write-Err     { param([string]$Msg) Write-Host "[ERROR]   $Msg" -ForegroundColor Red }

# Any terminating error (including a failed Invoke-Native) ends the script
# with a clear message and a non-zero exit code.
trap {
    Write-Err "$_"
    Write-Err "Installation failed. See the messages above."
    exit 1
}

# Native programs (python, pip, winget) do not raise PowerShell errors when
# they fail: run them through this helper, which checks the exit code.
function Invoke-Native {
    param(
        [Parameter(Mandatory)] [string]$Exe,
        [string[]]$Arguments = @(),
        [Parameter(Mandatory)] [string]$What
    )
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$What failed (exit code $LASTEXITCODE)."
    }
}

# ---------------------------------------------------------------------------
# Directory guard
# ---------------------------------------------------------------------------
if (-not (Test-Path "labelEarth.py") -or -not (Test-Path "pyproject.toml")) {
    Write-Err "Run this script from the labelEarth repository root."
    Write-Err "Expected: labelEarth.py and pyproject.toml in the current directory."
    exit 1
}

$RepoDir = (Get-Location).Path
$VenvDir = Join-Path $RepoDir "labelEarth_env"

# ---------------------------------------------------------------------------
# Helper: refresh PATH in the current PowerShell session
# ---------------------------------------------------------------------------
function Update-SessionPath {
    $machinePath = [System.Environment]::GetEnvironmentVariable("PATH", "Machine")
    $userPath    = [System.Environment]::GetEnvironmentVariable("PATH", "User")
    $env:PATH    = "$machinePath;$userPath"
}

# ---------------------------------------------------------------------------
# Helper: inspect a Python interpreter.  Returns $null when it does not run,
# else @{ Version; Conda; RuntimeOk; Base }.
#
# Conda Pythons ship their own MSVC runtime (msvcp140.dll) next to python.exe,
# and Windows loads it before the one in System32.  PyTorch 2.x needs runtime
# 14.40 or newer; with an older copy "import torch" fails with WinError 1114
# (c10.dll).  RuntimeOk is $false for such an interpreter.
# ---------------------------------------------------------------------------
function Get-PythonInfo {
    param([string]$Exe, [string[]]$PreArgs = @())
    $probe = "import os, sys; b = sys.base_prefix; " +
             "print('%d.%d|%d|%s' % (sys.version_info[0], sys.version_info[1], " +
             "os.path.isdir(os.path.join(b, 'conda-meta')), b))"
    try {
        $out = & $Exe @PreArgs -c $probe 2>$null
    } catch {
        return $null
    }
    if ($LASTEXITCODE -ne 0 -or "$out".Trim() -notmatch '^(\d+\.\d+)\|([01])\|(.+)$') { return $null }
    $info = @{ Version = [version]$Matches[1]; Conda = ($Matches[2] -eq "1"); Base = $Matches[3]; RuntimeOk = $true }
    $msvcp = Join-Path $info.Base "msvcp140.dll"
    if (Test-Path $msvcp) {
        $fileVer = (Get-Item $msvcp).VersionInfo
        $rtVer = [version]"$($fileVer.FileMajorPart).$($fileVer.FileMinorPart)"
        if ($rtVer -lt [version]"14.40") { $info.RuntimeOk = $false }
    }
    return $info
}

# ---------------------------------------------------------------------------
# Helper: find Python >= 3.10.  Returns @{ Exe = ...; Args = @(...) } or $null.
# The versions tested in CI (3.12, 3.10) and 3.11 are preferred; conda
# Pythons are used only when nothing else is found, and never for -Sam when
# their MSVC runtime is too old for PyTorch.
# ---------------------------------------------------------------------------
function Find-Python {
    param([bool]$NeedTorch = $false)

    $candidates = @()
    foreach ($ver in @("3.12", "3.11", "3.10", "3.13")) {
        $candidates += , @{ Exe = "py"; Args = @("-$ver") }
    }
    foreach ($cmd in @("python", "python3")) {
        $candidates += , @{ Exe = $cmd; Args = @() }
    }
    foreach ($tag in @("312", "311", "310", "313")) {
        foreach ($root in @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles")) {
            $candidates += , @{ Exe = "$root\Python$tag\python.exe"; Args = @() }
        }
    }

    $condaFallback = $null
    foreach ($c in $candidates) {
        $isFile = $c.Exe.Contains("\")
        if ($isFile -and -not (Test-Path $c.Exe)) { continue }
        if (-not $isFile -and -not (Get-Command $c.Exe -ErrorAction SilentlyContinue)) { continue }
        $info = Get-PythonInfo -Exe $c.Exe -PreArgs $c.Args
        if (-not $info -or $info.Version -lt [version]"3.10") { continue }
        $label = "Python $($info.Version) : $($c.Exe) $($c.Args -join ' ')"
        if (-not $info.Conda) {
            Write-Info "Found $label"
            return $c
        }
        if ($NeedTorch -and -not $info.RuntimeOk) {
            Write-Warn "Skipping conda $label - its MSVC runtime ($($info.Base)) is too old for PyTorch."
            continue
        }
        if (-not $condaFallback) { $condaFallback = $c; $condaLabel = $label }
    }
    if ($condaFallback) {
        Write-Warn "Using conda $condaLabel (no python.org Python >= 3.10 found)."
        return $condaFallback
    }
    return $null
}

# ---------------------------------------------------------------------------
# Helper: choose the PyTorch wheel index for the NVIDIA driver and GPU.
# PyTorch wheels bundle the CUDA runtime, so only the driver matters.
#   cu130 - driver with CUDA >= 13.0 and a GPU of compute capability >= 7.5
#   cu128 - Blackwell GPUs (compute capability >= 10) with a CUDA 12.8 driver
#   cu126 - driver with CUDA >= 12.6 (also older GPUs: Maxwell ... Volta)
#   cpu   - no NVIDIA GPU, or a driver older than CUDA 12.6
# ---------------------------------------------------------------------------
function Get-TorchIndex {
    if (-not (Get-Command "nvidia-smi" -ErrorAction SilentlyContinue)) { return "cpu" }
    $drv = $null; $cc = $null
    try {
        $smi = (& nvidia-smi 2>$null | Out-String)
        if ($smi -match 'CUDA[A-Za-z ]*Version:\s*(\d+)\.(\d+)') {
            $drv = [version]"$($Matches[1]).$($Matches[2])"
        }
        $ccOut = (& nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>$null | Select-Object -First 1)
        if ("$ccOut".Trim() -match '^(\d+)\.(\d+)$') {
            $cc = [version]"$($Matches[1]).$($Matches[2])"
        }
    } catch {}
    if (-not $drv) { return "cpu" }
    if ($drv -ge [version]"13.0" -and (-not $cc -or $cc -ge [version]"7.5")) { return "cu130" }
    if ($cc -and $cc -ge [version]"10.0" -and $drv -ge [version]"12.8") { return "cu128" }
    if ($drv -ge [version]"12.6") { return "cu126" }
    return "cpu"
}

# ---------------------------------------------------------------------------
# Step 1 - Platform checks
# ---------------------------------------------------------------------------
Write-Header "Environment checks"

if ($PSVersionTable.PSVersion.Major -lt 5) {
    Write-Err "PowerShell 5.0 or later is required. Please upgrade."
    exit 1
}
Write-Ok "PowerShell $($PSVersionTable.PSVersion)"

$osVer = [System.Environment]::OSVersion.Version
Write-Ok "Windows $($osVer.Major).$($osVer.Minor) (build $($osVer.Build))"
if ($osVer.Major -lt 10) {
    Write-Warn "Windows 10 or later is recommended. Proceed at your own risk."
}

# WSL_DISTRO_NAME is set only when PowerShell runs as a child process of WSL.
# (WSLENV exists on any Windows machine with WSL installed - do not use it.)
if ($env:WSL_DISTRO_NAME) {
    Write-Err "Running inside a WSL shell. Use install_linux.sh from the WSL terminal instead."
    exit 1
}

# ---------------------------------------------------------------------------
# Step 2 - Python
# ---------------------------------------------------------------------------
Write-Header "Checking Python 3.10+"

$Py = Find-Python -NeedTorch ([bool]$Sam)

if (-not $Py) {
    if ($SkipPython) {
        Write-Err "No Python >= 3.10 found and -SkipPython was given."
        Write-Err "Install Python 3.10 or newer from https://www.python.org/downloads/ and rerun."
        exit 1
    }
    Write-Info "Python 3.10+ not found. Installing Python 3.12..."

    $installed = $false
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        & winget install --id Python.Python.3.12 --exact --source winget --silent `
            --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -eq 0) {
            $installed = $true
            Write-Ok "Python 3.12 installed via winget."
        } else {
            Write-Warn "winget install failed (exit code $LASTEXITCODE) - trying python.org."
        }
    }

    if (-not $installed) {
        $InstallerName = "python-$PythonFallbackVersion-amd64.exe"
        $InstallerUrl  = "https://www.python.org/ftp/python/$PythonFallbackVersion/$InstallerName"
        $InstallerPath = Join-Path $env:TEMP $InstallerName

        Write-Info "Downloading $InstallerUrl ..."
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -Uri $InstallerUrl -OutFile $InstallerPath -UseBasicParsing
        } catch {
            Write-Err "Download failed: $_"
            Write-Err "Install Python 3.12 manually from https://www.python.org/downloads/ and rerun."
            exit 1
        }

        Write-Info "Running the Python installer (per-user, added to PATH)..."
        $proc = Start-Process -FilePath $InstallerPath `
            -ArgumentList "/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_test=0", "Include_launcher=1" `
            -Wait -PassThru
        if ($proc.ExitCode -ne 0) {
            Write-Err "Python installer exited with code $($proc.ExitCode)."
            Write-Err "Try running the installer manually: $InstallerPath"
            exit 1
        }
        Write-Ok "Python $PythonFallbackVersion installed from python.org."
    }

    Update-SessionPath
    $Py = Find-Python -NeedTorch ([bool]$Sam)
    if (-not $Py) {
        Write-Err "Python was installed but cannot be found."
        Write-Err "Close this terminal, open a new one, and rerun the script."
        exit 1
    }
}

# ---------------------------------------------------------------------------
# Step 3 - Create (or reuse) the virtual environment
# ---------------------------------------------------------------------------
Write-Header "Preparing virtual environment .\labelEarth_env\"

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

if (Test-Path $VenvDir) {
    $venvInfo = $null
    if (Test-Path $VenvPython) { $venvInfo = Get-PythonInfo -Exe $VenvPython }
    if ($Clean) {
        Write-Warn "-Clean given - deleting the existing virtual environment."
        Remove-Item $VenvDir -Recurse -Force
    } elseif (-not $venvInfo -or $venvInfo.Version -lt [version]"3.10") {
        Write-Warn "Existing virtual environment is broken or older than Python 3.10 - recreating it."
        Remove-Item $VenvDir -Recurse -Force
    } elseif ($Sam -and -not $venvInfo.RuntimeOk) {
        Write-Warn "Existing virtual environment uses a conda Python whose MSVC runtime is too old"
        Write-Warn "for PyTorch ($($venvInfo.Base)) - recreating it."
        Remove-Item $VenvDir -Recurse -Force
    } else {
        Write-Info "Reusing the existing virtual environment (Python $($venvInfo.Version); use -Clean to recreate it)."
    }
}

if (-not (Test-Path $VenvDir)) {
    Invoke-Native -Exe $Py.Exe -Arguments ($Py.Args + @("-m", "venv", $VenvDir)) -What "Virtual environment creation"
}
if (-not (Test-Path $VenvPython)) {
    Write-Err "Virtual environment creation failed: $VenvPython not found."
    exit 1
}

Write-Info "Upgrading pip / setuptools / wheel..."
Invoke-Native -Exe $VenvPython -Arguments @("-m", "pip", "install", "--upgrade", "pip", "setuptools>=77", "wheel") -What "pip upgrade"

Write-Ok "Virtual environment ready: $VenvDir"

# ---------------------------------------------------------------------------
# Step 4 - Install Python packages
# ---------------------------------------------------------------------------
Write-Header "Installing Python packages  (GUI + geo extras)"

Write-Info "Running: pip install -e .[gui]"
Invoke-Native -Exe $VenvPython -Arguments @("-m", "pip", "install", "-e", ".[gui]") -What "pip install -e .[gui]"

# Older LabelEarth versions used PyQt5; it is not needed any more.
# (checked from Python: redirecting a native command's stderr fails the script
# in Windows PowerShell 5.1 when $ErrorActionPreference is 'Stop')
& $VenvPython -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyQt5') else 1)"
if ($LASTEXITCODE -eq 0) {
    Write-Info "Removing PyQt5 left over from an older LabelEarth installation..."
    & $VenvPython -m pip uninstall -y PyQt5 PyQt5-Qt5 PyQt5-sip
    if ($LASTEXITCODE -ne 0) {
        Write-Warn "Could not remove PyQt5 (it is not used by LabelEarth any more)."
    }
}

Write-Ok "Core packages installed."

# ---------------------------------------------------------------------------
# Step 4b - Compile Qt resources for the installed Qt version
# ---------------------------------------------------------------------------
# resources.py is not stored in the repository: it is generated from
# resources.qrc.  Compiling it with the venv's own pyside6-rcc makes it match
# the installed PySide6 (a resources.py built for PyQt5 is not usable: it would
# load PyQt5 next to PySide6).  If this step fails, the application compiles
# the resources itself on first start.
Write-Header "Compiling Qt resources"

& (Join-Path $VenvDir "Scripts\pyside6-rcc.exe") resources.qrc -o resources.py
if ($LASTEXITCODE -eq 0) {
    Write-Ok "Qt resources compiled (resources.py)."
} else {
    Write-Warn "Could not compile resources.py - the application will try again on first start."
    Write-Warn "To compile manually:  labelEarth_env\Scripts\pyside6-rcc.exe resources.qrc -o resources.py"
}

# ---------------------------------------------------------------------------
# Step 5 - SAM2 / SAM-HQ (optional)
# ---------------------------------------------------------------------------
if ($Sam) {
    Write-Header "Installing SAM2 / SAM-HQ support"

    # PyTorch DLLs need the Visual C++ Redistributable.
    $vcKey = Get-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" `
        -ErrorAction SilentlyContinue
    if ($vcKey -and $vcKey.PSObject.Properties['Installed'] -and $vcKey.Installed -eq 1) {
        Write-Ok "Visual C++ Redistributable present ($($vcKey.PSObject.Properties['Version'].Value))."
    } elseif (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Info "Installing Visual C++ Redistributable (required by PyTorch)..."
        & winget install --id Microsoft.VCRedist.2015+.x64 --exact --source winget --silent `
            --accept-package-agreements --accept-source-agreements | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Ok "VC++ Redistributable installed."
        } else {
            Write-Warn "winget could not install the VC++ Redistributable (exit code $LASTEXITCODE)."
            Write-Warn "If PyTorch fails to load, install: https://aka.ms/vs/17/release/vc_redist.x64.exe"
        }
    } else {
        Write-Warn "winget not available - skipping the VC++ Redistributable check."
        Write-Warn "If PyTorch fails to load, install: https://aka.ms/vs/17/release/vc_redist.x64.exe"
    }

    # SAM2 is installed from GitHub - git must be available.
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-Warn "git not found. Attempting to install it via winget..."
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            & winget install --id Git.Git --exact --source winget --silent `
                --accept-package-agreements --accept-source-agreements
            Update-SessionPath
        }
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
            Write-Err "git is required to install SAM2 but could not be found or installed."
            Write-Err "Install Git for Windows from https://git-scm.com/download/win"
            Write-Err "then rerun: powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam"
            exit 1
        }
        Write-Ok "git installed: $(& git --version)"
    }

    if (-not $TorchIndex) {
        $TorchIndex = Get-TorchIndex
        if ($TorchIndex -eq "cpu") {
            if (Get-Command "nvidia-smi" -ErrorAction SilentlyContinue) {
                Write-Warn "NVIDIA driver too old for current PyTorch CUDA builds (needs CUDA >= 12.6)."
                Write-Warn "Installing CPU-only PyTorch. Update the driver and rerun with -Sam to use the GPU."
            } else {
                Write-Warn "No NVIDIA GPU detected - installing CPU-only PyTorch."
            }
        } else {
            Write-Info "NVIDIA GPU detected - using PyTorch index $TorchIndex."
        }
    }

    # PyPI only has CPU builds of PyTorch for Windows: always use the PyTorch index.
    Write-Info "Installing PyTorch ($TorchIndex)..."
    Invoke-Native -Exe $VenvPython -What "PyTorch installation" -Arguments @(
        "-m", "pip", "install", "torch", "torchvision", "--index-url", "$TorchIndexBase/$TorchIndex")

    # --no-build-isolation: build SAM2 against the PyTorch installed above;
    # an isolated build would download another PyTorch just to build.
    # SAM2_BUILD_CUDA=0: skip the optional CUDA extension, which needs the
    # CUDA toolkit and is not used by the image predictor.
    Write-Info "Installing SAM2 from GitHub..."
    $env:SAM2_BUILD_CUDA = "0"
    Invoke-Native -Exe $VenvPython -What "SAM2 installation" -Arguments @(
        "-m", "pip", "install", "--no-build-isolation", $Sam2Url)

    Write-Info "Installing SAM-HQ, timm and huggingface_hub (the [sam] extra)..."
    Invoke-Native -Exe $VenvPython -Arguments @("-m", "pip", "install", "-e", ".[gui,sam]") -What "pip install -e .[gui,sam]"

    Write-Ok "SAM2 / SAM-HQ installed."
} else {
    Write-Info "SAM2 not installed. To add AI segmentation later:"
    Write-Info "  powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam"
}

# ---------------------------------------------------------------------------
# Step 6 - Create launch scripts
# ---------------------------------------------------------------------------
Write-Header "Creating launch scripts"

# ASCII encoding: in Windows PowerShell 5.1 "-Encoding UTF8" writes a byte
# order mark, which cmd.exe reads as part of the first command ("@echo off").
$batContent = @"
@echo off
REM LabelEarth launcher - Windows
REM Generated by install_windows.ps1

cd /d "%~dp0"
"%~dp0labelEarth_env\Scripts\python.exe" labelEarth.py %*
if errorlevel 1 pause
"@
# cmd.exe expects CRLF line endings (this script may have been checked out with LF).
($batContent -replace "`r?`n", "`r`n") | Set-Content -Path (Join-Path $RepoDir "launch_labelearth.bat") -Encoding Ascii
Write-Ok "Created launch_labelearth.bat"

$ps1Content = @"
# LabelEarth launcher - Windows (PowerShell)
# Generated by install_windows.ps1
Set-Location `$PSScriptRoot
& "`$PSScriptRoot\labelEarth_env\Scripts\python.exe" labelEarth.py @args
"@
$ps1Content | Set-Content -Path (Join-Path $RepoDir "launch_labelearth.ps1") -Encoding Ascii
Write-Ok "Created launch_labelearth.ps1"

# ---------------------------------------------------------------------------
# Step 7 - Verify installation
# ---------------------------------------------------------------------------
Write-Header "Verifying installation"

$verifyScript = @"
import importlib, os, sys, warnings

warnings.simplefilter("ignore")  # timm prints registry warnings on import

checks = [
    ("numpy",               "NumPy"),
    ("rasterio",            "rasterio"),
    ("geopandas",           "GeoPandas"),
    ("shapely",             "Shapely"),
    ("pyproj",              "pyproj"),
    ("cv2",                 "OpenCV"),
    ("PIL",                 "Pillow"),
    ("PySide6.QtCore",      "PySide6"),
    ("PySide6.QtWidgets",   "PySide6.QtWidgets"),
]
sam_checks = [
    ("torch",               "PyTorch"),
    ("sam2",                "SAM2"),
    ("segment_anything_hq", "SAM-HQ"),
    ("huggingface_hub",     "huggingface_hub"),
]
require_sam = os.environ.get("LE_REQUIRE_SAM") == "1"

failed = []
for mod, name in checks + sam_checks:
    required = (mod, name) in checks or require_sam
    try:
        importlib.import_module(mod)
        print(f"  OK   {name}")
    except Exception as e:  # ImportError, or OSError from a DLL load failure
        if required:
            print(f"  FAIL {name}: {e}")
            failed.append(name)
            if "1114" in str(e):
                print("       An old MSVC runtime (msvcp140.dll) was loaded - usually the one")
                print("       of a conda Python. Install Python 3.12 from python.org and rerun")
                print("       the installer with -Clean.")
        else:
            if isinstance(e, ModuleNotFoundError):
                print(f"  --   {name} (optional - not installed)")
            else:
                print(f"  --   {name} (optional - installed but fails to load: {e})")

if require_sam:
    import torch
    print(f"\n  PyTorch {torch.__version__}, CUDA available: {torch.cuda.is_available()}")

if failed:
    print(f"\nFailed: {', '.join(failed)}", file=sys.stderr)
    sys.exit(1)
print("\nAll required packages OK.")
"@

$tmpScript = Join-Path $env:TEMP "le_verify.py"
$verifyScript | Set-Content -Path $tmpScript -Encoding Ascii
$env:LE_REQUIRE_SAM = if ($Sam) { "1" } else { "0" }

Invoke-Native -Exe $VenvPython -Arguments @($tmpScript) -What "Verification"
Remove-Item $tmpScript -ErrorAction SilentlyContinue
Write-Ok "Verification passed."

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
Write-Header "Installation complete"

Write-Host ""
Write-Host "LabelEarth is ready." -ForegroundColor Green
Write-Host ""
Write-Host "  Launch the application:" -ForegroundColor White
Write-Host "    Double-click  launch_labelearth.bat" -ForegroundColor Cyan
Write-Host "    - or -"
Write-Host "    powershell -ExecutionPolicy Bypass -File launch_labelearth.ps1" -ForegroundColor Cyan
Write-Host ""
if ($Sam) {
    Write-Host "  Model weights are downloaded on first use. To fetch them in advance:" -ForegroundColor White
    Write-Host "    .\labelEarth_env\Scripts\python.exe download_weights.py" -ForegroundColor Cyan
} else {
    Write-Host "  To add SAM2 AI segmentation later:" -ForegroundColor White
    Write-Host "    powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam" -ForegroundColor Cyan
}
Write-Host ""
Write-Host "  Full documentation:" -ForegroundColor White
Write-Host "    docs\USER_MANUAL.md  (section 2)" -ForegroundColor Cyan
Write-Host ""
