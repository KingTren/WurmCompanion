"""Area events from the official server message feed + the event log (invented names only)."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import areafeed as af
from wurmcompanion.core.journal import AreaEvents, JournalHub

FEED_XML = b'''<?xml version="1.0" encoding="UTF-8" standalone="no"?><server_feed><generated>1797048637</generated><messages>
<message text="The settlement of Mossy Vale has just been founded by Alaric." time="1797012828"/>
<message text="The settlement of Old Mill has just been disbanded by Brunhild." time="1797015295"/>
<message text="The settlement of Fern Hollow has just been disbanded." time="1796954287"/>
<message text="Tamsin, Corwin, aged moss hound, Delwyn slayed The venerable old mossback forest troll" time="1796843206"/>
<message text="The venerable old mossback forest troll has been slain." time="1796843206"/>
<message text="A new Rift has been reported!" time="1796800000"/>
<message text="The Rift that has plagued Testvale has been shut!" time="1796810000"/>
<message text="Bright need for Vynora has expired. A new mission is now available!" time="1796790000"/>
</messages></server_feed>'''


def test_parse_feed_and_classify():
    msgs = af.parse_feed(FEED_XML)
    assert len(msgs) == 8
    assert af.parse_feed(b"<html/>") == [] and af.parse_feed(b"not xml") == []
    kinds = [af.classify(x) for _, x in msgs]
    assert kinds[0] == ("founded", "Mossy Vale", "Alaric")
    assert kinds[1] == ("disbanded", "Old Mill", "Brunhild")
    assert kinds[2] == ("disbanded", "Fern Hollow", "")
    assert kinds[3] == ("slain", "venerable old mossback forest troll", "Tamsin, Corwin, aged moss hound, Delwyn")
    assert kinds[4] == ("slain", "venerable old mossback forest troll", "")
    assert kinds[5][0] == "rift" and kinds[6][0] == "rift"
    assert kinds[7] is None
    assert af.FEED_URL % "cadence" == "https://cadence.game.wurmonline.com/battles/server_feed.xml"
    assert af.host_of("Golden Valley") == "goldenvalley"


def test_server_detection_from_login_lines():
    assert af.server_of_line("3 other players are online. You are on Testvale (120 totally in Wurm).") == "Testvale"
    assert af.server_of_line("Welcome back, Somebody! The hammers strike in Testvale.") == "Testvale"
    assert af.server_of_line("Welcome back, Somebody! The Otherland server has been waiting for you.") == "Otherland"
    assert af.server_of_line("You see a tree.") == ""
    a = AreaEvents()
    a.line(100.0, "Welcome back, Somebody! The hammers strike in Testvale.")
    a.line(101.0, "The settlement of Mossy Vale has just been founded by Alaric.")
    a.line(102.0, "A new Rift has been reported!")
    assert [e["server"] for e in a.events] == ["Testvale", "Testvale"]
    assert a.events[1]["kind"] == "rift"


def test_history_dedup_and_persistence(tmp_path):
    p = str(tmp_path / "area_history.json")
    h = af.AreaHistory(p)
    msgs = af.parse_feed(FEED_XML)
    assert len(h.add("Testvale", msgs)) == 8
    assert h.add("Testvale", msgs) == []                  # same server, time and text
    assert len(h.add("Otherland", msgs)) == 8             # same text on another server is a different message
    h2 = af.AreaHistory(p)
    assert len(h2.all()) == 16
    assert h2.add("testvale", msgs) == []


def test_merge_sources_and_slaying_lines():
    feed = [{"server": "Testvale", "time": t, "text": x} for t, x in af.parse_feed(FEED_XML)]
    log = [
        {"ts": 1797012830.0, "kind": "founded", "name": "Mossy Vale", "who": "Alaric", "server": "Testvale"},
        {"ts": 1796843207.0, "kind": "slain", "name": "venerable old mossback forest troll", "who": "", "server": ""},
        {"ts": 1796000000.0, "kind": "disbanded", "name": "Quiet Shore", "who": "", "server": "Testvale"},
        {"ts": 1796000100.0, "kind": "warning", "name": "Quiet Shore", "who": "will disband in 24", "server": "Testvale"},
    ]
    rows = af.merge_rows(feed, log, "Testvale")
    by = {(r["kind"], r["name"]): r for r in rows}
    assert len(rows) == 8                                   # 6 feed events (two slaying lines joined) + 2 log-only
    sl = by[("slain", "venerable old mossback forest troll")]
    assert sl["who"].startswith("Tamsin, Corwin") and sl["source"] == "server feed + event log"
    assert by[("founded", "Mossy Vale")]["source"] == "server feed + event log"
    assert by[("disbanded", "Quiet Shore")]["source"] == "event log"
    assert by[("warning", "Quiet Shore")]["who"] == "will disband in 24"
    assert by[("disbanded", "Old Mill")]["who"] == "Brunhild"
    assert [r["ts"] for r in rows] == sorted((r["ts"] for r in rows), reverse=True)


class FakeClock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def test_throttle_and_popup_for_new_slain_only():
    clk = FakeClock()
    calls, notes = [], []
    state = {"alerts": True}

    def fetch(server):
        calls.append(server)
        base = af.parse_feed(FEED_XML)
        if len(calls) >= 2:
            base = base + [(clk.t, "The young grey forest troll has been slain.")]
        return base

    f = af.AreaFeed("", fetch=fetch, clock=clk, notify=lambda a, b: notes.append((a, b)),
                    alerts_on=lambda: state["alerts"])
    f.archive_base = lambda: ""
    f.refresh(["Testvale"], background=False)
    assert calls == ["Testvale"] and notes == []            # first fetch only primes the history
    clk.t += 60
    f.refresh(["Testvale"], background=False)
    assert calls == ["Testvale"]                            # not again within 5 minutes
    clk.t += 250
    f.refresh(["Testvale"], background=False)
    assert len(calls) == 2 and notes == [("Unique slain", "The young grey forest troll has been slain on Testvale.")]
    f.refresh(["Testvale"], force=True, background=False)
    assert len(calls) == 2                                  # manual refresh: at most every 30 s
    clk.t += 31
    state["alerts"] = False
    f.refresh(["Testvale"], force=True, background=False)
    assert len(calls) == 3 and len(notes) == 1              # pop-up off
    assert "new message" in f.status


def test_failed_fetch_waits_the_normal_five_minutes():
    """A failed fetch is retried on the normal 5-minute interval, not after a minute."""
    clk = FakeClock()
    calls = []

    def fetch(server):
        calls.append(server)
        raise OSError("offline")

    f = af.AreaFeed("", fetch=fetch, clock=clk)
    f.archive_base = lambda: ""
    f.refresh(["Testvale"], background=False)
    assert "Could not read: Testvale" in f.status
    assert af.MIN_RETRY == af.REFRESH_SECONDS == 300.0
    for _ in range(4):                                   # 1, 2, 3 and 4 minutes later: no retry yet
        clk.t += 60
        assert not f.due(["Testvale"])
        f.refresh(["Testvale"], background=False)
    assert len(calls) == 1
    clk.t += 60                                          # 5 minutes after the failed attempt
    assert f.due(["Testvale"])
    f.refresh(["Testvale"], background=False)
    assert len(calls) == 2
    clk.t += 299
    f.refresh(["Testvale"], background=False)
    assert len(calls) == 2                               # still failing: again only after 5 minutes
    clk.t += 1
    f.refresh(["Testvale"], background=False)
    assert len(calls) == 3


def test_hub_history_path_and_controller_servers(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    hub = JournalHub(str(tools / "journal.json"))
    assert hub.area_feed.history.path == str(tmp_path / "area_history.json")
    assert JournalHub("").area_feed.history.path == ""
    from wurmcompanion.controller import CompanionController
    servers = CompanionController.area_servers
    ctl = type("C", (), {})()
    ctl.journal = hub
    from wurmcompanion.settings import CompanionSettings
    ctl.settings = CompanionSettings()
    assert servers(ctl) == []
    hub.area.server = "Testvale"
    assert servers(ctl) == ["Testvale"]
    hub.set_area_all_servers(True)
    assert list(servers(ctl)) == list(af.FEED_SERVERS)


def test_area_page_columns_and_filters(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from wurmcompanion.controller import CompanionController
    
    from wurmcompanion.core.gui.journal_tab import AreaEventsPage
    from wurmcompanion.settings import CompanionSettings
    s = CompanionSettings()
    ctl = CompanionController(s, save=False)
    hub = ctl.journal
    hub.area_feed.fetch = lambda server: af.parse_feed(FEED_XML)
    hub.area_feed.archive_base = lambda: ""
    hub.area.server = "Testvale"
    hub.area_feed.refresh(["Testvale"], background=False)
    page = AreaEventsPage(ctl)
    page.fill()
    heads = [page.table.horizontalHeaderItem(i).text() for i in range(page.table.columnCount())]
    assert heads == ["When", "Server", "Type", "Settlement or creature", "Player / players", "Source"]
    assert page.table.rowCount() == 6
    assert "Unique slain: 1" in page.counts.text() and "Rift: 2" in page.counts.text()
    page.kind.setCurrentIndex(page.kind.findData("slain"))
    assert page.table.rowCount() == 1 and page.table.item(0, 1).text() == "Testvale"
    assert page.table.item(0, 5).text() == "server feed"
    page.kind.setCurrentIndex(0)
    page.search.setText("brunhild")
    assert page.table.rowCount() == 1
    assert page.table.item(0, 0).text() == time.strftime("%Y-%m-%d %H:%M", time.localtime(1797015295))
    del app
