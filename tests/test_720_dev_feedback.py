"""Developer feedback round: log source in Settings, one-click Arrived / Not arrived on each delivery (invented names only)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

T0 = 1_700_000_000.0


@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.core.gui import theme
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    return app


def _ctl(tmp_path):
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    return CompanionController(CompanionSettings(), save=False, settings_path=str(tmp_path / "settings.json"))


def test_log_source_lives_in_settings_not_main_window(qapp, tmp_path):
    from wurmcompanion.core.gui.log_source import LogSourcePanel
    from wurmcompanion.window import CompanionWindow, SettingsDialog
    ctl = _ctl(tmp_path)
    w = CompanionWindow(ctl)
    assert not hasattr(w, "log_source")
    assert w.findChildren(LogSourcePanel) == []
    d = SettingsDialog(ctl, w)
    panels = d.findChildren(LogSourcePanel)
    assert len(panels) == 1
    p = panels[0]
    for name in ("folder", "b_browse", "b_detect", "combo", "b_apply", "b_remove", "status"):
        assert hasattr(p, name)                          # same controls as the old row
    assert p._external_change in ctl.log_source_listeners
    d.close()
    w.close()


def _deliveries_page(ctl):
    from wurmcompanion.core.gui.journal_tab import DeliveriesPage
    hub = ctl.journal
    hub.deliveries.line(T0, "Delivery accepted from Abel.")
    hub.deliveries.line(T0 + 300, "Delivery accepted from Berta.")
    page = DeliveriesPage(ctl)
    page.refresh(True)
    return page


def _row_buttons(page, row):
    """The painted buttons of a row: 'checked' tells which one is shown pressed."""
    class _B:
        def __init__(self, checked):
            self._c = checked

        def isChecked(self):
            return self._c

        def click(self):
            _click_button(page, row, 0 if self._which == "a" else 1)

    a, n = _B(page.arrived_state(row)), _B(not page.arrived_state(row))
    a._which, n._which = "a", "n"
    return a, n


def _click_button(page, row, k):
    """Left-click the k-th painted button (0 = Arrived, 1 = Not arrived) of a row, through the table viewport."""
    from PySide6.QtCore import QPoint, Qt as _Qt
    from PySide6.QtTest import QTest
    t = page.table
    idx = t.model().index(row, page.COL_ARRIVED)
    rect = t.visualRect(idx)
    r = page.delegate.button_rects(rect, t.font())[k]
    QTest.mouseClick(t.viewport(), _Qt.LeftButton, _Qt.NoModifier, QPoint(int(r.center().x()), int(r.center().y())))


def test_each_delivery_has_one_click_arrived_buttons(qapp, tmp_path):
    from PySide6.QtWidgets import QPushButton
    ctl = _ctl(tmp_path)
    page = _deliveries_page(ctl)
    hub = ctl.journal
    assert page.table.rowCount() == 2
    labels = [b.text() for b in page.findChildren(QPushButton)]
    assert "Mark arrived" not in labels and "Not arrived" not in labels and "Save note" in labels
    # newest first: row 0 is Berta, row 1 is Abel
    assert page.table.item(0, 2).text() == "Berta"
    a, n = _row_buttons(page, 1)
    assert not a.isChecked() and n.isChecked()            # nothing marked yet: 'Not arrived' is shown pressed
    abel = hub.deliveries.entries[0]["id"]
    a.click()                                            # one click marks this entry
    assert hub.delivery_user(abel).get("arrived") is True
    a, n = _row_buttons(page, 1)
    assert a.isChecked() and not n.isChecked()
    berta = hub.deliveries.entries[1]["id"]
    assert not hub.delivery_user(berta).get("arrived")   # the other entry is untouched
    n.click()
    assert hub.delivery_user(abel).get("arrived") is False
    a, n = _row_buttons(page, 1)
    assert not a.isChecked() and n.isChecked()
    page.refresh(True)                                   # a later refill keeps the state
    assert page.arrived_state(1) is False and page.arrived_state(0) is False


def test_marking_with_many_deliveries_does_not_rebuild_the_table(qapp, tmp_path):
    """About 2000 deliveries: one click changes only that row and never refills / rebuilds the table."""
    import time
    from wurmcompanion.core.gui.journal_tab import DeliveriesPage
    ctl = _ctl(tmp_path)
    hub = ctl.journal
    for i in range(2000):
        hub.deliveries.line(T0 + i * 600, "Delivery accepted from Persn%d." % (i % 40))
    assert len(hub.deliveries.entries) == 2000
    page = DeliveriesPage(ctl)
    page.resize(1200, 700); page.show()
    page.refresh(True)
    assert page.table.rowCount() == 2000
    fills = []
    orig = page.fill

    def counted():
        fills.append(1)
        return orig()
    page.fill = counted
    items_before = [page.table.item(i, 0) for i in range(page.table.rowCount())]
    target_row = 1234
    eid = page.table.item(target_row, 0).data(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.UserRole)
    t = time.perf_counter()
    _click_button(page, target_row, 0)
    dt = time.perf_counter() - t
    assert fills == []                                   # no refill
    assert all(page.table.item(i, 0) is items_before[i] for i in range(page.table.rowCount()))   # same cell items
    assert hub.delivery_user(eid).get("arrived") is True
    assert page.arrived_state(target_row) is True
    assert sum(page.arrived_state(i) for i in range(2000)) == 1   # only the clicked row
    _click_button(page, target_row, 1)
    assert hub.delivery_user(eid).get("arrived") is False and page.arrived_state(target_row) is False
    page.refresh(True)                                   # the periodic refresh with nothing new rebuilds nothing
    assert fills == [1]
    assert all(page.table.item(i, 0) is items_before[i] for i in range(page.table.rowCount()))
    assert dt < 0.5, "marking a row took %.3f s" % dt
    page.close()


def test_delivery_buttons_fit_their_column_and_rows(qapp, tmp_path):
    from PySide6.QtGui import QFontMetrics
    ctl = _ctl(tmp_path)
    page = _deliveries_page(ctl)
    t = page.table
    f = page.delegate.button_font(t.font())
    fm = QFontMetrics(f)
    rect = t.visualRect(t.model().index(0, page.COL_ARRIVED))
    rects = page.delegate.button_rects(rect, t.font())
    for r, label in zip(rects, ("Arrived", "Not arrived")):
        assert r.width() >= fm.horizontalAdvance(label) + 2 * page.delegate.PAD_X
        assert r.height() >= fm.height()
        assert rect.contains(r.toRect()) or (r.left() >= rect.left() and r.right() <= rect.right() + 1)
    assert t.columnWidth(page.COL_ARRIVED) >= rects[1].right() - rect.left()
    assert t.rowHeight(0) >= rects[0].height()
