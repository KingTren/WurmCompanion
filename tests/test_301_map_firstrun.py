"""first-run experience of the Map tab and the 'Harmony by default' bug (a mouse wheel over the Server drop-down
changed the server while scrolling the sidebar)."""
import os
import json
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

from wurmcompanion.core.gui import theme
from wurmcompanion.core.worldmap.coords import DEFAULT_SERVER, SERVERS
from wurmcompanion.core.worldmap.store import MapCache
from wurmcompanion.core.worldmap import basemap

def sheet_html():
    raw = {"valueRanges": [
        {"range": "Deeds!A2:E816", "values": [["Example Deed", "2764", "3378"], ["Hidden", "10", "10", "HID"],
                                               ["Market Town", "120", "130", " MAR TOP"], ["Bad", "x", "1"]]},
        {"range": "Highways!A2:B846", "values": [["L16 to P16", "[[100,100],[150, 100],[150,160]]"]]},
        {"range": "Bridges!A2:E967", "values": [["", "60", "60", "60", "70"]]},
        {"range": "Tunnels!A2:I986", "values": [["", "595", "2063", "631", "2063", "TRUE", "", "TRUE", "L10"]]},
        {"range": "Resources!A2:E955", "values": [["Grumpy Lake", "82", "83", "BodyOfWater"], ["Clay pit", "90", "91", "Clay"]]},
        {"range": "Special!A2:E2026", "values": [["Zed 1", "40", "41", "GuardTowerFreedom"], ["Altar", "44", "45", "MissionStructure", "TOP"]]},
        {"range": "System!A2:B1000", "values": [["29/10/2026"]]}]}
    return "<html><script>window.sheetData = %s;</script></html>" % json.dumps(raw)


def tiny_png(path, h):
    basemap.save_png(str(path), np.dstack([h, h, h]).astype(np.uint8))

import numpy as np


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyleSheet(theme.QSS)
    return a


def pump(app, n=30, ms=0.01):
    for _ in range(n):
        app.processEvents(); time.sleep(ms)


def wait_for(app, cond, secs=5.0):
    end = time.time() + secs
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.01)
    return cond()


def test_default_server_is_cadence_and_listed_first(tmp_path, app):
    from wurmcompanion.core.gui.map_tab import MapTab
    assert DEFAULT_SERVER == "Cadence" and list(SERVERS)[0] == "Cadence"
    t = MapTab(cache_dir=str(tmp_path), load_base=False)
    assert t.spec.name == "Cadence" and t.server_box.currentText() == "Cadence" and t.title.text() == "Cadence"
    assert "Server: Cadence" in t.footer.text()
    assert t.cache.pages()[0] == ("womaps.yaga.info", "https://womaps.yaga.info/?cadence")


def test_wheel_over_server_box_does_not_change_server(tmp_path, app):
    from wurmcompanion.core.gui.map_tab import MapTab
    t = MapTab(cache_dir=str(tmp_path), load_base=False)
    t.resize(900, 700); t.show(); pump(app, 5)
    for box in (t.server_box, t.source_box):
        before = box.currentIndex()
        ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        QApplication.sendEvent(box, ev)
        assert box.currentIndex() == before
    assert t.spec.name == "Cadence"


def test_server_choice_persists_and_shows_in_title_and_footer(tmp_path, app):
    from wurmcompanion.core.gui.map_tab import MapTab
    t = MapTab(cache_dir=str(tmp_path), load_base=False)
    t.server_box.textActivated.emit("Harmony")                      # a real choice from the drop-down
    assert t.spec.name == "Harmony" and t.title.text() == "Harmony" and "Server: Harmony" in t.footer.text()
    t.server_box.textActivated.emit("Cadence")
    assert t.title.text() == "Cadence"
    t.save_view_state()
    assert MapTab(cache_dir=str(tmp_path), load_base=False).spec.name == "Cadence"
    t.set_server("Harmony"); t.save_view_state()
    assert MapTab(cache_dir=str(tmp_path), load_base=False).spec.name == "Harmony"


def test_refresh_loads_the_selected_server_data(tmp_path, app, monkeypatch):
    from wurmcompanion.core.gui.map_tab import MapTab
    urls = []
    png = None

    def fake_get(url, timeout=60.0):
        urls.append(url)
        return sheet_html().encode() if url.rstrip("/").endswith("?cadence") or url.endswith("/") else png
    tiny_png(tmp_path / "s.png", np.full((32, 32), 100, np.uint8)); png = (tmp_path / "s.png").read_bytes()
    monkeypatch.setattr("wurmcompanion.core.worldmap.store._http_get", fake_get)
    t = MapTab(cache_dir=str(tmp_path / "m"), load_base=False)
    t.show(); t.refresh_clicked()
    assert wait_for(app, lambda: not t._refreshing)
    assert urls[0] == "https://womaps.yaga.info/?cadence" and all("harmony" not in u.lower() for u in urls)
    assert t.cache.path("sheet").endswith("cadence-sheet.json") and os.path.exists(t.cache.path("site-terrain"))
    assert not t.data.empty and not t.empty_box.isVisible() and "womaps.yaga.info" in t.footer.text()


def test_first_open_without_data_starts_the_download_once(tmp_path, app, monkeypatch):
    from wurmcompanion.core.gui.map_tab import MapTab
    calls = []
    monkeypatch.setattr("wurmcompanion.core.worldmap.store._http_get", lambda url, timeout=60.0: (calls.append(url), (_ for _ in ()).throw(OSError("no network")))[1])
    monkeypatch.setattr(MapTab, "AUTO_DOWNLOAD", True)
    t = MapTab(cache_dir=str(tmp_path), load_base=False)
    t.resize(1000, 700); t.show()
    assert wait_for(app, lambda: t._auto_tried and not t._refreshing and bool(t._last_errors))
    n = len(calls)
    assert n >= 2 and t.empty_box.isVisible() and t.empty_btn.text() == "Try again" and t.empty_err.isVisible()
    assert "Could not download the map" in t.empty_err.text() and "no network" in t.empty_err.text()
    t.hide(); t.show(); pump(app, 10)
    assert len(calls) == n                                            # not retried automatically within the session
    t.empty_btn.click()                                               # the big button retries
    assert wait_for(app, lambda: len(calls) > n and not t._refreshing)


def test_no_auto_download_when_data_is_cached(tmp_path, app, monkeypatch):
    from wurmcompanion.core.gui.map_tab import MapTab
    from wurmcompanion.core.worldmap.sheet import extract_sheet_json
    c = MapCache(SERVERS["Cadence"], str(tmp_path))
    c.write_json("sheet", extract_sheet_json(sheet_html()))
    tiny_png(c.path("site-terrain"), np.full((32, 32), 100, np.uint8))
    calls = []
    monkeypatch.setattr("wurmcompanion.core.worldmap.store._http_get", lambda *a, **k: calls.append(a) or b"")
    monkeypatch.setattr(MapTab, "AUTO_DOWNLOAD", True)
    t = MapTab(cache_dir=str(tmp_path)); t.show(); pump(app, 20)
    assert calls == [] and not t.empty_box.isVisible()


def test_progress_and_big_button_while_downloading(tmp_path, app, monkeypatch):
    from wurmcompanion.core.gui.map_tab import MapTab
    import threading
    gate = threading.Event()

    def slow(url, timeout=60.0):
        gate.wait(5); raise OSError("stopped")
    monkeypatch.setattr("wurmcompanion.core.worldmap.store._http_get", slow)
    t = MapTab(cache_dir=str(tmp_path), load_base=False); t.resize(1000, 700); t.show(); pump(app, 5)
    t.empty_btn.click(); pump(app, 5)
    assert t._refreshing and t.empty_prog.isVisible() and not t.empty_btn.isEnabled() and t.empty_btn.text() == "Downloading..."
    assert wait_for(app, lambda: "Downloading Cadence map data from womaps.yaga.info" in t.tool_status.text())
    gate.set()
    assert wait_for(app, lambda: not t._refreshing)
    assert t.empty_btn.text() == "Try again" and t.b_refresh_top.isEnabled()

def test_server_selector_is_at_top_of_map_sidebar(tmp_path, app):
    """2.8.2: the Server drop-down sits right under the map title, so changing server needs no scrolling."""
    from wurmcompanion.core.gui.map_tab import MapTab
    t = MapTab(cache_dir=str(tmp_path), load_base=False)
    t.resize(1000, 560); t.show(); pump(app, 5)
    lay = t.side.layout()
    items = [lay.itemAt(i).widget() for i in range(lay.count())]
    assert items[0] is t.title
    assert items[1] is t.server_section
    assert t.server_section.isAncestorOf(t.server_box)
    # The Server control comes before every other sidebar control.
    assert items.index(t.server_section) < items.index(t.b_refresh_top)
    # It is not in the old "Map source" section at the bottom any more.
    source_section = t.source_box.parentWidget()
    assert not source_section.isAncestorOf(t.server_box)
    # And it is visible in the sidebar viewport without scrolling.
    assert t.side_scroll.verticalScrollBar().value() == 0
    top = t.server_box.mapTo(t.side_scroll.viewport(), t.server_box.rect().topLeft()).y()
    bottom = t.server_box.mapTo(t.side_scroll.viewport(), t.server_box.rect().bottomRight()).y()
    assert 0 <= top and bottom <= t.side_scroll.viewport().height()
    # Choosing a server from the moved drop-down still switches the map.
    t.server_box.textActivated.emit("Harmony")
    assert t.spec.name == "Harmony" and t.title.text() == "Harmony"
