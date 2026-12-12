"""Area events page and the redesigned Rarity charts (1.1.2) - synthetic lines with invented names only."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import journal as j

T0 = 1_700_000_000.0


def _area():
    a = j.AreaEvents()
    for i, line in enumerate([
            "The settlement of Mossy Dell has just been founded by Rowan.",
            "The settlement of Old Mill has just been disbanded by Petra.",
            "The settlement of High Cairn has just been disbanded.",
            "The old mossback forest troll has been slain.",
            "Mossy Dell will disband in 24 hours.",
            "You stop the disbanding of Mossy Dell.",
            "You mine some ore."]):
        a.line(T0 + i, line)
    return a


def test_area_events_parsing_counts_filters():
    a = _area()
    assert [e["kind"] for e in a.events] == ["founded", "disbanded", "disbanded", "slain", "warning", "stopped"]
    assert a.events[0]["name"] == "Mossy Dell" and a.events[0]["who"] == "Rowan"
    assert a.events[2]["who"] == ""
    assert a.events[3]["name"] == "old mossback forest troll"
    c = a.counts()
    assert c["founded"] == 1 and c["disbanded"] == 2 and c["slain"] == 1 and c["warning"] == 1 and c["stopped"] == 1
    assert len(a.rows("disbanded")) == 2
    assert [e["name"] for e in a.rows("", "petra")] == ["Old Mill"]
    assert a.line(T0, "The young grey forest troll has been slain.") == "young grey forest troll"


def test_area_popup_only_when_enabled(tmp_path):
    got = []
    hub = j.JournalHub(str(tmp_path / "journal.json"), notify=lambda t, x: got.append(t))
    hub.line(T0, "The young grey forest troll has been slain.", "event", live=True)
    assert got == []                                   # off by default
    hub.set_unique_alerts(True)
    hub.line(T0 + 5, "The old mossback forest troll has been slain.", "event", live=True)
    hub.line(T0 + 9, "The old mossback forest troll has been slain.", "event", live=False)
    assert got == ["Unique slain"]
    assert len(hub.area.events) == 3


def test_rarity_activity_groups_and_months():
    from wurmcompanion.core.gui import journal_tab as jt
    g = jt.group_activities([("mine some ore", 4), ("mine some stone shards", 8), ("dig a hole", 2),
                             ("create a smaller log from the felled tree", 2), ("cut down the grape bush", 1)])
    assert g == [("Mining", 12), ("Cutting wood", 3), ("Digging", 2)]
    ms = [{"ts": T0}, {"ts": T0 + 86400}, {"ts": T0 + 40 * 86400}]
    months = jt.by_month(ms)
    assert sum(n for _, n in months) == 3 and months == sorted(months)


def test_rarity_and_area_pages_build():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.window import CompanionWindow
    ctl = CompanionController(CompanionSettings(), save=False)
    ctl.journal.area = _area()
    win = CompanionWindow(ctl); win.resize(1000, 680); win.show()
    jt = win.show_journal("rarity")
    page = jt.currentWidget()
    page.acts.set_rows([("Mining", 12), ("Digging", 2)]); page.months.set_rows([("2024-10", 5), ("2025-09", 10)])
    assert not page.acts.grab().isNull() and not page.months.grab().isNull()
    page.acts.set_rows([]); page.months.set_rows([])
    assert not page.months.grab().isNull()
    jt.show_page("area events")
    ap = jt.currentWidget()
    ap.refresh(True)
    assert ap.table.rowCount() == 6
    ap.kind.setCurrentIndex(ap.kind.findData("slain"))
    assert ap.table.rowCount() == 1
    ctl.shutdown(); win.deleteLater()
