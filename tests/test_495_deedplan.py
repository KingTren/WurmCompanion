"""0.4.12: deed plan import (parser, summary, deed line, discovery, compare), the Deed tab, upkeep prefill, header fixes.

Fixtures are crops of real exports (tile data only, generic file names) plus a gzip of one whole export, all in
tests/data/deedplan.  Synthetic XML covers odd input.
"""
from __future__ import annotations

import gzip
import os
import shutil
from pathlib import Path

import pytest

from wurmcompanion.core import deedplan as dp

DATA = Path(__file__).parent / "data" / "deedplan"


def _tile(x, y, h=100, ground="gr", level=""):
    return '<tile height="%s" x="%d" y="%d"><ground id="%s"/><level value="0">%s</level></tile>' % (h, x, y, ground, level)


def _xml(tiles, w=10, h=10):
    return '<?xml version="1.0"?><map height="%d" width="%d">%s</map>' % (h, w, "".join(tiles))


def _rect_tiles(x0, y0, x1, y1, w=12, h=12, drop=()):
    """A closed bkdl rectangle covering tiles x0..x1-1 / y0..y1-1 inside a (w+1) x (h+1) record grid."""
    out = []
    for y in range(h + 1):
        for x in range(w + 1):
            inner = ""
            if y in (y0, y1) and x0 <= x < x1 and ("h", x, y) not in drop:
                inner += '<hBorder id="bkdl"/>'
            if x in (x0, x1) and y0 <= y < y1 and ("v", x, y) not in drop:
                inner += '<vBorder id="bkdl"/>'
            out.append(_tile(x, y, level=inner))
    return out


# ------------------------------------------------------------------ the real-data fixtures
@pytest.fixture(scope="module")
def full():
    with gzip.open(DATA / "full_new.MAP.gz", "rb") as f:
        return dp.parse_text(f.read(), "deed.Sample_Deed.20261206.1918.MAP")


def test_full_export_structure(full):
    assert (full.header_w, full.header_h) == (64, 49)
    assert len(full.tiles) == 3250                      # 0..64 x 0..49 inclusive: the header is the largest index
    assert full.size_tiles() == (65, 50)
    assert full.name == "Sample_Deed" and full.display_name == "Sample Deed"
    assert not full.unknown and not full.unknown_attrs and full.bad_tiles == 0


def test_full_export_deed_line_is_the_closed_52_by_37(full):
    d = full.deed
    assert d.status == "closed" and d.border_id == "bkdl"
    assert (d.x0, d.y0, d.x1, d.y1) == (6, 6, 58, 43)
    assert (d.width, d.height, d.tiles) == (52, 37, 1924)
    assert d.segments == 178 and d.coverage == 1.0 and d.stray == 0
    assert dp.upkeep_size(full)[:2] == (52, 37)


def test_full_export_counts(full):
    s = dp.summarize(full)
    assert s.tile_count == 3250 and sum(s.ground.values()) == 3250
    assert s.tree_total == 776 and s.bush_total == 46
    assert s.wall_total == 86 and sum(s.roofs.values()) == 18 and dict(s.roofs) == {"sRoof@1": 18}
    assert s.markers["token"] == 1 and not s.other_objects
    assert s.h_min == 5 and s.h_max == 409 and round(s.h_avg, 1) == 193.4
    assert s.h_min_at == (0, 49)
    sd = dp.summarize(full, "deed")
    assert sd.tile_count == 1924 and sd.tree_total == 385 and sd.bush_total == 17 and sd.wall_total == 74
    assert dp.summarize(full, "deed").scope == "deed"


def test_crop_fixture_details():
    p = dp.load_file(str(DATA / "sample_new.MAP"))
    assert len(p.tiles) == 323 and p.deed.status == "none"          # only the south border row is inside the crop
    houses = [t for t in p.tiles.values() if any(lv.roofs for lv in t.levels)]
    assert len(houses) == 18 and all(len(t.levels) == 2 and t.levels[1].value == 1 for t in houses)
    rev = [e for t in p.tiles.values() for lv in t.levels for e in lv.hwalls + lv.vwalls if e.attrs.get("reversed")]
    assert rev and dp.wall_category("dsArch") == "arch"
    s = dp.summarize(p)
    assert s.tree_total == 43 and s.bush_total == 2 and s.upper_level_tiles == 18
    assert dp.upkeep_size(p) is None                                  # no complete deed line -> never prefilled


def test_old_vs_new_diff_on_real_crops():
    old = dp.load_file(str(DATA / "sample_old.MAP"))
    new = dp.load_file(str(DATA / "sample_new.MAP"))
    d = dp.diff_plans(old, new)
    assert d.compared_tiles == 323 and d.only_new == d.only_old == 0
    assert sum(d.ground_changes.values()) == 181 and d.ground_changes[("gr", "pd")] == 47
    assert d.structure_delta["roof sRoof"] == 18 and d.structure_delta["Wooden fence gate"] == -2
    assert d.tree_delta["maple"] > 0 and d.tree_delta["pine"] < 0
    assert len(d.changed_tiles) == 262 and d.height_changed == 124
    assert any("Ground changed" in ln for ln in d.lines())
    same = dp.diff_plans(new, new)
    assert not same.changed_tiles and not same.ground_changes and not same.tree_delta
    assert "Ground: no changes." in same.lines()


# ------------------------------------------------------------------ vocabulary
def test_object_classification():
    assert dp.classify_object("maple") == ("tree", "maple", "")
    assert dp.classify_object("fir B".replace(" ", "")) == ("tree", "fir", "B")
    assert dp.classify_object("lemonS") == ("tree", "lemon", "S")
    assert dp.classify_object("cam") == ("bush", "cam", "")
    assert dp.classify_object("grape")[0] == "bush"
    assert dp.classify_object("token")[0] == "marker"
    assert dp.classify_object("mystery")[0] == "other"
    assert dp.object_label("olea") == "Oleander bush" and dp.object_label("pineB") == "Pine tree (big)"


def test_wall_categories():
    assert [dp.wall_category(i) for i in ("wFence", "wFenceG", "hHedge", "wPlan", "dsBars", "sstFence")] == \
        ["fence", "gate", "hedge", "plan", "arch", "fence"]
    assert dp.tag_category("hFloor") == "floor" and dp.tag_category("foo") == "other"


# ------------------------------------------------------------------ robustness
def test_unknown_elements_are_kept_and_counted():
    inner = ('<object id="oak" position="TOP_LEFT" rotation="3" colour="red"/><hFloor id="wood"/><weird id="x"/>'
             '<hWall id="wFence" style="fancy"/>')
    xml = _xml([_tile(0, 0, level=inner).replace("</tile>", "<mystery a='1'/></tile>"), _tile(1, 0)])
    xml = xml.replace("</map>", "<note text='hi'/></map>")
    p = dp.parse_text(xml)
    assert p.unknown["level/hFloor"] == 1 and p.unknown["level/weird"] == 1
    assert p.unknown["tile/mystery"] == 1 and p.unknown["map/note"] == 1
    assert p.unknown_attrs["object@colour"] == 1 and p.unknown_attrs["hWall@style"] == 1
    t = p.get(0, 0)
    assert [e.id for e in t.levels[0].floors] == ["wood"] and [e.tag for e in t.levels[0].other] == ["weird"]
    assert t.other[0].tag == "mystery"
    s = dp.summarize(p)
    assert s.tree_total == 1 and sum(s.floors.values()) == 1 and s.wall_total == 1


@pytest.mark.parametrize("data", [b"", b"   ", b"not xml at all", b"<map><tile x='1'", b"<html></html>", b"<map/>",
                                  b"<map><tile x='a' y='b' height='c'/></map>",
                                  b'<!DOCTYPE map [<!ENTITY a "b">]><map/>'])
def test_garbage_raises_only_deedparseerror(data):
    with pytest.raises(dp.DeedParseError):
        dp.parse_text(data)


def test_bad_values_do_not_crash():
    xml = _xml(['<tile x="1" y="1"/>', '<tile x="2" y="2" height="oops"><ground/><level/></tile>',
                '<tile x="-1" y="3" height="5"/>', '<tile y="3" height="5"/>', _tile(1, 1, h=7)])
    p = dp.parse_text(xml)
    assert p.bad_tiles == 2 and p.duplicate_tiles == 1
    assert p.get(1, 1).height == 7 and p.get(2, 2).height == 0 and p.get(2, 2).ground == ""
    assert any("no usable height" in w for w in p.warnings)
    s = dp.summarize(p)
    assert s.tile_count == 2


def test_headerless_and_oversize(tmp_path):
    p = dp.parse_text('<map><tile x="0" y="0" height="1"/></map>')
    assert (p.header_w, p.header_h) == (0, 0) and p.size_tiles() == (1, 1)
    f = tmp_path / "deed.X.20260101.0101.MAP"
    f.write_bytes(b"x")
    with pytest.raises(dp.DeedParseError):
        dp.load_file(str(tmp_path / "missing.MAP"))
    old = dp.MAX_BYTES
    try:
        dp.MAX_BYTES = 0
        with pytest.raises(dp.DeedParseError):
            dp.load_file(str(f))
    finally:
        dp.MAX_BYTES = old


# ------------------------------------------------------------------ deed line
def test_closed_rectangle_detected():
    p = dp.parse_text(_xml(_rect_tiles(3, 2, 9, 8)))
    d = p.deed
    assert d.status == "closed" and (d.x0, d.y0, d.x1, d.y1) == (3, 2, 9, 8) and (d.width, d.height) == (6, 6)
    assert d.contains(3, 2) and d.contains(8, 7) and not d.contains(9, 7) and not d.contains(2, 2)
    assert dp.upkeep_size(p)[:2] == (6, 6)
    assert dp.summarize(p, "deed").tile_count == 36
    assert dp.summarize(p, "all").tile_count == 169


def test_open_rectangle_is_partial_and_never_used():
    p = dp.parse_text(_xml(_rect_tiles(3, 2, 9, 8, drop={("h", 5, 2), ("v", 9, 4)})))
    assert p.deed.status == "partial" and 0.8 < p.deed.coverage < 1.0
    assert dp.upkeep_size(p) is None
    assert dp.summarize(p, "deed").tile_count == 36                  # scope still follows the detected box


def test_no_borders_means_no_deed_line():
    p = dp.parse_text(_xml([_tile(0, 0), _tile(1, 0)]))
    assert p.deed.status == "none" and dp.upkeep_size(p) is None
    assert dp.summarize(p, "deed").tile_count == 2                    # no line: the scope falls back to everything


def test_stray_border_segment_stops_it_being_closed():
    tiles = _rect_tiles(3, 2, 9, 8)
    tiles[0] = _tile(0, 0, level='<hBorder id="bkdl"/>')
    p = dp.parse_text(_xml(tiles))
    assert p.deed.status == "partial" and p.deed.stray == 1 and dp.upkeep_size(p) is None


# ------------------------------------------------------------------ files
def _touch(d, name, size=10):
    p = Path(d) / name
    p.write_bytes(b"x" * size)
    return p


def test_discovery_newest_per_deed(tmp_path):
    for n in ("deed.Alpha_One.20250907.1827.MAP", "deed.Alpha_One.20261206.1918.MAP", "deed.Alpha_One.20261206.0900.MAP",
              "deed.Beta.20250101.0101.MAP", "notes.txt", "deed.bad.MAP", "deed.Gamma.2026.MAP"):
        _touch(tmp_path, n)
    files = dp.list_deed_files(str(tmp_path))
    assert [f.name for f in files] == ["Alpha_One", "Alpha_One", "Alpha_One", "Beta"]
    best = dp.newest_per_deed(files)
    assert set(best) == {"alpha_one", "beta"}
    assert best["alpha_one"].path.endswith("20261206.1918.MAP")
    assert [os.path.basename(f.path) for f in dp.older_exports(files, best["alpha_one"])] == \
        ["deed.Alpha_One.20261206.0900.MAP", "deed.Alpha_One.20250907.1827.MAP"]
    assert dp.pick_default(files).name == "Alpha_One"
    # the deed that was open last time wins over a newer export of another deed
    assert dp.pick_default(files, str(tmp_path / "deed.Beta.20240101.0000.MAP")).name == "Beta"
    assert dp.pick_default([]) is None
    assert dp.list_deed_files(str(tmp_path / "nope")) == [] and dp.list_deed_files("") == []


def test_filename_stamp():
    n, st = dp.parse_filename(r"C:\Users\x\wurm\deed.Some_Deed.20261206.1918.MAP")
    assert n == "Some_Deed" and st > 0
    assert dp.parse_filename("random.map") == ("", 0.0)


# ------------------------------------------------------------------ controller + GUI
@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.core.gui import theme
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    return app


def _wurm_dir(tmp_path):
    d = tmp_path / "wurm"
    d.mkdir()
    shutil.copy(DATA / "sample_old.MAP", d / "deed.Sample_Deed.20250907.1827.MAP")
    with gzip.open(DATA / "full_new.MAP.gz", "rb") as f:
        (d / "deed.Sample_Deed.20261206.1918.MAP").write_bytes(f.read())
    return d


def _ctl(wurm_dir=""):
    from wurmcompanion.controller import CompanionController as Controller
    from wurmcompanion.settings import CompanionSettings as Settings
    s = Settings()
    s.wurm_dir = str(wurm_dir)
    return Controller(s, save=False)


def test_controller_picks_newest_export_and_remembers(tmp_path):
    d = _wurm_dir(tmp_path)
    ctl = _ctl(d)
    plan = ctl.current_deed()
    assert plan.path.endswith("20261206.1918.MAP") and plan.deed.status == "closed"
    assert ctl.current_deed() is plan
    assert ctl.settings.deed_file == "" or ctl.settings.deed_file.endswith(".MAP")
    assert _ctl("").current_deed() is None and _ctl(tmp_path / "missing").current_deed() is None


def test_deed_tab_loads_and_summarises(qapp, tmp_path):
    from wurmcompanion.core.gui.deed_tab import DeedTab
    ctl = _ctl(_wurm_dir(tmp_path))
    tab = DeedTab(ctl)
    tab.resize(1100, 700); tab.show(); qapp.processEvents()
    assert tab.plan is not None and tab.plan.deed.width == 52
    assert tab.combo.count() == 1 and "Sample Deed" in tab.combo.itemText(0)
    s = tab.summary()
    assert s.tile_count == 3250 and s.tree_total == 776
    tab.set_scope("deed")
    assert tab.summary().tile_count == 1924
    texts = " ".join(l.text() for l in tab.body.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
    assert "52 × 37" in texts and "closed rectangle" in texts and "Every element and attribute" in texts


def test_scope_toggle_keeps_panel_scroll(qapp, tmp_path):
    from wurmcompanion.core.gui.deed_tab import DeedTab
    tab = DeedTab(_ctl(_wurm_dir(tmp_path)))
    tab.resize(1100, 500); tab.show(); qapp.processEvents()
    bar = tab.panel.verticalScrollBar()
    assert bar.maximum() > 100
    bar.setValue(150)
    tab.set_scope("deed")
    for _ in range(3):
        qapp.processEvents()
    assert abs(bar.value() - 150) <= 2


def test_deed_tab_cards_and_tables_fit(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QWidget
    from wurmcompanion.core.gui.deed_tab import DeedTab, _CountTable
    from wurmcompanion.core.gui.widgets import StatCard
    tab = DeedTab(_ctl(_wurm_dir(tmp_path)))
    tab.resize(1100, 700); tab.show(); qapp.processEvents()
    vpw = tab.panel.viewport().width()                           # nothing may need more width than the panel gives it
    wide = [(type(w).__name__, w.objectName(), (getattr(w, "text", lambda: "")() or "")[:30], w.minimumSizeHint().width(), w.minimumWidth())
            for w in tab.body.findChildren(QWidget) if max(w.minimumSizeHint().width(), w.minimumWidth()) > vpw]
    env = (qapp.font().family(), qapp.font().pixelSize(), qapp.font().pointSizeF(), tab.logicalDpiX(), tab.devicePixelRatioF(),
           len(qapp.styleSheet()), qapp.style().objectName(), tab.font().pixelSize(), tab.font().pointSizeF(), os.environ.get("QT_FONT_DPI"))
    assert not wide and tab.body.minimumSizeHint().width() <= vpw, (env, vpw, tab.body.minimumSizeHint().width(), wide,
                                                                   tab.panel.horizontalScrollBar().maximum(), tab.body.width())
    cards = tab.body.findChildren(StatCard)
    assert len(cards) == 6
    rects = []
    for c in cards:
        c.adjustSize(); qapp.processEvents()
        assert c.width() >= c.minimumWidth() and c.height() >= c.minimumHeight()
        for lab in (c.value, c.label):
            r = lab.contentsRect()
            br = lab.fontMetrics().boundingRect(r, int(Qt.TextWordWrap), lab.text())
            assert br.width() <= r.width() + 2 and br.height() <= r.height() + 2, (lab.text(), br, r)
        rects.append(c.geometry().translated(c.parentWidget().geometry().topLeft()))
    for i in range(len(rects)):                                  # no two cards overlap
        for j in range(i + 1, len(rects)):
            assert not rects[i].intersects(rects[j]), (i, j, rects[i], rects[j])
    for t in tab.body.findChildren(_CountTable):                 # tables show every row, nothing hidden
        assert t.height() >= t.rowCount() * t.rowHeight(0)


def test_deed_canvas_hit_test_zoom_and_hover(qapp, tmp_path):
    from wurmcompanion.core.gui.deed_tab import DeedTab
    tab = DeedTab(_ctl(_wurm_dir(tmp_path)))
    tab.resize(1100, 700); tab.show(); qapp.processEvents()
    cv = tab.canvas
    r = cv.tile_rect(30, 27)
    assert cv.tile_at(r.center().x(), r.center().y()) == (30, 27)
    assert cv.tile_at(-50, -50) is None
    txt = cv.describe(31, 26)
    assert "tile x 31, y 26" in txt and "token" in txt and "inside the deed line" in txt and "ground" in txt and "height" in txt
    assert "outside the deed line" in cv.describe(1, 1)
    before = cv.scale
    cv.zoom_by(2.0, r.center().x(), r.center().y())
    assert cv.scale == pytest.approx(before * 2)
    r2 = cv.tile_rect(30, 27)                                    # zoom is about the cursor: that tile stays put
    assert abs(r2.center().x() - r.center().x()) <= cv.scale and abs(r2.center().y() - r.center().y()) <= cv.scale
    cv.fit()
    assert cv.scale == pytest.approx(before, rel=0.05)
    cv.zoom_by(1000)
    assert cv.scale == cv.MAX_SCALE
    cv.zoom_by(1e-6)
    assert cv.scale == cv.MIN_SCALE
    # toggles repaint without error
    for a in ("show_height", "show_objects", "show_structs", "show_grid", "show_deed"):
        setattr(cv, a, not getattr(cv, a))
        cv.grab()
    cv.fit()
    img = cv.grab().toImage()
    assert not img.isNull() and img.width() > 100


def test_height_shading_changes_colour(qapp, tmp_path):
    from wurmcompanion.core.gui.deed_tab import DeedTab
    tab = DeedTab(_ctl(_wurm_dir(tmp_path)))
    cv = tab.canvas
    lo = min(cv.plan.tiles.values(), key=lambda t: t.height)
    hi = max(cv.plan.tiles.values(), key=lambda t: t.height)
    lo.ground = hi.ground = "gr"
    cv.show_height = False
    assert cv.color_for(lo) == cv.color_for(hi)
    cv.show_height = True
    assert cv.color_for(lo).value() < cv.color_for(hi).value()


def test_compare_old_export(qapp, tmp_path):
    from wurmcompanion.core.gui.deed_tab import DeedTab
    d = _wurm_dir(tmp_path)
    tab = DeedTab(_ctl(d))
    tab.resize(1100, 700); tab.show(); qapp.processEvents()
    older = [f for f in tab.files if f.path.endswith("20250907.1827.MAP")][0]
    tab.compare_with(older.path)
    assert tab.diff is not None and tab.diff.compared_tiles == 323 and tab.diff.only_new == 2927 and tab.canvas.diff_tiles
    assert tab.cmp_combo.currentIndex() == 1
    tab.compare_with("")
    assert tab.diff is None and not tab.canvas.diff_tiles


def test_deed_tab_bad_file_and_empty_state(qapp, tmp_path):
    from wurmcompanion.core.gui.deed_tab import DeedTab
    empty = tmp_path / "empty"; empty.mkdir()
    tab = DeedTab(_ctl(empty))
    tab.resize(1000, 600); tab.show(); qapp.processEvents()
    assert tab.plan is None and tab.canvas.grab().width() > 0
    bad = tmp_path / "deed.Broken.20260101.0101.MAP"
    bad.write_text("<<<nope")
    assert tab.load_path(str(bad)) is False and "Could not open" in tab.error and tab.plan is None
    good = tmp_path / "deed.Fine.20260101.0101.MAP"
    good.write_text(_xml(_rect_tiles(3, 2, 9, 8)))
    assert tab.load_path(str(good)) is True and tab.error == "" and tab.plan.deed.width == 6
    assert tab.load_path(str(bad)) is False and tab.plan.deed.width == 6      # a bad pick keeps the open deed


def test_unknown_elements_listed_in_panel(qapp, tmp_path):
    from PySide6.QtWidgets import QLabel
    from wurmcompanion.core.gui.deed_tab import DeedTab
    f = tmp_path / "deed.Odd.20260101.0101.MAP"
    f.write_text(_xml([_tile(0, 0, level='<hFloor id="wood"/><zzz/>'), _tile(1, 0)]))
    tab = DeedTab(_ctl(tmp_path))
    assert tab.load_path(str(f))
    texts = " ".join(l.text() for l in tab.body.findChildren(QLabel))
    assert "level/hFloor" in texts and "level/zzz" in texts and "No deed line" in texts


# ------------------------------------------------------------------ upkeep
def test_upkeep_prefill_from_closed_deed_line(qapp, tmp_path):
    from wurmcompanion.core.gui.info_tab import InfoTab
    ctl = _ctl(_wurm_dir(tmp_path))
    it = InfoTab(ctl)
    assert (it.up_w.value(), it.up_h.value()) == (52, 37)
    assert it.up_peri.value() == 5 and it.up_guards.value() == 0 and it.up_cits.value() == 1 and it.up_fund.text() == ""
    note = it.deed_note_lbl.text()
    assert "52 × 37" in note and "65 × 50" in note and "does not say" in note
    assert "1924 × 20i" in it.upkeep_lbl.text()                   # the estimate uses the imported tile count


def test_upkeep_untouched_without_a_deed_line(qapp, tmp_path):
    from wurmcompanion.core.gui.info_tab import InfoTab
    from wurmcompanion.core import deedplan
    it = InfoTab(_ctl(""))
    assert (it.up_w.value(), it.up_h.value()) == (11, 11) and it.deed_note_lbl.text() == ""
    plan = deedplan.load_file(str(DATA / "sample_new.MAP"))
    it.apply_deed(plan)
    assert (it.up_w.value(), it.up_h.value()) == (11, 11)
    assert "no complete deed line" in it.deed_note_lbl.text() and "not changed" in it.deed_note_lbl.text()
    it.apply_deed(None)


