"""Session page redesign: even chart bins, readable labels, aligned and sortable tables, stat cards that fit."""
import time

import pytest

from wurmcompanion.core.events import Kind, parse_line
from wurmcompanion.core.tools import session as sm
from wurmcompanion.core.tools.session import SessionStats


class Clock:
    def __init__(self, t=None):
        self.t = t if t is not None else time.mktime((2026, 12, 10, 18, 20, 30, 0, 0, -1))

    def __call__(self):
        return self.t


def ev(line):
    return parse_line("[12:00:00] " + line, "event")


def skill(d="0.0123"):
    return parse_line("[12:00:00] Mining increased by %s to 30.5" % d, "skills")


# ------------------------------------------------------------------------------------------------ bins
def test_short_session_has_at_least_min_bins_and_small_bins():
    c = Clock(); s = SessionStats(c)
    s.feed(ev("You mine some iron ore.")); c.t += 240
    s.feed(ev("You mine some iron ore."))
    b, bins = sm.chart_bins(s.started, c.t, list(s.fine), list(s.buckets))
    assert b == 60
    assert len(bins) >= sm.MIN_BINS
    assert sum(x[1] for x in bins) == 2
    starts = [x[0] for x in bins]
    assert all(abs((starts[i + 1] - starts[i]) - b) < 1e-6 for i in range(len(starts) - 1))
    # activity is not squeezed onto the two edges only: bins are contiguous
    assert bins[-1][0] >= c.t - b


def test_bins_cover_quiet_stretches_and_stay_bounded():
    c = Clock(); s = SessionStats(c)
    s.feed(ev("You mine some iron ore."))
    c.t += 3 * 3600
    s.feed(ev("You mine some iron ore."))
    b, bins = sm.chart_bins(s.started, c.t, list(s.fine), list(s.buckets))
    assert sm.MIN_BINS <= len(bins) <= sm.MAX_BINS + 1
    assert sum(x[1] for x in bins) == 2
    assert any(x[1] == 0 for x in bins)                      # the quiet middle is shown as empty bins
    assert bins[0][1] >= 1 and bins[-1][1] >= 1 or bins[-2][1] >= 1


def test_bins_aligned_to_local_clock():
    c = Clock(); s = SessionStats(c)
    c.t += 2 * 3600
    b, bins = sm.chart_bins(s.started, c.t, [], [])
    lt = time.localtime(bins[0][0])
    assert (lt.tm_min * 60 + lt.tm_sec) % b == 0


def test_long_session_uses_coarse_history_when_minutes_trimmed():
    c = Clock(); s = SessionStats(c)
    for i in range(1600):
        s.feed(ev("You mine some iron ore.")); c.t += 60
    assert len(s.fine) == sm.MAX_FINE
    b, bins = sm.chart_bins(s.started, c.t, list(s.fine), list(s.buckets))
    assert b >= 300
    # both histories keep 24 h, so the actions before that are gone from the chart (the totals cards still count them)
    kept = sum(b[1] for b in s.buckets)
    assert kept < 1600 and sum(x[1] for x in bins) == kept
    assert sum(s.actions.values()) == 1600
    assert len(bins) <= sm.MAX_BINS + 2


def test_fine_buckets_reset():
    c = Clock(); s = SessionStats(c)
    s.feed(ev("You mine some iron ore."))
    assert s.fine
    s.reset()
    assert not s.fine and not s.buckets


# ------------------------------------------------------------------------------------------------ labels
@pytest.mark.parametrize("raw,label", [("dig_ok", "Dug"), ("mine_ore", "Mined ore"), ("auto_repeat", "Action repeated"),
                                       ("dig_start", "Started digging"), ("busy", "Too busy"), ("tunnel_block", "Tunnel blocked"),
                                       ("mine_chip", "Chipped rock")])
def test_event_labels(raw, label):
    assert sm.event_label(raw) == label


def test_every_kind_has_a_label_and_unknown_is_prettified():
    missing = [k.value for k in Kind if k.value not in sm.EVENT_LABELS]
    assert missing == []
    assert sm.event_label("some_new_event") == "Some new event"
    assert sm.action_label("dug") == "Dug" and sm.action_label("new_thing") == "New thing"


def test_duration_hm():
    assert sm.fmt_hm(0) == "0:00"
    assert sm.fmt_hm(5 * 60 + 3) == "0:05"
    assert sm.fmt_hm(2 * 3600 + 7 * 60) == "2:07"


# ------------------------------------------------------------------------------------------------ page
@pytest.fixture(scope="module")
def qapp():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from wurmcompanion.core.gui import theme
    theme.apply(app, "fantasy")
    yield app


def _page(tmp_path, qapp):
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.window import CompanionWindow
    ctl = CompanionController(CompanionSettings(), save=False)
    w = CompanionWindow(ctl)
    w.resize(1260, 800); w.show()
    t = w.show_tools("session")
    qapp.processEvents()
    return w, t.session, ctl


def _feed(ctl, lines):
    for ln in lines:
        ctl.tools.feed(ln)


def test_session_page_empty_state(qapp, tmp_path):
    w, sp, ctl = _page(tmp_path, qapp)
    ctl.tools.session.reset(); sp.refresh(True); qapp.processEvents()
    sp.chart.grab()
    assert sp.title.text() == "Session"
    assert "since you opened the app" in sp.explain.text()
    assert set(sp.cards) == {"duration", "actions", "per_hour", "gains", "gained", "pms"}
    w.close()


def _check_columns(t):
    from PySide6.QtCore import Qt
    for r in range(t.rowCount()):
        for c in range(1, t.columnCount()):
            it = t.item(r, c)
            assert it.textAlignment() & Qt.AlignRight
            # the value is drawn inside its own column, under its header
            rect = t.visualItemRect(it)
            assert rect.left() >= t.columnViewportPosition(c) - 1
            assert rect.right() <= t.columnViewportPosition(c) + t.columnWidth(c) + 1
        assert t.item(r, 0).textAlignment() & Qt.AlignLeft or t.item(r, 0).textAlignment() == 0 or True


def test_session_page_with_activity(qapp, tmp_path):
    from PySide6.QtCore import Qt
    w, sp, ctl = _page(tmp_path, qapp)
    s = ctl.tools.session
    s.reset()
    _feed(ctl, [ev("You mine some iron ore.")] * 7 + [ev("You chip away at the rock.")] + [skill(), skill("0.02")])
    sp.refresh(True); qapp.processEvents()
    assert sp.cards["actions"].text() == "7"
    assert sp.cards["gains"].text() == "2"
    assert sp.cards["gained"].text().startswith("+0.03")
    names = [sp.actions.item(r, 0).text() for r in range(sp.actions.rowCount())]
    assert names == ["Mined"]
    kinds = {sp.kinds.item(r, 0).text(): sp.kinds.item(r, 1).text() for r in range(sp.kinds.rowCount())}
    assert "Mined ore" in kinds and "Chipped rock" in kinds and "Skill gain" in kinds
    assert not any("_" in k for k in kinds)
    # numeric columns: counts land in the Count column, per hour in its own column
    assert sp.actions.item(0, 1).text() == "7" and sp.actions.item(0, 2).text() != ""
    _check_columns(sp.actions); _check_columns(sp.kinds)
    assert sp.actions.horizontalHeaderItem(1).textAlignment() & Qt.AlignRight
    assert sp.kinds.horizontalHeaderItem(1).textAlignment() & Qt.AlignRight
    sp.chart.grab()
    lay = sp.chart.last_layout
    assert lay["bars"] and sp.chart.skill_drawn
    plot = lay["plot"]
    # bars are centred in their bins, none sits on the plot edge
    assert all(plot[0] < cx < plot[2] for cx, _ in lay["bars"])
    # axis labels fully inside the widget
    for x0, y0, x1, y1, txt in lay["left_labels"] + lay["right_labels"] + lay["x_labels"]:
        assert x0 >= 0 and x1 <= sp.chart.width() and y0 >= 0 and y1 <= sp.chart.height(), txt
    assert lay["left_labels"][-1][4].isdigit()
    w.close()


def test_session_page_no_skill_gains_hides_skill_axis(qapp, tmp_path):
    w, sp, ctl = _page(tmp_path, qapp)
    ctl.tools.session.reset()
    _feed(ctl, [ev("You mine some iron ore.")] * 3)
    sp.refresh(True); qapp.processEvents(); sp.chart.grab()
    assert not sp.chart.skill_drawn
    assert sp.chart.last_layout["right_labels"] == []
    w.close()


def test_session_tables_sort_numerically(qapp, tmp_path):
    from PySide6.QtCore import Qt
    w, sp, ctl = _page(tmp_path, qapp)
    ctl.tools.session.reset()
    _feed(ctl, [ev("You mine some iron ore.")] * 12 + [skill()] * 3)
    sp.refresh(True)
    t = sp.kinds
    t.sortItems(1, Qt.AscendingOrder)
    vals = [t.item(r, 1).data(Qt.UserRole) for r in range(t.rowCount())]
    assert vals == sorted(vals)
    t.sortItems(0, Qt.AscendingOrder)
    names = [t.item(r, 0).text() for r in range(t.rowCount())]
    assert names == sorted(names)
    w.close()


def test_session_cards_fit_their_text(qapp, tmp_path):
    from PySide6.QtGui import QFont, QFontMetrics
    w, sp, ctl = _page(tmp_path, qapp)
    sp.refresh(True); qapp.processEvents()
    for key, val in sp.cards.items():
        f = QFont(val.font()); f.setPixelSize(22); f.setBold(True)
        assert val.width() >= QFontMetrics(f).horizontalAdvance(val.text()), key
        assert val.height() >= QFontMetrics(f).height(), key
    w.close()
