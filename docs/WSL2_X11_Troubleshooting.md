# Running LabelEarth under WSL2 / X11 — setup and troubleshooting

This guide covers the display setup for the LabelEarth GUI on Linux and WSL2.
On native Windows nothing here is needed: PySide6 uses the Windows platform plugin.

The steps below assume the standard installation:

```bash
bash install_linux.sh      # system libraries, labelEarth_env/ venv, Python packages
./launch_labelearth.sh     # activates the venv, sets up the display, starts the GUI
```

Always start the GUI with `./launch_labelearth.sh` (or `python labelEarth.py` inside
the activated `labelEarth_env`). Do not replace the launcher with your own script.

---

## 1. Which setup do I need?

| Environment | What to do |
|-------------|------------|
| **Windows 11, WSL2 with WSLg** (`/mnt/wslg` exists) | Nothing. WSLg provides the display and sets `DISPLAY` itself. |
| **Windows 10, or WSL2 without WSLg** | Run an X server on Windows (section 2). The launcher points `DISPLAY` at the Windows host. |
| **Native Linux desktop** | Nothing; the desktop session sets `DISPLAY`. |
| **Remote Linux over SSH** | Connect with `ssh -X` (or `-Y`). If `DISPLAY` is empty, the launcher uses `:10.0`. |

Check for WSLg:

```bash
ls /mnt/wslg && echo "WSLg available"
```

If WSLg is missing on Windows 11, update WSL from PowerShell: `wsl --update`, then `wsl --shutdown`.

---

## 2. X server on Windows (only without WSLg)

1. Install [VcXsrv](https://sourceforge.net/projects/vcxsrv/) (free) or [X410](https://x410.dev/).
2. Start **XLaunch** with: *Multiple windows*, *Start no client*, and
   **Disable access control** checked.
3. Allow VcXsrv in Windows Defender Firewall for private networks
   (the WSL2 network is treated as a separate network).
4. In WSL, start LabelEarth with `./launch_labelearth.sh`.

When `DISPLAY` is empty, the launcher (and `labelEarth_env/bin/activate`, which
`install_linux.sh` extends) sets it to the Windows host, i.e. the default gateway
of the WSL2 network:

```bash
export DISPLAY=$(ip route show default | awk '{print $3; exit}'):0.0
```

Do not derive the address from `/etc/resolv.conf` or `hostname -I`: the first fails
with a custom DNS or `networkingMode=mirrored`, the second returns the WSL address,
not the Windows host.

Test the connection (`x11-xserver-utils` is installed by `install_linux.sh`):

```bash
xset q          # prints the X server settings if DISPLAY works
```

---

## 3. Common errors

### `qt.qpa.plugin: Could not load the Qt platform plugin "xcb"`

The XCB libraries used by the Qt bundled in the PySide6 wheels are missing.
Rerun the installer **without** `--skip-sys`:

```bash
bash install_linux.sh
```

On Ubuntu/Debian it installs, among others, `libxcb-xinerama0`, `libxcb-cursor0`,
`libxkbcommon-x11-0`, `libx11-xcb1`, `libgl1` and `libegl1`.

To see which library is missing:

```bash
QT_DEBUG_PLUGINS=1 ./launch_labelearth.sh 2>&1 | grep -i "cannot load\|not found"
```

Do **not** set `QT_PLUGIN_PATH` or `QT_QPA_PLATFORM_PLUGIN_PATH` to the system Qt
plugins (e.g. `/usr/lib/x86_64-linux-gnu/qt6/plugins`), and do not install the system
`python3-pyside6` or Qt packages for it. PySide6 from pip brings its own Qt; mixing it with the system Qt is
a common cause of this error. Unset these variables if they are set in `~/.bashrc`.

### `cannot connect to X server` / `could not connect to display`

- WSLg: check that `/mnt/wslg` exists and run `wsl --shutdown` from PowerShell to restart WSL.
- X server: check that VcXsrv is running with *Disable access control*, that the
  firewall allows it, and that `echo $DISPLAY` shows the Windows host address
  (e.g. `172.x.x.1:0.0`).

### `QStandardPaths: wrong permissions on runtime directory`

The launcher sets `XDG_RUNTIME_DIR=/tmp/labelearth-runtime` with permissions 0700.
If you start `labelEarth.py` directly, set it yourself:

```bash
export XDG_RUNTIME_DIR=/tmp/labelearth-runtime
mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
```

### Black or empty window, OpenGL errors

Try software rendering:

```bash
LIBGL_ALWAYS_SOFTWARE=1 QT_OPENGL=software ./launch_labelearth.sh
```

### Missing icons or texts in the GUI

`resources.py` is generated from `resources.qrc`. The launcher regenerates it on
each start; you can also run `pyside6-rcc -o resources.py resources.qrc` inside the venv.
A `resources.py` built by `pyrcc5` for an older (PyQt5) LabelEarth is detected and
rebuilt automatically.

### Flickering dialogs or slow redraws under WSLg

By default the GUI uses X11 (`xcb`), which WSLg runs through XWayland. With Qt 6 you
can try the native Wayland backend of WSLg instead:

```bash
LABELEARTH_QPA=wayland ./launch_labelearth.sh
```

Under Wayland an application cannot position its own windows, so dialogs may open
in a different place. If it works worse, start without the variable (X11 again).
Slow directory listings usually come from data on the Windows drives (`/mnt/c`,
`/mnt/e`, …), which WSL2 reaches over a network protocol: keep large datasets on
the WSL file system (e.g. under `~`) or run LabelEarth natively on Windows.

---

## 4. Diagnostic summary

Run inside the activated `labelEarth_env` and include the output in bug reports:

```bash
echo "DISPLAY=$DISPLAY  QT_QPA_PLATFORM=$QT_QPA_PLATFORM"
ls -d /mnt/wslg 2>/dev/null || echo "no WSLg"
python -c "import PySide6, PySide6.QtCore as c; print('Qt', c.qVersion(), 'PySide6', PySide6.__version__)"
xset q >/dev/null 2>&1 && echo "X11 OK" || echo "X11 connection failed"
```
