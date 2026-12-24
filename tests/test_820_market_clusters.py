"""Market cluster detection (NFI / SFI) - synthetic logs with invented names only."""
import os
import time
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from wurmcompanion.core.tools import clusters as cl
from wurmcompanion.core.tools.trade_market import TradeMarket

DAY = "Logging started 2026-12-01\n"


def ts(hms, day="2026-12-01"):
    h, m, s = (int(x) for x in hms.split(":"))
    y, mo, d = (int(x) for x in day.split("-"))
    return datetime(y, mo, d, h, m, s).timestamp()


def write(folder, name, body):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        f.write(body)


def on(server):
    return "12 other players are online. You are on %s (500 totally in Wurm)." % server


def clusters_by_text(tm):
    return {m.text: m.cluster for m in tm.index.msgs}


# ------------------------------------------------------------------ mapping
@pytest.mark.parametrize("server", ["Cadence", "Harmony", "Melody"])
def test_nfi_servers(server):
    assert cl.cluster_of_server(server) == "NFI"


@pytest.mark.parametrize("server", ["Independence", "Deliverance", "Exodus", "Celebration", "Pristine", "Release",
                                    "Xanadu"])
def test_sfi_servers(server):
    assert cl.cluster_of_server(server) == "SFI"


def test_other_servers_and_case():
    assert cl.cluster_of_server("cadence") == "NFI"
    assert cl.cluster_of_server("Chaos") == "SFI"          # PvP server of the Southern Freedom Isles
    assert cl.cluster_of_server("Defiance") == "NFI"       # PvP server of the Northern Freedom Isles
    for s in ("Elevation", "Affliction", "Desertion", "Serenity"):
        assert cl.cluster_of_server(s) == "Epic"
    assert cl.cluster_of_server("Nowhere") == ""


@pytest.mark.parametrize("line,server", [
    ("17 other players are online. You are on Exodus (714 totally in Wurm).", "Exodus"),
    ("1 other player is online. You are on Harmony (3 totally in Wurm).", "Harmony"),
    ("Welcome back, Someone! The hammers strike in Cadence.", "Cadence"),
    ("Reconnecting Someone! The hammers strike in Cadence.", "Cadence"),
    ("Welcome back, Someone! The Exodus server has been waiting for you.", "Exodus"),
    ("Welcome back, Someone! A harmonious Melody...", "Melody"),
    ("Welcome back, Someone! All is Pristine.", "Pristine"),
    ("Someone is logged in on Xanadu.", ""),
    ("Welcome back, Someone! Wurm has been waiting for you.", ""),
    ("You step into the portal...", ""),
])
def test_server_lines(line, server):
    assert cl.server_of_event(line) == server


# ------------------------------------------------------------------ backfill
def test_same_character_travels_between_clusters_in_one_day(tmp_path):
    d = str(tmp_path / "logs")
    write(d, "_Event.2026-12.txt", DAY +
          "[10:00:00] Welcome back, Someone! The hammers strike in Cadence.\n"
          "[10:00:01] %s\n"
          "[12:00:00] You step into the portal...\n"
          "[12:00:02] Welcome back, Someone! The Exodus server has been waiting for you.\n"
          "[12:00:02] %s\n"
          "[14:00:00] You step into the portal...\n"
          "[14:00:01] Welcome back, Someone! A harmonious Melody...\n"
          "[14:00:02] %s\n" % (on("Cadence"), on("Exodus"), on("Melody")))
    write(d, "Trade.2026-12.txt", DAY +
          "[10:30:00] <Alice> wts mortar 4s per k\n"
          "[12:30:00] <Bob> wts mortar 2s per k\n"
          "[14:30:00] <Cara> wts mortar 5s per k\n")
    tm = TradeMarket()
    assert tm.backfill(d, "Traveller") == 3
    got = clusters_by_text(tm)
    assert got["wts mortar 4s per k"] == "NFI"
    assert got["wts mortar 2s per k"] == "SFI"
    assert got["wts mortar 5s per k"] == "NFI"
    assert [r.speaker for r in tm.index.search("mortar", cluster="SFI")] == ["Bob"]
    assert sorted(r.speaker for r in tm.index.search("mortar", cluster="NFI")) == ["Alice", "Cara"]
    assert len(tm.index.search("mortar")) == 3


def test_months_apart_and_midnight_rollover(tmp_path):
    d = str(tmp_path / "logs")
    write(d, "_Event.2026-10.txt", "Logging started 2026-10-05\n[23:59:00] %s\n[00:10:00] still up\n" % on("Xanadu"))
    write(d, "_Event.2026-11.txt", "Logging started 2026-11-02\n[09:00:00] %s\n" % on("Harmony"))
    write(d, "Trade.2026-10.txt", "Logging started 2026-10-05\n[23:59:30] <Alice> wts clay 1s\n"
                                  "[00:20:00] <Bob> wts clay 2s\n")
    write(d, "Trade.2026-11.txt", "Logging started 2026-11-02\n[09:30:00] <Cara> wts clay 3s\n")
    tm = TradeMarket()
    tm.backfill(d, "Traveller")
    got = {m.speaker: (m.cluster, m.ts) for m in tm.index.msgs}
    assert got["Alice"][0] == "SFI"
    assert got["Bob"][0] == "SFI"
    assert got["Bob"][1] == ts("00:20:00", "2026-10-06")
    assert got["Cara"][0] == "NFI"


def test_two_characters_on_different_clusters_at_the_same_time(tmp_path):
    a, b = str(tmp_path / "a"), str(tmp_path / "b")
    write(a, "_Event.2026-12.txt", DAY + "[10:00:00] %s\n" % on("Cadence"))
    write(a, "Trade.2026-12.txt", DAY + "[10:10:00] <Alice> wts mortar 4s per k\n")
    write(b, "_Event.2026-12.txt", DAY + "[10:00:00] %s\n" % on("Independence"))
    write(b, "Trade.2026-12.txt", DAY + "[10:10:00] <Bob> wts mortar 2s per k\n")
    tm = TradeMarket()
    tm.backfill(a, "Alpha")
    tm.backfill(b, "Beta")
    got = clusters_by_text(tm)
    assert got == {"wts mortar 4s per k": "NFI", "wts mortar 2s per k": "SFI"}
    assert tm.current_cluster("Alpha") == "NFI" and tm.current_cluster("Beta") == "SFI"


def test_missing_event_logs_are_unknown(tmp_path):
    d = str(tmp_path / "logs")
    write(d, "Trade.2026-12.txt", DAY + "[10:10:00] <Alice> wts mortar 4s per k\n")
    tm = TradeMarket()
    tm.backfill(d, "Alpha")
    assert clusters_by_text(tm) == {"wts mortar 4s per k": ""}
    assert len(tm.index.search("mortar")) == 1
    assert tm.index.search("mortar", cluster="NFI") == []
    assert tm.index.search("mortar", cluster="SFI") == []
    assert tm.index.cluster_counts() == {"": 1}


def test_trade_before_first_server_line(tmp_path):
    d = str(tmp_path / "logs")
    write(d, "_Event.2026-12.txt", DAY + "[10:00:05] %s\n" % on("Exodus"))
    write(d, "Trade.2026-12.txt", DAY + "[08:00:00] <Alice> wts mortar 4s per k\n"
                                       "[10:00:01] <Bob> wts mortar 2s per k\n")
    tm = TradeMarket()
    tm.backfill(d, "Alpha")
    got = clusters_by_text(tm)
    assert got["wts mortar 4s per k"] == ""          # long before any server line
    assert got["wts mortar 2s per k"] == "SFI"       # within the login grace window


def test_duplicate_post_takes_known_cluster_from_other_account(tmp_path):
    a, b = str(tmp_path / "a"), str(tmp_path / "b")
    write(a, "Trade.2026-12.txt", DAY + "[10:10:00] <Alice> wts mortar 4s per k\n")
    write(b, "_Event.2026-12.txt", DAY + "[10:00:00] %s\n" % on("Melody"))
    write(b, "Trade.2026-12.txt", DAY + "[10:10:00] <Alice> wts mortar 4s per k\n")
    tm = TradeMarket()
    tm.backfill(a, "Alpha")
    assert tm.backfill(b, "Beta") == 0
    assert clusters_by_text(tm) == {"wts mortar 4s per k": "NFI"}


# ------------------------------------------------------------------ live
def hms(t):
    lt = time.localtime(t)
    return (lt.tm_hour, lt.tm_min, lt.tm_sec)


def live(tm, character, speaker, text, t):
    tm.live_line(character, hms(t), speaker, text, t)
    tm.flush_partials(0.0, t + 5)


def test_live_event_server_switch_updates_following_trade(tmp_path):
    tm = TradeMarket()
    now = time.time()
    base = now - 600
    tm.note_event_line("Alpha", "Welcome back, Someone! The hammers strike in Cadence.", hms(base), base)
    tm.note_event_line("Alpha", on("Cadence"), hms(base + 1), base + 1)
    live(tm, "Alpha", "Alice", "wts mortar 4s per k", base + 60)
    tm.note_event_line("Alpha", "You step into the portal...", hms(base + 120), base + 120)
    tm.note_event_line("Alpha", "Welcome back, Someone! The Exodus server has been waiting for you.", hms(base + 122),
                       base + 122)
    live(tm, "Alpha", "Bob", "wts mortar 2s per k", base + 180)
    # another character's server never leaks onto this one
    tm.note_event_line("Beta", on("Celebration"), hms(base + 200), base + 200)
    live(tm, "Alpha", "Cara", "wts mortar 3s per k", base + 240)
    live(tm, "Beta", "Dan", "wts mortar 1s per k", base + 250)
    got = clusters_by_text(tm)
    assert got["wts mortar 4s per k"] == "NFI"
    assert got["wts mortar 2s per k"] == "SFI"
    assert got["wts mortar 3s per k"] == "SFI"
    assert got["wts mortar 1s per k"] == "SFI"


def test_controller_feeds_live_event_lines(tmp_path):
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.core.events import parse_line
    from wurmcompanion.settings import CompanionSettings
    c = CompanionController(CompanionSettings(), save=False)
    b = c.active_bundle()
    now = time.time()
    ev = parse_line("[%02d:%02d:%02d] %s" % (*hms(now - 60), on("Exodus")), "event")
    c._on_event(b, ev)
    assert c.trade_market.current_cluster(b.name) == "SFI"


# ------------------------------------------------------------------ projector and persistence
def test_cost_projector_uses_selected_cluster(tmp_path):
    tm = TradeMarket(str(tmp_path / "market_projects.json"))
    base = time.time() - 3600
    tm.index.add(base, "Alice", "wts mortar 4s per k", "A", "NFI")
    tm.index.add(base + 1, "Cara", "wts mortar 6s per k", "A", "NFI")
    tm.index.add(base + 2, "Bob", "wts mortar 2s per k", "B", "SFI")
    p = tm.new_project("Wall")
    tm.add_line(p.id, "mortar", 2000, "per 1k", "wts_median")
    assert tm.project_summary()["proj"] == 80000           # all clusters: median 4s
    tm.set_cluster_filter("NFI")
    assert tm.project_summary()["proj"] == 100000          # NFI median 5s
    tm.set_cluster_filter("SFI")
    assert tm.project_summary()["proj"] == 40000           # SFI 2s
    assert "SFI prices" in tm.summary_text()
    assert TradeMarket(str(tmp_path / "market_projects.json")).cluster_filter == "SFI"
    tm.set_cluster_filter("")
    assert tm.project_summary()["proj"] == 80000


def test_watchlist_alert_records_cluster():
    tm = TradeMarket()
    tm.add_watch("mortar")
    now = time.time()
    tm.note_event_line("Alpha", on("Exodus"), hms(now - 60), now - 60)
    live(tm, "Alpha", "Bob", "wts mortar 2s per k", now - 10)
    assert tm.alerts and tm.alerts[-1]["cluster"] == "SFI"


# ------------------------------------------------------------------ GUI
def test_market_tab_cluster_selectors():
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.core.gui.tools_tab import ToolsTab
    app = QApplication.instance() or QApplication([])
    c = CompanionController(CompanionSettings(), save=False)
    tm = c.trade_market
    base = time.time() - 3600
    tm.index.add(base, "Alice", "wts mortar 4s per k", "A", "NFI")
    tm.index.add(base + 1, "Cara", "wts mortar 6s per k", "A", "NFI")
    tm.index.add(base + 2, "Bob", "wts mortar 2s per k", "B", "SFI")
    tm.index.add(base + 3, "Dan", "wts mortar 9s per k", "B", "")
    t = ToolsTab(c)
    m = t.market
    p = m.prices
    p.search.setText("mortar")
    p.refresh(True)
    assert p.table.rowCount() == 4
    assert [p.cluster.itemData(i) for i in range(p.cluster.count())] == ["", "NFI", "SFI", "Epic"]
    assert p.cluster.itemText(1).startswith("NFI (Cadence, Harmony, Melody)")
    assert "Independence" in p.cluster.itemText(2)
    p.cluster.setCurrentIndex(2)
    p._cluster_chosen(2)
    assert tm.cluster_filter == "SFI"
    assert p.table.rowCount() == 1 and p.table.item(0, 3).text() == "Bob"
    assert p.table.item(0, 1).text() == "SFI"
    assert "Cluster SFI: 1 posts" in p.status.text() and "1 unknown cluster" in p.status.text()
    m.projector.refresh(True)
    assert m.projector.cluster.currentIndex() == 2          # shared filter
    p.cluster.setCurrentIndex(0)
    p._cluster_chosen(0)
    p.refresh(True)
    assert p.table.rowCount() == 4
    assert {p.table.item(i, 1).text() for i in range(4)} == {"NFI", "SFI", "Unknown"}
    # the wheel never changes the cluster
    ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                     Qt.NoScrollPhase, False)
    before = p.cluster.currentIndex()
    QApplication.sendEvent(p.cluster, ev)
    assert p.cluster.currentIndex() == before
    app.processEvents()
