# Wurm Companion - macOS build: dist/WurmCompanion.app (a windowed .app bundle), zipped by the release workflow as WurmCompanion-mac.zip.
# The Windows build (wurmcompanion.spec) is untouched and stays a single exe.  This spec shares the same hidden imports and the
# same exclude list (everything in wurmcompanion/guard.py FORBIDDEN_MODULES is excluded; tests/test_510_companion.py checks both specs).
# The app is NOT signed or notarized (it is only ad-hoc signed, which Apple Silicon needs to run at all), so macOS asks the user to
# confirm opening it once.  It is built on a GitHub Actions macOS runner (Apple Silicon, arm64).
import sys
sys.path.insert(0, ".")
from wurmcompanion import guard, __version__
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
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="WurmCompanion", console=False, debug=False,
          strip=False, upx=False, argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="WurmCompanion")
app = BUNDLE(coll, name="WurmCompanion.app", icon="wurmcompanion/assets/icon.icns",
             bundle_identifier="com.kingtren.wurmcompanion", version=__version__,
             info_plist={
                 "CFBundleName": "WurmCompanion",
                 "CFBundleDisplayName": "Wurm Companion",
                 "CFBundleShortVersionString": __version__,
                 "CFBundleVersion": __version__,
                 "NSHighResolutionCapable": True,
                 "LSMinimumSystemVersion": "12.0",
                 "LSApplicationCategoryType": "public.app-category.utilities",
                 "NSHumanReadableCopyright": "Copyright (c) 2026 TheArchitect. All rights reserved.",
             })
