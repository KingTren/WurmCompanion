"""Mac tester report: Digging showed 4.7500 in the app but is 99.716 in game.

4.7500 is how a level taken from the skill-log history is shown; the dump would show its own text "99.716".
An old log line ("... to 4.7500") that is read again by the live reader was dated 'now' and so looked newer
than the dump.  Digging 99.716 must not become 4.75.
"""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from wurmcompanion.core.events import parse_line
from wurmcompanion.core.logtail import LogTailer
from wurmcompanion.core.tools import skills as sk


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


DUMP = ("Skills dumped at Dec 14, 2026\nPlayer: Tester\nPremium: Yes\nServer: X\n-----\nSkills: 0.0 0.0 0\n"
        "   Digging: 99.716 99.716 1\n")


def _setup(tmp_path, dump_names=("skills",)):
    root = tmp_path / "Library" / "Application Support" / "Steam" / "steamapps" / "common" / "Wurm Online" / "gamedata"
    logs = root / "players" / "Tester" / "logs"
    dumps = root / "players" / "Tester" / "dumps"
    logs.mkdir(parents=True); dumps.mkdir(parents=True)
    # Each line gets the date of the moment it was written, so the fixture stays consistent at any time of day
    # (just after midnight, "30 minutes ago" is still yesterday and must not be filed under today's date).
    old = time.localtime(time.time() - 3 * 86400)
    recent = time.localtime(time.time() - 1800)
    lines = ["Logging started %s" % time.strftime("%Y-%m-%d", old),
             "[%s] Digging increased by 0.0120 to 4.7500" % time.strftime("%H:%M:%S", old)]
    if time.strftime("%Y-%m-%d", recent) != time.strftime("%Y-%m-%d", old):
        lines.append("Logging started %s" % time.strftime("%Y-%m-%d", recent))
    lines.append("[%s] Digging increased by 0.0100 to 99.7000" % time.strftime("%H:%M:%S", recent))
    (logs / time.strftime("_Skills.%Y-%m.txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    stamp = time.strftime("skills.%Y%m%d.%H%M", time.localtime(time.time() - 600))
    for n in dump_names:
        name = stamp + (".txt" if n == "skills" else "_1.txt")
        older = n == "skills" and "_1" in dump_names          # the first dump of that minute, before the _1 dump
        (dumps / name).write_text(DUMP.replace("99.716 99.716", "90.0 90.0") if older else DUMP,
                                  encoding="utf-8")
    return logs


def _controller(logs, base):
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
    return c, SkillsPage


def _rows(c, SkillsPage):
    pg = SkillsPage(c); pg.refresh(force=True)
    return {r["skill"]: (r["display"], r["source"]) for r in pg._rows}


def test_dump_row_first_column_is_the_level():
    row = sk._DUMP_ROW.fullmatch("   Digging: 99.716 99.716 1")
    assert row[2] == "99.716"
    e = parse_line("[10:00:00] Digging increased by 4.7500 to 99.7160", "skills")
    assert e.data["value"] == pytest.approx(99.716)            # the 'to' value, not the gain
    e = parse_line("[10:00:00] Digging decreased by 4.7500 to 94.9660", "skills")
    assert e.data["value"] == pytest.approx(94.966)
    assert parse_line("[10:00:00] Digging has increased to rank 1 affinity", "skills").data == {}


def test_digging_99_716_does_not_become_4_75_when_the_log_is_read_again(tmp_path, app):
    logs = _setup(tmp_path)
    c, SkillsPage = _controller(logs, tmp_path / "data")
    assert _rows(c, SkillsPage)["Digging"] == ("99.716", "Skill dump")
    got = []
    tail = LogTailer(str(logs), got.append)
    tail._first_scan = False                                   # file read from its beginning after start
    tail.poll_once()
    assert [e.data.get("day") for e in got] == [time.strftime("%Y-%m-%d", time.localtime(time.time() - 3 * 86400)),
                                               time.strftime("%Y-%m-%d", time.localtime(time.time() - 1800))]
    for ev in got:
        c.tools.feed(ev)
    rows = _rows(c, SkillsPage)
    assert rows["Digging"][0] != "4.7500"
    assert rows["Digging"] == ("99.716", "Skill dump")
    c.backfill_skills()
    assert _rows(c, SkillsPage)["Digging"] == ("99.716", "Skill dump")


def test_digging_history_saved_with_a_wrong_now_stamp_is_repaired(tmp_path, app):
    logs = _setup(tmp_path)
    c, SkillsPage = _controller(logs, tmp_path / "data")
    s = c.tools.skills.skills["Digging"]
    s.points.append((time.time(), 4.75))                       # what 2.4.0 stored after re-reading an old line
    s.points = type(s.points)(sorted(s.points), maxlen=s.points.maxlen)
    c.tools.skills.file.dirty = True; c.tools.skills.save(force=True)
    assert _rows(c, SkillsPage)["Digging"] == ("4.7500", "Skill log")
    c.backfill_skills()
    assert _rows(c, SkillsPage)["Digging"] == ("99.716", "Skill dump")


def test_live_line_keeps_its_date_when_following_from_the_end(tmp_path):
    logs = _setup(tmp_path)
    got = []
    tail = LogTailer(str(logs), got.append)
    tail.poll_once()                                           # first scan: start at the end
    assert got == []
    with open(logs / time.strftime("_Skills.%Y-%m.txt"), "a", encoding="utf-8") as f:
        f.write("[%s] Digging increased by 0.0200 to 99.7200\n" % time.strftime("%H:%M:%S"))
    tail.poll_once()
    assert len(got) == 1 and got[0].data["day"] == time.strftime("%Y-%m-%d")
    t = sk.SkillTracker()
    t.feed(got[0])
    assert abs(t.skills["Digging"].points[-1][0] - time.time()) < 120


def test_second_dump_in_the_same_minute_is_the_newest(tmp_path, app):
    logs = _setup(tmp_path, dump_names=("skills", "_1"))
    c, SkillsPage = _controller(logs, tmp_path / "data")
    assert _rows(c, SkillsPage)["Digging"] == ("99.716", "Skill dump")
    logs = _setup(tmp_path / "only", dump_names=("_1",))
    c, SkillsPage = _controller(logs, tmp_path / "only" / "data")
    assert _rows(c, SkillsPage)["Digging"] == ("99.716", "Skill dump")


def test_lines_after_midnight_are_dated_the_next_day(tmp_path):
    """A session that runs past midnight: lines after the clock jumps back belong to the next day, whenever it is read."""
    logs = tmp_path / "logs"; logs.mkdir()
    name = time.strftime("_Skills.%Y-%m.txt")
    yesterday = time.localtime(time.time() - 86400)
    (logs / name).write_text("Logging started %s\n[23:50:00] Digging increased by 0.0100 to 50.0000\n"
                             % time.strftime("%Y-%m-%d", yesterday), encoding="utf-8")
    got = []
    tail = LogTailer(str(logs), got.append)
    tail._first_scan = False
    tail.poll_once()
    with open(logs / name, "a", encoding="utf-8") as f:
        f.write("[00:05:00] Digging increased by 0.0100 to 50.0100\n")
    tail.poll_once()
    assert [e.data.get("day") for e in got] == [time.strftime("%Y-%m-%d", yesterday), time.strftime("%Y-%m-%d")]
