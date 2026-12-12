"""Trade price quotes (1.1.1) - synthetic messages with invented names only.  The Prices page itself is set aside."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import journal as j

T0 = 1_700_000_000.0


def q(text, term):
    r = j.quote_for(text, term)
    return (r["norm"], r["unit"])


def test_units_per_1k_kg_each():
    assert q("(Har) WTS 98ql wemp, 1s/k", "wemp") == (10000, "1k")
    assert q("(Har) WTS stone bricks 1.5s/1k", "brick") == (15000, "1k")
    assert q("(Cad) wts mortar 4s per k", "mortar") == (40000, "1k")
    assert q("(Cad) WTS 4k mortar 3s each k", "mortar") == (30000, "1k")
    assert q("(Cad) selling bricks 3c/kg", "brick") == (300, "kg")
    assert q("(Cad) WTS 2x [rare null stone brick QL:40.4 DMG:0.0 WT:15.0 ] 80 C each", "brick") == (8000, "piece")
    assert q("(Har) WTS bulk mortar,3k available right now, 3.5/k wagoner 3.7/k delivered", "mortar") == (35000, "1k")


def test_lot_prices_are_normalised():
    assert q("(Cad) WTB 6k mortar 18s, WTB 6k marble bricks 18s", "mortar") == (30000, "1k")
    assert q("(Cad) wtb 2k mortar for 8s (CAD)", "mortar") == (40000, "1k")
    assert q("(Har) WTS Mortar 1k - 3,5s", "mortar") == (35000, "1k")
    assert q("(Har) wts sandstonebricks 3k=8s", "brick")[1] == "1k"
    assert q("(Cad) wts [common null wemp fibre QL:97.6 DMG:0.0 WT:9616.741 ] 38s", "wemp") == (39514, "1k")
    assert q("(Cad) wts 13 sleep powders for 9s", "sleep powder") == (6923, "piece")
    assert q("(Cad) WTS [sleep powder] 27x all 20s", "sleep powder") == (7407, "piece")
    assert q("(Cad) wts => [sleep powder] x17 13.5s >>> delivery", "sleep powder") == (7941, "piece")
    assert q("(Har) WTS [rare iron lump QL:32.6 DMG:0.0 WT:1.0 ] 20c", "iron lump") == (2000, "piece")


def test_segment_price_still_matches_term():
    assert q("(Cad) WTB Rare Tar 10c, rare dirt 10c, Rare Mortar 10c, Rare sand 10c", "mortar") == (1000, "piece")
    assert j.quote_for("(Cad) WTS shovel 1s", "mortar")["norm"] is None


def _rows(vals, unit="1k", intent="WTS", age_days=1):
    return [{"ts": T0 - age_days * 86400, "norm": v, "unit": unit, "intent": intent} for v in vals]


def test_price_summary_lines():
    rows = _rows([10000, 15000, 20000]) + _rows([12000, 14000], intent="WTB") + _rows([5000], unit="piece")
    lines = j.price_summary(rows, now=T0)
    assert lines[0].startswith("Typical price: selling (WTS) 1s 50c per 1k, 3 offers; buying (WTB) 1s 30c per 1k, 2 offers")
    assert "median of 5 priced offers, last 30 days; range 1s-2s" in lines[0]
    assert lines[1].startswith("Also, selling (WTS) 50c each")
    old = _rows([30000], age_days=90)
    assert "all dates" in j.price_summary(old, now=T0)[0]
    assert j.price_summary([], now=T0) == ["No matching Trade messages."]


