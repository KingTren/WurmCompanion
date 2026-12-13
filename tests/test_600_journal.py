"""Journal (1.1) parsers - synthetic lines with invented names only."""
import os
import time

from wurmcompanion.core import journal as j
from wurmcompanion.core.events import Event, Kind
from wurmcompanion.core.tools.timers import TimerManager

T0 = 1_700_000_000.0


def test_parse_prices_tolerant():
    p = lambda s: [(iv, per) for _, iv, per, _ in j.parse_prices(s)]
    assert p("WTS 98ql wemp, 1s/k") == [(10000, "1k")]
    assert p("selling bricks 3c/kg") == [(300, "kg")]
    assert p("pick 1.5s") == [(15000, "")]
    assert p("price 1s 50c") == [(15000, "")]
    assert p("30-35s each") == [(300000, "each")]
    assert p("2 silver") == [(20000, "")]
    assert p("need 5sp shovels") == []


def test_price_for_matches_segment_and_ql():
    msg = "WTS [rare iron pickaxe QL:91.057 DMG:0.0 WT:2.0 ] 2s, shovel 50c"
    iron, per, raw, ql = j.price_for(msg, "shovel")
    assert iron == 5000
    iron, per, raw, ql = j.price_for(msg, "pickaxe")
    assert iron == 20000 and ql == 91.057
    assert j.intent_of(msg) == "WTS"


def test_prices_search_dedupes_repeats():
    pr = j.Prices()
    pr.line(T0, "<Abel> WTS mortar 2c each")
    pr.line(T0 + 60, "<Abel> WTS mortar 2c each")
    pr.line(T0 + 7 * 3600, "<Abel> WTS mortar 2c each")
    pr.line(T0 + 10, "<Corin> WTB mortar 1c")
    hits = pr.search("mortar")
    assert len(hits) == 3 and sorted(h["price"] for h in hits) == [100, 200, 200]


def test_deliveries_bank_and_crate():
    d = j.Deliveries()
    d.line(T0, "You sense a wagoner whispering your name and saying you have 3 deliveries waiting to be accepted.")
    assert d.waiting_to_accept() == 3
    d.line(T0 + 5, "Delivery accepted from Abel.")
    d.line(T0 + 6, "You now have 25 silver, 56 copper and 21 iron in the bank.")
    e = d.entries[-1]
    assert e["kind"] == "in" and e["who"] == "Abel" and e["bank"] == 255621
    assert d.waiting_to_accept() == 0
    d.line(T0 + 99, "A small crate. It has a security seal, applied by Wagoner Dorn, and was sent from Abel to Corin.")
    assert e["status"] == "crate seen"
    d.line(T0 + 200, "You have set up a delivery to Corin for 40 copper.")
    d.line(T0 + 201, "Set up Delivery Cancelled!")
    assert d.entries[-1]["status"] == "cancelled"
    d.line(T0 + 300, "You sense imps whispering your name and saying you have 2 mail waiting to be picked up.")
    assert d.mail_waiting[1] == 2
    d.line(T0 + 301, "The items are now available in the spirit cottage.")
    assert d.mail_waiting[1] == 0 and d.entries[-1]["kind"] == "mail_in"


def test_affinity_and_rarity():
    a = j.Affinities()
    a.line(T0, "You think the wrapped portion of pumpkin pie might give you more of an insight about shields!")
    a.line(T0 + 30, "You suddenly realise that you have more of an insight about shields!")
    assert a.gains[0]["food"] == "pumpkin pie"
    r = j.Rarity()
    r.line(T0, "You have a moment of inspiration...")
    r.line(T0 + 2, "You mine some rock shards.")
    r.line(T0 + 50, "A sturdy pickaxe. This is a very rare and interesting version of the item. Ql: 28.774, Dam: 0.0.")
    assert r.moments[0]["activity"].startswith("mine") and r.by_activity()[0] == ("mine", 1)
    assert r.items[0]["rarity"] == "rare" and r.items[0]["ql"] == 28.774


def test_animal_record():
    an = j.Animals()
    an.line(T0, "You smile at the venerable fat Mistmane.")
    for s in ("Horses like this one have many uses.", "She has been branded by and belongs to the settlement of Elmrest.",
              "She is being taken care of by Corin.", "She has a total of 85 trait points."):
        an.line(T0 + 10, s)
    an.line(T0 + 10, "Her colour is ebony black.")
    an.line(T0 + 10, "Her mother is the venerable fat Ashwind. Her father is the old fat Stormhoof.")
    rec = an.records[-1]
    assert rec["name"] == "Mistmane" and rec["species"] == "horse" and rec["traits"] == 85 and rec["sex"] == "female"
    assert rec["brand"] == "Elmrest" and rec["colour"] == "ebony black" and rec["mother"] == "Ashwind" and rec["father"] == "Stormhoof"


def test_bank_ledger_cause_and_items():
    b = j.Bank()
    b.line(T0, "You now have 1 silver in the bank.")
    b.line(T0 + 100, "Delivery accepted by Corin.")
    b.line(T0 + 102, "Bank balance: 1s, 40c, 0i")
    rows = b.rows()
    assert rows[-1]["change"] == 4000 and "Corin" in rows[-1]["cause"]
    q = j.ItemQuality()
    q.line(T0, "A small iron hammer. Ql: 40.5, Dam: 1.0.")
    q.line(T0 + 9, "A small iron hammer. Ql: 41.0, Dam: 1.5.")
    it = list(q.items.values())[0]
    assert [r[1] for r in it["readings"]] == [40.5, 41.0]


def test_friends_and_deeds():
    f = j.Friends()
    assert f.line(T0, "Abel is logged in on Cadence.") is None
    assert f.line(T0 + 5, "Corin has logged in on Melody.") == ("Corin", "Melody")
    f.line(T0 + 9, "Abel lost link.")
    assert f.state["abel"]["online"] is False and f.state["corin"]["online"] is True
    d = j.Deeds()
    assert d.line(T0, "Elmrest will disband in 24 hours.") == "Elmrest will disband in 24 hours"
    d.line(T0 + 9, "You stop the disbanding of Elmrest.")
    assert d.events[-1]["what"] == "disbanding stopped"


def test_hub_backfill_and_live_alerts(tmp_path):
    logs = tmp_path / "logs"; logs.mkdir()
    (logs / "_Event.2026-01.txt").write_text("Logging started 2026-01-05\n[10:00:00] Delivery accepted from Abel.\n"
                                             "[10:00:01] You now have 2 silver in the bank.\n[23:59:59] You have no mail.\n"
                                             "[00:00:05] Elmrest will disband in 24 hours.\n", encoding="utf-8")
    (logs / "Trade.2026-01.txt").write_text("Logging started 2026-01-05\n[11:00:00] <Abel> WTS mortar 2c each\n", encoding="utf-8")
    (logs / "_Friends.2026-01.txt").write_text("Logging started 2026-01-05\n[12:00:00] Corin is logged in on Cadence.\n", encoding="utf-8")
    got = []
    hub = j.JournalHub(str(tmp_path / "journal.json"), notify=lambda t, x: got.append((t, x)))
    hub.backfill(str(logs))
    assert hub.loaded and hub.deliveries.entries[0]["bank"] == 20000
    assert hub.prices.search("mortar") == []                # Prices page set aside: Trade logs are no longer read
    assert hub.items.items == {}                            # Items page set aside: item quality is no longer tracked
    assert hub.friends.state["corin"]["online"]
    d0 = hub.deeds.events[0]["ts"] - hub.deliveries.entries[0]["ts"]
    assert 13 * 3600 < d0 < 15 * 3600          # day rollover handled
    assert got == []                           # backfill never alerts
    hub.feed(Event(Kind.CHAT, "<Dorn> hi", "chan:_Friends", (9, 0, 0), {}))
    hub.line(time.time(), "Dorn has logged in on Cadence.", "friends", live=True)
    hub.line(time.time(), "Elmrest will disband in 23 hours.", "event", live=True)
    assert [t for t, _ in got] == ["Friend online", "Deed warning"]
    hub.delivery_mark(hub.deliveries.entries[0]["id"], True)
    assert os.path.exists(tmp_path / "journal.json")
    again = j.JournalHub(str(tmp_path / "journal.json"))
    assert again.delivery_user(hub.deliveries.entries[0]["id"])["arrived"] is True


def test_log_cooldown_timers(tmp_path):
    now = [T0]
    tm = TimerManager(str(tmp_path / "timers.json"), clock=lambda: now[0])
    tm.feed(Event(Kind.PRAY_COOLDOWN, "You can gain Faith from praying again in 17 minutes, and can do so 3 more times today.",
                  "event", (1, 0, 0), {"minutes": "17", "left": "3"}))
    tm.feed(Event(Kind.MEDITATE_OK, "You finish your meditation.", "event", (1, 0, 0), {}))
    ids = {t.id: t for t in tm.timers}
    assert ids["cooldown:prayer"].due == T0 + 17 * 60
    assert "cooldown:meditation" not in ids  # do not invent the old fixed 30-minute cooldown
    tm.feed(Event(Kind.MEDITATE_COOLDOWN, "You can gain skill from meditating again in 2 hours, 30 minutes.",
                  "event", (1, 30, 0), {"duration": "2 hours, 30 minutes", "seconds": 9000}))
    ids = {t.id: t for t in tm.timers}
    assert ids["cooldown:meditation"].due == T0 + 9000
    again = TimerManager(str(tmp_path / "timers.json"), clock=lambda: now[0])
    assert {t.id for t in again.timers} >= {"cooldown:prayer", "cooldown:meditation"}
    again.set_cooldowns(False)
    assert not [t for t in again.timers if t.id.startswith("cooldown:")]
    again.feed(Event(Kind.MEDITATE_OK, "You finish your meditation.", "event", (1, 0, 0), {}))
    assert not again.timers


