"""2.8.2: Map tab - the Server drop-down at the top, and the My deed plan buttons (Open in Yaga, Nudge) on Linux.

Synthetic fixtures only: made-up deed names, made-up coordinates."""
import os
import stat
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_800_deed_overlay import _Ctl, _plan_xml, _write          # noqa: F401  (synthetic deed plan helpers)
from wurmcompanion.core import openurl


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _tab(tmp_path, wurm):
    from wurmcompanion.core.gui.map_tab import MapTab
    return MapTab(ctl=_Ctl(str(wurm)), cache_dir=str(tmp_path / "map"), load_base=False)


def _lined_up(tmp_path):
    wurm = tmp_path / "wurm"
    _write(str(wurm / "deed.Oak_Hollow.20261201.1200.MAP"), _plan_xml(12, 12, (2, 3, 8, 7), token=(4, 5)))
    t = _tab(tmp_path, wurm)
    from PySide6.QtWidgets import QDialog

    def ask(dlg):
        dlg.loc_edit.setText("1000, 800")
        return QDialog.Accepted
    t.ask = ask
    t.deed_plan_dialog()
    assert t.dp_placement is not None
    return t


def _settle(app, n=15):
    for _ in range(n):
        app.processEvents()


def _buttons(t):
    return [("yaga", t.b_dp_yaga), ("goto", t.b_dp_goto)] + [("nudge " + b.text(), b) for b in t.dp_nudge_btns]


# ------------------------------------------------------------------ geometry / clicks
@pytest.mark.parametrize("size", [(1100, 640), (1000, 560)])
def test_yaga_and_nudge_buttons_visible_enabled_uncovered_and_clickable(tmp_path, app, size):
    t = _lined_up(tmp_path)
    t.resize(*size); t.show(); _settle(app)
    t.side_scroll.ensureWidgetVisible(t.dp_nudge_btns[0]); _settle(app)
    vp = t.side_scroll.viewport()
    for name, b in _buttons(t):
        assert b.isVisible() and b.isEnabled(), name
        assert b.width() > 0 and b.height() > 0, name
        # inside the scrolling sidebar viewport (not clipped away)
        c_vp = b.mapTo(vp, b.rect().center())
        assert vp.rect().contains(c_vp), (name, c_vp)
        assert not b.visibleRegion().isEmpty(), name
        # nothing on top of it: the widget under its centre, looked up from the whole tab, is the button itself
        c_tab = b.mapTo(t, b.rect().center())
        assert t.rect().contains(c_tab), name
        assert t.childAt(c_tab) is b, (name, t.childAt(c_tab))
        assert vp.childAt(c_vp) is b, name
    # real mouse clicks on the nudge buttons move the overlay one tile
    start = (t.dp_placement.alignment.world_x, t.dp_placement.alignment.world_y)
    east = t.dp_nudge_btns[3]
    QTest.mouseClick(east, Qt.LeftButton)
    assert (t.dp_placement.alignment.world_x, t.dp_placement.alignment.world_y) == (start[0] + 1, start[1])
    north = t.dp_nudge_btns[1]
    QTest.mouseClick(north, Qt.LeftButton)
    assert (t.dp_placement.alignment.world_x, t.dp_placement.alignment.world_y) == (start[0] + 1, start[1] - 1)
    # a real mouse click on Open in Yaga asks to open the token's community-map link
    opened = []
    import wurmcompanion.core.gui.map_tab as mt
    real = mt.open_url
    mt.open_url = lambda url: opened.append(url) or True
    try:
        QTest.mouseClick(t.b_dp_yaga, Qt.LeftButton)
    finally:
        mt.open_url = real
    assert opened == ["https://cadence.yaga.host/#%d,%d" % (start[0] + 1, start[1] - 1)]


def test_server_selector_stays_at_top_after_scrolling_to_deed_plan(tmp_path, app):
    t = _lined_up(tmp_path)
    t.resize(1000, 560); t.show(); _settle(app)
    lay = t.side.layout()
    assert lay.itemAt(0).widget() is t.title and lay.itemAt(1).widget() is t.server_section
    assert t.server_section.isAncestorOf(t.server_box)
    t.side_scroll.verticalScrollBar().setValue(0); _settle(app)
    c = t.server_box.mapTo(t.side_scroll.viewport(), t.server_box.rect().center())
    assert t.side_scroll.viewport().rect().contains(c)
    assert t.childAt(t.server_box.mapTo(t, t.server_box.rect().center())) is t.server_box


def test_buttons_before_line_up_are_clickable_and_say_what_to_do(tmp_path, app):
    wurm = tmp_path / "wurm"
    _write(str(wurm / "deed.Oak_Hollow.20261201.1200.MAP"), _plan_xml(12, 12, (2, 3, 8, 7), token=(4, 5)))
    t = _tab(tmp_path, wurm)
    t.resize(1000, 700); t.show(); _settle(app)
    assert t.dp_plan is not None and t.dp_placement is None
    for name, b in _buttons(t):
        assert b.isEnabled(), name                       # clicks are not silently ignored
        assert "Line up" in b.toolTip(), name
    opened = []
    import wurmcompanion.core.gui.map_tab as mt
    real = mt.open_url
    mt.open_url = lambda url: opened.append(url) or True
    try:
        QTest.mouseClick(t.b_dp_yaga, Qt.LeftButton)
    finally:
        mt.open_url = real
    assert opened == []
    assert "Press Line up..." in t.dp_status.text() and "then use this button" in t.dp_status.text()
    QTest.mouseClick(t.dp_nudge_btns[0], Qt.LeftButton)
    assert t.dp_placement is None and "then use this button" in t.dp_status.text()


def test_buttons_without_any_export_stay_disabled(tmp_path, app):
    t = _tab(tmp_path, tmp_path / "empty")
    assert t.dp_plan is None
    for name, b in _buttons(t):
        assert not b.isEnabled(), name
        assert "File..." in b.toolTip(), name


# ------------------------------------------------------------------ opening links on Linux
def test_clean_environment_restores_pyinstaller_originals():
    env = {"LD_LIBRARY_PATH": "/opt/WC/_internal", "LD_LIBRARY_PATH_ORIG": "",
           "QT_PLUGIN_PATH": "/opt/WC/_internal/PySide6/qt-plugins", "QT_PLUGIN_PATH_ORIG": "/usr/lib/qt/plugins",
           "PATH": "/usr/bin", "_PYI_ARCHIVE_FILE": "/opt/WC/WurmCompanion", "HOME": "/home/someone"}
    out = openurl.clean_environment(env)
    assert "LD_LIBRARY_PATH" not in out
    assert out["QT_PLUGIN_PATH"] == "/usr/lib/qt/plugins"
    assert not any(k.endswith("_ORIG") or k.startswith("_PYI_") for k in out)
    assert out["PATH"] == "/usr/bin" and out["HOME"] == "/home/someone"
    env2 = {"LD_LIBRARY_PATH": "/opt/WC/_internal:/home/someone/lib", "LD_LIBRARY_PATH_ORIG": "/home/someone/lib"}
    assert openurl.clean_environment(env2)["LD_LIBRARY_PATH"] == "/home/someone/lib"


def test_clean_environment_drops_bundle_entries_without_saved_copy(tmp_path):
    bundle = str(tmp_path / "_internal")
    os.makedirs(os.path.join(bundle, "sub"))
    env = {"LD_LIBRARY_PATH": os.pathsep.join([bundle, os.path.join(bundle, "sub"), "/usr/local/lib"])}
    assert openurl.clean_environment(env, bundle_dir=bundle)["LD_LIBRARY_PATH"] == "/usr/local/lib"
    env = {"LD_LIBRARY_PATH": bundle}
    assert "LD_LIBRARY_PATH" not in openurl.clean_environment(env, bundle_dir=bundle)
    # not bundled and nothing saved: untouched
    assert openurl.clean_environment({"LD_LIBRARY_PATH": "/x"})["LD_LIBRARY_PATH"] == "/x"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux helper programs")
def test_linux_open_url_starts_xdg_open_with_clean_library_path(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "xdg.log"
    script = bindir / "xdg-open"
    script.write_text("#!/bin/sh\necho \"$*\" > %s\necho \"LD=${LD_LIBRARY_PATH-unset}\" >> %s\nexit 0\n" % (log, log))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/WC/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", "/opt/WC/_internal", raising=False)
    assert openurl.open_url("https://cadence.yaga.host/#10,20") is True
    lines = log.read_text().splitlines()
    assert lines[0] == "https://cadence.yaga.host/#10,20"
    assert lines[1] == "LD=unset"
