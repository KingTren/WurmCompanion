"""Skills tab redesign: groups, gains over periods, sessions, page behaviour (invented values only)."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core.tools import skills as sk


def test_skill_groups():
    assert sk.skill_group("Pickaxe") == "Miscellaneous items"
    assert sk.skill_group("Hatchet") == "Axes"
    assert sk.skill_group("Body control") == "Characteristics"
    assert sk.skill_group("Mining") == "Mining"
    assert sk.skill_group("Paving") == "Paving"


def test_gain_since_and_value_at():
    pts = [(100.0, 10.0), (200.0, 10.5), (300.0, 11.25)]
    assert sk.value_at(pts, 250.0) == 10.5
    assert sk.value_at(pts, 50.0) is None
    assert abs(sk.gain_since(pts, 150.0) - 1.25) < 1e-9
    assert abs(sk.gain_since(pts, 50.0) - 1.25) < 1e-9      # baseline = first recorded value
    assert sk.gain_since([], 0) == 0.0


def test_session_starts():
    assert sk.session_starts([]) == []
    ts = [0, 60, 120, 10000, 10060, 30000]
    assert sk.session_starts(ts) == [0, 10000, 30000]


def _page():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.core.gui.tools_tab import SkillsPage
    ctl = CompanionController(CompanionSettings(), save=False)
    now = time.time()
    tracker = ctl.tools.skills
    for name, pts in {"Mining": [(now - 10 * 86400, 40.0), (now - 3 * 86400, 41.5), (now - 3600, 42.25)],
                      "Pickaxe": [(now - 3 * 86400, 30.0), (now - 1800, 30.8)],
                      "Cooking": [(now - 40 * 86400, 12.0)]}.items():
        s = tracker.skills.setdefault(name, sk.Skill(name))
        for t, v in pts:
            s.points.append((t, v))
    tracker.stamp = now
    page = SkillsPage(ctl)
    page.refresh(force=True)
    return app, page


def test_skills_page_rows_filter_and_cards():
    app, page = _page()
    assert [page.table.horizontalHeaderItem(i).text() for i in range(page.table.columnCount())] == page.COLS
    assert page.table.rowCount() == 3
    assert page.cards["skills"][0].text() == "3"
    assert page.cards["week"][0].text() == "+3.050"
    rows = {page.table.item(i, 0).text(): i for i in range(page.table.rowCount())}
    m = rows["Mining"]
    assert page.table.item(m, 1).text() == "Mining"
    assert page.table.item(m, 2).text() == "42.25"
    assert page.table.item(m, 3).text().startswith("25%")
    assert page.table.item(rows["Pickaxe"], 1).text() == "Miscellaneous items"
    page.search.setText("pick")
    visible = [page.table.item(i, 0).text() for i in range(page.table.rowCount()) if not page.table.isRowHidden(i)]
    assert visible == ["Pickaxe"]
    page.search.setText("")
    page.group.setCurrentIndex(page.group.findData("Miscellaneous items"))
    visible = [page.table.item(i, 0).text() for i in range(page.table.rowCount()) if not page.table.isRowHidden(i)]
    assert visible == ["Pickaxe"]
    assert page.top.rowCount() == 3 and page.top.item(0, 1).text() == "Mining"


def test_skills_page_skips_unchanged_refresh_and_sorts_numerically():
    from PySide6.QtCore import Qt
    app, page = _page()
    sig = page._sig
    page.refresh()
    assert page._sig is sig
    page.table.sortItems(2, Qt.DescendingOrder)
    assert page.table.item(0, 0).text() == "Mining"
    page.table.sortItems(2, Qt.AscendingOrder)
    assert page.table.item(0, 0).text() == "Cooking"
    page.table.sortItems(2, Qt.DescendingOrder)
    page._select("Pickaxe")
    assert page._selected == "Pickaxe" and page.chart_title.text().startswith("Pickaxe")
    from PySide6.QtWidgets import QHeaderView
    assert page.table.horizontalHeader().sectionResizeMode(0) == QHeaderView.Interactive
