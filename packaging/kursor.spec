# PyInstaller spec: `pyinstaller packaging/kursor.spec` (run from the repo root).
# Windows -> dist/Kursor/Kursor.exe   macOS -> dist/Kursor.app
import sys
from pathlib import Path

root = Path(SPECPATH).parent
is_mac = sys.platform == "darwin"
is_win = sys.platform == "win32"
icon = str(root / "kursor" / "assets" / ("kursor.icns" if is_mac else "kursor.ico"))

a = Analysis(
    [str(root / "packaging" / "entry.py")],
    pathex=[str(root)],
    datas=[(str(root / "kursor" / "assets"), "kursor/assets")],
    # GTK/cairo are Linux-only; the frozen app always uses the Qt backend.
    hiddenimports=["kursor.qtui.app", "kursor.qtui.overlay", "kursor.qtui.settings",
                   "kursor.qtui.pixeleditor", "kursor.qtui.render", "kursor.qtui.chat",
                   "kursor.qtui.options", "kursor.qtui.shortcuts", "kursor.appcore",
                   "kursor.assistant", "kursor.hotkeys", "kursor.keys", "kursor.themes", "kursor.share",
                   "pygame",
                   "pynput.keyboard._win32", "pynput.keyboard._darwin",
                   "pynput.mouse._win32", "pynput.mouse._darwin"],
    excludes=["gi", "cairo", "tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml",
              "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Kursor", icon=icon,
          console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Kursor")

if is_mac:
    app = BUNDLE(
        coll, name="Kursor.app", icon=icon, bundle_identifier="app.kursor.overlay",
        info_plist={
            "CFBundleDisplayName": "Kursor",
            "CFBundleShortVersionString": "3.2.1",
            "LSUIElement": True,           # menu-bar app, no Dock icon
            "NSHighDPIRequired": False,
            "NSInputMonitoringUsageDescription":
                "Kursor ascolta i tasti solo per confrontarli con le tue scorciatoie (cambia mirino, mostra/nascondi).",
        },
    )
