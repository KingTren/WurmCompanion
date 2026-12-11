"""Passive currency readout (0.4.5).

The player types ``/balances`` in Wurm (Wurm Companion never types it).  The game writes three lines to the
``_Event`` log, which we parse from the existing log tailer::

    Bank balance: 55s, 21i
    Marks: 36500
    Rift Points: 258

Coin amounts are any comma-separated mix of ``Ng``, ``Ns``, ``Nc``, ``Ni`` (1g = 100s, 1s = 100c, 1c = 100i).
Word-form bank updates already in the same log (``New balance: ...``, ``Your available money in the bank is
now ...``, ``You have no money in the bank.``) refresh the bank figure only.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Iterable, List, Optional

IRON = 1
COPPER = 100
SILVER = 10_000
GOLD = 1_000_000
COMPACT_UNIT = {"g": GOLD, "s": SILVER, "c": COPPER, "i": IRON}
WORD_UNIT = {"gold": GOLD, "silver": SILVER, "copper": COPPER, "iron": IRON}

# Compact body after "Bank balance: "  e.g. "55s, 21i" / "8s, 22c, 55i" / "1g, 2s"
COMPACT_BODY = re.compile(r"^\s*((?:\d+[gsci](?:,\s*)?)+)\s*$", re.I)
COMPACT_TOKEN = re.compile(r"(\d+)([gsci])", re.I)
WORD_TOKEN = re.compile(r"(\d+)\s+(gold|silver|copper|iron)", re.I)

BANK_COMPACT = re.compile(r"^Bank balance:\s*(.+?)\s*$", re.I)
MARKS_RE = re.compile(r"^Marks:\s*(\d+)\s*$", re.I)
RIFT_RE = re.compile(r"^Rift Points:\s*(\d+)\s*$", re.I)
BANK_EMPTY = re.compile(r"^You have no money in the bank\.\s*$", re.I)
BANK_NOW = re.compile(r"^New balance:\s*(.+?)\.?\s*$", re.I)
BANK_AVAIL = re.compile(r"^Your available money in the bank is now\s+(.+?)\.?\s*$", re.I)

HINT = "Type /balances in Wurm to update"


def parse_compact_coins(text: str) -> Optional[int]:
    """'55s, 21i' / '8s, 22c, 55i' / '1g, 2s, 3c, 4i' -> total iron, or None if not a coin string."""
    m = COMPACT_BODY.match((text or "").strip())
    if not m:
        return None
    body = m.group(1)
    tokens = COMPACT_TOKEN.findall(body)
    if not tokens:
        return None
    # reject leftover junk (e.g. a chat sentence that happens to contain "12s")
    rebuilt = ", ".join("%s%s" % (n, u.lower()) for n, u in tokens)
    compact = re.sub(r"\s+", "", body).lower().strip(",")
    if re.sub(r"\s+", "", rebuilt).lower() != compact:
        return None
    return sum(int(n) * COMPACT_UNIT[u.lower()] for n, u in tokens)


def parse_word_coins(text: str) -> Optional[int]:
    """'8 silver and 98 copper' / '13 silver, 24 copper and 73 iron.' -> total iron."""
    raw = (text or "").strip().rstrip(".")
    tokens = WORD_TOKEN.findall(raw)
    if not tokens:
        return None
    # the remainder after stripping tokens should be just commas / 'and' / spaces
    leftover = WORD_TOKEN.sub(" ", raw)
    leftover = re.sub(r"(?:,|\band\b|\s)+", "", leftover, flags=re.I)
    if leftover:
        return None
    return sum(int(n) * WORD_UNIT[u.lower()] for n, u in tokens)


def format_coins(irons: int) -> str:
    """Compact display matching the game (zero denominations omitted; 0 -> '0i')."""
    n = int(irons)
    if n < 0:
        n = 0
    g, n = divmod(n, GOLD)
    s, n = divmod(n, SILVER)
    c, i = divmod(n, COPPER)
    parts = []
    if g:
        parts.append("%dg" % g)
    if s:
        parts.append("%ds" % s)
    if c:
        parts.append("%dc" % c)
    if i or not parts:
        parts.append("%di" % i)
    return ", ".join(parts)


def format_marks(n: int) -> str:
    return format(int(n), ",")


@dataclass
class Currency:
    irons: Optional[int] = None
    marks: Optional[int] = None
    rift: Optional[int] = None
    bank_at: float = 0.0
    marks_at: float = 0.0
    rift_at: float = 0.0
    source: str = "event_log"

    def as_of(self) -> float:
        return max(self.bank_at or 0.0, self.marks_at or 0.0, self.rift_at or 0.0)

    def to_dict(self) -> dict:
        return {"irons": self.irons, "marks": self.marks, "rift": self.rift,
                "bank_at": self.bank_at, "marks_at": self.marks_at, "rift_at": self.rift_at,
                "source": self.source}

    @staticmethod
    def from_dict(d: dict) -> Optional["Currency"]:
        if not isinstance(d, dict):
            return None
        if d.get("irons") is None and d.get("marks") is None and d.get("rift") is None:
            return None
        def num(k):
            v = d.get(k)
            return None if v is None or v == "" else int(v)
        def ts(k):
            try:
                return float(d.get(k) or 0)
            except (TypeError, ValueError):
                return 0.0
        return Currency(irons=num("irons"), marks=num("marks"), rift=num("rift"),
                        bank_at=ts("bank_at"), marks_at=ts("marks_at"), rift_at=ts("rift_at"),
                        source=str(d.get("source") or "event_log"))


def parse_line_text(text: str) -> Optional[tuple]:
    """Classify one log *body* (no timestamp).  Returns ('bank', irons), ('marks', n), ('rift', n), or None."""
    t = (text or "").strip()
    m = BANK_COMPACT.match(t)
    if m:
        irons = parse_compact_coins(m.group(1))
        return ("bank", irons) if irons is not None else None
    m = MARKS_RE.match(t)
    if m:
        return ("marks", int(m.group(1)))
    m = RIFT_RE.match(t)
    if m:
        return ("rift", int(m.group(1)))
    if BANK_EMPTY.match(t):
        return ("bank", 0)
    m = BANK_NOW.match(t) or BANK_AVAIL.match(t)
    if m:
        irons = parse_word_coins(m.group(1))
        return ("bank", irons) if irons is not None else None
    return None


def apply_update(cur: Optional[Currency], kind: str, value: int, when: float) -> Currency:
    c = cur or Currency()
    if kind == "bank":
        c.irons, c.bank_at = int(value), when
    elif kind == "marks":
        c.marks, c.marks_at = int(value), when
    elif kind == "rift":
        c.rift, c.rift_at = int(value), when
    return c


def format_as_of(ts: float, now: Optional[float] = None) -> str:
    """'as of 16:33' when it is the same local calendar day, otherwise 'as of 2026-12-02 16:33'."""
    import time as _time
    if not ts:
        return ""
    now = _time.time() if now is None else now
    local = _time.localtime(ts)
    today = _time.localtime(now)
    hm = _time.strftime("%H:%M", local)
    if local[:3] == today[:3]:
        return "as of %s" % hm
    return "as of %s" % _time.strftime("%Y-%m-%d %H:%M", local)


def scan_log_dir(log_dir: str) -> Optional[Currency]:
    """Walk ``_Event*.txt`` (oldest to newest) and fold every recognised currency line.  Chat logs are ignored."""
    from ..events import LINE_RE
    if not log_dir or not os.path.isdir(log_dir):
        return None
    files: List[str] = []
    for name in os.listdir(log_dir):
        if re.match(r"^_Event\..+\.txt$", name, re.I):
            files.append(os.path.join(log_dir, name))
    files.sort()
    cur: Optional[Currency] = None
    from datetime import date, datetime, timedelta
    for path in files:
        current_day = None
        last_hms = None
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except OSError:
            continue
        for raw in lines:
            m = re.match(r"^Logging started (\d{4}-\d{2}-\d{2})", raw)
            if m:
                try:
                    current_day = date.fromisoformat(m.group(1))
                except ValueError:
                    current_day = None
                last_hms = None
                continue
            lm = LINE_RE.match(raw.rstrip("\r\n"))
            if not lm:
                continue
            hms = (int(lm.group(1)), int(lm.group(2)), int(lm.group(3)))
            if current_day is not None and last_hms is not None and hms < last_hms:
                current_day = current_day + timedelta(days=1)
            last_hms = hms
            got = parse_line_text(lm.group(4))
            if not got or current_day is None:
                continue
            try:
                when = datetime(current_day.year, current_day.month, current_day.day, hms[0], hms[1], hms[2]).timestamp()
            except ValueError:
                continue
            cur = apply_update(cur, got[0], got[1], when)
    return cur
