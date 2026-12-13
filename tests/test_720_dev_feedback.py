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
    from PySide6.QtWidgets import QPushButton
    w = page.table.cellWidget(row, page.COL_ARRIVED)
    btns = {b.text(): b for b in w.findChildren(QPushButton)}
    return btns["Arrived"], btns["Not arrived"]


def test_each_delivery_has_one_click_arrived_buttons(qapp, tmp_path):
    from PySide6.QtWidgets import QPushButton
    ctl = _ctl(tmp_path)
    page = _deliveries_page(ctl)
    hub = ctl.journal
    assert page.table.rowCount() == 2
    labels = [b.text() for b in page.findChildren(QPushButton)]
    assert "Mark arrived" not in labels and "Save note" in labels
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
    page.refresh(True)                                   # a later refill keeps the buttons
    assert page.table.cellWidget(0, page.COL_ARRIVED) is not None
