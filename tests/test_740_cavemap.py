"""2.3.0: the Cave Map tab - coordinate math, calibration, save / load / import / export, log ore suggestions, the two
views and the keyboard flow."""
import json
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

from wurmcompanion.core.worldmap import cavemap as cm


# ------------------------------------------------------------------ coordinate math
def test_scene_to_tile_and_steps():
    assert cm.scene_to_tile(10.0, 20.99) == (10, 20)
    assert cm.scene_to_tile(-0.1, 0.0) == (-1, 0)
    assert cm.tile_center(3, 4) == (3.5, 4.5)
    assert cm.step((5, 5), "n", 4096) == (5, 4) and cm.step((5, 5), "s", 4096) == (5, 6)
    assert cm.step((5, 5), "e", 4096) == (6, 5) and cm.step((5, 5), "w", 4096) == (4, 5)
    assert cm.step((0, 0), "n", 4096) == (0, 0) and cm.step((4095, 0), "e", 4096) == (4095, 0)


def test_parse_tile_respects_server_size():
    assert cm.parse_tile("1234, 2345", 4096) == (1234, 2345)
    assert cm.parse_tile("[12 34]", 4096) == (12, 34)
    assert cm.parse_tile("3000, 10", 2048) is None
    assert cm.parse_tile("abc", 4096) is None and cm.parse_tile("-1, 3", 4096) is None


def test_servers_cover_all_public_maps():
    for name, size in (("Cadence", 4096), ("Xanadu", 8192), ("Melody", 2048), ("Chaos", 4096), ("Defiance", 4096),
                       ("Independence", 4096), ("Release", 2048)):
        assert cm.server_size(name) == size
    assert cm.server_spec("Chaos").size == 4096
    assert [u for _n, u in cm.surface_urls("Cadence", "topo")] == [
        "https://womaps.yaga.info/cadence-topo.png", "https://cadence.yaga.host/cadence-topo.png",
        "https://wurmmaps.com/Cadence/topo.png", "https://wurmmaps.xyz/Cadence/topo.png"]
    assert cm.surface_urls("Chaos", "terrain")[0][1] == "https://wurmmaps.com/Chaos/terrain.png"       # Yaga has no Chaos map
    assert cm.surface_urls("Xanadu", "terrain")[0][1] == "https://womaps.yaga.info/xanadu-terrain.png"


# ------------------------------------------------------------------ calibration
def test_calibration_two_points_round_trip():
    c = cm.calibrate((100, 200), (1100, 1400), (600, 900), (2100, 2800))
    assert c.sx == pytest.approx(2.0) and c.sy == pytest.approx(2.0)
    assert c.to_tile(100, 200) == pytest.approx((1100, 1400))
    assert c.to_tile(350, 550) == pytest.approx((1600, 2100))
    assert c.to_pixel(*c.to_tile(123.5, 456.25)) == pytest.approx((123.5, 456.25))
    assert cm.Calibration.from_dict(c.to_dict()) == c


def test_calibration_one_axis_uses_square_pixels_and_rejects_bad_input():
    c = cm.calibrate((0, 50), (0, 100), (400, 52), (800, 101))          # almost no vertical spread
    assert c.sx == pytest.approx(2.0) and c.sy == pytest.approx(2.0)
    with pytest.raises(ValueError):
        cm.calibrate((10, 10), (5, 5), (11, 11), (500, 500))           # points too close
    with pytest.raises(ValueError):
        cm.calibrate((0, 0), (500, 500), (100, 100), (400, 600))        # flipped x: not north-up
    w = cm.Calibration.whole_server(2048, 2048, 4096)
    assert w.to_tile(2048, 2048) == (4096, 4096)
    assert cm.Calibration.from_dict({"sx": -1, "sy": 1, "ox": 0, "oy": 0}) is None


# ------------------------------------------------------------------ log ore suggestion
@pytest.mark.parametrize("line,want", [
    ("You mine some iron ore.", "iron"), ("[12:01:02] You mine some copper ore.", "copper"),
    ("You mine some gold ore.", "gold"), ("You mine some marble shards.", "marble"),
    ("You mine some slate shards.", "slate"), ("You mine some stone shards.", "rock"),
    ("You mine some rock salt.", "rocksalt"), ("You mine some sandstone shards.", "sandstone"),
    ("You mine some adamantine ore.", None), ("You mine some glimmersteel ore.", None),
    ("You mine some adamantine.", None), ("You mine some zinc ore.", "zinc"),
    ("Bob mines some iron ore.", None), ("You mine some pink crystals.", None), ("You start to mine.", None),
    ("You would mine iron ore here.", None),
])
def test_suggest_from_line(line, want):
    assert cm.suggest_from_line(line) == want


# ------------------------------------------------------------------ projects, undo, save / load / import / export
def test_edits_undo_redo_and_strokes():
    p = cm.CaveProject(server="Melody")
    h = cm.EditHistory()
    h.record(cm.set_tiles(p, [(1, 1)], "tunnel"))
    h.begin()
    for x in range(2, 6):
        h.record(cm.set_tiles(p, [(x, 1)], "iron"))
    h.record(cm.set_tiles(p, [(3000, 1)], "iron"))                    # outside a 2048 server: ignored
    h.end()
    assert len(p.tiles) == 5 and len(h.undo_stack) == 2
    assert cm.set_tiles(p, [(1, 1)], "tunnel") == []                  # no-op changes are not recorded
    cm.undo(p, h)
    assert list(p.tiles) == [(1, 1)]
    cm.redo(p, h)
    assert p.tiles[(5, 1)] == "iron"
    h.record(cm.set_tiles(p, [(1, 1)], None))
    assert (1, 1) not in p.tiles and not h.redo_stack
    cm.undo(p, h)
    assert p.tiles[(1, 1)] == "tunnel"


def test_store_save_load_export_import(tmp_path):
    st = cm.ProjectStore(str(tmp_path / "cave"))
    p = st.create("Boat canal", "Cadence")
    p.tiles.update({(10, 20): "tunnel", (11, 20): "iron", (12, 20): "reinforced"})
    p.notes[(11, 20)] = "vein, 90ql"
    p.here = (12, 20)
    p.view = {"x": 11.0, "y": 20.0, "zoom": 16.0, "mode": "mine"}
    st.save(p)
    q = st.load(p.id)
    assert q.tiles == p.tiles and q.notes == p.notes and q.here == (12, 20) and q.view["zoom"] == 16.0
    assert st.create("Boat canal", "Cadence").name == "Boat canal (2)"
    assert [x.name for x in st.list("Cadence")] == ["Boat canal", "Boat canal (2)"] and st.list("Xanadu") == []
    out = tmp_path / "share.cavemap.json"
    st.export(p, str(out))
    d = json.loads(out.read_text())
    assert d["format"] == cm.FORMAT and "here" not in d and "view" not in d
    assert d["tiles"]["iron"] == [11, 20]
    assert out.stat().st_size < 400
    other = cm.ProjectStore(str(tmp_path / "friend"))
    imp = other.import_file(str(out))
    assert imp.tiles == p.tiles and imp.notes == p.notes and imp.server == "Cadence" and imp.id != p.id
    again = other.import_file(str(out))
    assert again.name == "Boat canal (2)" and len(other.list()) == 2


def test_import_rejects_and_cleans(tmp_path):
    st = cm.ProjectStore(str(tmp_path))
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    with pytest.raises(ValueError):
        st.import_file(str(bad))
    bad.write_text(json.dumps({"name": "x"}))
    with pytest.raises(ValueError):
        st.import_file(str(bad))
    bad.write_text(json.dumps({"format": cm.FORMAT, "server": "Nowhere"}))
    with pytest.raises(ValueError):
        st.import_file(str(bad))
    messy = tmp_path / "messy.json"
    messy.write_text(json.dumps({"format": cm.FORMAT, "server": "Melody", "name": "M" * 300, "id": "../../evil",
                                 "tiles": {"iron": [1, 2, 5000, 5, "x", 3], "lava": [1, 1], "tin": [7]},
                                 "notes": [[1, 2, "ok"], [9999, 1, "out"], ["a"], [3, 3, "   "]]}))
    p = st.import_file(str(messy))
    assert p.tiles == {(1, 2): "iron"} and p.notes == {(1, 2): "ok"} and len(p.name) <= 80
    assert os.path.dirname(st.path(p.id)) == st.pdir


def test_download_surface_tries_the_fallback_host(tmp_path):
    st = cm.ProjectStore(str(tmp_path))
    urls = []

    def fetch(u):
        urls.append(u)
        if "wurmmaps.com" in u:
            raise OSError("down")
        return b"\x89PNG fake"
    p = st.download_surface("Chaos", "terrain", fetch=fetch)
    assert urls == ["https://wurmmaps.com/Chaos/terrain.png", "https://wurmmaps.xyz/Chaos/terrain.png"]
    assert open(p, "rb").read().startswith(b"\x89PNG") and p.endswith("chaos-terrain.png")
    with pytest.raises(OSError):
        st.download_surface("Chaos", "topo", fetch=lambda u: b"<html>")


def test_footprint_cells():
    p = cm.CaveProject()
    p.tiles.update({(0, 0): "tunnel", (3, 3): "tunnel", (4, 0): "iron", (100, 100): "rock"})
    assert cm.footprint_cells(p, 4) == [(0, 0), (1, 0), (25, 25)]


# ------------------------------------------------------------------ the tab
@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _tab(tmp_path, app, **kw):
    from wurmcompanion.core.gui.cave_tab import CaveMapTab
    t = CaveMapTab(base_dir=str(tmp_path / "cave"), ask=lambda *a: kw.get("answer", "Tunnel A"))
    t.resize(1200, 760); t.show(); app.processEvents()
    return t


def _key(t, key, mods=None, text=""):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    return t.handle_key(QKeyEvent(QEvent.KeyPress, key, mods or Qt.NoModifier, text))


def test_tab_keyboard_flow_marks_and_moves(tmp_path, app):
    from PySide6.QtCore import Qt
    t = _tab(tmp_path, app)
    assert t.server == "Cadence" and t.project.name == "My first mine"
    assert t.mark_here() == 0                                         # no position yet: nothing marked
    t.ed_here.setText("1000, 2000"); t._here_typed()
    assert t.project.here == (1000, 2000) and t.mode == "mine"
    assert _key(t, Qt.Key_M)
    assert t.project.tiles[(1000, 2000)] == "tunnel"
    assert _key(t, Qt.Key_Up, Qt.ShiftModifier)                       # step north and mark with the selected type
    assert t.project.here == (1000, 1999) and t.project.tiles[(1000, 1999)] == "tunnel"
    assert _key(t, Qt.Key_4, text="4") and t.selected == "iron"
    assert _key(t, Qt.Key_D) and t.project.here == (1001, 1999)
    assert _key(t, Qt.Key_Space) and t.project.tiles[(1001, 1999)] == "iron"
    t.feed_line("You mine some copper ore.")
    assert t.suggested == "copper" and "Copper" in t.lbl_suggest.text()
    assert _key(t, Qt.Key_S) and _key(t, Qt.Key_Return)
    assert t.project.tiles[(1001, 2000)] == "copper"
    assert _key(t, Qt.Key_Z, Qt.ControlModifier) and (1001, 2000) not in t.project.tiles
    assert _key(t, Qt.Key_Y, Qt.ControlModifier) and t.project.tiles[(1001, 2000)] == "copper"
    assert _key(t, Qt.Key_Delete) and (1001, 2000) not in t.project.tiles
    t.save_now(force=True)
    again = t.store.load(t.project.id)
    assert again.tiles == t.project.tiles and again.here == (1001, 2000)


def test_tab_views_projects_and_servers(tmp_path, app):
    t = _tab(tmp_path, app)
    t.set_here(500, 600)
    for x in range(500, 530):
        t.mark(x, 600, "tunnel")
    t.set_mode("overview")
    assert t.mode == "overview" and t.footprint.isVisible() and not t.footprint.path().isEmpty()
    assert t._hits_footprint(510.5, 600.5)
    t._on_click(510.5, 600.5)                                         # clicking the footprint opens the mine view there
    assert t.mode == "mine" and t.view.zoom() >= 16
    assert not t.footprint.isVisible()
    t.set_mode("overview"); assert t.mode == "overview"
    t.toggle_mode(); assert t.mode == "mine"
    first = t.project.id
    t.new_project("Second")
    assert t.project.name == "Second" and t.project.id != first and t.project.tiles == {}
    t.set_server("Melody")
    assert t.project.server == "Melody" and t.project.size == 2048 and t.cb_project.count() == 1
    t.set_server("Cadence")
    assert t.project.name == "Second"
    t.cb_project.setCurrentIndex(t.cb_project.findData(first))
    assert len(t.project.tiles) == 30
    out = tmp_path / "x.cavemap.json"
    t.export_project(str(out))
    t.set_server("Xanadu")
    imp = t.import_project(str(out))
    assert t.server == "Cadence" and imp.name.startswith("My first mine (") and len(imp.tiles) == 30


def test_tab_custom_image_and_calibration(tmp_path, app):
    from PySide6.QtGui import QColor, QImage
    from wurmcompanion.core.gui.cave_tab import CalibrateDialog
    img = QImage(400, 300, QImage.Format_RGB32); img.fill(QColor("#447744"))
    src = tmp_path / "mine.png"; img.save(str(src))
    t = _tab(tmp_path, app)
    t.set_surface_kind("custom")
    assert not t.surface.loaded
    assert t.load_custom_image(str(src))
    d = CalibrateDialog(t.store.custom_path("Cadence"), 4096)
    d.set_point(0, 0, 0); d.set_point(1, 400, 300)
    d.edits[0].setText("1000, 1000"); d.edits[1].setText("1400, 1300")
    cal = d.compute()
    assert cal.sx == pytest.approx(1.0) and cal.ox == pytest.approx(1000)
    t.set_custom_calibration(cal)
    t.load_surface("custom", sync=True)
    assert t.surface.loaded and t.surface.boundingRect().topLeft().x() == pytest.approx(1000)
    assert t.store.state()["surface"]["Cadence"] == "custom"


def test_tab_credits_idea_and_map_source(tmp_path, app):
    t = _tab(tmp_path, app)
    assert "Cave mapping idea by Batty" in t.lbl_credit.text()
    assert "Code Club AB" in t.lbl_credit.text() and "WurmMaps" in t.lbl_credit.text()


def test_many_tiles_paint_fast(tmp_path, app):
    from PySide6.QtGui import QImage, QPainter
    t = _tab(tmp_path, app)
    cells = [(1000 + i % 300, 1000 + i // 300) for i in range(30000)]
    t._apply(cells, "tunnel")
    assert len(t.project.tiles) == 30000
    t.go_mine(1150, 1050)
    t.view.set_zoom(0.5)
    img = QImage(1000, 700, QImage.Format_ARGB32); p = QPainter(img)
    start = time.perf_counter(); t.view.render(p); first = time.perf_counter() - start
    start = time.perf_counter(); t.view.render(p); second = time.perf_counter() - start
    p.end()
    assert second < 0.25, (first, second)                             # cached chunks: a repaint is cheap


def test_overview_deed_search_and_layers(tmp_path, app, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path)); monkeypatch.setenv("HOME", str(tmp_path))
    from wurmcompanion.core.worldmap.coords import SERVERS
    from wurmcompanion.core.worldmap.store import MapCache
    raw = {"valueRanges": [
        {"range": "Deeds!A2:E816", "values": [["Example Settlement", "2764", "3378"], ["Market Town", "120", "130", " MAR TOP"]]},
        {"range": "Highways!A2:B846", "values": [["L16 to P16", "[[100,100],[150, 100],[150,160]]"]]},
        {"range": "Tunnels!A2:I986", "values": [["", "595", "2063", "631", "2063", "TRUE", "", "TRUE", "L10"]]}]}
    MapCache(SERVERS["Cadence"]).write_json("sheet", raw)
    t = _tab(tmp_path, app)
    assert set(t.deed_index) == {"Example Settlement", "Market Town"}
    assert len(t.layer_items["highways"]) == 1 and len(t.layer_items["tunnels"]) == 1
    t.go_mine(10, 10)
    assert not any(it.isVisible() for it in t.layer_items["deeds"] + t.layer_items["highways"])   # the Mine view stays clean
    assert t.find_deed("example sett") == (2764, 3378)
    assert t.mode == "overview" and all(it.isVisible() for it in t.layer_items["deeds"])
    t.chk_highways.setChecked(False)
    assert not t.layer_items["highways"][0].isVisible() and t.layer_items["tunnels"][0].isVisible()
    assert t.find_deed("nowhere at all") is None
    t.set_server("Chaos")                                             # no Yaga data for Chaos: no deed layer, no crash
    assert t.deed_index == {} and not t.b_routes.isVisible()


# ------------------------------------------------------------------ keeping the surface maps current (3-day check)
def _png(color):
    import cv2
    import numpy as np
    return cv2.imencode(".png", np.full((32, 32, 3), color, np.uint8))[1].tobytes()


PNG_A, PNG_B = _png(40), _png(200)
DAY = 86400.0


class FakeHost:
    """A map host: answers HEAD / conditional GET like Apache (Yaga's host) does."""

    def __init__(self, body=PNG_A, lm="Fri, 09 Oct 2026 09:14:46 GMT", etag='"a1"'):
        self.body, self.lm, self.etag = body, lm, etag
        self.calls = []
        self.fail = False
        self.conditional = True

    def __call__(self, url, method, headers):
        self.calls.append((url, method, dict(headers)))
        if self.fail:
            raise OSError("could not connect")
        h = {"last-modified": self.lm, "etag": self.etag, "content-length": str(len(self.body))}
        if method == "HEAD":
            return cm.FetchResult(200, h, b"")
        if self.conditional and (headers.get("If-None-Match") == self.etag or
                                 (headers.get("If-Modified-Since") == self.lm and "If-None-Match" not in headers)):
            return cm.FetchResult(304, h, b"")
        return cm.FetchResult(200, h, self.body)

    def gets(self):
        return [c for c in self.calls if c[1] == "GET" and not (c[2].get("If-None-Match") or c[2].get("If-Modified-Since"))]


def _png(color):
    import cv2, numpy as np
    ok, buf = cv2.imencode(".png", np.full((32, 32, 3), color, np.uint8))
    return buf.tobytes()




def _lm_after(path, seconds=3600.0):
    """An HTTP Last-Modified later than the cached copy and the current time, so the test does not depend
    on the date (a fixed date stops being 'newer' once the real clock passes it)."""
    from email.utils import formatdate
    # faketime moves the clock but not file modification times, so also stay ahead of the clock itself
    return formatdate(max(os.path.getmtime(path), time.time()) + seconds, usegmt=True)


def _cached(tmp_path, server="Cadence", kind="terrain"):
    st = cm.ProjectStore(str(tmp_path / "cave"))
    p = st.download_surface(server, kind, fetch=lambda u: PNG_A)
    return st, p


def test_refresh_unchanged_is_a_conditional_request_without_download(tmp_path):
    st, p = _cached(tmp_path)
    clock = [time.time() + 4 * DAY]
    host = FakeHost()
    rf = cm.SurfaceRefresh(st, request=host, now=lambda: clock[0])
    # first check has no saved validators: HEAD, Last-Modified older than our copy -> unchanged, no download
    res = rf.check("Cadence", "terrain")
    assert res["result"] == "unchanged" and [c[1] for c in host.calls] == ["HEAD"]
    assert open(p, "rb").read() == PNG_A
    assert rf.status_text("Cadence", "terrain").startswith("Map checked ")
    # 3 days later: validators are known -> one conditional GET, answered 304
    clock[0] += 4 * DAY; host.calls.clear()
    res = rf.check("Cadence", "terrain")
    assert res["result"] == "unchanged" and len(host.calls) == 1 and host.calls[0][1] == "GET"
    assert host.calls[0][2]["If-None-Match"] == '"a1"' and host.calls[0][0] == "https://womaps.yaga.info/cadence-terrain.png"
    assert open(p, "rb").read() == PNG_A and not host.gets()


def test_refresh_changed_replaces_atomically(tmp_path):
    st, p = _cached(tmp_path)
    clock = [time.time() + 4 * DAY]
    host = FakeHost()
    rf = cm.SurfaceRefresh(st, request=host, now=lambda: clock[0])
    rf.check("Cadence", "terrain")
    clock[0] += 4 * DAY
    host.body, host.etag, host.lm = PNG_B, '"b2"', "Sun, 13 Dec 2026 09:00:00 GMT"
    res = rf.check("Cadence", "terrain")
    assert res["result"] == "updated" and open(p, "rb").read() == PNG_B
    assert not [f for f in os.listdir(os.path.dirname(p)) if f.endswith(".tmp")]
    txt = rf.status_text("Cadence", "terrain")
    assert "Map checked " in txt and "Updated from Yaga " in txt
    clock[0] += 4 * DAY; host.calls.clear()
    assert rf.check("Cadence", "terrain")["result"] == "unchanged"          # the new validators were saved
    assert host.calls[0][2]["If-None-Match"] == '"b2"'


def test_refresh_changed_without_validators_uses_head_then_get(tmp_path):
    st, p = _cached(tmp_path, "Chaos")
    clock = [time.time() + 30 * DAY]
    host = FakeHost(body=PNG_B, lm=_lm_after(p))
    rf = cm.SurfaceRefresh(st, request=host, now=lambda: clock[0])
    res = rf.check("Chaos", "terrain")
    assert res["result"] == "updated" and [c[1] for c in host.calls] == ["HEAD", "GET"]
    assert host.calls[0][0] == "https://wurmmaps.com/Chaos/terrain.png" and open(p, "rb").read() == PNG_B


def test_refresh_failure_keeps_the_cached_map(tmp_path):
    st, p = _cached(tmp_path)
    clock = [time.time() + 4 * DAY]
    host = FakeHost(body=PNG_B); host.fail = True
    rf = cm.SurfaceRefresh(st, request=host, now=lambda: clock[0])
    res = rf.check("Cadence", "terrain")
    assert res["result"] == "failed" and res["error"] and open(p, "rb").read() == PNG_A
    assert len(host.calls) == 1                                              # the known host only, no fallback hopping
    bad = FakeHost(body=b"<html>maintenance</html>")
    clock[0] += 4 * DAY
    assert cm.SurfaceRefresh(st, request=bad, now=lambda: clock[0]).check("Cadence", "terrain")["result"] == "failed"
    assert open(p, "rb").read() == PNG_A
    assert "kept the cached map" in rf.status_text("Cadence", "terrain")


def test_refresh_period_is_respected(tmp_path):
    st, p = _cached(tmp_path)
    t0 = time.time()
    clock = [t0 + 2 * DAY]
    host = FakeHost()
    rf = cm.SurfaceRefresh(st, request=host, now=lambda: clock[0])
    assert rf.check("Cadence", "terrain")["result"] == "skipped" and host.calls == []   # downloaded 2 days ago
    clock[0] = t0 + 3 * DAY + 60
    assert rf.check("Cadence", "terrain")["result"] == "unchanged" and len(host.calls) == 1
    host.calls.clear()
    clock[0] += DAY
    assert rf.check("Cadence", "terrain")["result"] == "skipped" and host.calls == []
    assert rf.check("Cadence", "terrain", force=True)["result"] == "unchanged" and len(host.calls) == 1   # Check map now
    clock[0] += 4 * DAY; host.fail = True; host.calls.clear()
    assert rf.check("Cadence", "terrain")["result"] == "failed"
    host.calls.clear(); clock[0] += DAY
    assert rf.check("Cadence", "terrain")["result"] == "skipped" and host.calls == []   # a failure also waits
    assert rf.check("Cadence", "topo")["result"] == "none"                              # nothing cached for topo


def test_refresh_copies_the_map_tab_image_instead_of_replacing_it(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path)); monkeypatch.setenv("HOME", str(tmp_path))
    from wurmcompanion.core.worldmap.coords import SERVERS
    from wurmcompanion.core.worldmap.store import MapCache
    site = MapCache(SERVERS["Cadence"]).path("site-terrain")
    open(site, "wb").write(PNG_A)
    old = time.time() - 10 * DAY
    os.utime(site, (old, old))
    st = cm.ProjectStore(str(tmp_path / "cave2"))
    host = FakeHost(body=PNG_B, lm=_lm_after(site))
    rf = cm.SurfaceRefresh(st, request=host, now=time.time)
    assert rf.check("Cadence", "terrain", shown=site)["result"] == "updated"
    assert open(site, "rb").read() == PNG_A                                  # the Map tab's file is untouched
    assert open(st.surface_path("Cadence", "terrain"), "rb").read() == PNG_B


def test_tab_check_now_swaps_in_the_new_map(tmp_path, app):
    st, p = _cached(tmp_path)
    t = _tab(tmp_path, app)
    t.load_surface("terrain", sync=True)
    assert t.surface.loaded
    pieces = t._pieces_dir(p)
    assert os.path.isdir(pieces)
    t.refresher.request = FakeHost(body=PNG_B, lm=_lm_after(p))
    t.check_map_now()
    end = time.time() + 10
    while t._checking and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    app.processEvents()
    assert open(p, "rb").read() == PNG_B
    end = time.time() + 10
    while not t.surface.loaded and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    assert "Updated from Yaga" in t.lbl_checked.text()
    t.chk_refresh.setChecked(False)
    assert not cm.SurfaceRefresh(t.store).enabled()


# ------------------------------------------------------------------ overview zoom, no auto-switch, mine start
def test_overview_zooms_to_single_tiles_and_never_switches_view(tmp_path, app):
    from wurmcompanion.core.gui import cave_tab as ct
    assert ct.MAX_ZOOM >= 64
    t = _tab(tmp_path, app)
    t.set_start(1200, 1300)
    t.set_mode("overview")
    assert t.mode == "overview"
    for z in (1.0, 4.0, 16.0, 32.0, 64.0, 200.0):
        t.view.set_zoom(z)
        assert t.mode == "overview"                          # zooming never changes the view
    assert t.view.zoom() == 64.0                             # capped at 64 px per tile
    assert t.tiles.overview
    t.toggle_mode()
    assert t.mode == "mine"
    t.view.set_zoom(0.1)
    assert t.mode == "mine"                                  # zooming out in Mine view stays in Mine view
    assert not hasattr(t, "chk_auto")


def test_mine_start_pick_undo_and_save(tmp_path, app):
    from PySide6.QtCore import Qt
    t = _tab(tmp_path, app)
    assert t.project.start is None
    t.prompt_start()
    assert t.mode == "overview" and t.picking_start and t.b_start.isChecked()
    t._on_hover(2000.3, 1500.7)
    assert t.start_hover == (2000, 1500) and t.hover_tile.isVisible() and "2000, 1500" in t.status.text()
    t._on_click(2000.3, 1500.7)
    assert t.project.start == (2000, 1500) and t.project.here == (2000, 1500)
    assert not t.picking_start and t.mode == "mine" and t.start_marker.isVisible()
    c = t.view.mapToScene(t.view.viewport().rect().center())
    assert abs(c.x() - 2000.5) < 2 and abs(c.y() - 1500.5) < 2   # Mine view centres on the start
    assert _key(t, Qt.Key_Z, Qt.ControlModifier) is True
    assert t.project.start is None
    assert _key(t, Qt.Key_Y, Qt.ControlModifier) is True
    assert t.project.start == (2000, 1500)
    t.save_now(force=True)
    assert t.store.load(t.project.id).start == (2000, 1500)
    out = tmp_path / "s.cavemap.json"
    t.export_project(str(out))
    assert json.loads(out.read_text())["start"] == [2000, 1500]
    # typed x, y still works as an alternative for a mine without a start
    t.new_project("Second")
    assert t.picking_start                                   # a new mine asks for its start
    t.ed_here.setText("300, 400"); t._here_typed()
    assert t.project.start == (300, 400) and t.project.here == (300, 400) and not t.picking_start
    t.set_pick_start(True)
    assert _key(t, Qt.Key_Escape) and not t.picking_start and t.project.start == (300, 400)


def test_event_ores_are_not_tile_types_and_old_files_still_load(tmp_path):
    assert "adamantine" not in cm.TYPE_KEYS and "glimmersteel" not in cm.TYPE_KEYS
    assert "adamantine" not in cm.ORE_TYPES and "glimmersteel" not in cm.ORE_TYPES
    st = cm.ProjectStore(str(tmp_path / "old"))
    old = {"format": cm.FORMAT, "version": 1, "name": "Old mine", "server": "Cadence", "id": "old1",
           "tiles": {"tunnel": [10, 10], "adamantine": [11, 10, 12, 10], "glimmersteel": [13, 10], "iron": [14, 10]},
           "notes": []}
    path = st.pdir + "/old1.json"
    with open(path, "w") as f:
        json.dump(old, f)
    p = st.load("old1")
    assert p is not None and p.tiles == {(10, 10): "tunnel", (14, 10): "iron"}
    imp = tmp_path / "old-export.cavemap.json"
    imp.write_text(json.dumps(old))
    q = st.import_file(str(imp))
    assert q.tiles == {(10, 10): "tunnel", (14, 10): "iron"}


# ------------------------------------------------------------------ brush size
def test_brush_paint_erase_hover_keys_and_state(tmp_path, app):
    from PySide6.QtCore import Qt
    from wurmcompanion.core.gui.cave_tab import CaveMapTab
    t = _tab(tmp_path, app)
    assert t.brush == 1 and t.cb_brush.currentData() == 1
    t.set_start(100, 100)
    t.set_mode("mine")
    # 2 x 2: the anchor is the top-left corner
    t.set_brush(2)
    assert sorted(t.brush_cells(10, 10)) == [(10, 10), (10, 11), (11, 10), (11, 11)]
    t.set_tool("paint"); t.select_type("iron")
    t._on_stroke("begin", 10.5, 10.5); t._on_stroke("end", 10.5, 10.5)
    assert {k for k, v in t.project.tiles.items() if v == "iron"} == {(10, 10), (10, 11), (11, 10), (11, 11)}
    t.undo()
    assert not any(v == "iron" for v in t.project.tiles.values())          # one undo step for the whole square
    # hover highlight covers the brush square
    t._on_hover(10.5, 10.5)
    assert t.hover_tile.isVisible() and t.hover_tile.n == 2 and (t.hover_tile.x0, t.hover_tile.y0) == (10, 10)
    # 3 x 3: the anchor is the centre; keyboard marking uses the position as anchor
    t.set_brush(3)
    t.set_here(50, 50)
    t.select_type("copper")
    _key(t, Qt.Key_Space)
    assert sum(1 for v in t.project.tiles.values() if v == "copper") == 9 and t.project.tiles[(49, 49)] == "copper"
    t.undo()
    assert not any(v == "copper" for v in t.project.tiles.values())
    t._on_hover(50.5, 50.5)
    assert (t.hover_tile.x0, t.hover_tile.y0, t.hover_tile.n) == (49, 49, 3)
    t.feed_line("You mine some tin ore.")
    _key(t, Qt.Key_Return)
    assert sum(1 for v in t.project.tiles.values() if v == "tin") == 9
    _key(t, Qt.Key_Right, Qt.ShiftModifier)                                  # step east and mark with the brush
    assert t.project.here == (51, 50) and t.project.tiles[(52, 51)] == "copper"
    _key(t, Qt.Key_Delete)
    assert (51, 50) not in t.project.tiles and (50, 49) not in t.project.tiles
    # clipping at the map edge
    assert sorted(t.brush_cells(0, 0)) == [(0, 0), (0, 1), (1, 0), (1, 1)]
    # set position, note and mine start stay single-tile
    t.set_tool("here"); t._on_click(70.5, 70.5)
    assert t.project.here == (70, 70) and (70, 70) not in t.project.tiles and not t.hover_tile.isVisible()
    # [ and ] cycle the brush
    t.set_brush(1)
    _key(t, Qt.Key_BracketRight, text="]")
    assert t.brush == 2 and t.cb_brush.currentData() == 2
    _key(t, Qt.Key_BracketRight, text="]"); _key(t, Qt.Key_BracketRight, text="]")
    assert t.brush == 3
    _key(t, Qt.Key_BracketLeft, text="[")
    assert t.brush == 2
    assert t.store.state()["brush"] == 2
    again = CaveMapTab(base_dir=str(tmp_path / "cave"))
    assert again.brush == 2 and again.cb_brush.currentData() == 2


# ------------------------------------------------------------------ wall-break log cues (2.4.0)
def test_wall_cues_are_off_by_default_and_change_only_the_selected_tile(tmp_path, app):
    from PySide6.QtCore import Qt
    from wurmcompanion.core.events import Event, Kind
    t = _tab(tmp_path, app)
    assert not t.chk_wall_cues.isChecked()
    t.set_here(1000, 2000)
    t.set_brush(3)                                              # the brush never applies to log cues
    assert t.feed_event(Event(Kind.WALL_BREAKS, "The wall breaks!")) is None
    assert (1000, 2000) not in t.project.tiles
    t.chk_wall_cues.setChecked(True)
    assert t.store.state().get("wall_cues") is True
    assert t.feed_event(Event(Kind.WALL_SOON, "The wall will break soon.")) == "wall_soon"
    assert t.project.tiles == {(1000, 2000): "wall_soon"}
    assert t.feed_event(Event(Kind.WALL_BREAKS, "The wall breaks!")) == "tunnel"
    assert t.project.tiles == {(1000, 2000): "tunnel"}
    t.undo()
    assert t.project.tiles == {(1000, 2000): "wall_soon"}
    t.chk_wall_cues.setChecked(False)
    t.feed_event(Event(Kind.WALL_BREAKS, "The wall breaks!"))
    assert t.project.tiles == {(1000, 2000): "wall_soon"}
    assert t.feed_event(Event(Kind.UNKNOWN, "You mine some iron ore.")) == "iron"
    # U marks "wall nearly open" at the position (with the brush, like M), and is not used by anything else
    t.set_brush(1); t.set_here(10, 10)
    assert _key(t, Qt.Key_U) and t.project.tiles[(10, 10)] == "wall_soon"
    assert "wall_soon" in cm.TYPE_KEYS and cm.TYPE_LABEL["wall_soon"] == "Wall nearly open"
    assert not any(hot.lower() == "u" for _k, _l, _c, hot in cm.TILE_TYPES)
