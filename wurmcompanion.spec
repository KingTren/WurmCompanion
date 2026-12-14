# Wurm Companion 1.0.0 - ONE-FILE windowed build: dist\WurmCompanion.exe, a single file.
# One file so a user has no folder of program files to browse: Python code ships only as compiled bytecode inside the
# exe's archive, and the icons / third-party files are packed in too (unpacked to a temp folder only while it runs).
# optimize=2 strips docstrings and asserts from the bytecode.
# Wurm Companion is read-only and never sends input to the game.  Everything in wurmcompanion/guard.py
# (FORBIDDEN_MODULES) is excluded below; tests/test_510_companion.py and `WurmCompanion.exe --selftest` check the result.
import sys
sys.path.insert(0, ".")
from wurmcompanion import guard

block_cipher = None
from PyInstaller.utils.hooks import collect_data_files
datas = [("wurmcompanion/assets", "wc_assets")]
datas += [("CHANGELOG.md", ".")]   # CHANGELOG.md, shown on the What's new page
datas += collect_data_files("certifi")   # cacert.pem for HTTPS (see core/net.py)
binaries = []
hidden = ["wurmcompanion.app", "wurmcompanion.window", "wurmcompanion.controller", "wurmcompanion.settings",
          "wurmcompanion.guard", "wurmcompanion.core.deed_export_help",
          "wurmcompanion.core.gui.info_tab", "wurmcompanion.core.gui.map_tab", "wurmcompanion.core.gui.cave_tab", "wurmcompanion.core.worldmap.cavemap", "wurmcompanion.core.gui.deed_tab",
          "wurmcompanion.core.gui.tools_tab", "wurmcompanion.core.gui.log_source", "wurmcompanion.core.gui.theme",
          "wurmcompanion.core.gui.icons", "wurmcompanion.core.gui.widgets", "wurmcompanion.core.deedplan",
          "wurmcompanion.core.info", "wurmcompanion.core.info.calendar", "wurmcompanion.core.info.population",
          "wurmcompanion.core.info.service", "wurmcompanion.core.info.currency", "wurmcompanion.core.info.upkeep",
          "wurmcompanion.core.worldmap.basemap", "wurmcompanion.core.worldmap.nodes", "wurmcompanion.core.worldmap.deeds",
          "wurmcompanion.core.worldmap.nodedb", "wurmcompanion.core.worldmap.pins", "wurmcompanion.core.worldmap.sheet",
          "wurmcompanion.core.worldmap.stamp", "wurmcompanion.core.worldmap.store", "wurmcompanion.core.worldmap.coords",
          "wurmcompanion.core.tools", "wurmcompanion.core.logsource", "wurmcompanion.core.logtail",
          "wurmcompanion.core.discovery", "wurmcompanion.core.alarm", "wurmcompanion.core.events", "wurmcompanion.core.journal", "wurmcompanion.core.areafeed",
          "wurmcompanion.core.gui.journal_tab",
          "wurmcompanion.core.updater", "wurmcompanion.core.gui.update_dialog",
          "wurmcompanion.core.net",
          "wurmcompanion.core.changelog", "wurmcompanion.core.gui.whats_new"]
a = Analysis(
    ["wurmcompanion/__main__.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=list(guard.FORBIDDEN_MODULES) + [
        "tkinter", "matplotlib", "scipy", "pandas", "yaml", "shapely", "pyclipper",
        "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtMultimedia", "PySide6.Qt3DCore",
        "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtSvg", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
        "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtWebSockets",
        "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtTextToSpeech"],
    noarchive=False,
    optimize=2,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="WurmCompanion", console=False, debug=False,
          strip=False, upx=False, runtime_tmpdir=None, icon="wurmcompanion/assets/icon.ico", version="version_info.txt")
