"""2.4.0: the Map tab's "My deeds" layer - each character marks their own deed tokens on top of the community map, finds them
by name, moves or removes them, and keeps them through a map refresh.  Duplicate names (case-insensitive, per character and
server) are refused, and a community-map deed of the same name on another tile shows up as a hint."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class _Settings:
    character = "Alice"
    map_mined_ore = True


class _Ctl:
    def __init__(self):
        self.settings = _Settings()
        self.log_source_listeners = []
        self.log_dir = ""

    def save(self):
        pass


def _tab(tmp_path, app):
    from wurmcompanion.core.gui.map_tab import MapTab
    ctl = _Ctl()
    t = MapTab(ctl=ctl, cache_dir=str(tmp_path), load_base=False)
    return t, ctl


def _answer(name, x, y, note=""):
    seen = {}

    def ask(dlg):
        seen["dlg"] = dlg
        dlg.name.setText(name); dlg.x_tile.setValue(x); dlg.y_tile.setValue(y); dlg.note.setText(note)
        seen["save_enabled"] = dlg.save_btn.isEnabled()
        seen["warn"] = dlg.warn.text()
        seen["hint"] = dlg.hint.text() if dlg.hint.isVisible() or dlg.hint.text() else ""
        return QDialog.Accepted
    return ask, seen


def test_mark_find_edit_remove_and_keep_through_refresh(tmp_path, app):
    t, ctl = _tab(tmp_path, app)
    assert t.b_mark_deed.isEnabled() and t.personal_deeds is not None
    t.ask, _ = _answer("Oak Hollow", 1000, 900, "token by the gate")
    t.deed_marker_dialog(5, 5)
    pins = t.personal_deeds.pins
    assert [(p.label, p.x, p.y, p.server, p.note) for p in pins] == [("Oak Hollow", 1000, 900, "Cadence", "token by the gate")]
    assert len(t.items["my_deeds"]) == 2 and t.layer_checks["my_deeds"].isChecked()
    assert all(it.zValue() > 21 for it, _z in t.items["my_deeds"])          # drawn above the community deeds and labels
    t.rb_find_deed.setChecked(True); t._fill_find()
    assert t.find_box.itemText(1) == "Oak Hollow (my deed)"
    m = pins[0]
    t.ask, _ = _answer("Oak Hollow", 1010, 905)
    t.deed_marker_dialog(m.x, m.y, m)
    assert [(p.label, p.x, p.y) for p in t.personal_deeds.pins] == [("Oak Hollow", 1010, 905)]
    t.reload_data()                                                           # a map refresh redraws from the new data
    assert len(t.items["my_deeds"]) == 2
    again, _ = _tab(tmp_path, app)                                            # saved on disk
    assert [(p.label, p.x, p.y) for p in again.personal_deeds.pins] == [("Oak Hollow", 1010, 905)]
    t._change_personal_deed("remove", m.id)
    assert not t.personal_deeds.pins and not t.items["my_deeds"]


def test_markers_are_per_character_and_server(tmp_path, app):
    t, ctl = _tab(tmp_path, app)
    t.ask, _ = _answer("Oak Hollow", 100, 100)
    t.deed_marker_dialog(1, 1)
    ctl.settings.character = "Bob"; t._load_personal_deeds()
    assert t.personal_deeds.pins == [] and not t.items["my_deeds"]
    ctl.settings.character = "ALICE"; t._load_personal_deeds()                 # same character, other spelling
    assert len(t.personal_deeds.pins) == 1
    ctl.settings.character = ""; t._load_personal_deeds()
    assert not t.b_mark_deed.isEnabled() and t.personal_deeds is None
    t.deed_marker_dialog(1, 1)                                                # no character: nothing happens
    ctl.settings.character = "Alice"; t._load_personal_deeds()
    assert len(t.personal_deeds.pins) == 1


def test_duplicate_names_are_refused_case_insensitively(tmp_path, app):
    t, ctl = _tab(tmp_path, app)
    t.ask, _ = _answer("Oak Hollow", 100, 100)
    t.deed_marker_dialog(1, 1)
    t.ask, seen = _answer("  oak   HOLLOW ", 200, 200)
    t.deed_marker_dialog(2, 2)
    assert not seen["save_enabled"] and "already" in seen["warn"]
    assert len(t.personal_deeds.pins) == 1
    from wurmcompanion.core.worldmap.pins import Pin
    t._change_personal_deed("add", Pin(3, 3, category="Deed", label="OAK HOLLOW", server="Cadence"))
    assert len(t.personal_deeds.pins) == 1 and "already" in t.tool_status.text()
    m = t.personal_deeds.pins[0]
    t.ask, seen = _answer("Oak Hollow", 150, 150)                             # editing a marker keeps its own name
    t.deed_marker_dialog(m.x, m.y, m)
    assert seen["save_enabled"] and t.personal_deeds.pins[0].x == 150
    t._change_personal_deed("add", Pin(3, 3, category="Deed", label="Oak Hollow", server="Xanadu"))   # other server: fine
    assert len(t.personal_deeds.pins) == 2


def test_hint_when_the_community_map_shows_the_deed_elsewhere(tmp_path, app):
    from wurmcompanion.core.worldmap.sheet import Deed
    t, ctl = _tab(tmp_path, app)
    t.ask, _ = _answer("Oak Hollow", 1000, 900)
    t.deed_marker_dialog(1, 1)
    m = t.personal_deeds.pins[0]
    t.data.deeds = [Deed("oak hollow", 1000, 900)]
    assert t.yaga_hint(m) == ""                                               # same tile: no hint
    t.data.deeds = [Deed("Oak Hollow", 1040, 920), Deed("Elsewhere", 5, 5)]
    t._redraw_personal_deeds()
    assert t.yaga_hint(m) == "Yaga shows it at 1040, 920"
    assert any("Yaga shows it at 1040, 920" in it.toolTip() for it, _z in t.items["my_deeds"])
    t.ask, seen = _answer("Oak Hollow", 1000, 900)
    t.deed_marker_dialog(m.x, m.y, m)
    assert seen["hint"] == "Yaga shows it at 1040, 920"


def test_dialog_fits_its_contents(tmp_path, app):
    from PySide6.QtWidgets import QLayout
    from wurmcompanion.core.gui.map_tab import DeedMarkerDialog
    from wurmcompanion.core.worldmap.pins import Pin
    dlg = DeedMarkerDialog(Pin(10, 10, category="Deed", label="A", server="Cadence"), 4096, hint="Yaga shows it at 1, 2")
    dlg.show(); app.processEvents()
    assert dlg.layout().sizeConstraint() == QLayout.SetFixedSize
    assert dlg.size() == dlg.sizeHint() and dlg.width() >= 300
    assert dlg.x_tile.maximum() == 4095 and dlg.save_btn.isEnabled()
    dlg.close()
