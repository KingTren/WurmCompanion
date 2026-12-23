"""Trade Market, Cost Projector and Trade watchlist - synthetic messages with invented names only."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from wurmcompanion.core.events import Event
from wurmcompanion.core.logtail import LogTailer
from wurmcompanion.core.tools.trade_market import TradeMarket, iter_trade_file, parse_user_money, side_for

T0_DAY = "Logging started 2026-12-01\n"


def write_trade(folder, name, body):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    return p


def market(tmp_path=None):
    return TradeMarket(str(tmp_path / "market_projects.json") if tmp_path else "")


def fill(tm, rows):
    base = time.time() - 3600
    for i, (sp, tx) in enumerate(rows):
        tm.index.add(base + i, sp, tx)


SAMPLE = [
    ("Alice", "(Cad) wts mortar@ 4s per k"),
    ("Bob", "(Har) WTS bulk mortar, 3k available, 3.5/k wagoner"),
    ("Comet", "(Cad) WTB 6k mortar 18s, WTB 6k marble bricks 18s"),
    ("Delta", "(Har) wts clay 70c/1000"),
    ("Echo", "(Cad) wts [rare iron lump QL:32.6 DMG:0.0 WT:1.0 ] 20c"),
    ("Foxtrot", "(Cad) WTS [rare iron lump QL:40.0 DMG:0.0 WT:1.0 ] 30c"),
    ("Golf", "(Har) WTB 64kg 90ql+ iron lump 40c / WTS iron Ribbons 100/1s"),
]


def test_parse_user_money():
    assert parse_user_money("1s 20c") == 12000
    assert parse_user_money("3.5s") == 35000
    assert parse_user_money("45c") == 4500
    assert parse_user_money("") is None


def test_file_reader_joins_wrapped_posts(tmp_path):
    p = write_trade(str(tmp_path), "Trade.2026-12.txt", T0_DAY +
                    "[11:55:53] <Alice> (Cad) wts mortar 4s per k\n"
                    "[12:11:44] <Bob> (Cad) WTS Bricks & Mortar via wagoner.\n"
                    " In stock - Stone (1k) Mortar (2k)\n"
                    "[12:25:25] <Comet> (Har) WTB 6k mortar 18s\n")
    rows = list(iter_trade_file(p))
    assert [r[1] for r in rows] == ["Alice", "Bob", "Comet"]
    assert rows[1][2].endswith("In stock - Stone (1k) Mortar (2k)")
    assert rows[0][0] < rows[1][0] < rows[2][0]


def test_backfill_reads_every_month_and_dedups_accounts(tmp_path):
    a, b = str(tmp_path / "alice"), str(tmp_path / "bob")
    write_trade(a, "Trade.2026-11.txt", "Logging started 2026-11-03\n[10:00:00] <Comet> (Cad) wts clay 70c/1k\n")
    write_trade(a, "Trade.2026-12.txt", T0_DAY + "[11:55:53] <Alice> (Cad) wts mortar 4s per k\n"
                "[12:00:00] <Delta> (Har) WTB 1k mortar\n")
    write_trade(b, "Trade.2026-12.txt", T0_DAY + "[11:55:53] <Alice> (Cad) wts mortar 4s per k\n"
                "[12:05:00] <Echo> (Cad) WTS planks 1s/1k\n")
    tm = market()
    assert tm.backfill(a, "Alice") == 3
    assert tm.backfill(b, "Bob") == 1          # the shared post is not counted twice
    assert len(tm.index) == 4
    assert tm.backfill(a, "Alice") == 0


def test_tailer_follows_trade_and_wrapped_lines(tmp_path):
    d = str(tmp_path)
    ym = time.strftime("%Y-%m")
    p = write_trade(d, "Trade.%s.txt" % ym, T0_DAY)
    got = []
    t = LogTailer(d, got.append, channels=("Trade",))
    t.poll_once()                               # starts at the end
    with open(p, "a", encoding="utf-8") as f:
        f.write("[12:11:44] <Bob> (Cad) WTS Bricks & Mortar via wagoner.\n In stock - Mortar (2k)\n")
    t.poll_once()
    trade = [e for e in got if e.source == "chan:Trade"]
    assert len(trade) == 2
    assert trade[0].data["sender"] == "Bob"
    assert trade[1].data["sender"] == "" and trade[1].data.get("continuation")
    assert "Mortar (2k)" in trade[1].text


def test_search_stats_split_by_side_and_unit():
    tm = market()
    fill(tm, SAMPLE)
    rows = tm.index.search("mortar")
    st = tm.index.stats(rows)
    assert st[("WTS", "1k")]["low"] == 35000 and st[("WTS", "1k")]["high"] == 40000
    assert st[("WTS", "1k")]["median"] == 37500
    assert st[("WTB", "1k")]["median"] == 30000
    clay = tm.index.search("clay")
    assert clay[0].unit == "1k" and clay[0].price == 7000           # '70c/1000' is per 1k
    lumps = tm.index.search("iron lump")
    assert {r.unit for r in lumps if r.price} == {"piece"}
    assert [r.side for r in tm.index.search("mortar", "WTB")] == ["WTB"]
    assert side_for("(Har) WTB 64kg iron lump 40c / WTS iron Ribbons 100/1s", "ribbons") == "WTS"


def test_time_window_and_newest_first():
    tm = market()
    now = time.time()
    tm.index.add(now - 40 * 86400, "Alice", "(Cad) wts mortar 5s per k")
    tm.index.add(now - 2 * 86400, "Bob", "(Cad) wts mortar 4s per k")
    tm.index.add(now - 10 * 86400, "Comet", "(Cad) wts mortar 3s per k")
    assert len(tm.index.search("mortar", days=7, now=now)) == 1
    rows = tm.index.search("mortar", days=30, now=now)
    assert [r.speaker for r in rows] == ["Bob", "Comet"]
    assert len(tm.index.search("mortar", days=0, now=now)) == 3


def test_plural_search():
    tm = market()
    fill(tm, [("Alice", "(Cad) WTS [rare null stone brick QL:21.0 DMG:0.0 WT:15.0 ] 1s")])
    assert len(tm.index.search("stone bricks")) == 1


def test_cost_projection_per_1k_and_each(tmp_path):
    tm = market(tmp_path)
    fill(tm, SAMPLE + [("Hotel", "(Cad) wts mortar 4.5s per k")])
    p = tm.new_project("Small house")
    m = tm.add_line(p.id, "mortar", 5000)
    assert m.unit == "per 1k"
    iron = tm.add_line(p.id, "iron lump", 10)
    assert iron.unit == "each"
    r = tm.price_line(m)
    assert r["unit_proj"] == 40000 and r["unit_low"] == 35000 and r["unit_high"] == 45000
    assert (r["low"], r["proj"], r["high"]) == (175000, 200000, 225000)     # 5k x 3.5s .. 4.5s
    assert r["note"] == "from 3 WTS quotes"
    r2 = tm.price_line(iron)
    assert (r2["low"], r2["proj"], r2["high"]) == (20000, 25000, 30000)     # 10 x 20c .. 30c
    s = tm.project_summary(p.id)
    assert s["proj"] == 225000 and s["unpriced"] == 0


def test_basis_wtb_and_manual_override():
    tm = market()
    fill(tm, SAMPLE)
    p = tm.new_project("P")
    ln = tm.add_line(p.id, "mortar", 2000, "per 1k", "wtb_median")
    assert tm.price_line(ln)["unit_proj"] == 30000
    tm.update_line(p.id, ln.id, manual_unit_price=50000, basis="manual")
    r = tm.price_line(ln)
    assert r["unit_proj"] == 50000 and r["proj"] == 100000
    unpriced = tm.add_line(p.id, "unobtainium widget", 3, "each")
    r = tm.price_line(unpriced)
    assert not r["priced"] and "manual" in r["note"]
    assert tm.project_summary(p.id)["unpriced"] == 1
    tm.update_line(p.id, unpriced.id, manual_unit_price=1000)
    assert tm.project_summary(p.id)["unpriced"] == 0
    assert "Cost projection: P" in tm.summary_text(p.id)


def test_projects_persist(tmp_path):
    tm = market(tmp_path)
    p = tm.new_project("Wall")
    tm.add_line(p.id, "stone bricks", 3000, "per 1k")
    tm.add_watch("mortar", "WTS", 40000)
    tm2 = market(tmp_path)
    assert [x.name for x in tm2.projects] == ["Wall"]
    assert tm2.projects[0].lines[0].item == "stone bricks" and tm2.projects[0].lines[0].qty == 3000
    assert tm2.watchlist[0].keyword == "mortar" and tm2.watchlist[0].max_price == 40000
    tm2.rename_project(p.id, "Big wall")
    tm2.delete_project(p.id)
    assert market(tmp_path).projects == []


def test_watchlist_live_alert_once_across_accounts():
    tm = market()
    tm.add_watch("mortar", "WTS")
    now = time.time()
    hms = time.localtime(now)[3:6]
    assert tm.live_line("Alice", hms, "Bob", "(Cad) wts mortar 4s per k", now) == []
    hits = tm.flush_partials(max_age=0.0, now=now + 5)
    assert len(hits) == 1 and hits[0][2] == "Alice" and "mortar" in hits[0][0]
    # the same post seen by the second watched account: no second alert
    tm.live_line("Comet", hms, "Bob", "(Cad) wts mortar 4s per k", now + 6)
    assert tm.flush_partials(max_age=0.0, now=now + 12) == []
    assert len(tm.index) == 1
    assert len(tm.alerts) == 1


def test_watchlist_side_max_price_and_wrapped_post():
    tm = market()
    tm.add_watch("mortar", "WTS", 38000)
    now = time.time()
    hms = time.localtime(now)[3:6]
    tm.live_line("Alice", hms, "Bob", "(Cad) WTB mortar 2s per k", now)
    assert tm.flush_partials(0.0, now + 3) == []                  # wrong side
    tm.live_line("Alice", hms, "Comet", "(Cad) wts mortar 4s per k", now + 4)
    assert tm.flush_partials(0.0, now + 8) == []                  # too expensive
    tm.live_line("Alice", hms, "Delta", "(Cad) WTS bulk goods:", now + 9)
    tm.live_line("Alice", None, "", "mortar 3s per k", now + 9)    # wrapped continuation
    hits = tm.flush_partials(0.0, now + 12)
    assert len(hits) == 1


def test_controller_routes_trade_and_tags_popup(tmp_path):
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    logs = {}
    for name in ("Alice", "Bob"):
        d = str(tmp_path / name / "logs")
        write_trade(d, "Trade.2026-12.txt", T0_DAY + "[11:55:53] <Comet> (Cad) wts mortar 4s per k\n")
        logs[name] = d
    s = CompanionSettings()
    c = CompanionController(s, save=False)
    c.trade_market.add_watch("mortar")
    pops = []
    c.alert_listeners.append(lambda t, x: pops.append(t))
    tm = c.trade_market
    assert tm.backfill(logs["Alice"], "Alice") == 1
    assert tm.backfill(logs["Bob"], "Bob") == 0
    now = time.time()
    hms = time.localtime(now)[3:6]
    for name in ("Alice", "Bob"):
        tm.live_line(name, hms, "Delta", "(Cad) wts mortar 3s per k", now)
    c._trade_alerts(tm.flush_partials(0.0, now + 5))
    assert len(pops) == 1


def test_market_tab_ui():
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.core.gui.tools_tab import ToolsTab
    app = QApplication.instance() or QApplication([])
    c = CompanionController(CompanionSettings(), save=False)
    fill(c.trade_market, SAMPLE)
    t = ToolsTab(c)
    m = t.market
    assert [m.tabText(i) for i in range(m.count())] == ["Trade & Prices", "Cost Projector", "Watchlist", "Spending Ledger"]
    assert m.ledger.hub is c.tools
    m.prices.search.setText("mortar")
    m.prices.refresh(True)
    assert m.prices.table.rowCount() == 3
    m.add_item_to_project("mortar")
    assert m.currentWidget() is m.projector
    assert c.trade_market.project().lines[0].item == "mortar"
    m.projector.refresh(True)
    assert m.projector.table.rowCount() == 1
    m.watchlist.keyword.setText("clay")
    m.watchlist._add()
    assert c.trade_market.watchlist[0].keyword == "clay"
    app.processEvents()


def test_prices_of_other_items_are_not_borrowed():
    from wurmcompanion.core.tools.trade_market import quote_for_item
    assert quote_for_item("(Cad) WTS 1k clay, rare stone shards 20c", "clay")["price"] is None
    assert quote_for_item("(Cad) WTS 300 Support Beams 6s/100 [rare clay clay QL:20.0 DMG:0.0 WT:2.0 ]", "clay")["price"] is None
    assert quote_for_item("(Cad) WTB largecrate/300 iron lumps 80q", "iron lump")["price"] is None
    r = quote_for_item("(Mel) WTS [rare marble marble brick QL:38.1 DMG:0.0 WT:15.0 ]2S "
                       "[rare null cordage rope QL:80.3 DMG:0.0 WT:0.5 ]3S", "rope")
    assert r["price"] == 30000
    r = quote_for_item("(Cad) wts [rare zinc lump QL:91.3 DMG:0.0 WT:1.0 ][rare lead lump QL:52.4 DMG:0.0 WT:1.0 ] 1s ea",
                       "zinc lump")
    assert r["price"] == 10000
    assert quote_for_item("(Har) wts clay 70c/1000", "clay")["unit"] == "1k"
    r = quote_for_item("(Cad) WTS 1k Sandstone bricks & Mortar for 4s", "brick")
    assert r["norm"] == 40000 and r["unit"] == "1k"
