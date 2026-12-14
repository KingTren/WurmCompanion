"""Skills values on macOS-style setups: decimal commas (locale), non-premium dumps capped at 20, dump folder spelling,
dump encodings, picking the newest dump, and the one-time carry-over of the old shared skill history."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from wurmcompanion.core.events import parse_line, Kind
from wurmcompanion.core.tools import skills as sk


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _char(tmp_path, dumps_name="dumps"):
    root = tmp_path / "Library" / "Application Support" / "Steam" / "steamapps" / "common" / "Wurm Online" / "gamedata"
    logs = root / "players" / "Tester" / "logs"
    dumps = root / "players" / "Tester" / dumps_name
    logs.mkdir(parents=True); dumps.mkdir(parents=True)
    return logs, dumps


def _page(logs, base):
    from wurmcompanion.core.gui.tools_tab import SkillsPage
    from wurmcompanion.core.tools.hub import ToolsHub

    class S:
        character = "Tester"; tools_backfill = True

    class C:
        settings = S()

        def __init__(self):
            self.tools = ToolsHub(base=str(base), skill_source=str(logs))

        @property
        def log_dir(self):
            return str(logs)

        def backfill_skills(self, background=False):
            return self.tools.backfill(str(logs))

    c = C(); c.backfill_skills()
    pg = SkillsPage(c); pg.refresh(force=True)
    return {r["skill"]: (r["display"], r["source"]) for r in pg._rows}, c


def test_skill_log_lines_with_decimal_commas_are_read():
    e = parse_line("[05:59:37] Mining increased by 0,002 to 83,618", "skills")
    assert e.kind == Kind.SKILL_GAIN and e.data["delta"] == pytest.approx(0.002) and e.data["value"] == pytest.approx(83.618)
    e = parse_line("[06:00:00] Coal-making decreased by 0,5 to 30,25", "skills")
    assert e.kind == Kind.SKILL_LOSS and e.data["value"] == pytest.approx(30.25)
    e = parse_line("[06:00:00] Mining increased by 0.002 to 83.618", "skills")
    assert e.data["value"] == pytest.approx(83.618)


def test_backfill_reads_decimal_comma_logs(tmp_path):
    logs, _ = _char(tmp_path)
    (logs / "_Skills.2026-12.txt").write_text("Logging started 2026-12-01\n[09:03:26] Mining increased by 0,020 to 40,375\n",
                                              encoding="utf-8")
    t = sk.SkillTracker()
    assert t.backfill(str(logs)) == 1
    assert t.skills["Mining"].value == pytest.approx(40.375)


def test_dump_with_decimal_commas_crlf_and_cp1252(tmp_path):
    logs, dumps = _char(tmp_path)
    body = "Skills dumped at 14. Dez. 2026\r\nPlayer: Téster\r\nPremium: Yes\r\n-----\r\nSkills: 0,0 0,0 0\r\n   Mining: 47,1234567 48,0 0\r\n"
    (dumps / "skills.20261214.0900.txt").write_bytes(body.encode("cp1252"))
    _stamp, levels = sk.latest_skill_dump(str(logs))
    assert levels["Mining"] == "47.1234567"


def test_non_premium_dump_capped_at_20_uses_the_real_level(tmp_path):
    logs, dumps = _char(tmp_path)
    (dumps / "skills.20261214.0900.txt").write_text(
        "Skills dumped at Dec 14, 2026\nPlayer: T\nPremium: No\nServer: X\n-----\nSkills: 0.0 0.0 0\n"
        "   Mining: 20.0 71.57469 0\n   Digging: 12.5 12.5 0\n   Healing: 20.0 20.0 0\n", encoding="utf-8")
    _stamp, levels = sk.latest_skill_dump(str(logs))
    assert levels["Mining"] == "71.57469" and levels["Digging"] == "12.5" and levels["Healing"] == "20.0"


def test_premium_dump_keeps_the_current_level_even_if_it_dropped(tmp_path):
    logs, dumps = _char(tmp_path)
    (dumps / "skills.20261214.0900.txt").write_text(
        "Skills dumped at Dec 14, 2026\nPremium: Yes\n-----\n   Mining: 20.0 71.57469 0\n", encoding="utf-8")
    assert sk.latest_skill_dump(str(logs))[1]["Mining"] == "20.0"


def test_dumps_folder_with_other_capitalisation_and_newest_by_name(tmp_path):
    logs, dumps = _char(tmp_path, "Dumps")
    (dumps / "skills.20261201.1000.txt").write_text("Skills dumped at a\n   Mining: 30.0 30.0 0\n")
    newest = dumps / "skills.20261210.1000.txt"
    newest.write_text("Skills dumped at b\n   Mining: 40.0 40.0 0\n")
    os.utime(newest, (1_000_000_000, 1_000_000_000))             # copied file with an old modification time
    (dumps / "skills.backup.txt").write_text("Skills dumped at c\n   Mining: 99.0 99.0 0\n")
    assert sk.latest_skill_dump(str(logs))[1]["Mining"] == "40.0"


def test_newer_comma_log_line_updates_the_dump_value(tmp_path, app):
    logs, dumps = _char(tmp_path)
    stamp = time.time() - 3600
    (dumps / time.strftime("skills.%Y%m%d.%H%M.txt", time.localtime(stamp))).write_text("Skills dumped at x\n   Mining: 80.0 80.0 0\n")
    (logs / time.strftime("_Skills.%Y-%m.txt")).write_text(
        "Logging started %s\n[%s] Mining increased by 0,5 to 83,5\n" % (time.strftime("%Y-%m-%d"), time.strftime("%H:%M:%S")))
    rows, _c = _page(logs, tmp_path / "data")
    assert rows["Mining"] == ("83.5000", "Skill log")


def test_old_shared_history_is_carried_over_only_once(tmp_path):
    import json
    from wurmcompanion.core.tools.hub import ToolsHub
    from wurmcompanion.core.tools import store as tstore
    d = tstore.tools_dir(str(tmp_path)); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "skills.json"), "w") as f:
        json.dump({"version": 1, "skills": {"Mining": [[time.time() + 86400, 12.0]]}}, f)
    a = ToolsHub(base=str(tmp_path), skill_source=str(tmp_path / "A" / "logs"))
    assert "Mining" in a.skills.skills
    a.set_character("B", str(tmp_path / "B" / "logs"))
    assert "Mining" not in a.skills.skills                      # another character does not inherit A's history
