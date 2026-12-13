"""Journal (1.1): read-only logbooks built from YOUR own Wurm log files.

Deliveries and mail, affinity food, inspiration and rarity, an animal notebook, a bank ledger, friends online and deed disband
warnings.  Every tracker only reads lines the game already wrote to the player's own
logs (_Event, _Friends); (the trade-chat prices and item quality trackers are kept below but no longer run or shown) nothing here sends input to the game or shows anything the game hides.  Wording marked V was
checked against real logs; W is Wurmpedia wording.  User notes (delivery 'arrived' ticks, friend alerts) are kept in
the app's tools folder (journal.json); everything else is rebuilt from the log files on start.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from typing import Callable, Deque, Dict, Iterable, List, Optional, Tuple

from .events import LINE_RE, parse_need
from .info.currency import parse_line_text, parse_word_coins
from .tools.store import JsonFile


def _R(p):
    return re.compile(p, re.I)


def _id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8", "replace")).hexdigest()[:12]


def iter_dated(path: str) -> Iterable[Tuple[float, str]]:
    """(epoch, line body) for every timestamped line of one log file; 'Logging started YYYY-MM-DD' gives the date (V)."""
    day = None
    last = None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return
    for raw in lines:
        m = re.match(r"^Logging started (\d{4}-\d{2}-\d{2})", raw)
        if m:
            try:
                day = date.fromisoformat(m.group(1))
            except ValueError:
                day = None
            last = None
            continue
        lm = LINE_RE.match(raw)
        if not lm or day is None:
            continue
        hms = (int(lm.group(1)), int(lm.group(2)), int(lm.group(3)))
        if last is not None and hms < last:
            day = day + timedelta(days=1)
        last = hms
        try:
            ts = datetime(day.year, day.month, day.day, *hms).timestamp()
        except ValueError:
            continue
        yield ts, lm.group(4)


def stamp_live(hms, now: float) -> float:
    """A live line's own [hh:mm:ss] on today's date (same value the file scan gives)."""
    if not hms:
        return now
    lt = time.localtime(now)
    ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hms[0], hms[1], hms[2], 0, 0, -1))
    if ts > now + 120:
        ts -= 86400
    return float(ts)


# ================================================================== 1. deliveries and mail
W_NOTICE = _R(r"^You sense a wagoner whispering your name and saying you have (a|\d+) deliver(?:y|ies) waiting to be accepted\.$")  # V
ACC_FROM = _R(r"^Delivery accepted from (.+?)\.$")                      # V
ACC_BY = _R(r"^Delivery accepted by (.+?)\.$")                          # V
SETUP = _R(r"^You have set up a delivery to (.+?) for (.+?)\.$")        # V
CANCEL = _R(r"^Set up Delivery Cancelled!$")                            # V
SEAL = _R(r"It has a security seal, applied by (.+?), and was sent from (.+?) to (.+?)\.")   # V (examine of a sealed crate)
MAIL_WAIT = _R(r"^You sense imps whispering your name and saying you have (\d+) mail waiting to be picked up\.$")  # V
MAIL_NONE = _R(r"^You have no mail\.$")                                 # V
MAIL_SENT = _R(r"^The items silently disappear from the spirit \w+\. You expect them to reach (.+?) in less than (.+?)\.$")  # V
MAIL_GOT = _R(r"^The items are now available in the spirit \w+\.$")     # V
BANK_HAVE = _R(r"^You now have (.+?) in the bank\.$")                   # V


def bank_reading(text: str) -> Optional[int]:
    """Bank balance in iron from any balance line, else None."""
    m = BANK_HAVE.match(text)
    if m:
        return parse_word_coins(m.group(1))
    got = parse_line_text(text)
    if got and got[0] == "bank":
        return got[1]
    return None


class Deliveries:
    def __init__(self):
        self.entries: List[dict] = []          # newest last
        self.notices: List[Tuple[float, int]] = []
        self.mail_waiting = (0.0, 0)          # (ts, count) from the last mail line
        self._bank: Tuple[float, Optional[int]] = (0.0, None)

    def _add(self, ts, kind, who, status, extra=None):
        e = {"id": _id(ts, kind, who), "ts": ts, "kind": kind, "who": who, "status": status, "bank": None, "crate_seen": 0.0}
        e.update(extra or {})
        self.entries.append(e)
        return e

    def line(self, ts: float, text: str):
        b = bank_reading(text)
        if b is not None:
            self._bank = (ts, b)
            last = next((e for e in reversed(self.entries) if e["kind"] == "in"), None)
            if last and last["bank"] is None and 0 <= ts - last["ts"] <= 3:
                last["bank"] = b
            return
        m = W_NOTICE.match(text)
        if m:
            self.notices.append((ts, 1 if m.group(1).lower() == "a" else int(m.group(1))))
            return
        m = ACC_FROM.match(text)
        if m:
            e = self._add(ts, "in", m.group(1), "accepted - on the way")
            if self._bank[1] is not None and 0 <= ts - self._bank[0] <= 3:
                e["bank"] = self._bank[1]
            return
        m = ACC_BY.match(text)
        if m:
            self._add(ts, "out", m.group(1), "accepted by them")
            return
        m = SETUP.match(text)
        if m:
            self._add(ts, "out", m.group(1), "set up, waiting for them", {"cost": m.group(2)})
            return
        if CANCEL.match(text):
            last = next((e for e in reversed(self.entries) if e["kind"] == "out"), None)
            if last:
                last["status"] = "cancelled"
            return
        m = SEAL.search(text)
        if m:
            sender = m.group(2).strip().lower()
            for e in reversed(self.entries):
                if e["kind"] == "in" and e["who"].lower() == sender and not e["crate_seen"] and e["ts"] <= ts:
                    e["crate_seen"] = ts
                    e["status"] = "crate seen"
                    break
            return
        m = MAIL_WAIT.match(text)
        if m:
            self.mail_waiting = (ts, int(m.group(1)))
            return
        if MAIL_NONE.match(text) or MAIL_GOT.match(text):
            self.mail_waiting = (ts, 0)
            if MAIL_GOT.match(text):
                self._add(ts, "mail_in", "", "picked up")
            return
        m = MAIL_SENT.match(text)
        if m:
            self._add(ts, "mail_out", m.group(1), "sent (due in under %s)" % m.group(2))

    def waiting_to_accept(self) -> int:
        """Deliveries announced after the last one you accepted (0 when none)."""
        last_acc = max((e["ts"] for e in self.entries if e["kind"] == "in"), default=0.0)
        later = [n for t, n in self.notices if t > last_acc]
        return later[-1] if later else 0


# ================================================================== 3. trade-chat prices
CHAT_LINE = re.compile(r"^<([^>]+)>\s?(.*)$")
_UNIT = {"g": 1000000, "gold": 1000000, "s": 10000, "silver": 10000, "c": 100, "copper": 100, "i": 1, "iron": 1}
PRICE_RX = re.compile(
    r"(?<![\w.:])(\d+(?:[.,]\d+)?)(?:\s*-\s*(\d+(?:[.,]\d+)?))?\s*(gold|silver|copper|iron|g|s|c|i)(?![a-z])"
    r"(?:\s*(?:/|per)\s*(k|kg|each|ea|piece|pc|set|unit|stack|\d+\s*kg)\b|\s+(each|ea)\b)?", re.I)
QL_RX = re.compile(r"QL:\s*(\d+(?:\.\d+)?)|(?<![\w.])(\d{1,3}(?:\.\d+)?)\s*ql\b|\bql\s*(\d{1,3}(?:\.\d+)?)", re.I)
INTENT_RX = re.compile(r"\b(wts|wtb|wtt|pc|price ?check|selling|buying|lf)\b", re.I)
_SEG = re.compile(r"[,;|]|\]\s*\[|\s+-\s+|\s+&\s+")


def parse_prices(text: str) -> List[Tuple[int, int, str, str]]:
    """Every price in a chat message: [(start, iron, per, raw)].  '1s 50c' is one price; '30-35s' gives the low end;
    'per' is the unit ('kg', 'each', 'set' ...) or ''.  Tolerant: '1.5s', '3c/kg', '1s/k', '2 silver', '45c each'."""
    out = []
    for m in PRICE_RX.finditer(text):
        v = float(m.group(1).replace(",", ".")) * _UNIT[m.group(3).lower()]
        per = (m.group(4) or m.group(5) or "").lower().replace(" ", "")
        per = {"k": "1k", "ea": "each", "pc": "each", "piece": "each"}.get(per, per)
        if out and not out[-1][2]:
            gap = text[out[-1][0] + len(out[-1][3]):m.start()]
            if re.fullmatch(r"\s*(?:and\s*)?", gap) and len(gap) <= 5:
                s, iv, _, raw = out.pop()
                out.append((s, iv + int(round(v)), per, text[s:m.end()]))
                continue
        out.append((m.start(), int(round(v)), per, m.group(0)))
    return out


def intent_of(text: str) -> str:
    m = INTENT_RX.search(text)
    if not m:
        return ""
    w = m.group(1).lower()
    return {"selling": "WTS", "buying": "WTB", "price check": "PC", "pricecheck": "PC", "lf": "WTB"}.get(w, w.upper())


def price_for(text: str, term: str):
    """(iron, per, raw, ql) for the price that belongs to the search term in a message.  The price in the same segment
    after the term wins, then any price in that segment, then the only price of a one-price message (approximate)."""
    low = text.lower()
    i = low.find(term.lower())
    if i < 0:
        return (None, "", "", None)
    bounds = [0] + [m.end() for m in _SEG.finditer(text)] + [len(text) + 1]
    seg_s = max(b for b in bounds if b <= i)
    seg_e = min(b for b in bounds if b > i)
    prices = parse_prices(text)
    seg = [p for p in prices if seg_s <= p[0] < seg_e]
    pick = next((p for p in seg if p[0] >= i), None) or (seg[0] if seg else None) or (prices[0] if len(prices) == 1 else None)
    q = QL_RX.search(text[seg_s:seg_e])
    ql = float(next(g for g in q.groups() if g)) if q else None
    if not pick:
        return (None, "", "", ql)
    return (pick[1], pick[2], pick[3], ql)


class Prices:
    MAX = 60000

    def __init__(self):
        self.msgs: Deque[Tuple[float, str, str]] = collections.deque(maxlen=self.MAX)   # (ts, sender, message)
        self._last: Dict[Tuple[str, str], float] = {}

    def line(self, ts: float, text: str):
        m = CHAT_LINE.match(text)
        if not m:
            return
        sender, msg = m.group(1).strip(), m.group(2).strip()
        key = (sender.lower(), msg.lower())
        if ts - self._last.get(key, -1e18) < 6 * 3600:          # repeated adverts count once per 6 h
            return
        self._last[key] = ts
        self.msgs.append((ts, sender, msg))

    def search(self, term: str, limit: int = 500) -> List[dict]:
        term = term.strip()
        if len(term) < 2:
            return []
        out = []
        for ts, sender, msg in reversed(self.msgs):
            if term.lower() not in msg.lower():
                continue
            iron, per, raw, ql = price_for(msg, term)
            qt = quote_for(msg, term)
            out.append({"ts": ts, "sender": sender, "intent": intent_of(msg), "price": iron, "per": per, "raw": raw, "ql": ql,
                        "text": msg, "unit": qt["unit"], "norm": qt["norm"], "how": qt["how"], "listed": qt["price"]})
            if len(out) >= limit:
                break
        return out


# ------------------------------------------------------------------ price quotes (normalised units, 1.1.1)
# Bulk goods in Trade chat are priced per 1k (weight): '3s/1k', '4s/k', '3s each k', '3,5/k'.  '6k mortar 18s' is a lot
# price for 6k; a linked bulk stack '[... WT:9616.7 ] 38s' is a lot price for its weight; '13 sleep powders for 9s' is a lot
# of pieces.  Quotes turn these into a price per 1k, per kg or per piece so offers can be compared.
BARE_UNIT_RX = re.compile(r"(?<![\w.:,])(\d+(?:[.,]\d+)?)\s*(?:/|per\s*|each\s+)\s*(1k|k|kg|100)\b", re.I)
LOT_K_RX = re.compile(r"(?<![\w.:,/])(\d+(?:[.,]\d+)?)\s*k\b(?!\s*(?:left|available|avail))", re.I)
LINK_WT_RX = re.compile(r"\bWT:\s*(\d+(?:\.\d+)?)")
COUNT_X_RX = re.compile(r"(?<![\w.])(\d+)\s*x\b(?!\s*\d)|\bx\s*(\d+)\b(?![.,]\d)", re.I)
COUNT_FOR_RX = re.compile(r"(?<![\w.])(\d+)\s+(?:[a-z]+\s+){0,2}?[a-z]+s?\s+(?:for|all)\b", re.I)
COUNT_WORD_RX = re.compile(r"(?<![\w.])(\d+)\s+(?:[a-z]+\s+)?([a-z]+)", re.I)
OTHER_ITEM_RX = re.compile(r"\[|\b(?:wts|wtb|pc)\b|\b(?:pizza|rift|points?|crates?|concrete|dirt|clay|sand|tar|lead|"
                          r"tools?|animals?|colts?|horses?|shards?|lumps?|bricks?|mortar|planks?|nails?)\b", re.I)
UNIT_LABEL = {"1k": "per 1k", "kg": "per kg", "piece": "each", "100": "per 100", "": "as listed"}


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _all_prices(text: str) -> List[Tuple[int, int, str, str, int]]:
    """parse_prices plus bare silver amounts before a unit ('3.5/k', '3,5 per 1k'): [(start, iron, unit, raw, end)]."""
    out = [(s, iv, per, raw, s + len(raw)) for s, iv, per, raw in parse_prices(text)]
    for m in BARE_UNIT_RX.finditer(text):
        if any(s <= m.start() < e or m.start() <= s < m.end() for s, _, _, _, e in out):
            continue
        u = m.group(2).lower()
        out.append((m.start(), int(round(_num(m.group(1)) * 10000)), "kg" if u == "kg" else ("100" if u == "100" else "1k"), m.group(0),
                    m.end()))
    out.sort()
    return out


def _unit_of(per: str, text: str, end: int) -> str:
    if per in ("each", "ea") and re.match(r"\s*k\b", text[end:end + 12].lower()):
        return "1k"
    if per in ("k", "1k"):
        return "1k"
    if per == "kg":
        return "kg"
    if per in ("each", "ea", "piece", "pc"):
        return "piece"
    if per == "100":
        return "100"
    tail = text[end:end + 12].lower()
    if re.match(r"\s*(?:each|ea)\s+k\b", tail) or re.match(r"\s*(?:/|per)\s*(?:1k|k)\b", tail):
        return "1k"
    if re.match(r"\s*(?:/|per)\s*kg\b", tail):
        return "kg"
    if re.match(r"\s*(?:/|per)?\s*(?:each|ea|piece)\b", tail):
        return "piece"
    if re.match(r"\s*(?:/|per)\s*100\b", tail):
        return "100"
    return ""


def quote_for(text: str, term: str) -> dict:
    """Price quote for ``term`` in a Trade message: {'price': iron as listed, 'unit': '1k'|'kg'|'piece'|'100'|'',
    'norm': iron per unit (None when no price), 'raw': text matched, 'ql': ql or None, 'how': short note}."""
    low, tl = text.lower(), term.lower().strip()
    i = low.find(tl)
    if i < 0 or not tl:
        return {"price": None, "unit": "", "norm": None, "raw": "", "ql": None, "how": ""}
    bounds = [0] + [m.end() for m in _SEG.finditer(text)] + [len(text) + 1]
    seg_s = max(b for b in bounds if b <= i)
    seg_e = min(b for b in bounds if b > i)
    prices = _all_prices(text)
    seg = [p for p in prices if seg_s <= p[0] < seg_e]
    pick = next((p for p in seg if p[0] >= i), None) or (seg[0] if seg else None)
    if pick is None and len(prices) == 1 and prices[0][0] >= seg_s:
        pick = prices[0]          # 'WTS Mortar 1k - 3,5s': the only price, just after the term's segment
    if pick is None and prices:
        # a price later in the message, only across commas / ' - ' and only if no other item is named in between
        after = [p for p in prices if p[0] >= seg_e]
        if after:
            gap = text[seg_e:after[0][0]]
            if not OTHER_ITEM_RX.search(gap):
                pick = after[0]
    # (when the term's segment has no price, the nearest price after the term is used - check the full message)
    q = QL_RX.search(text[seg_s:seg_e])
    ql = float(next(g for g in q.groups() if g)) if q else None
    if pick is None or pick[1] <= 0:
        return {"price": None, "unit": "", "norm": None, "raw": "", "ql": ql, "how": ""}
    start, iron, per, raw, end = pick
    unit = _unit_of(per, text, end)
    res = {"price": iron, "unit": unit, "norm": iron, "raw": raw, "ql": ql, "how": ""}
    if unit:
        return res
    # lot prices: find the amount the listed price buys, in the term's segment and the price's segment
    ps = max(b for b in bounds if b <= start)
    pe = min(b for b in bounds if b > start)
    area_s, area_e = min(seg_s, ps), max(seg_e, pe)
    area = text[area_s:area_e]
    rel_price = (start - area_s, end - area_s)
    lots = []
    for m in LOT_K_RX.finditer(area):
        if rel_price[0] <= m.start() < rel_price[1]:
            continue
        k = _num(m.group(1))
        if k > 0:
            lots.append((k, "for %gk" % k))
    if not lots:
        for m in LINK_WT_RX.finditer(area):
            wt = float(m.group(1))
            if wt >= 100:
                lots.append((wt / 1000.0, "stack of %.3g" % wt))
    if lots:
        k, how = min(lots, key=lambda x: abs(x[0] - 1.0)) if len(lots) > 1 else lots[0]
        res.update(unit="1k", norm=int(round(iron / k)), how=how)
        return res
    counts = []
    for rx in (COUNT_X_RX, COUNT_FOR_RX):
        for m in rx.finditer(area):
            n = int(next(g for g in m.groups() if g))
            if 1 < n < 1000:
                counts.append(n)
    if not counts:
        words = tl.split()
        for m in COUNT_WORD_RX.finditer(area):
            n = int(m.group(1))
            tail = area[m.start():m.end()].lower()
            if 1 < n < 1000 and any(w in tail for w in words) and not re.search(r"\d\s*ql", tail):
                counts.append(n)
    if counts:
        n = counts[0]
        res.update(unit="piece", norm=int(round(iron / n)), how="for %d" % n)
        return res
    res.update(unit="piece", how="")          # a plain price on an item is taken as the price of one
    return res


def _median(vals: List[int]) -> int:
    v = sorted(vals)
    n = len(v)
    return v[n // 2] if n % 2 else int(round((v[n // 2 - 1] + v[n // 2]) / 2.0))


def price_summary(rows: List[dict], now: Optional[float] = None, days: int = 30) -> List[str]:
    """Plain lines describing the typical price: one per unit, WTS and WTB apart."""
    from .tools.market import fmt_money
    quoted = [r for r in rows if r.get("norm")]
    if not quoted:
        return ["No prices found in %d matching messages." % len(rows) if rows else "No matching Trade messages."]
    newest = now if now is not None else time.time()
    recent = [r for r in quoted if r["ts"] >= newest - days * 86400]
    window = "last %d days" % days
    if len(recent) < 3 and len(quoted) > len(recent):
        recent, window = quoted, "all dates"
    groups: Dict[str, List[dict]] = collections.defaultdict(list)
    for r in recent:
        groups[r["unit"]].append(r)
    order = sorted(groups, key=lambda u: (-len(groups[u]), u))
    lines = []
    for gi, u in enumerate(order):
        g = groups[u]
        label = UNIT_LABEL.get(u, u)
        parts = []
        for intent, name in (("WTS", "selling (WTS)"), ("WTB", "buying (WTB)")):
            vals = [r["norm"] for r in g if r["intent"] == intent]
            if vals:
                parts.append("%s %s %s, %d offer%s" % (name, fmt_money(_median(vals)), label, len(vals),
                                                      "" if len(vals) == 1 else "s"))
        vals = [r["norm"] for r in g]
        head = "Typical price: " if gi == 0 else "Also, "
        if parts:
            line = head + "; ".join(parts)
        else:
            line = head + "%s %s" % (fmt_money(_median(vals)), label)
        line += " (median of %d priced offer%s, %s; range %s-%s)" % (len(vals), "" if len(vals) == 1 else "s", window,
                                                                     fmt_money(min(vals)), fmt_money(max(vals)))
        lines.append(line)
    return lines


# ================================================================== 4. affinity food
THINK = _R(r"^You think the (.+?) might give you more of an insight about (.+?)!$")   # V
INSIGHT = _R(r"^You suddenly realise that you have more of an insight about (.+?)!$")  # V


def food_name(s: str) -> str:
    s = s.strip().lower()
    return re.sub(r"^(?:wrapped |unwrapped |portion of )+", "", s)


# Eating lines that name the food, logged just before (often at the same second as) the insight line:
#   "The wrapped full house pizza tastes royal, noble, and utterly delicious!"
#   "The wrapped dagwood tastes good."   /  "... tastes so good you almost feel like singing."
#   "You carefully unwrap the full house pizza before eating it."
TASTE = _R(r"^The (.+?) tastes?\b.*$")
UNWRAP = _R(r"^You carefully unwrap (?:the |a |an |some )?(.+?) before eating it\.$")
EAT_WINDOW = 10.0          # seconds: the taste / unwrap line is at most this long before the insight


class Affinities:
    def __init__(self):
        self.foods: Dict[Tuple[str, str], List[float]] = {}     # (food, skill) -> times seen
        self.gains: List[dict] = []
        self._last_think: Dict[str, Tuple[float, str]] = {}
        self._last_taste: Optional[Tuple[float, str]] = None
        self._last_unwrap: Optional[Tuple[float, str]] = None

    def _recent_food(self, ts) -> str:
        """Food from the latest taste line (preferred) or unwrap line within EAT_WINDOW seconds before the insight."""
        for last in (self._last_taste, self._last_unwrap):
            if last and 0 <= ts - last[0] <= EAT_WINDOW:
                return last[1]
        return ""

    def line(self, ts, text):
        m = THINK.match(text)
        if m:
            food, skill = food_name(m.group(1)), m.group(2).strip().lower()
            self.foods.setdefault((food, skill), []).append(ts)
            self._last_think[skill] = (ts, food)
            return
        m = TASTE.match(text)
        if m:
            self._last_taste = (ts, food_name(m.group(1)))
            return
        m = UNWRAP.match(text)
        if m:
            self._last_unwrap = (ts, food_name(m.group(1)))
            return
        m = INSIGHT.match(text)
        if m:
            skill = m.group(1).strip().lower()
            t = self._last_think.get(skill)
            food = t[1] if t and 0 <= ts - t[0] <= 300 else self._recent_food(ts)
            self.gains.append({"ts": ts, "skill": skill, "food": food})


# ================================================================== 5. inspiration and rarity
INSPIRE = _R(r"^You have a moment of inspiration")                      # V
RARE_RX = _R(r"This is (?:a |an )?(very rare and interesting version|supreme example|fantastic example) of the item")  # V/W
QL_EX = re.compile(r"Ql: (\d+(?:\.\d+)?), Dam: (\d+(?:\.\d+)?)")
RARITY = {"very rare and interesting version": "rare", "supreme example": "supreme", "fantastic example": "fantastic"}


def item_label(text: str) -> str:
    """A readable name for an examined item: the improve hint names it when it can, else a quoted name, else the first
    sentence."""
    need = parse_need(text)
    if need and need[0] and len(need[0]) < 40:
        return need[0]
    m = re.search(r'"([^"]{2,40})"', text)
    if m:
        return m.group(1)
    first = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0].rstrip(".")
    return first[:60]


def _activity_key(a: str) -> str:
    """'mine some stone shards' -> 'mine', 'create a smaller log from ...' -> 'create a smaller log'."""
    if not a:
        return "(unknown)"
    w = a.split()
    if w[0] == "create":
        return " ".join(w[:4])
    if w[0] in ("improve", "repair", "damage", "cut", "harvest", "chip"):
        return " ".join(w[:3])
    return w[0]


class Rarity:
    def __init__(self):
        self.moments: List[dict] = []
        self.items: List[dict] = []
        self._pending: Optional[dict] = None

    def line(self, ts, text):
        if INSPIRE.match(text):
            self._pending = {"ts": ts, "activity": ""}
            self.moments.append(self._pending)
            return
        p = self._pending
        if p is not None:
            if ts - p["ts"] > 20:
                self._pending = None
            elif text.startswith("You "):
                p["activity"] = re.sub(r"[.!]$", "", text[4:])[:50]
                self._pending = None
        m = RARE_RX.search(text)
        if m:
            q = QL_EX.search(text)
            self.items.append({"ts": ts, "rarity": RARITY[m.group(1).lower()], "item": item_label(text),
                               "ql": float(q.group(1)) if q else None})

    def by_day(self) -> List[Tuple[str, int]]:
        c = collections.Counter(time.strftime("%Y-%m-%d", time.localtime(m["ts"])) for m in self.moments)
        return sorted(c.items())

    def by_activity(self) -> List[Tuple[str, int]]:
        return collections.Counter(_activity_key(m["activity"]) for m in self.moments).most_common()

    def activities_full(self) -> List[Tuple[str, int]]:
        """Like by_activity, but with the full activity text (for readable chart labels)."""
        return collections.Counter((m["activity"] or "").strip() for m in self.moments).most_common()


# ================================================================== 6. animal notebook
TRAIT = _R(r"^(He|She|It) has a total of (\d+) trait points\.$")                          # V
PARENTS = _R(r"^(?:His|Her|Its) mother (?:is|was) (?:the )?(.+?)\.(?: (?:His|Her|Its) father (?:is|was) (?:the )?(.+?)\.)?$")  # V
COLOUR = _R(r"^(?:His|Her|Its) colou?r is (.+?)\.$")                                     # V
BRAND = _R(r"^(?:He|She|It) has been branded by and belongs to the settlement of (.+?)\.$")  # V
CARE = _R(r"^(?:He|She|It) is being taken care of by (.+?)\.$")                           # V
PREG = _R(r"^(?:You (?:(?:make an educated guess that )|(?:predict )|(?:feel confident )|(?:guess that ))?(?:(?:she|it) )?(?:(?:will|might) )?(?:give birth|deliver) in (?:about )?|(?:She|It) will deliver in about )(.+?)\.$")  # Wurmpedia estimate phrasings
NAME_HINT = _R(r"^You (?:smile at|start leading|stop leading|tend to|groom|feed|brand|pet) (?:the )?(.+?)\.$")  # V (smile)
GIVE_BIRTH = _R(r"^(.+?) gives? birth to (.+?)!$")                                         # W
_AGE = r"(?:young|adolescent|mature|aged|old|venerable|fat|starving|underweight|very|scrawny|diseased|champion|greenish|lagging|alert|slow|strong|tough|nimble|fierce|angry|hardened|raging|scared|sly|fat)"
SPECIES = ("horse", "hell horse", "bison", "cow", "bull", "calf", "foal", "sheep", "ram", "lamb", "pig", "hen", "rooster",
           "chicken", "deer", "dog", "cat", "unicorn", "camel", "donkey", "goat", "bear", "wolf")


def animal_name(s: str) -> str:
    """'venerable fat Starhoof' -> 'Starhoof'."""
    return re.sub(r"^(?:%s\s+)+" % _AGE, "", s.strip(), flags=re.I).strip()


def species_of(desc: str) -> str:
    low = desc.lower()
    for sp in sorted(SPECIES, key=len, reverse=True):
        if re.search(r"\b%ss?\b" % re.escape(sp), low):
            return sp
    return "animal"


def pregnancy_estimate(text: str) -> Optional[str]:
    """Return the game-reported pregnancy estimate without inventing a fixed birth timer."""
    m = PREG.match((text or "").strip())
    return m.group(1).strip() if m else None


class Animals:
    def __init__(self):
        self.records: List[dict] = []
        self.births: List[dict] = []
        self._buf: List[Tuple[float, str]] = []
        self._hint: Tuple[float, str] = (0.0, "")

    def line(self, ts, text):
        if self.records and ts - self.records[-1]["ts"] > 2:
            self._merge_named()             # the previous examine block has ended
        m = NAME_HINT.match(text)
        if m:
            self._hint = (ts, animal_name(m.group(1)))
        m = GIVE_BIRTH.match(text)
        if m:
            self.births.append({"ts": ts, "mother": animal_name(m.group(1)), "young": m.group(2)})
        self._buf = [(t, s) for t, s in self._buf if ts - t <= 2]
        self._buf.append((ts, text))
        m = TRAIT.match(text)
        if m:
            same = [s for t, s in self._buf if ts - t <= 1]
            rec = {"ts": ts, "traits": int(m.group(2)), "sex": {"he": "male", "she": "female"}.get(m.group(1).lower(), ""),
                   "species": "animal", "brand": "", "care": "", "colour": "", "mother": "", "father": "", "due": "",
                   "name": self._hint[1] if self._hint[1] and 0 <= ts - self._hint[0] <= 60 else "(unnamed - smile at it before examining)"}
            for s in same:
                if BRAND.match(s):
                    rec["brand"] = BRAND.match(s).group(1)
                elif CARE.match(s):
                    rec["care"] = CARE.match(s).group(1)
                elif pregnancy_estimate(s):
                    rec["due"] = pregnancy_estimate(s)
                elif rec["species"] == "animal" and not s.startswith("You "):
                    sp = species_of(s)
                    if sp != "animal":
                        rec["species"] = sp
            self.records.append(rec)
            return
        if self.records and ts - self.records[-1]["ts"] <= 2:
            r = self.records[-1]
            m = COLOUR.match(text)
            if m:
                r["colour"] = m.group(1)
            m = PARENTS.match(text)
            if m:
                r["mother"] = animal_name(m.group(1))
                r["father"] = animal_name(m.group(2) or "")
            due = pregnancy_estimate(text)
            if due:
                r["due"] = due
            if COLOUR.match(text) or PARENTS.match(text):
                self._merge_named()         # the examine block is complete: fold a named animal into its earlier row


    UNNAMED = "(unnamed"

    @staticmethod
    def _is_named(rec: dict) -> bool:
        n = (rec.get("name") or "").strip()
        return bool(n) and not n.startswith("(unnamed")

    def _merge_named(self):
        """A named animal is one row: when it is examined again, the earlier row is updated (last seen and every detail the
        new examine gives) instead of a new row being added.  Unnamed examines are kept as separate rows."""
        if len(self.records) < 2:
            return
        new = self.records[-1]
        if not self._is_named(new):
            return
        key = new["name"].strip().lower()
        for i in range(len(self.records) - 2, -1, -1):
            old = self.records[i]
            if self._is_named(old) and old["name"].strip().lower() == key:
                merged = dict(old)
                for k, v in new.items():
                    if k == "ts" or (v not in ("", None) and not (k == "species" and v == "animal")):
                        merged[k] = v
                del self.records[i]
                self.records[-1] = merged          # the updated row moves to the end (shown first, newest on top)
                return

    def collapse_named(self):
        """Merge named duplicates in the whole list (records rebuilt from the logs; safe to call again)."""
        out: List[dict] = []
        for rec in self.records:
            out.append(rec)
            if self._is_named(rec):
                key = rec["name"].strip().lower()
                for i in range(len(out) - 2, -1, -1):
                    old = out[i]
                    if self._is_named(old) and old["name"].strip().lower() == key:
                        merged = dict(old)
                        for k, v in rec.items():
                            if k == "ts" or (v not in ("", None) and not (k == "species" and v == "animal")):
                                merged[k] = v
                        del out[i]
                        out[-1] = merged
                        break
        self.records = out

# ================================================================== 7. bank ledger
CAUSES = [
    (_R(r"^Delivery accepted from (.+?)\.$"), "delivery from {1}"),
    (_R(r"^Delivery accepted by (.+?)\.$"), "delivery accepted by {1}"),
    (_R(r"^You have set up a delivery to (.+?) for (.+?)\.$"), "delivery to {1} ({2})"),
    (_R(r"^You withdraw (.+?) from the bank\.$"), "withdrew {1}"),
    (_R(r"^You deposit (.+?)\.$"), "deposit {1}"),
    (_R(r"upkeep"), "deed upkeep"),
    (_R(r"^You (?:are|were) charged (.+?)\.$"), "charged {1}"),
    (_R(r"^You (?:sell|sold) (.+?)\.$"), "sold {1}"),
    (_R(r"^You (?:buy|bought) (.+?)\.$"), "bought {1}"),
]


class Bank:
    def __init__(self):
        self.readings: List[Tuple[float, int]] = []
        self.causes: List[Tuple[float, str]] = []

    def line(self, ts, text):
        b = bank_reading(text)
        if b is not None:
            if not self.readings or self.readings[-1][1] != b or ts - self.readings[-1][0] > 60:
                self.readings.append((ts, b))
            return
        for rx, fmt in CAUSES:
            m = rx.search(text)
            if m:
                self.causes.append((ts, fmt.format(*([text] + list(m.groups())))))
                self.causes = self.causes[-5000:]
                return

    def rows(self) -> List[dict]:
        """Each balance reading, its change from the previous reading and the nearest cause line within 10 s."""
        out, prev = [], None
        for ts, b in self.readings:
            near = [c for t, c in self.causes if abs(t - ts) <= 10]
            out.append({"ts": ts, "balance": b, "change": None if prev is None else b - prev, "cause": near[-1] if near else ""})
            prev = b
        return out


# ================================================================== 8. item quality history
ITEM_EX = re.compile(r"^(?:A|An|The) .*Ql: (\d+(?:\.\d+)?), Dam: (\d+(?:\.\d+)?)")


class ItemQuality:
    def __init__(self):
        self.items: Dict[str, dict] = {}

    def line(self, ts, text):
        m = ITEM_EX.match(text)
        if not m:
            return
        first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0].rstrip(".")
        name = item_label(text)
        key = (name + "|" + first[:80]).lower()
        it = self.items.setdefault(key, {"name": name, "desc": first[:80], "readings": []})
        ql, dam = float(m.group(1)), float(m.group(2))
        if not it["readings"] or it["readings"][-1][1:] != (ql, dam):
            it["readings"].append((ts, ql, dam))


# ================================================================== 10. friends online
F_ON = _R(r"^(\S+) (?:is logged in|has logged in) on (.+?)\.$")     # V
F_OFF = _R(r"^(\S+) (?:lost link|left the world)\.?$")             # V


class Friends:
    def __init__(self):
        self.state: Dict[str, dict] = {}

    def line(self, ts, text) -> Optional[Tuple[str, str]]:
        m = F_ON.match(text)
        if m:
            name = m.group(1)
            self.state[name.lower()] = {"name": name, "online": True, "server": m.group(2), "ts": ts}
            return (name, m.group(2)) if "has logged in" in text else None
        m = F_OFF.match(text)
        if m:
            name = m.group(1)
            st = self.state.setdefault(name.lower(), {"name": name, "server": ""})
            st.update({"online": False, "ts": ts})
        return None


# ================================================================== 11. deed disband warnings
D_WARN = _R(r"^(.+?) will disband in (.+?)\.$")                                         # V
D_STOP = _R(r"^(?:You stop the disbanding of (.+?)|The disbanding of (.+?) has been stopped by .+?)\.$")  # V


class Deeds:
    def __init__(self):
        self.events: List[dict] = []

    def line(self, ts, text) -> Optional[str]:
        m = D_WARN.match(text)
        if m:
            self.events.append({"ts": ts, "deed": m.group(1), "what": "will disband in " + m.group(2)})
            return "%s will disband in %s" % (m.group(1), m.group(2))
        m = D_STOP.match(text)
        if m:
            self.events.append({"ts": ts, "deed": m.group(1) or m.group(2), "what": "disbanding stopped"})
        return None


# ================================================================== 12. area events (1.1.2)
AE_FOUND = _R(r"^The settlement of (.+?) has just been founded by (.+?)\.$")                 # V
AE_DIS_BY = _R(r"^The settlement of (.+?) has just been disbanded by (.+?)\.$")              # V
AE_DIS = _R(r"^The settlement of (.+?) has just been disbanded\.$")                          # V
AE_SLAIN = _R(r"^The (.+?) has been slain\.$")                                               # V
AE_RIFT_NEW = _R(r"^A new Rift has been reported!")                                          # V
AE_RIFT_SHUT = _R(r"^The Rift that has plagued (.+?) has been shut!")                        # V
AE_TYPES = {"founded": "Settlement founded", "disbanded": "Settlement disbanded", "slain": "Unique slain", "rift": "Rift",
            "warning": "Disband warning", "stopped": "Disbanding stopped"}


class AreaEvents:
    """Settlement foundings / disbandings, unique creatures slain and deed disband warnings from your own event log."""

    def __init__(self):
        self.events: List[dict] = []
        self.server = ""                   # the server you were on, from the login lines

    def _add(self, ts, kind, name, who=""):
        self.events.append({"ts": ts, "kind": kind, "type": AE_TYPES[kind], "name": name, "who": who,
                            "server": self.server})

    def line(self, ts, text) -> Optional[str]:
        """Returns the creature name when a unique was slain (for the optional pop-up), else None."""
        from .areafeed import server_of_line
        srv = server_of_line(text)
        if srv:
            self.server = srv
            return None
        if AE_RIFT_NEW.match(text):
            self._add(ts, "rift", "new rift reported"); return None
        m = AE_RIFT_SHUT.match(text)
        if m:
            self._add(ts, "rift", "rift shut"); return None
        m = AE_FOUND.match(text)
        if m:
            self._add(ts, "founded", m.group(1), m.group(2)); return None
        m = AE_DIS_BY.match(text)
        if m:
            self._add(ts, "disbanded", m.group(1), m.group(2)); return None
        m = AE_DIS.match(text)
        if m:
            self._add(ts, "disbanded", m.group(1)); return None
        m = D_WARN.match(text)
        if m:
            self._add(ts, "warning", m.group(1), "will disband in " + m.group(2)); return None
        m = D_STOP.match(text)
        if m:
            self._add(ts, "stopped", m.group(1) or m.group(2)); return None
        m = AE_SLAIN.match(text)
        if m:
            self._add(ts, "slain", m.group(1))
            return m.group(1)
        return None

    def counts(self) -> Dict[str, int]:
        c = collections.Counter(e["kind"] for e in self.events)
        return {k: c.get(k, 0) for k in AE_TYPES}

    def rows(self, kind: str = "", search: str = "") -> List[dict]:
        q = search.strip().lower()
        out = [e for e in self.events if (not kind or e["kind"] == kind)
               and (not q or q in e["name"].lower() or q in e["who"].lower() or q in e["type"].lower())]
        return list(reversed(out))


# ================================================================== hub
class JournalHub:
    CHANNELS = ("_Friends",)            # the Trade logs are no longer followed (the Prices page is set aside)

    def __init__(self, path: str = "", clock: Callable[[], float] = time.time,
                 notify: Optional[Callable[[str, str], None]] = None):
        self.clock = clock
        self.notify = notify
        self.file = JsonFile(path, clock, every=0.0)
        self.user = self.file.load({}) or {}
        self.user.setdefault("deliveries", {})
        self.user.setdefault("friend_alerts", True)
        self.user.setdefault("unique_alerts", False)
        self.lock = threading.RLock()
        self._recent: Deque[Tuple[str, float, str]] = collections.deque(maxlen=400)
        self.loaded = False
        from .areafeed import AreaFeed
        import os as _os
        self.area_feed = AreaFeed(_os.path.join(_os.path.dirname(_os.path.dirname(path)), "area_history.json") if path else "",
                                  notify=notify, alerts_on=lambda: bool(self.user.get("unique_alerts", False)))
        self.user.setdefault("area_all_servers", False)
        self.area_feed.recent_slain = lambda: [(e["name"], e["ts"]) for e in self.area.events if e["kind"] == "slain"]
        self._fresh()

    def _fresh(self):
        self.deliveries, self.prices, self.affinities = Deliveries(), Prices(), Affinities()
        self.rarity, self.animals, self.bank = Rarity(), Animals(), Bank()
        self.items, self.friends, self.deeds = ItemQuality(), Friends(), Deeds()
        self.area = AreaEvents()

    def _save(self):
        self.file.save(self.user)

    # ---- user data
    def delivery_mark(self, eid: str, arrived: bool):
        with self.lock:
            self.user["deliveries"].setdefault(eid, {})["arrived"] = bool(arrived)
            self._save()

    def delivery_note(self, eid: str, note: str):
        with self.lock:
            self.user["deliveries"].setdefault(eid, {})["note"] = note
            self._save()

    def delivery_user(self, eid: str) -> dict:
        return self.user["deliveries"].get(eid, {})

    def set_unique_alerts(self, on: bool):
        self.user["unique_alerts"] = bool(on)
        self._save()

    def set_area_all_servers(self, on: bool):
        self.user["area_all_servers"] = bool(on)
        self._save()

    def set_friend_alerts(self, on: bool):
        self.user["friend_alerts"] = bool(on)
        self._save()

    # ---- lines
    def line(self, ts: float, text: str, src: str = "event", live: bool = False):
        with self.lock:
            if live:
                k = (src, round(ts), text)
                if k in self._recent:
                    return
                self._recent.append(k)
            if src == "trade":
                return                  # Prices page set aside: Trade lines are not parsed or kept
            if src == "friends":
                hit = self.friends.line(ts, text)
                if live and hit and self.user.get("friend_alerts") and self.notify:
                    self.notify("Friend online", "%s logged in on %s" % hit)
                return
            for t in (self.deliveries, self.affinities, self.rarity, self.animals, self.bank):   # ItemQuality set aside
                t.line(ts, text)
            warn = self.deeds.line(ts, text)
            if live and warn and self.notify:
                self.notify("Deed warning", warn)
            slain = self.area.line(ts, text)
            if live and slain and self.user.get("unique_alerts") and self.notify:
                self.notify("Unique slain", "The %s has been slain." % slain)

    def feed(self, ev):
        src = getattr(ev, "source", "")
        kind = {"event": "event", "chan:Trade": "trade", "chan:_Friends": "friends"}.get(src)
        if not kind:
            return
        text = getattr(ev, "text", "") or ""
        if kind == "trade":
            d = getattr(ev, "data", None) or {}
            if d.get("sender") is not None:
                text = "<%s> %s" % (d.get("sender"), d.get("message", ""))
        self.line(stamp_live(getattr(ev, "hms", None), self.clock()), text, kind, live=True)

    def backfill(self, log_dir: str):
        """Rebuild every tracker from the log files (runs in a background thread); swaps in under the lock."""
        tmp = JournalHub.__new__(JournalHub)
        tmp.user, tmp.notify, tmp.lock, tmp._recent = self.user, None, threading.RLock(), collections.deque(maxlen=1)
        tmp._fresh()
        for pat, src in (("_Event.*", "event"), ("_Friends.*", "friends")):   # Trade.* logs are no longer read
            for path in sorted(glob.glob(os.path.join(log_dir, pat))):
                for ts, body in iter_dated(path):
                    tmp.line(ts, body, src)
        with self.lock:
            for a in ("deliveries", "prices", "affinities", "rarity", "animals", "bank", "items", "friends", "deeds", "area"):
                setattr(self, a, getattr(tmp, a))
            self.animals.collapse_named()   # named animals examined more than once: one row each
            self.loaded = True
