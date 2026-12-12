"""The Prices and Items pages of the Journal are set aside: not shown, and no work runs for them."""
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import journal as j                                        # noqa: E402

T0 = 1_700_000_000.0


def test_journal_has_no_prices_or_items_page():
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.window import CompanionWindow
    app = QApplication.instance() or QApplication([])
    ctl = CompanionController(CompanionSettings(), save=False)
    win = CompanionWindow(ctl)
    try:
        t = win.show_journal("affinities")
        names = [t.tabText(i) for i in range(t.count())]
        assert "Prices" not in names and "Items" not in names
        assert names == ["Deliveries", "Affinities", "Rarity", "Animals", "Bank", "Friends", "Area events", "Deeds"]
        assert "prices" not in t.PAGES and "items" not in t.PAGES
        for old in ("prices", "items"):                     # an old request for a removed page just leaves the page as is
            before = t.currentIndex()
            t.show_page(old)
            assert t.currentIndex() == before
    finally:
        ctl.shutdown()
        win.deleteLater()


def test_no_work_for_prices_or_items(tmp_path):
    logs = tmp_path / "logs"; logs.mkdir()
    (logs / "_Event.2026-01.txt").write_text("Logging started 2026-01-05\n[10:00:00] A small iron hammer. Ql: 40.5, Dam: 1.0.\n"
                                             "[10:00:01] A small iron hammer. Ql: 41.0, Dam: 1.5.\n", encoding="utf-8")
    (logs / "Trade.2026-01.txt").write_text("Logging started 2026-01-05\n[11:00:00] <Abel> WTS mortar 2c each\n", encoding="utf-8")
    hub = j.JournalHub(str(tmp_path / "journal.json"))
    assert "Trade" not in hub.CHANNELS                       # the Trade logs are not followed live
    hub.backfill(str(logs))
    assert hub.loaded
    assert hub.prices.msgs == [] or not hub.prices.msgs
    assert hub.prices.search("mortar") == []
    assert hub.items.items == {}
    hub.line(T0, "<Abel> WTS mortar 2c each", "trade", live=True)
    hub.line(T0, "A small iron hammer. Ql: 40.5, Dam: 1.0.", "event", live=True)
    assert hub.prices.search("mortar") == []
    assert hub.items.items == {}
