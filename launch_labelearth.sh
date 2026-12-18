#!/bin/bash

# Comprehensive launch script for LabelEarth with Qt/X11 troubleshooting

echo "=== LabelEarth Qt/X11 Launcher ==="

# Function to check if a command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Function to test X11 connection
test_x11() {
    if [ -z "$DISPLAY" ]; then
        echo "❌ DISPLAY variable not set"
        return 1
    fi
    
    if command_exists xset; then
        if xset q >/dev/null 2>&1; then
            echo "✅ X11 connection working"
            return 0
        else
            echo "❌ Cannot connect to X11 display: $DISPLAY"
            return 1
        fi
    else
        echo "⚠️  xset not available, cannot test X11 connection"
        return 0
    fi
}

# Auto-detect environment and set appropriate variables
setup_environment() {
    echo "--- Environment Setup ---"
    
    # Qt platform plugin: X11 (xcb) by default; LABELEARTH_QPA=wayland tries
    # native Wayland (e.g. under WSLg) instead.
    local qpa="${LABELEARTH_QPA:-xcb}"

    # Qt on WSL requires a private XDG runtime dir with 0700 permissions.
    # /mnt/wslg/runtime-dir is often 0777, which makes Qt refuse to use it.
    export XDG_RUNTIME_DIR="/tmp/labelearth-runtime"
    mkdir -p "$XDG_RUNTIME_DIR"
    chmod 700 "$XDG_RUNTIME_DIR"

    if [ -n "$DISPLAY" ] && [ "$DISPLAY" = ":0" ]; then
        export DISPLAY=:0
    fi
    
    # Check if we're in WSL
    if grep -qEi "(Microsoft|WSL)" /proc/version 2>/dev/null; then
        echo "🐧 Detected WSL environment"
        export QT_QPA_PLATFORM="$qpa"
        if [ -z "$DISPLAY" ]; then
            # No WSLg: use an X server (e.g. VcXsrv) on the Windows host,
            # which is the default gateway of the WSL2 network.
            HOST_IP=$(ip route show default 2>/dev/null | awk '{print $3; exit}')
            export DISPLAY="${HOST_IP:-localhost}:0.0"
            export LIBGL_ALWAYS_INDIRECT=1
            echo "🔧 Set DISPLAY=$DISPLAY (X server on the Windows host)"
        else
            # WSLg or an already configured X server
            unset LIBGL_ALWAYS_INDIRECT
        fi
    else
        export QT_QPA_PLATFORM="$qpa"
    fi
    
    # Check if we're connected via SSH
    if [ -n "$SSH_CLIENT" ] || [ -n "$SSH_TTY" ]; then
        echo "🔗 Detected SSH connection"
        if [ -z "$DISPLAY" ]; then
            export DISPLAY=:10.0
            echo "🔧 Set DISPLAY=$DISPLAY (SSH default)"
        fi
    fi
    
    echo "🔧 QT_QPA_PLATFORM=$QT_QPA_PLATFORM"
    echo "🔧 DISPLAY=$DISPLAY"
    echo "🔧 XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR"
}

# Try different fallback options
try_fallbacks() {
    echo "--- Trying Fallback Options ---"
    
    # Option 1: Software rendering
    echo "🔄 Trying software rendering..."
    export LIBGL_ALWAYS_SOFTWARE=1
    export QT_OPENGL=software
    
    # Option 2: Different platform plugins
    local platforms=("xcb" "wayland" "minimal")
    for platform in "${platforms[@]}"; do
        echo "🔄 Trying platform: $platform"
        export QT_QPA_PLATFORM=$platform
        
        if python3 -c "
import sys
sys.path.insert(0, '$(dirname $0)')
try:
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    print('✅ $platform platform works')
    exit(0)
except Exception as e:
    print('❌ $platform platform failed:', str(e))
    exit(1)
" 2>/dev/null; then
            echo "✅ Found working platform: $platform"
            break
        fi
    done
}

# Regenerate Qt resources before launching to avoid stale translations
regenerate_resources() {
    echo "--- Refreshing Qt resources ---"

    if [ -f "resources.qrc" ]; then
        if command_exists pyside6-rcc; then
            echo "🧩 Regenerating resources.py from resources.qrc"
            pyside6-rcc resources.qrc -o resources.py
        else
            echo "⚠️ pyside6-rcc not found; the application compiles resources.py on start"
        fi
    else
        echo "⚠️ resources.qrc not found; skipping resource regeneration"
    fi

    python3 - <<'PY'
import os
import sys

sys.path.insert(0, os.getcwd())
try:
    import resources
    from PySide6.QtCore import QFile, QIODevice, QCoreApplication

    app = QCoreApplication.instance() or QCoreApplication([])
    res = QFile(':/strings')
    if not res.exists():
        raise RuntimeError('Resource :/strings was not registered')
    if not res.open(QIODevice.ReadOnly):
        raise RuntimeError('Resource :/strings could not be opened')

    data = bytes(res.readAll()).decode('utf-8', 'replace')
    res.close()

    if 'boxLabelText' not in data:
        raise RuntimeError('Resource :/strings is missing boxLabelText')

    print('✅ Qt resources contain boxLabelText')
except Exception as exc:
    print(f'❌ Qt resource validation failed: {exc}')
    raise
PY
}

# Main execution
main() {
    cd "$(dirname "$0")"
    
    # Activate virtual environment FIRST if not already active
    if [ -z "$VIRTUAL_ENV" ]; then
        if [ -f "labelEarth_env/bin/activate" ]; then
            source "labelEarth_env/bin/activate"
        fi
    fi
    
    setup_environment
    
    echo "--- Testing Environment ---"
    test_x11
    
    # Test PySide6 import
    echo "🧪 Testing PySide6 import..."
    if python3 -c "from PySide6.QtWidgets import QApplication; print('✅ PySide6 import successful')" 2>/dev/null; then
        echo "✅ PySide6 imports successfully"
    else
        echo "❌ PySide6 import failed, trying fallbacks..."
        try_fallbacks
    fi

    regenerate_resources
    
    # Launch the application
    echo "--- Launching LabelEarth ---"

    echo "🚀 Starting LabelEarth..."
    python3 labelEarth.py "$@"
}

# Run main function
main "$@"