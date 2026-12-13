"""Wurm calendar maths, harvest windows and seasons - computed locally, no network.

Calendar (Wurmpedia "Harvest calendar" https://www.wurmpedia.com/index.php/Harvest_calendar and "Wurm Universe"
https://www.wurmpedia.com/index.php/Wurm_Universe): a Wurm year = 12 starfalls x 4 weeks x 7 days = 336 Wurm days = 42 real
days; Wurm time runs 8x real time (a Wurm day = 3 real hours).

Harvest table: Wurmpedia "Harvest calendar" and "Wurm Universe" (starfall + week per crop).  Each window starts on day 1 of
the listed (starfall, week) and is drawn 28 Wurm days (84 real hours) long, following WurmNode's "Upcoming harvests"
(https://www.wurmnode.com/tool/harvests; checked 2026-12-04 against WurmNode's own timestamps, all 20 rows, within a
minute - see tests/test_440_info.py).  Wurmpedia: "The actual season for harvest can be -/+ 2 weeks", so every date shown
is APPROXIMATE.

Season starts, Wurmpedia "Wurm Universe": Spring begins in week 3 of the Diamonds starfall (Wurm day 14), Summer in week 1
of Leaf (day 84), Autumn in week 4 of Raven (day 245), Winter in week 2 of Silence (day 315).  (Until 2026-12-10 Summer was
at day 59.5, taken from WurmNode; that contradicted Wurmpedia and is corrected.)
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

SPEED = 8.0                                   # Wurm seconds per real second
DAY = 86400                                   # Wurm seconds per Wurm day
WEEK_DAYS = 7
STARFALL_DAYS = 28
YEAR_DAYS = 336
YEAR = YEAR_DAYS * DAY
HARVEST_DAYS = 28
CREDIT = ("Crop weeks: Wurmpedia Harvest calendar. The 28-Wurm-day display window follows WurmNode as a planning estimate; "
          "Wurmpedia says actual harvest timing may vary by about 2 Wurm weeks. Confirm readiness in game")

STARFALLS = ["Diamonds", "Saw", "Digging", "Leaf", "Bear", "Snake", "White Shark", "Fire", "Raven", "Dancer", "Omen",
             "Silence"]
_STARFALL_KEYS = ["diamond", "saw", "digging", "leaf", "bear", "snake", "shark", "fire", "raven", "dancer", "omen",
                  "silence"]
DAYS = ["Ant", "Luck", "Wurm", "Wrath", "Tears", "Sleep", "Awakening"]
_DAY_KEYS = ["ant", "luck", "wurm", "wrath", "tears", "sleep", "awakening"]

# (name, starfall index, week index 0..3, group)
HARVESTS: List[Tuple[str, int, int, str]] = [
    ("Pinenuts", 0, 0, "Nuts"), ("Oleander", 3, 1, "Flowers"), ("Camellia", 3, 3, "Flowers"),
    ("Lavender", 4, 1, "Flowers"), ("Rose", 4, 2, "Flowers"), ("Maple sap", 4, 3, "Special"),
    ("Acorns", 5, 1, "Nuts"), ("Cherries", 6, 0, "Fruit"), ("Olives", 7, 0, "Fruit"), ("Blueberries", 7, 1, "Berries"),
    ("Hops", 7, 2, "Other"), ("Oranges", 7, 3, "Fruit"), ("Grapes", 8, 0, "Berries"), ("Lemons", 8, 1, "Fruit"),
    ("Apples", 8, 2, "Fruit"), ("Chestnuts", 8, 3, "Nuts"), ("Raspberries", 9, 0, "Berries"),
    ("Walnuts", 9, 1, "Nuts"), ("Hazelnuts", 9, 2, "Nuts"), ("Lingonberries", 9, 3, "Berries"),
]
# (name, start in Wurm days from new year) - sorted by start within the year (Winter wraps from the previous year)
SEASONS: List[Tuple[str, float]] = [("Spring", 14.0), ("Summer", 84.0), ("Fall", 245.0), ("Winter", 315.0)]

TIME_RE = re.compile(r"It is (\d{1,2}):(\d\d):(\d\d) on (.+?) in week (\d) of (.+?) in the year of (\d+)\.")


@dataclass(frozen=True)
class WurmDate:
    year: int
    starfall: int          # 0..11
    week: int              # 0..3
    day: int               # 0..6
    seconds: int           # seconds into the Wurm day

    @property
    def absolute(self) -> float:
        """Wurm seconds since the start of year 0 (only differences matter)."""
        return self.year * YEAR + ((self.starfall * STARFALL_DAYS + self.week * WEEK_DAYS + self.day) * DAY) + self.seconds

    def text(self) -> str:
        h, r = divmod(self.seconds, 3600)
        return "%02d:%02d, day of %s, week %d of the starfall of %s, year %d" % (
            h, r // 60, DAYS[self.day], self.week + 1, STARFALLS[self.starfall], self.year)


def from_absolute(a: float) -> WurmDate:
    a = int(a)
    y, r = divmod(a, YEAR)
    d, s = divmod(r, DAY)
    sf, d = divmod(d, STARFALL_DAYS)
    w, d = divmod(d, WEEK_DAYS)
    return WurmDate(y, sf, w, d, s)


def _lookup(phrase: str, keys: List[str]) -> Optional[int]:
    p = phrase.lower()
    for i, k in enumerate(keys):
        if re.search(r"\b%s" % k, p):
            return i
    return None


def parse_time_text(text: str) -> Optional[WurmDate]:
    """'It is 10:55:40 on day of Tears in week 3 of the starfall of Silence in the year of 1148.'  Handles every
    phrasing seen in the owner's logs: 'starfall of (the) X', "Bear's starfall", 'White Shark starfall', 'Luck day',
    'day of the Ant' ..."""
    m = TIME_RE.search(text or "")
    if not m:
        return None
    h, mi, s, dayp, wk, sfp, yr = m.groups()
    sfp = re.sub(r"\bstarfall\b", " ", sfp)
    day = _lookup(dayp, _DAY_KEYS)
    sf = _lookup(sfp, _STARFALL_KEYS)
    week = int(wk) - 1
    if day is None or sf is None or not (0 <= week <= 3):
        return None
    return WurmDate(int(yr), sf, week, day, int(h) * 3600 + int(mi) * 60 + int(s))


@dataclass
class Anchor:
    """A Wurm date seen at a real (epoch) time.  source: 'official' | 'log' | 'wurmnode'."""
    wurm: float            # absolute Wurm seconds
    real: float            # epoch seconds
    source: str = ""

    def wurm_at(self, real: float) -> float:
        return self.wurm + (real - self.real) * SPEED

    def real_at(self, wurm: float) -> float:
        return self.real + (wurm - self.wurm) / SPEED

    def to_dict(self) -> dict:
        return {"wurm": self.wurm, "real": self.real, "source": self.source}

    @staticmethod
    def from_dict(d) -> Optional["Anchor"]:
        try:
            return Anchor(float(d["wurm"]), float(d["real"]), str(d.get("source") or ""))
        except (KeyError, TypeError, ValueError):
            return None


@dataclass
class Window:
    name: str
    group: str
    start: float           # epoch
    end: float             # epoch
    starfall: int
    week: int

    def state(self, now: float) -> str:
        return "now" if self.start <= now < self.end else ("soon" if now < self.start else "past")


def season_at(anchor: Anchor, now: Optional[float] = None) -> Tuple[str, str, float]:
    """-> (current season, next season, epoch when the next one starts)."""
    now = time.time() if now is None else now
    w = anchor.wurm_at(now)
    day_in_year = (w % YEAR) / DAY
    year_start = w - (w % YEAR)
    cur = "Winter"
    for name, start in SEASONS:
        if day_in_year >= start:
            cur = name
    idx = [n for n, _ in SEASONS].index(cur)
    nxt_name, nxt_day = SEASONS[(idx + 1) % len(SEASONS)]
    nxt_w = year_start + nxt_day * DAY
    if nxt_w <= w:
        nxt_w += YEAR
    return cur, nxt_name, anchor.real_at(nxt_w)


def harvest_windows(anchor: Anchor, now: Optional[float] = None, horizon_days: float = 14.0) -> List[Window]:
    """Harvests in season now plus those starting within ``horizon_days`` REAL days, sorted by start."""
    now = time.time() if now is None else now
    w = anchor.wurm_at(now)
    year_start = w - (w % YEAR)
    out: List[Window] = []
    for name, sf, wk, group in HARVESTS:
        off = (sf * STARFALL_DAYS + wk * WEEK_DAYS) * DAY
        for ys in (year_start - YEAR, year_start, year_start + YEAR):
            s = anchor.real_at(ys + off)
            e = anchor.real_at(ys + off + HARVEST_DAYS * DAY)
            if e <= now or s > now + horizon_days * 86400:
                continue
            out.append(Window(name, group, s, e, sf, wk))
    out.sort(key=lambda x: (x.start, x.name))
    return out


def all_windows(anchor: Anchor, year: int) -> List[Window]:
    """Every harvest window of Wurm ``year`` (tests / the 'whole year' view)."""
    ys = year * YEAR
    return [Window(n, g, anchor.real_at(ys + (sf * STARFALL_DAYS + wk * WEEK_DAYS) * DAY),
                   anchor.real_at(ys + (sf * STARFALL_DAYS + wk * WEEK_DAYS + HARVEST_DAYS) * DAY), sf, wk)
            for n, sf, wk, g in HARVESTS]


def format_until_short(ts: float, now: float) -> str:
    """Compact remaining time: '2d', '1d 4h', '3h', '40m', or 'now'."""
    d = int(ts - now)
    if d <= 0:
        return "now"
    days, r = divmod(d, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    if days:
        return "%dd %dh" % (days, h) if h else "%dd" % days
    if h:
        return "%dh %dm" % (h, m) if m else "%dh" % h
    return "%dm" % max(m, 1)


def next_upcoming(windows: List[Window], now: float) -> Optional[Window]:
    soon = [w for w in windows if w.state(now) == "soon"]
    return min(soon, key=lambda w: w.start) if soon else None


def nothing_ripe_message(windows: List[Window], now: float, has_clock: bool) -> Optional[str]:
    """None when something is in season (caller renders the list). Otherwise a one-line empty state."""
    if not has_clock:
        return "Need a Wurm-time reading first."
    if any(w.state(now) == "now" for w in windows):
        return None
    nxt = next_upcoming(windows, now)
    if nxt is None:
        return "Nothing ripe right now."
    return "Nothing ripe right now - next: %s in %s" % (nxt.name, format_until_short(nxt.start, now))
