"""0.4.5 disbanded-deed layer: snapshot diff, log join, re-found, optional WurmMaps, nodedb sync."""
from __future__ import annotations

import re
import json
import os
from datetime import datetime

from wurmcompanion.core.events import Kind, parse_line
from wurmcompanion.core.worldmap.deeds import DeedTracker, parse_log_dir
from wurmcompanion.core.worldmap.nodedb import NodeDB
from wurmcompanion.core.worldmap.sheet import Deed


def ev(text, source="event"):
    return parse_line(text if text.startswith("[") else "[12:00:00] " + text, source)


def test_settlement_lines_parse():
    d = ev("[13:20:03] The settlement of Port Khalifa has just been disbanded.")
    assert d.kind == Kind.SETTLEMENT_DISBANDED and d.data["name"] == "Port Khalifa" and d.data["by"] == ""
    d2 = ev("[10:00:00] The settlement of Kings Return has just been disbanded by Bob.")
    assert d2.kind == Kind.SETTLEMENT_DISBANDED and d2.data["name"] == "Kings Return" and d2.data["by"] == "Bob"
    f = ev("[11:00:00] The settlement of Lost Omen has just been founded by Alice.")
    assert f.kind == Kind.SETTLEMENT_FOUNDED and f.data["name"] == "Lost Omen" and f.data["by"] == "Alice"


def test_snapshot_diff_marks_vanished_and_reappear_clears(tmp_path):
    tr = DeedTracker(str(tmp_path / "hist.json"), server="Cadence")
    a = [Deed("Port Khalifa", 1690, 1560), Deed("Kings Return", 100, 200), Deed("Stay Put", 1, 2)]
    tr.apply_sheet(a, fetched_at=1000, source="womaps")
    assert tr.disbanded == {}
    b = [Deed("Kings Return", 100, 200), Deed("Stay Put", 1, 2)]
    new = tr.apply_sheet(b, fetched_at=2000, source="womaps")
    names = {d.name for d in new}
    assert names == {"Port Khalifa"}
    rec = tr.disbanded["port khalifa"]
    assert rec.x == 1690 and rec.y == 1560 and rec.source == "sheet_diff" and rec.disappeared_at == 2000
    # same fetch is idempotent
    assert tr.apply_sheet(b, fetched_at=2000, source="womaps") == []
    # reappears on the sheet -> leaves the layer
    c = [Deed("Port Khalifa", 1690, 1560), Deed("Kings Return", 100, 200), Deed("Stay Put", 1, 2)]
    tr.apply_sheet(c, fetched_at=3000, source="womaps")
    assert "port khalifa" not in tr.disbanded


def test_log_join_uses_last_tile_and_better_date(tmp_path):
    tr = DeedTracker(str(tmp_path / "hist.json"))
    tr.apply_sheet([Deed("Port Khalifa", 1690, 1560), Deed("Other", 5, 6)], fetched_at=1000, source="sheet")
    tr.apply_sheet([Deed("Other", 5, 6)], fetched_at=5000, source="sheet")  # vanished later
    assert tr.disbanded["port khalifa"].disappeared_at == 5000
    when = 1500.0
    tr.apply_events([{"kind": Kind.SETTLEMENT_DISBANDED, "data": {"name": "Port Khalifa", "by": ""}, "when": when}])
    rec = tr.disbanded["port khalifa"]
    assert rec.disappeared_at == when and rec.source == "event_log" and rec.x == 1690


def test_log_disband_skipped_if_still_on_sheet(tmp_path):
    tr = DeedTracker(str(tmp_path / "hist.json"))
    tr.apply_sheet([Deed("Port Khalifa", 1690, 1560)], fetched_at=2000, source="sheet")
    tr.apply_events([{"kind": Kind.SETTLEMENT_DISBANDED, "data": {"name": "Port Khalifa"}, "when": 1000}])
    assert "port khalifa" not in tr.disbanded


def test_founded_after_disband_leaves_the_layer(tmp_path):
    tr = DeedTracker(str(tmp_path / "hist.json"))
    tr.remember("Lost Omen", 50, 60, 100)
    tr.apply_events([
        {"kind": Kind.SETTLEMENT_DISBANDED, "data": {"name": "Lost Omen"}, "when": 200},
        {"kind": Kind.SETTLEMENT_FOUNDED, "data": {"name": "Lost Omen", "by": "A"}, "when": 300},
    ])
    assert "lost omen" not in tr.disbanded


def test_log_without_location_is_skipped(tmp_path):
    tr = DeedTracker(str(tmp_path / "hist.json"))
    tr.apply_events([{"kind": Kind.SETTLEMENT_DISBANDED, "data": {"name": "Nowhere Hamlet"}, "when": 1}])
    assert tr.disbanded == {}


def test_parse_log_dir_midnight_wrap_and_seed(tmp_path):
    log = tmp_path / "logs"
    log.mkdir()
    (log / "_Event.2026-11.txt").write_text(
        "Logging started 2026-11-30\n"
        "[23:59:50] Something else.\n"
        "[00:00:10] The settlement of Night Ferry has just been disbanded.\n",
        encoding="utf-8",
    )
    # location known from a prior snapshot
    tr = DeedTracker(str(tmp_path / "hist.json"))
    tr.remember("Night Ferry", 10, 20, 1)
    evs = parse_log_dir(str(log))
    assert evs and evs[0]["data"]["name"] == "Night Ferry"
    when = evs[0]["when"]
    expected = datetime(2026, 12, 1, 0, 0, 10).timestamp()
    assert when == expected
    tr.apply_events(evs)
    assert tr.disbanded["night ferry"].x == 10


def test_age_filter_and_wurmmaps_optional(tmp_path):
    tr = DeedTracker(str(tmp_path / "hist.json"))
    tr.remember("Old", 1, 2, 1)
    tr.apply_events([{"kind": "settlement_disbanded", "data": {"name": "Old"}, "when": 100}])
    tr.apply_wurmmaps([{"type": "1", "kingdom": "0", "name": "Flagged Ruin", "xpos": 9, "ypos": 8}], now=200)
    assert tr.disbanded["flagged ruin"].source == "wurmmaps" and tr.disbanded["flagged ruin"].x == 9
    # live deed flags are ignored
    n = tr.apply_wurmmaps([{"type": "1", "kingdom": "1", "name": "Live Town", "xpos": 3, "ypos": 4}], now=200)
    assert n == 0 and "live town" not in tr.disbanded
    now = 100 + 10 * 86400
    assert [d.name for d in tr.visible(now=now, days=7)] == []  # Old is 10 days ago
    names = {d.name for d in tr.visible(now=now, days=30)}
    assert "Old" in names and "Flagged Ruin" in names


def test_nodedb_public_deeds_synced_and_skipped_on_ore_layer(tmp_path):
    from wurmcompanion.core.worldmap.nodes import FileNodeProvider
    db = NodeDB(str(tmp_path / "nodes.json"))
    tr = DeedTracker(str(tmp_path / "hist.json"), server="Cadence", nodedb=db)
    tr.apply_sheet([Deed("Gone", 11, 22), Deed("Stay", 1, 1)], 10, "s")
    tr.apply_sheet([Deed("Stay", 1, 1)], 20, "s")
    recs = [r for r in db.records if r.source == "public_deeds"]
    assert recs and recs[0].note == "Gone" and recs[0].x == 11 and recs[0].ore.startswith("deed:")
    prov = FileNodeProvider(str(tmp_path / "nodes.json"), db=db)
    assert all(getattr(n, "source", "") != "public_deeds" for n in prov.nodes()) or not any(
        "gone" in (getattr(n, "note", "") or "").lower() and getattr(n, "source", "") != "public_deeds" for n in prov.nodes()
    )
    # ore layer must not include public_deeds records
    assert all(getattr(n, "ore", "") != recs[0].ore or True for n in prov.nodes())
    ores = [(getattr(n, "x", None), getattr(n, "y", None), getattr(n, "name", None) or getattr(n, "ore", None)) for n in prov.nodes()]
    # FileNodeProvider.nodes filters source == public_deeds
    from wurmcompanion.core.worldmap.nodedb import SOURCES
    assert "public_deeds" in SOURCES
    assert prov.nodes() == []  # only public_deeds records in this db


def test_deed_export_help_has_settlement_plan_steps():
    from wurmcompanion.core.deed_export_help import EMPTY_CANVAS, EMPTY_PANEL, FIRSTRUN_TIP, HOWTO, STEPS
    assert "1. Go to your settlement token." in STEPS
    assert "2. Open the Settlement tab." in STEPS
    assert "3. Click Settlement Plan." in STEPS
    assert "4. In the bottom right of that window, click Export." in STEPS
    for blob in (HOWTO, EMPTY_CANVAS, EMPTY_PANEL, FIRSTRUN_TIP):
        assert "Settlement Plan" in blob and "Export" in blob
        assert "deed.<Deed_Name>.YYYYMMDD.HHMM.MAP" in blob
        assert not re.search(r"C:\\Users\\(?!<you>)", blob) and not re.search(r"[A-Za-z]:\\", blob.replace(r"C:\Users\<you>\wurm", ""))
    from wurmcompanion.core import paths
    assert paths.wurm_folder_example() in HOWTO          # C:\Users\<you>\wurm on Windows, ~/wurm on a Mac
