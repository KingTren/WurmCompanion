"""Deed map fix: tile / object ids are named and coloured from the Deed Planner 3.1.1 catalogue (no guesses),
unknown ids are flagged, and the top-down render is oriented like Deed Planner (north up, x not mirrored)."""
from __future__ import annotations

import gzip
import re
from collections import Counter
from pathlib import Path

import pytest

from wurmcompanion.core import deedcatalog as cat
from wurmcompanion.core import deedplan as dp

DATA = Path(__file__).parent / "data" / "deedplan"


@pytest.fixture
def full():
    return dp.parse_text(gzip.open(DATA / "full_new.MAP.gz").read(), "full_new.MAP")


def _raw_counts(tag):
    text = gzip.open(DATA / "full_new.MAP.gz").read().decode("utf-8", "replace")
    c = Counter()
    for m in re.finditer(r"<%s\b([^>]*)>" % tag, text):
        i = re.search(r'\bid="([^"]*)"', m.group(1))
        c[i.group(1) if i else ""] += 1
    return c


# ------------------------------------------------------------------ catalogue
def test_ground_ids_of_real_export_have_deed_planner_names_and_counts(full):
    expected = {"gr": 1837, "ssl": 453, "mb": 248, "pd": 216, "msl": 121, "gv": 94, "cs": 92, "ssl2": 73,
                "di": 31, "ro": 30, "csr": 16, "eg": 15, "lw": 12, "sl": 11, "wcaDoor": 1}
    assert dict(dp.summarize(full).ground) == expected
    assert dict(_raw_counts("ground")) == expected
    names = {g: dp.ground_name(g) for g in expected}
    assert names == {
        "gr": "Grass", "ssl": "Slate brick", "mb": "Marble brick", "pd": "Packed dirt", "msl": "Marble slab",
        "gv": "Gravel", "cs": "Cobblestone", "ssl2": "Slate slab", "di": "Dirt", "ro": "Rock",
        "csr": "Round cobblestone", "eg": "Enchanted grass", "lw": "Lawn", "sl": "Stone slab",
        "wcaDoor": "Wooden cave door"}
    assert all(dp.ground_known(g) for g in expected)
    assert all("?" not in n for n in names.values())
    # colours are the sampled Deed Planner texture averages, distinct enough to tell paving apart
    assert dp.ground_color("ssl") == "#3d3936" and dp.ground_color("ssl2") == "#35302d"
    assert dp.ground_color("gr") == "#505630"


def test_every_object_wall_roof_border_in_real_exports_is_in_the_catalogue():
    files = [DATA / "full_new.MAP.gz", DATA / "sample_new.MAP", DATA / "sample_old.MAP", DATA / "dp3_save.MAP"]
    missing = set()
    for f in files:
        raw = gzip.open(f).read() if f.suffix == ".gz" else f.read_bytes()
        text = raw.decode("utf-8", "replace")
        for tag, table in (("ground", cat.GROUNDS), ("object", cat.OBJECTS), ("hWall", cat.WALLS),
                           ("vWall", cat.WALLS), ("roof", cat.ROOFS), ("cave", cat.CAVES)):
            for m in re.finditer(r"<%s\b([^>]*)>" % tag, text):
                i = re.search(r'\bid="([^"]*)"', m.group(1))
                if i and i.group(1) not in table:
                    missing.add((tag, i.group(1)))
        for m in re.finditer(r"<[hv]Border\b([^>]*)>", text):
            i = re.search(r'\bid="([^"]*)"', m.group(1))
            if i and cat.border_name(i.group(1)).startswith("Unknown"):
                missing.add(("border", i.group(1)))
    assert not missing


def test_structure_and_object_names_from_deed_planner():
    assert cat.wall_name("sstFence") == "Slate fence"
    assert cat.wall_name("stsFence") == "Tall slate stone wall"
    assert cat.wall_name("sehiFenceG") == "Slate high iron fence gate"
    assert cat.wall_name("dsBars") == "Slate bars"
    assert cat.wall_name("hHedge") == "High hedge"
    assert cat.wall_name("wPlan") == "Wall plan"
    assert cat.roof_name("sRoof") == "Slate shingle roof"
    assert cat.border_name("bkdl") == "Black dotted line"
    assert dp.object_label("token") == "Settlement token"
    assert dp.object_label("appS") == "Apple tree (small)"
    assert dp.object_label("cam") == "Camellia bush"


def test_unknown_ids_are_flagged_not_guessed():
    assert not dp.ground_known("zz9")
    assert dp.ground_name("zz9") == "Unknown (id zz9)"
    assert dp.ground_color("zz9") is None                      # no hashed colour
    assert dp.object_label("blob") == "Unknown (id blob)"
    assert cat.wall_name("qWall") == "Unknown (id qWall)"
    xml = ('<map width="2" height="2">'
           '<tile x="0" y="0" height="1"><ground id="gr"/></tile>'
           '<tile x="1" y="0" height="1"><ground id="zz9"/><level value="0"><object id="blob" position="MIDDLE_CENTER"/>'
           '<hWall id="qWall"/></level></tile></map>')
    p = dp.parse_text(xml)
    s = dp.summarize(p)
    assert s.ground["zz9"] == 1 and s.other_objects["blob"] == 1 and s.walls["qWall"] == 1


# ------------------------------------------------------------------ Deed Planner 3 saves
def test_deed_planner_3_save_is_fully_recognised():
    p = dp.load_file(str(DATA / "dp3_save.MAP"))
    assert not p.unknown and not p.unknown_attrs, (dict(p.unknown), dict(p.unknown_attrs))
    assert sum(1 for t in p.tiles.values() if t.cave == "sw") == 2592
    objs = [o for t in p.tiles.values() for o in t.objects()]
    assert len(objs) == 142 and all("x" in o.attrs and "position" not in o.attrs for o in objs)


def test_object_fraction_north_up():
    assert dp.object_fraction({"position": "TOP_LEFT"}) == (0.2, 0.2)
    fx, fy = dp.object_fraction({"x": "0.6666667", "y": "3.333333"})     # DP3 top-left third
    assert fx == pytest.approx(1 / 6, abs=1e-3) and fy == pytest.approx(1 / 6, abs=1e-3)
    fx, fy = dp.object_fraction({"x": "3.333333", "y": "0.6666667"})     # DP3 bottom-right third
    assert fx == pytest.approx(5 / 6, abs=1e-3) and fy == pytest.approx(5 / 6, abs=1e-3)


# ------------------------------------------------------------------ orientation
@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    return app


def _canvas(qapp, plan):
    from wurmcompanion.core.gui.deed_tab import DeedCanvas
    cv = DeedCanvas()
    cv.resize(700, 560)
    cv.set_plan(plan)
    return cv


def test_north_is_up_and_x_is_not_mirrored(qapp, full):
    """Asymmetric landmarks of the 2026-12-06 export: the single wooden cave door tile at (1, 32) is on the
    west side and above the middle (y 32 of 0..49); the gravel patch (y 0..9) is along the south edge."""
    cv = _canvas(qapp, full)
    door = cv.tile_rect(1, 32)
    assert door.center().x() < cv.width() / 3                         # west = left, no x mirror
    assert door.center().y() < cv.height() / 2                        # y 32 is north of the middle -> upper half
    top = cv.tile_rect(10, cv._maxy)
    bottom = cv.tile_rect(10, cv._miny)
    assert top.top() < bottom.top()
    east = cv.tile_rect(cv._maxx, 10)
    west = cv.tile_rect(cv._minx, 10)
    assert west.left() < east.left()
    gv = [xy for xy, t in full.tiles.items() if t.ground == "gv"]
    assert max(y for _, y in gv) <= 9
    assert cv.tile_rect(*gv[0]).center().y() > cv.height() / 2        # gravel is south -> lower half
    for (x, y) in ((1, 32), (31, 26), (0, 0), (64, 49), (64, 0), (0, 49)):
        r = cv.tile_rect(x, y)
        assert cv.tile_at(r.center().x(), r.center().y()) == (x, y)


def test_house_walls_enclose_the_roof_on_screen(qapp, full):
    """Roof rows y=35..37; h walls on y=35 (south wall) and y=38 (north wall).  North up, the y=38 wall must be
    drawn above the roof and the y=35 wall below it."""
    cv = _canvas(qapp, full)
    roof = cv.tile_rect(25, 36)
    north_wall_y = cv.tile_rect(25, 38).bottom() + 1        # h wall = south edge of tile (25, 38)
    south_wall_y = cv.tile_rect(25, 35).bottom() + 1        # h wall = south edge of tile (25, 35)
    assert north_wall_y < roof.top() < roof.bottom() < south_wall_y


def test_pixel_colours_follow_the_deed_planner_ground(qapp, full):
    cv = _canvas(qapp, full)
    cv.show_height = False
    img = cv.grab().toImage()
    def px(x, y):
        r = cv.tile_rect(x, y)
        c = img.pixelColor(r.center().x(), r.center().y())
        return c
    grass = [xy for xy, t in full.tiles.items() if t.ground == "gr" and not t.objects()
             and not any(lv.hwalls or lv.vwalls or lv.roofs or lv.hborders or lv.vborders for lv in t.levels)]
    c = px(*grass[len(grass) // 2])
    want = dp.ground_color("gr")
    assert abs(c.red() - int(want[1:3], 16)) <= 6 and abs(c.green() - int(want[3:5], 16)) <= 6


def test_unknown_ground_is_hatched(qapp):
    tiles = []
    for y in range(4):
        for x in range(4):
            g = "zz9" if (x, y) == (1, 3) else "gr"
            tiles.append('<tile x="%d" y="%d" height="1"><ground id="%s"/></tile>' % (x, y, g))
    p = dp.parse_text('<map width="3" height="3">%s</map>' % "".join(tiles))
    cv = _canvas(qapp, p)
    cv.show_height = False
    img = cv.grab().toImage()
    def shades(x, y):
        r = cv.tile_rect(x, y).adjusted(1, 1, -1, -1)
        return {img.pixel(px, py) for px in range(r.left(), r.right() + 1) for py in range(r.top(), r.bottom() + 1)}
    assert len(shades(3, 0)) == 1                               # known grass: flat colour
    assert len(shades(1, 3)) > 1                                # unknown: stripes


def test_legend_panel_lists_names_with_counts(qapp, tmp_path):
    from PySide6.QtWidgets import QTableWidget
    from wurmcompanion.core.gui.deed_tab import DeedTab
    import shutil
    from wurmcompanion.controller import CompanionController as Controller
    from wurmcompanion.settings import CompanionSettings as Settings
    d = tmp_path / "wurm"; d.mkdir()
    with gzip.open(DATA / "full_new.MAP.gz") as src, open(d / "deed.Sample_Deed.20261206.1918.MAP", "wb") as dst:
        shutil.copyfileobj(src, dst)
    st = Settings(); st.wurm_dir = str(d)
    tab = DeedTab(Controller(st, save=False))
    tab.load_path(str(d / "deed.Sample_Deed.20261206.1918.MAP"))
    assert tab.plan is not None
    tab._build_summary()
    texts = []
    for tb in tab.body.findChildren(QTableWidget):
        for r in range(tb.rowCount()):
            texts.append((tb.item(r, 0).text(), tb.item(r, 1).text()))
    d = dict(texts)
    assert d.get("Slate brick  [ssl]") == "453"
    assert d.get("Packed dirt  [pd]") == "216"
    assert d.get("Wooden cave door  [wcaDoor]") == "1"
    assert not any("?" in k for k, _ in texts)
