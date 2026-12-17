"""2.5.0: My deed plan on the Map tab - the newest deed plan export laid over the community map, lined up by the deed token.

Synthetic fixtures only: made-up deed names, made-up coordinates."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog

from wurmcompanion.core import deedplan as dp
from wurmcompanion.core.worldmap import deedoverlay as dov


def _plan_xml(w, h, deed, token=None, dp3_token=False, walls=()):
    """A (w+1) x (h+1) record export with a closed bkdl deed line around tiles deed=(x0, y0, x1, y1) (x1 / y1 exclusive)."""
    x0, y0, x1, y1 = deed
    out = []
    for y in range(h + 1):
        for x in range(w + 1):
            inner = ""
            if y in (y0, y1) and x0 <= x < x1:
                inner += '<hBorder id="bkdl"/>'
            if x in (x0, x1) and y0 <= y < y1:
                inner += '<vBorder id="bkdl"/>'
            if token == (x, y):
                inner += ('<object id="token" x="2.0" y="2.0" rotation="0.0"/>' if dp3_token else
                          '<object id="token" position="MIDDLE_CENTER" rotation="0.0"/>')
            if (x, y) in walls:
                inner += '<hWall id="sWallStone"/>'
            out.append('<tile height="10" x="%d" y="%d"><ground id="gr"/><level value="0">%s</level></tile>' % (x, y, inner))
    return '<?xml version="1.0"?><map height="%d" width="%d">%s</map>' % (h, w, "".join(out))


def _plan(w, h, deed, token=None, name="deed.Oak_Hollow.20261201.1200.MAP", **kw):
    return dp.parse_text(_plan_xml(w, h, deed, token, **kw).encode(), name)


# ------------------------------------------------------------------ links and coordinates
@pytest.mark.parametrize("text,want", [
    ("https://cadence.yaga.host/#1234,567", (1234, 567)),
    ("https://womaps.yaga.info/?cadence#10,20", (10, 20)),
    ("#5,6", (5, 6)), ("1234, 567", (1234, 567)), ("1234 567", (1234, 567)), ("(7; 8)", (7, 8)),
    ("", None), ("hello", None), ("1,2,3", None), ("-1, 5", None), ("5000, 1", None),
])
def test_parse_location(text, want):
    assert dov.parse_location(text, 4096) == want


def test_map_link():
    assert dov.map_link("Cadence", 12, 34) == "https://cadence.yaga.host/#12,34"
    assert dov.map_link("Harmony", 1, 2) == "https://womaps.yaga.info/?harmony#1,2"


def test_plan_to_world_flips_north():
    a = dov.Alignment(world_x=2000, world_y=1500, plan_x=10, plan_y=10)
    assert a.plan_to_world(10, 10) == (2000, 1500)
    assert a.plan_to_world(12, 13) == (2002, 1497)            # plan y grows north, world y grows south
    assert a.world_to_plan(2002, 1497) == (12, 13)
    assert a.corner_to_scene(10, 10) == (2000, 1501)          # SW corner of the token tile
    assert a.corner_to_scene(11, 11) == (2001, 1500)          # NE corner of the token tile


def test_deed_rect_and_tiles():
    plan = _plan(12, 12, (2, 3, 8, 7), token=(4, 5))
    assert plan.deed.status == "closed"
    assert dov.token_tiles(plan) == [(4, 5)]
    pl = dov.place(plan, dov.Alignment(world_x=1000, world_y=800, plan_x=4, plan_y=5))
    assert pl.status == "ok"
    # plan x 2..7 -> world 998..1003; plan y 3..6 -> world 801..798 (north = smaller world y)
    assert pl.deed_tiles(plan) == (998, 799, 1003, 802)
    assert pl.deed_rect(plan) == (998, 799, 6, 4)
    assert pl.export_rect(plan) == (996, 793, 13, 13)


def test_reexport_after_the_deed_grew_keeps_the_token_in_place():
    old = _plan(12, 12, (2, 3, 8, 7), token=(4, 5))
    saved = dov.Alignment(world_x=1000, world_y=800, plan_x=4, plan_y=5)
    before = dov.place(old, saved).deed_tiles(old)
    # the deed grew 4 tiles east and 2 north; the export's grid starts further out, so the token is on another plan tile
    new = _plan(20, 16, (5, 5, 15, 11), token=(7, 7), name="deed.Oak_Hollow.20261210.0900.MAP")
    pl = dov.place(new, saved)
    assert pl.status == "token-moved" and (pl.alignment.plan_x, pl.alignment.plan_y) == (7, 7)
    assert (pl.alignment.world_x, pl.alignment.world_y) == (1000, 800)
    w, n, e, s = pl.deed_tiles(new)
    assert (w, s) == (before[0], before[3])                    # west and south edges did not move
    assert e == before[2] + 4 and n == before[1] - 2


def test_dp3_token_and_no_token_and_two_tokens():
    assert dov.token_tiles(_plan(6, 6, (1, 1, 5, 5), token=(3, 3), dp3_token=True)) == [(3, 3)]
    a = dov.Alignment(world_x=50, world_y=60, plan_x=3, plan_y=3)
    assert dov.place(_plan(6, 6, (1, 1, 5, 5)), a).status == "no-token"
    two = dp.parse_text(_plan_xml(6, 6, (1, 1, 5, 5), token=(2, 2)).replace(
        '<tile height="10" x="4" y="4"><ground id="gr"/><level value="0">',
        '<tile height="10" x="4" y="4"><ground id="gr"/><level value="0"><object id="token" position="MIDDLE_CENTER" rotation="0.0"/>').encode(),
        "deed.Two.20261201.1200.MAP")
    assert dov.token_tiles(two) == [(2, 2), (4, 4)]
    assert dov.place(two, a).status == "several-tokens"
    assert dov.place(two, a.with_token(4, 4)).status == "ok"


# ------------------------------------------------------------------ files
def _write(path, text, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if mtime:
        os.utime(path, (mtime, mtime))


def test_find_exports_recursive_newest_first(tmp_path):
    xml = _plan_xml(6, 6, (1, 1, 5, 5), token=(3, 3))
    _write(str(tmp_path / "deed.Oak_Hollow.20261201.1200.MAP"), xml)
    _write(str(tmp_path / "plans" / "old" / "deed.Oak_Hollow.20261205.0800.MAP"), xml)
    _write(str(tmp_path / "players" / "someone" / "logs" / "deed.Skip_Me.20261231.2359.MAP"), xml)
    _write(str(tmp_path / "notes.txt"), "x")
    files = dov.find_exports(str(tmp_path))
    assert [os.path.basename(f.path) for f in files] == ["deed.Oak_Hollow.20261205.0800.MAP", "deed.Oak_Hollow.20261201.1200.MAP"]
    assert dov.newest_for(files, "oak hollow").path.endswith("20261205.0800.MAP")
    assert dov.find_exports(str(tmp_path / "missing")) == []


def test_store_round_trip(tmp_path):
    p = str(tmp_path / "deed-overlay.json")
    st = dov.AlignmentStore(p)
    st.set("Oak_Hollow", dov.Alignment(world_x=1, world_y=2, plan_x=3, plan_y=4))
    again = dov.AlignmentStore(p)
    a = again.get("oak hollow")
    assert (a.world_x, a.world_y, a.plan_x, a.plan_y, a.server, a.name) == (1, 2, 3, 4, "Cadence", "Oak_Hollow")
    again.remove("OAK_HOLLOW")
    assert dov.AlignmentStore(p).get("Oak_Hollow") is None
    with open(p, "w") as f:
        json.dump({"schema": 99, "deeds": {}}, f)
    newer = dov.AlignmentStore(p)
    assert newer.newer_schema
    with pytest.raises(OSError):
        newer.set("x", dov.Alignment())
    with open(p, "w") as f:
        f.write("{not json")
    assert dov.AlignmentStore(p).deeds == {}


# ------------------------------------------------------------------ the Map tab
@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class _Settings:
    character = ""
    map_mined_ore = True


class _Ctl:
    def __init__(self, wurm):
        self.settings = _Settings()
        self.log_source_listeners = []
        self.log_dir = ""
        self.wurm = wurm

    def save(self):
        pass

    def wurm_folder(self):
        return self.wurm


def _tab(tmp_path, wurm):
    from wurmcompanion.core.gui.map_tab import MapTab
    return MapTab(ctl=_Ctl(str(wurm)), cache_dir=str(tmp_path / "map"), load_base=False)


def test_map_tab_line_up_with_a_link_and_reuse_it_for_a_new_export(tmp_path, app):
    wurm = tmp_path / "wurm"
    _write(str(wurm / "deed.Oak_Hollow.20261201.1200.MAP"), _plan_xml(12, 12, (2, 3, 8, 7), token=(4, 5), walls={(3, 3)}))
    t = _tab(tmp_path, wurm)
    assert t.dp_plan is not None and t.dp_plan.name == "Oak_Hollow"
    assert "Not lined up" in t.dp_status.text() and not t.b_dp_goto.isEnabled()
    seen = {}

    def ask(dlg):
        seen["token"] = dlg.token
        seen["save_before"] = dlg.save_btn.isEnabled()
        dlg.loc_edit.setText("https://cadence.yaga.host/#1000,800")
        seen["save_after"] = dlg.save_btn.isEnabled()
        dlg.canvas.resize(400, 300); dlg.canvas.grab()                 # paints without errors
        return QDialog.Accepted
    t.ask = ask
    t.deed_plan_dialog()
    assert seen == {"token": (4, 5), "save_before": False, "save_after": True}
    assert t.dp_placement is not None and t.dp_placement.status == "ok"
    assert t.dp_placement.deed_tiles(t.dp_plan) == (998, 799, 1003, 802)
    assert t.dp_yaga_url() == "https://cadence.yaga.host/#1000,800"
    assert len(t.items["deed_plan"]) == 5 and t.layer_checks["deed_plan"].isChecked()
    assert t.selected == (1000, 800)
    t.resize(900, 700); t.view.grab()

    t.dp_nudge(1, -1)
    assert (t.dp_placement.alignment.world_x, t.dp_placement.alignment.world_y) == (1001, 799)
    t.dp_nudge(-1, 1)

    # a newer export of the same deed, grown and with its grid moved: picked up and placed by the token on its own
    _write(str(wurm / "deed.Oak_Hollow.20261210.0900.MAP"), _plan_xml(20, 16, (5, 5, 15, 11), token=(7, 7)))
    t.dp_rescan()
    assert t.dp_plan.path.endswith("20261210.0900.MAP")
    assert t.dp_placement.status == "token-moved"
    assert t.dp_placement.deed_tiles(t.dp_plan) == (998, 797, 1007, 802)

    # saved: a new tab (next start) shows it straight away
    t2 = _tab(tmp_path, wurm)
    assert t2.dp_placement is not None and t2.dp_yaga_url() == "https://cadence.yaga.host/#1000,800"
    # only on the server it was lined up on
    t2.set_server("Harmony")
    assert t2.dp_placement is None and "Cadence" in t2.dp_status.text()
    t2.set_server("Cadence")
    assert t2.dp_placement is not None


def test_map_tab_pick_the_token_on_the_map(tmp_path, app):
    wurm = tmp_path / "wurm"
    _write(str(wurm / "deed.Oak_Hollow.20261201.1200.MAP"), _plan_xml(12, 12, (2, 3, 8, 7), token=(4, 5)))
    t = _tab(tmp_path, wurm)
    from wurmcompanion.core.gui.deed_align import PICK_ON_MAP
    t.ask = lambda dlg: PICK_ON_MAP
    t.deed_plan_dialog()
    assert t._dp_pick == (4, 5) and "Click" in t.dp_status.text()
    t._on_click(1500.7, 1200.2)
    assert t._dp_pick is None
    a = t.dp_placement.alignment
    assert (a.world_x, a.world_y, a.plan_x, a.plan_y) == (1500, 1200, 4, 5)
    assert t.selected == (1500, 1200)


def test_map_tab_choose_another_file_and_no_exports(tmp_path, app):
    t = _tab(tmp_path, tmp_path / "empty")
    assert t.dp_plan is None and "No deed plan export" in t.dp_status.text() and not t.b_dp_align.isEnabled()
    other = tmp_path / "elsewhere" / "deed.Pine_Rest.20261101.1000.MAP"
    _write(str(other), _plan_xml(6, 6, (1, 1, 5, 5), token=(3, 3)))
    t.dp_use_file(str(other))
    assert t.dp_plan is not None and t.dp_plan.name == "Pine_Rest" and t.b_dp_align.isEnabled()
    bad = tmp_path / "elsewhere" / "deed.Broken.20261101.1000.MAP"
    _write(str(bad), "not xml at all")
    t.dp_use_file(str(bad))
    assert t.dp_plan is None and "Could not read" in t.dp_status.text()
