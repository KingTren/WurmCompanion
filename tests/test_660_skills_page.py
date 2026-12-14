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
    assert page.table.item(m, 2).text() == "42.2500"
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


def test_full_sheet_uses_current_value_and_newer_log(tmp_path):
    from wurmcompanion.core.events import parse_line
    app, page = _page()
    logs = tmp_path / "logs"
    dumps = tmp_path / "dumps"
    logs.mkdir()
    dumps.mkdir()
    page.ctl.log_dir_override = str(logs)
    stamp = time.time() - 10
    path = dumps / time.strftime("skills.%Y%m%d.%H%M.txt", time.localtime(stamp))
    path.write_text("Skills dumped at test\n-----\nSkills: 0.0 0.0 0\n"
                    "   Mining: 47.1234567 48.1234567 1\n   Religion: 8.125 8.5 0\n"
                    "Religion: 0.0 0.0 0\n   Faith: 33.98765 34.0 0\n", encoding="utf-8")
    os.utime(path, (stamp, stamp))
    page.refresh(force=True)
    rows = {row["skill"]: row for row in page._rows}
    assert rows["Mining"]["display"] == "47.1234567"
    assert rows["Faith"]["session"] == 0 and not rows["Faith"]["points"]
    assert rows["Religion"]["display"] == "8.125" and "Skills" not in rows
    page._select("Mining")
    assert "47.1234567" in page.detail.text()
    assert page.top.item(0, 2).text() == "47.1234567"
    raw = time.strftime("[%H:%M:%S] Mining decreased by 0.1234 to 47.0001")
    page.hub.feed(parse_line(raw, "skills"))
    page.refresh(force=True)
    assert page.top.item(0, 2).text() == "47.0001"
    assert "Skill log" in page.detail.text()


def test_import_rollover_and_same_second_loss(tmp_path):
    log = tmp_path / "_Skills.2026-01.txt"
    log.write_text("Logging started 2026-01-01\n[23:59:59] Coal-making increased by 0.1 to 31.1234\n"
                   "[00:00:01] Coal-making increased by 0.2 to 31.3234\n"
                   "[00:00:01] Coal-making decreased by 0.5 to 30.8234\n")
    tracker = sk.SkillTracker()
    assert tracker.backfill(str(tmp_path)) == 3
    assert tracker.skills["Coal-making"].value == 30.8234
    assert tracker.backfill(str(tmp_path)) == 0


def test_skill_history_is_kept_per_log_folder_and_old_history_carries_over(tmp_path):
    import json
    from wurmcompanion.core.tools.hub import ToolsHub
    from wurmcompanion.core.tools import store as tstore
    d = tstore.tools_dir(str(tmp_path))
    os.makedirs(d, exist_ok=True)
    legacy = sk.SkillTracker(os.path.join(d, "skills.json"))
    from wurmcompanion.core.events import parse_line
    legacy.feed(parse_line(time.strftime("[%H:%M:%S] Mining increased by 0.1 to 20.1"), "skills"))
    legacy.save(force=True)
    hub = ToolsHub(base=str(tmp_path), skill_source=str(tmp_path / "a" / "logs"))
    assert "Mining" in hub.skills.skills                       # carried over from the shared 2.3 file
    hub.set_character("B", str(tmp_path / "b" / "logs"))
    assert "Mining" not in hub.skills.skills                   # the shared file is carried over only once
    hub.skills.skills.clear(); hub.skills.file.dirty = True; hub.skills.save(force=True)
    hub.set_character("A", str(tmp_path / "a" / "logs"))
    assert "Mining" in hub.skills.skills
    hub.set_character("B", str(tmp_path / "b" / "logs"))
    assert "Mining" not in hub.skills.skills                   # B's own file is not re-seeded
