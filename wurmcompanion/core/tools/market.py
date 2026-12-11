"""Market / price log.  Money in iron (1 copper = 100 iron, 1 silver = 100 copper, 1 gold = 100 silver).

Automatic entries from YOUR event log (VERIFIED wording, counts are lines in your logs):
* 'The items are now available and you have been charged 1 silver and 20 copper.' (57) -> buy from a merchant/trader
* 'You have been charged 5 copper.' (9)                                               -> other charge (e.g. delivery/service)
* 'You pay 2 silver to the upkeep fund of <deed>.' (16)                  -> deed upkeep
* 'You have set up a delivery to <name> for 40 copper.' (1)                          -> delivery cost
The game does not name the bought item in those lines, so auto buys are 'unnamed' until you edit them.  Sales by your own
merchant / to other players have NO line in your logs -> add them by hand (item, quantity, price).  Profit = sales - buys -
costs; per item: average buy/sell price per unit and margin.
"""
from __future__ import annotations

import glob
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, List, Optional

from ..events import Event
from .store import JsonFile

UNITS = {"gold": 1000000, "silver": 10000, "copper": 100, "iron": 1}
_MONEY = re.compile(r"(\d+)\s+(gold|silver|copper|iron)", re.I)
AUTO = [
    (re.compile(r"^The items are now available and you have been charged (.+?)\.$"), "buy", "merchant purchase"),
    (re.compile(r"^You have been charged (.+?)\.$"), "cost", "charge"),
    (re.compile(r"^You pay (.+?) to the upkeep fund of (.+?)\.$"), "cost", "upkeep: {2}"),
    (re.compile(r"^You have set up a delivery to (.+?) for (.+?)\.$"), "cost", "delivery to {1}"),
]


def parse_money(text: str) -> int:
    """'1 silver and 20 copper' -> 12000 iron.  0 when no amount is found."""
    return sum(int(n) * UNITS[u.lower()] for n, u in _MONEY.findall(text or ""))


def fmt_money(iron: int) -> str:
    neg = iron < 0
    iron = abs(int(iron))
    parts = []
    for u in ("gold", "silver", "copper", "iron"):
        v, iron = divmod(iron, UNITS[u])
        if v:
            parts.append("%d%s" % (v, u[0]))
    return ("-" if neg else "") + (" ".join(parts) or "0i")


@dataclass
class Trade:
    kind: str                       # buy | sell | cost
    item: str
    qty: float
    price: int                      # total, in iron
    ts: float = field(default_factory=time.time)
    source: str = "manual"          # manual | log
    note: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])


class MarketLog:
    def __init__(self, path: str = "", clock: Callable[[], float] = time.time):
        self.clock = clock
        self.file = JsonFile(path, clock, every=10.0)
        self.trades: List[Trade] = []
        self.stamp = 0.0
        for d in (self.file.load({}) if path else {}).get("trades", []):
            try:
                self.trades.append(Trade(**d))
            except TypeError:
                pass

    def save(self, force: bool = True):
        self.file.dirty = True
        self.file.maybe_save(lambda: {"version": 1, "trades": [asdict(t) for t in self.trades]}, force=force)
        self.stamp = self.clock()

    def flush(self):
        if self.file.dirty:
            self.file.maybe_save(lambda: {"version": 1, "trades": [asdict(t) for t in self.trades]}, force=True)

    def add(self, kind: str, item: str, qty: float, price: int, note: str = "", source: str = "manual") -> Trade:
        if kind not in ("buy", "sell", "cost"):
            raise ValueError("kind must be buy, sell or cost")
        t = Trade(kind, (item or "").strip().lower() or "(unnamed)", float(qty or 1), int(price), self.clock(), source, note)
        self.trades.append(t); self.save()
        return t

    def edit(self, tid: str, **kw):
        for t in self.trades:
            if t.id == tid:
                for k, v in kw.items():
                    setattr(t, k, v)
        self.save()

    def remove(self, tid: str):
        self.trades = [t for t in self.trades if t.id != tid]; self.save()

    def _auto(self, text: str, ts: float) -> Optional[Trade]:
        for rx, kind, label in AUTO:
            m = rx.match(text)
            if not m:
                continue
            amount = parse_money(text)
            if not amount:
                return None
            g = m.groups()
            item = label.replace("{1}", g[0] if g else "").replace("{2}", g[1] if len(g) > 1 else "")
            return Trade(kind, item, 1.0, amount, ts, "log", text)
        return None

    def backfill(self, log_dir: str) -> int:
        """Import the charge / upkeep / delivery lines from your old _Event logs (skips ones already in the list)."""
        have = {(round(t.ts), t.note) for t in self.trades if t.source == "log"}
        start = re.compile(r"^Logging started (\d{4})-(\d\d)-(\d\d)")
        line = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]\s?(.*?)\s*$")
        n = 0
        for path in sorted(glob.glob(os.path.join(log_dir, "_Event.*.txt"))):
            day = None
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()
            except OSError:
                continue
            for ln in lines:
                m = start.match(ln)
                if m:
                    day = tuple(int(v) for v in m.groups()); continue
                m = line.match(ln)
                if not m or day is None:
                    continue
                ts = time.mktime((day[0], day[1], day[2], int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, -1))
                t = self._auto(m.group(4), float(ts))
                if t and (round(t.ts), t.note) not in have:
                    have.add((round(t.ts), t.note)); self.trades.append(t); n += 1
        if n:
            self.trades.sort(key=lambda t: t.ts)
            self.save()
        return n

    def feed(self, ev: Event) -> Optional[Trade]:
        if ev.source != "event":
            return None
        t = self._auto(ev.text, self.clock())
        if t is None:
            return None
        self.trades.append(t); self.save(force=False)          # throttled; ToolsHub.tick / shutdown flush
        return t

    def totals(self, since: float = 0.0) -> Dict[str, int]:
        t = {"buy": 0, "sell": 0, "cost": 0}
        for x in self.trades:
            if x.ts >= since:
                t[x.kind] += x.price
        t["profit"] = t["sell"] - t["buy"] - t["cost"]
        return t

    def by_item(self) -> List[dict]:
        agg: Dict[str, dict] = {}
        for x in self.trades:
            if x.kind == "cost":
                continue
            a = agg.setdefault(x.item, {"item": x.item, "bought": 0.0, "buy_total": 0, "sold": 0.0, "sell_total": 0})
            if x.kind == "buy":
                a["bought"] += x.qty; a["buy_total"] += x.price
            else:
                a["sold"] += x.qty; a["sell_total"] += x.price
        out = []
        for a in agg.values():
            a["avg_buy"] = a["buy_total"] / a["bought"] if a["bought"] else None
            a["avg_sell"] = a["sell_total"] / a["sold"] if a["sold"] else None
            a["margin_per_unit"] = (a["avg_sell"] - a["avg_buy"]) if (a["avg_buy"] is not None and a["avg_sell"] is not None) else None
            a["profit"] = a["sell_total"] - a["buy_total"]
            out.append(a)
        out.sort(key=lambda a: -abs(a["profit"]))
        return out
