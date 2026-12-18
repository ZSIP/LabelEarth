#!/usr/bin/env bash
# =============================================================================
# LabelEarth — Linux / WSL2 Installer
# =============================================================================
# Supported platforms:
#   • Ubuntu 22.04 / 24.04 (native and WSL2)
#   • Debian 12+
#   • Fedora, openSUSE and other apt/dnf/zypper distros — best effort
#
# What this script does:
#   1. Installs the system libraries needed by the PySide6 wheels (XCB / X11)
#      and, if no Python >= 3.10 is present, Python 3.12 (deadsnakes PPA on Ubuntu)
#   2. Creates (or reuses) the virtual environment ./labelEarth_env/
#   3. Installs the Python packages of the pyproject.toml [gui] extra
#   4. Compiles Qt resources (resources.qrc → resources.py)
#   5. Optionally installs PyTorch, SAM2 and SAM-HQ (the [sam] extra)
#   6. Writes Qt/X11 environment variables into the venv activation script
#   7. Verifies the installation
#
# Usage:
#   bash install_linux.sh                 # GUI + geo dependencies
#   bash install_linux.sh --sam           # + SAM2 / SAM-HQ (CUDA build if an NVIDIA GPU is found)
#   bash install_linux.sh --cpu-only      # + SAM2 / SAM-HQ with CPU-only PyTorch
#   bash install_linux.sh --sam --torch-index=cu126   # force a PyTorch wheel index
#                                         #   (cpu, cu126, cu128, cu130)
#   bash install_linux.sh --skip-sys      # skip the apt/dnf/zypper step
#   bash install_linux.sh --clean         # delete and recreate labelEarth_env/
#
# After installation:
#   ./launch_labelearth.sh
# =============================================================================

set -euo pipefail

# SAM2 is not published on PyPI by Meta; it is installed from GitHub at a
# fixed commit so that every installation gets the same code.
SAM2_URL="git+https://github.com/facebookresearch/sam2.git@2b90b9f5ceec907a1c18123530e92e794ad901a4"
TORCH_INDEX_BASE="https://download.pytorch.org/whl"

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
OPT_SAM=0
OPT_CPU_ONLY=0
OPT_SKIP_SYS=0
OPT_CLEAN=0
OPT_TORCH_INDEX=""

for arg in "$@"; do
    case "$arg" in
        --sam)       OPT_SAM=1 ;;
        --cpu-only)  OPT_SAM=1; OPT_CPU_ONLY=1 ;;
        --skip-sys)  OPT_SKIP_SYS=1 ;;
        --clean)     OPT_CLEAN=1 ;;
        --torch-index=*)
            OPT_SAM=1
            OPT_TORCH_INDEX="${arg#*=}"
            case "$OPT_TORCH_INDEX" in
                cpu|cu126|cu128|cu130) ;;
                *) echo "Unknown PyTorch index: $OPT_TORCH_INDEX (use cpu, cu126, cu128 or cu130)" >&2
                   exit 1 ;;
            esac
            ;;
        -h|--help)
            sed -n '3,30p' "$0" | sed 's/^# \{0,2\}//'
            exit 0
            ;;
        *)
            echo "Unknown argument: $arg  (use --help for usage)" >&2
            exit 1
            ;;
    esac
done
if [[ "$OPT_CPU_ONLY" -eq 1 ]]; then
    OPT_TORCH_INDEX="cpu"
fi

# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

info()    { echo -e "${BLUE}[INFO]${NC}    $*"; }
success() { echo -e "${GREEN}[OK]${NC}      $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}    $*"; }
error()   { echo -e "${RED}[ERROR]${NC}   $*" >&2; }
header()  { echo -e "\n${BOLD}${CYAN}>>> $* ${NC}"; echo -e "${CYAN}$(printf '─%.0s' {1..72})${NC}"; }

trap 'error "Installation failed (line $LINENO). See the messages above."' ERR

# ---------------------------------------------------------------------------
# Directory guard
# ---------------------------------------------------------------------------
if [[ ! -f "labelEarth.py" || ! -f "pyproject.toml" ]]; then
    error "Run this script from the labelEarth repository root."
    error "Expected: labelEarth.py and pyproject.toml in the current directory."
    exit 1
fi

REPO_DIR="$(pwd)"
VENV_DIR="$REPO_DIR/labelEarth_env"

# ---------------------------------------------------------------------------
# Detect environment
# ---------------------------------------------------------------------------
header "Detecting environment"

IS_WSL=0
IS_UBUNTU=0
PKG_MANAGER=""

if grep -qiE "(Microsoft|WSL)" /proc/version 2>/dev/null; then
    IS_WSL=1
    info "WSL2 environment detected."
else
    info "Native Linux environment detected."
fi

if command -v apt-get &>/dev/null; then
    PKG_MANAGER="apt"
    if grep -qi "ubuntu" /etc/os-release 2>/dev/null; then
        IS_UBUNTU=1
        info "Package manager: apt (Ubuntu)"
    else
        info "Package manager: apt (Debian/derivative)"
    fi
elif command -v dnf &>/dev/null; then
    PKG_MANAGER="dnf"
    info "Package manager: dnf (Fedora/RHEL)"
elif command -v zypper &>/dev/null; then
    PKG_MANAGER="zypper"
    info "Package manager: zypper (openSUSE)"
else
    warn "Could not detect package manager. System package installation will be skipped."
    warn "Ensure the XCB/X11 libraries and Python >= 3.10 are installed manually."
    OPT_SKIP_SYS=1
fi

# ---------------------------------------------------------------------------
# Helper: find a Python interpreter >= 3.10.  The versions tested in CI
# (3.12, 3.10) and 3.11 come first; plain python3 is the last resort.
# ---------------------------------------------------------------------------
find_python() {
    local candidate ver major minor
    for candidate in python3.12 python3.11 python3.10 python3.13 python3; do
        if command -v "$candidate" &>/dev/null; then
            ver=$("$candidate" -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>/dev/null || true)
            IFS='.' read -r major minor <<< "$ver"
            if [[ "${major:-0}" -eq 3 && "${minor:-0}" -ge 10 ]]; then
                echo "$candidate"
                return 0
            fi
        fi
    done
    return 1
}

# ---------------------------------------------------------------------------
# Step 1 — System packages
# ---------------------------------------------------------------------------
# PySide6, rasterio, geopandas, pyproj and shapely are installed as wheels that
# bundle Qt, GDAL, GEOS and PROJ, so only the libraries the bundled Qt loads
# from the system (XCB, X11, OpenGL, fonts) are needed here.
if [[ "$OPT_SKIP_SYS" -eq 0 ]]; then
    header "Installing system packages"

    if [[ "$PKG_MANAGER" == "apt" ]]; then
        info "Updating apt package lists…"
        sudo apt-get update -qq

        info "Installing base tools…"
        sudo apt-get install -y --no-install-recommends \
            build-essential git curl ca-certificates

        # ---- Python >= 3.10 ----
        if ! PY_SYS=$(find_python); then
            if [[ "$IS_UBUNTU" -eq 1 ]]; then
                info "No Python >= 3.10 found — installing Python 3.12 from the deadsnakes PPA…"
                sudo apt-get install -y --no-install-recommends software-properties-common
                sudo add-apt-repository -y ppa:deadsnakes/ppa
                sudo apt-get update -qq
                sudo apt-get install -y --no-install-recommends \
                    python3.12 python3.12-venv python3.12-dev
                PY_SYS=python3.12
            else
                error "No Python >= 3.10 found and this distribution has no deadsnakes PPA."
                error "Install Python 3.10 or newer, then rerun this script."
                exit 1
            fi
        fi
        # venv/ensurepip ship as a separate package on Debian/Ubuntu
        # (python3-venv for the default python3, python3.X-venv otherwise).
        sudo apt-get install -y --no-install-recommends "${PY_SYS}-venv" \
            || warn "Could not install ${PY_SYS}-venv; venv creation may fail."

        # ---- XCB / X11 libraries loaded by the Qt in the PySide6 wheel ----
        info "Installing XCB / X11 libraries…"
        sudo apt-get install -y --no-install-recommends \
            libxcb1 libxcb-xinerama0 libxcb-cursor0 libxcb-randr0 \
            libxcb-render-util0 libxcb-icccm4 libxcb-image0 \
            libxcb-keysyms1 libxcb-util1 libxcb-shape0 libxcb-xkb1 libxcb-xfixes0 \
            libxkbcommon-x11-0 libxkbcommon0 \
            libx11-xcb1 libx11-6 libxrender1 libxi6 libxext6 \
            libdbus-1-3 libglib2.0-0 libfontconfig1 libgl1 libegl1 \
            || warn "Some XCB/X11 packages could not be installed (may already be present)."

        # ---- X11 tools and fonts (WSL2 / remote sessions) ----
        info "Installing X11 utilities and fonts…"
        sudo apt-get install -y --no-install-recommends \
            x11-xserver-utils xauth fonts-dejavu-core \
            || true

        success "apt packages installed."

    elif [[ "$PKG_MANAGER" == "dnf" ]]; then
        info "Installing Fedora/RHEL packages…"
        sudo dnf install -y \
            gcc gcc-c++ make git curl \
            python3 python3-devel python3-pip \
            libxcb xcb-util xcb-util-image xcb-util-keysyms xcb-util-renderutil \
            xcb-util-wm xcb-util-cursor libxkbcommon-x11 \
            mesa-libGL mesa-libEGL fontconfig dejavu-sans-fonts \
            || warn "Some packages could not be installed."
        success "dnf packages installed."

    elif [[ "$PKG_MANAGER" == "zypper" ]]; then
        info "Installing openSUSE packages…"
        sudo zypper install -y --no-recommends \
            gcc gcc-c++ make git curl \
            python311 python311-devel python311-pip \
            libxcb1 libxcb-util1 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
            libxcb-icccm4 libxcb-xinerama0 libxcb-cursor0 libxkbcommon-x11-0 \
            Mesa-libGL1 Mesa-libEGL1 fontconfig dejavu-fonts \
            || warn "Some packages could not be installed."
        success "zypper packages installed."
    fi
fi  # OPT_SKIP_SYS

# ---------------------------------------------------------------------------
# Step 2 — Locate Python interpreter
# ---------------------------------------------------------------------------
header "Locating Python interpreter"

PYTHON_BIN=""
if PYTHON_BIN=$(find_python); then
    PY_VER=$("$PYTHON_BIN" -c "import sys; print('%d.%d.%d' % sys.version_info[:3])")
    success "Using $PYTHON_BIN  (Python $PY_VER)"
else
    error "No suitable Python 3.10+ interpreter found."
    error "Install Python 3.10 or newer and rerun (add --skip-sys if the system"
    error "packages are already installed)."
    exit 1
fi

# ---------------------------------------------------------------------------
# Step 3 — Create (or reuse) the virtual environment
# ---------------------------------------------------------------------------
header "Preparing virtual environment ./labelEarth_env/"

if [[ -d "$VENV_DIR" ]]; then
    if [[ "$OPT_CLEAN" -eq 1 ]]; then
        warn "--clean given — deleting the existing virtual environment."
        rm -rf "$VENV_DIR"
    elif "$VENV_DIR/bin/python" -c "import sys; sys.exit(sys.version_info < (3, 10))" &>/dev/null; then
        info "Reusing the existing virtual environment (use --clean to recreate it)."
    else
        warn "Existing virtual environment is broken or older than Python 3.10 — recreating it."
        rm -rf "$VENV_DIR"
    fi
fi

if [[ ! -d "$VENV_DIR" ]]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
fi
# shellcheck source=/dev/null
source "$VENV_DIR/bin/activate"

info "Upgrading pip / setuptools / wheel inside venv…"
python -m pip install --upgrade pip "setuptools>=77" wheel

success "Virtual environment ready: $VENV_DIR  ($(python --version))"

# ---------------------------------------------------------------------------
# Step 4 — Install Python packages
# ---------------------------------------------------------------------------
header "Installing Python packages  (GUI + geo extras)"

info "Running: pip install -e '.[gui]'"
python -m pip install -e ".[gui]"

# Older LabelEarth versions used PyQt5; it is not needed any more.
if python -m pip show PyQt5 &>/dev/null; then
    info "Removing PyQt5 left over from an older LabelEarth installation…"
    python -m pip uninstall -y PyQt5 PyQt5-Qt5 PyQt5-sip \
        || warn "Could not remove PyQt5 (it is not used by LabelEarth any more)."
fi

success "Core packages installed."

# ---------------------------------------------------------------------------
# Step 4b — Compile Qt resources for the installed Qt version
# ---------------------------------------------------------------------------
# resources.py is not stored in the repository: it is generated from
# resources.qrc.  Compiling it with the venv's own pyside6-rcc makes it match
# the installed PySide6 (a resources.py built for PyQt5 is not usable: it would
# load PyQt5 next to PySide6).  If this step fails, the application compiles
# the resources itself on first start.
header "Compiling Qt resources"

if "$VENV_DIR/bin/pyside6-rcc" resources.qrc -o resources.py; then
    success "Qt resources compiled (resources.py)."
else
    warn "Could not compile resources.py — the application will try again on first start."
    warn "To compile manually:  $VENV_DIR/bin/pyside6-rcc resources.qrc -o resources.py"
fi

# ---------------------------------------------------------------------------
# Step 5 — SAM2 / SAM-HQ (optional)
# ---------------------------------------------------------------------------
# Picks the PyTorch wheel index for the NVIDIA driver and GPU found by
# nvidia-smi.  PyTorch wheels bundle the CUDA runtime, so only the driver
# matters (nvcc / the CUDA toolkit are not needed).
#   cu130 — driver with CUDA >= 13.0 and a GPU of compute capability >= 7.5
#   cu128 — Blackwell GPUs (compute capability >= 10) with a CUDA 12.8 driver
#   cu126 — driver with CUDA >= 12.6 (also older GPUs: Maxwell … Volta)
#   cpu   — no NVIDIA GPU, or a driver older than CUDA 12.6
detect_torch_index() {
    if ! command -v nvidia-smi &>/dev/null; then
        echo cpu; return
    fi
    local drv_cuda cc
    drv_cuda=$(nvidia-smi 2>/dev/null | grep -oE 'CUDA[A-Za-z ]*Version: *[0-9]+\.[0-9]+' \
               | grep -oE '[0-9]+\.[0-9]+$' | head -1 || true)
    cc=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | tr -d ' ' || true)
    python - "$drv_cuda" "$cc" << 'PY'
import sys

def ver(text):
    try:
        return tuple(int(p) for p in text.split(".")[:2])
    except ValueError:
        return None

drv, cc = ver(sys.argv[1]), ver(sys.argv[2])
if drv is None:
    print("cpu")
elif drv >= (13, 0) and (cc is None or cc >= (7, 5)):
    print("cu130")
elif cc is not None and cc >= (10, 0) and drv >= (12, 8):
    print("cu128")
elif drv >= (12, 6):
    print("cu126")
else:
    print("cpu")
PY
}

if [[ "$OPT_SAM" -eq 1 ]]; then
    header "Installing SAM2 / SAM-HQ support"

    if ! command -v git &>/dev/null; then
        error "git is required to install SAM2 (from GitHub). Install git and rerun."
        exit 1
    fi

    TORCH_INDEX="$OPT_TORCH_INDEX"
    if [[ -z "$TORCH_INDEX" ]]; then
        TORCH_INDEX=$(detect_torch_index)
        if [[ "$TORCH_INDEX" == "cpu" ]]; then
            if command -v nvidia-smi &>/dev/null; then
                warn "NVIDIA driver too old for current PyTorch CUDA builds (needs CUDA >= 12.6)."
                warn "Installing CPU-only PyTorch. Update the driver and rerun with --sam to use the GPU."
            else
                warn "No NVIDIA GPU detected — installing CPU-only PyTorch."
            fi
        else
            info "NVIDIA GPU detected — using PyTorch index $TORCH_INDEX."
        fi
    fi

    info "Installing PyTorch ($TORCH_INDEX)…"
    python -m pip install torch torchvision --index-url "$TORCH_INDEX_BASE/$TORCH_INDEX"

    # --no-build-isolation: build SAM2 against the PyTorch installed above;
    # an isolated build would download another (CUDA) PyTorch just to build.
    # SAM2_BUILD_CUDA=0: skip the optional CUDA extension, which needs nvcc
    # and is not used by the image predictor.
    info "Installing SAM2 from GitHub…"
    SAM2_BUILD_CUDA=0 python -m pip install --no-build-isolation "$SAM2_URL"

    info "Installing SAM-HQ, timm and huggingface_hub (the [sam] extra)…"
    python -m pip install -e ".[gui,sam]"

    success "SAM2 / SAM-HQ installed."
else
    info "SAM2 not installed. Run with --sam to add AI segmentation support later:"
    info "  bash install_linux.sh --sam"
fi

# ---------------------------------------------------------------------------
# Step 6 — Qt / X11 environment variables
# ---------------------------------------------------------------------------
header "Configuring Qt / X11 environment"

ACTIVATE_D="$VENV_DIR/bin/activate.d"
mkdir -p "$ACTIVATE_D"
ENV_SCRIPT="$ACTIVATE_D/labelearth_qt.sh"

cat > "$ENV_SCRIPT" << 'QTENV'
# LabelEarth — Qt/X11 environment (auto-sourced on venv activation)
# X11 (xcb) by default; LABELEARTH_QPA=wayland tries native Wayland (e.g. WSLg).
export QT_QPA_PLATFORM="${LABELEARTH_QPA:-xcb}"

# DISPLAY is set by the desktop session, by WSLg and by ssh -X.  Only when it
# is missing on WSL2 (no WSLg) route X11 to an X server (e.g. VcXsrv) on the
# Windows host; indirect GLX rendering is needed for that setup only.
if [ -z "${DISPLAY:-}" ] && grep -qiE "(Microsoft|WSL)" /proc/version 2>/dev/null; then
    _LE_HOST_IP=$(ip route show default 2>/dev/null | awk '{print $3; exit}')
    export DISPLAY="${_LE_HOST_IP:-localhost}:0.0"
    export LIBGL_ALWAYS_INDIRECT=1
    unset _LE_HOST_IP
fi
QTENV

# Hook into the main activate script if not already present
ACTIVATE_SCRIPT="$VENV_DIR/bin/activate"
if ! grep -q "activate.d/labelearth_qt.sh" "$ACTIVATE_SCRIPT"; then
    cat >> "$ACTIVATE_SCRIPT" << 'HOOK'

# --- LabelEarth Qt/X11 env hook ---
if [ -f "${VIRTUAL_ENV}/bin/activate.d/labelearth_qt.sh" ]; then
    # shellcheck source=/dev/null
    . "${VIRTUAL_ENV}/bin/activate.d/labelearth_qt.sh"
fi
HOOK
fi

success "Qt/X11 environment script written to $ENV_SCRIPT"
if [[ "$IS_WSL" -eq 1 && ! -d /mnt/wslg ]]; then
    warn "WSL2 without WSLg — you must start an X11 server on Windows before launching."
    warn "Recommended: VcXsrv (free) — see docs/WSL2_X11_Troubleshooting.md"
fi

# ---------------------------------------------------------------------------
# Step 7 — Verify installation
# ---------------------------------------------------------------------------
header "Verifying installation"

LE_REQUIRE_SAM="$OPT_SAM" python - << 'PYTEST'
import importlib, os, sys, warnings

warnings.simplefilter("ignore")  # timm prints registry warnings on import

checks = [
    ("numpy",                  "NumPy"),
    ("rasterio",               "rasterio"),
    ("geopandas",              "GeoPandas"),
    ("shapely",                "Shapely"),
    ("pyproj",                 "pyproj"),
    ("cv2",                    "OpenCV"),
    ("PIL",                    "Pillow"),
    ("PySide6.QtCore",         "PySide6"),
    ("PySide6.QtWidgets",      "PySide6.QtWidgets"),
]
sam_checks = [
    ("torch",                  "PyTorch"),
    ("sam2",                   "SAM2"),
    ("segment_anything_hq",    "SAM-HQ"),
    ("huggingface_hub",        "huggingface_hub"),
]
require_sam = os.environ.get("LE_REQUIRE_SAM") == "1"

failed = []
for mod, name in checks + sam_checks:
    required = (mod, name) in checks or require_sam
    try:
        importlib.import_module(mod)
        print(f"  ✓  {name}")
    except Exception as e:  # ImportError, or OSError from a broken native library
        if required:
            print(f"  ✗  {name}: {e}")
            failed.append(name)
        else:
            if isinstance(e, ModuleNotFoundError):
                print(f"  –  {name} (optional - not installed)")
            else:
                print(f"  –  {name} (optional - installed but fails to load: {e})")

if require_sam:
    import torch
    print(f"\n  PyTorch {torch.__version__}, CUDA available: {torch.cuda.is_available()}")

if failed:
    print(f"\nFailed checks: {', '.join(failed)}", file=sys.stderr)
    sys.exit(1)
print("\nAll required packages OK.")
PYTEST

success "Installation verification passed."

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
header "Installation complete"

echo -e "${GREEN}${BOLD}LabelEarth is ready.${NC}"
echo
echo -e "  ${BOLD}Launch the application:${NC}"
echo -e "    ${CYAN}./launch_labelearth.sh${NC}"
echo
echo -e "  ${BOLD}Or manually:${NC}"
echo -e "    ${CYAN}source labelEarth_env/bin/activate${NC}"
echo -e "    ${CYAN}python labelEarth.py${NC}"
echo
if [[ "$OPT_SAM" -eq 1 ]]; then
    echo -e "  ${BOLD}Model weights are downloaded on first use. To fetch them in advance:${NC}"
    echo -e "    ${CYAN}source labelEarth_env/bin/activate${NC}"
    echo -e "    ${CYAN}python download_weights.py${NC}"
    echo
else
    echo -e "  ${BOLD}To add SAM2 AI segmentation later:${NC}"
    echo -e "    ${CYAN}bash install_linux.sh --sam${NC}"
    echo
fi
if [[ "$IS_WSL" -eq 1 && ! -d /mnt/wslg ]]; then
    echo -e "  ${YELLOW}${BOLD}WSL2 — X11 server required on Windows:${NC}"
    echo -e "    See ${CYAN}docs/WSL2_X11_Troubleshooting.md${NC} for setup instructions."
    echo
fi
echo -e "  ${BOLD}Troubleshooting:${NC}"
echo -e "    ${CYAN}docs/WSL2_X11_Troubleshooting.md${NC}"
echo -e "    ${CYAN}docs/USER_MANUAL.md${NC}  section 2"
