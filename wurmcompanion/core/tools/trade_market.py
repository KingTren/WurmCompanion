"""Trade Market: Trade-chat listings, going-rate stats, cost projections and watchlist alerts.

Reads the player's own `Trade.YYYY-MM.txt` chat logs (live through the log tailer, and every older month on start).
Read-only: nothing here sends input to the game or writes to the game's folders.

Money is kept in iron (1 copper = 100 iron, 1 silver = 100 copper, 1 gold = 100 silver).  Bulk goods in Trade chat are
priced per 1k (weight), single items per piece, some goods per kg or per 100; quotes are kept apart by that unit so a
per-1k price never mixes with a per-piece price.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from ..events import LINE_RE
from ..journal import CHAT_LINE, _SEG, _all_prices, _unit_of, _median, intent_of, quote_for, stamp_live
from .market import fmt_money
from .store import JsonFile
from .clusters import (CLUSTER_NAME, EPIC, NFI, SFI, UNKNOWN, ServerTimeline, cluster_of_server,
                       server_of_event)

MAX_MSGS = 250000
UNITS = ("per 1k", "each", "per 100", "per kg")
UNIT_KEY = {"per 1k": "1k", "each": "piece", "per 100": "100", "per kg": "kg"}
KEY_UNIT = {v: k for k, v in UNIT_KEY.items()}
BASIS = ("wts_median", "wts_avg", "wts_low", "wts_high", "wtb_median", "manual")
BASIS_LABEL = {"wts_median": "WTS median", "wts_avg": "WTS average", "wts_low": "WTS low", "wts_high": "WTS high",
               "wtb_median": "WTB median", "manual": "manual"}
SIDES = ("Any", "WTS", "WTB")

_TAG = re.compile(r"^\(([A-Za-z]{2,4})\)\s*")
_INTENT = re.compile(r"\b(wts|wtb|wtt|selling|buying|lf)\b", re.I)
_PER_1000 = re.compile(r"(?:/|\bper\s*)\s*1000\b", re.I)
_BULK_WORD = re.compile(r"\b(?:bulk|bricks?|mortar|clay|sand|dirt|tar|favor|planks?|shafts?|nails?|lumps?|ore|peat|shards?|"
                        r"stone|slate|marble|sandstone|concrete|logs?|ribbons?|powder)\b", re.I)


def parse_user_money(text: str) -> Optional[int]:
    """'1s 20c', '3.5s', '45c', '2 silver' -> iron.  None when nothing is found."""
    t = (text or "").strip().lower()
    if not t:
        return None
    total, found = 0.0, False
    for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(gold|silver|copper|iron|g|s|c|i)\b", t):
        u = m.group(2)
        total += float(m.group(1).replace(",", ".")) * {"g": 1000000, "gold": 1000000, "s": 10000, "silver": 10000,
                                                        "c": 100, "copper": 100, "i": 1, "iron": 1}[u]
        found = True
    return int(round(total)) if found else None


def side_for(text: str, term: str) -> str:
    """WTS / WTB / ... for the part of the message that names `term`: the last intent word before the term wins
    ('WTB iron lump 40c / WTS iron ribbons 1s/k' -> ribbons is WTS), else the message's first intent."""
    low, tl = text.lower(), (term or "").lower().strip()
    i = low.find(tl) if tl else -1
    best = ""
    if i >= 0:
        for m in _INTENT.finditer(text):
            if m.start() <= i:
                best = m.group(1)
            else:
                break
    if best:
        w = best.lower()
        return {"selling": "WTS", "buying": "WTB", "lf": "WTB"}.get(w, w.upper())
    return intent_of(text)


# A price written as '<n> iron' right before a material word is a quantity of iron items, not money ('300 iron lumps').
_IRON_ITEM = re.compile(r"^\s*(?:lumps?|bars?|ores?|ingots?|bands?|sheets?)", re.I)
# Bulk stacks sold by weight: weight / count words that sit between the item and a lot price.
_STACK_WORD = re.compile(r"\b(?:wt|kg|k|crates?|large|small|stacks?|bulk|via|wagoner|delivery|delivered|available|ql|dmg|rare|"
                        r"common|supreme|fantastic|x|and|or|for|all|the|of|in|with|each|per|quality)", re.I)
_WORD = re.compile(r"[a-z]{3,}", re.I)


def _segments(text: str) -> List[int]:
    return [0] + [m.end() for m in _SEG.finditer(text)] + [len(text) + 1]


def quote_for_item(text: str, term: str) -> dict:
    """journal.quote_for for one item, hardened against prices that belong to something else in the same post:
    * '<n> iron lumps' is not a price of n iron;
    * a price in another part of the post is only used when nothing else is named in between ('1k clay, rare stone
      shards 20c' -> the 20c is the shards; '300 beams 6s/100 [clay]' -> the beams' price is not the clay's);
    * a lot count ('450 stone brick 50c' -> 50c / 450) only divides when the count is right next to the item or the
      post says 'for' / 'all' / 'x';
    * '70c/1000' is per 1k."""
    q = dict(quote_for(text, term))
    if not q.get("price"):
        # '[zinc lump][lead lump] 1s ea': a price shared by neighbouring linked items, which quote_for leaves out
        tl0 = (term or "").lower().strip()
        ti0 = text.lower().find(tl0) if tl0 else -1
        link = next((l for l in re.finditer(r"\[[^\]]*\]", text) if l.start() <= ti0 < l.end()), None) if ti0 >= 0 else None
        if link is None:
            return q
        rest = text[link.end():]
        m = re.match(r"(?:\s*\[[^\]]*\])*\s*(?:x\s*\d+)?\s*", rest)
        after = rest[m.end():]
        prices = [pp for pp in _all_prices(after[:60]) if pp[0] <= 3]
        if prices and re.search(r"\b(?:ea|each)\b", after[:prices[0][4] + 8], re.I):
            st, iron, per, raw0, e0 = prices[0]
            return {"price": iron, "unit": "piece", "norm": iron, "raw": raw0, "ql": q.get("ql"), "how": ""}
        return q
    tl0 = (term or "").lower().strip()
    ti0 = text.lower().find(tl0) if tl0 else -1
    if ti0 >= 0:
        link = next((l for l in re.finditer(r"\[[^\]]*\]", text) if l.start() <= ti0 < l.end()), None)
        if link is not None:
            # the item is a linked item: its price is the one right after its link (after any 'x3'), before the next link
            tail = text[link.end():]
            nxt = tail.find("[")
            zone_end = link.end() + (nxt if nxt >= 0 else len(tail))
            here = [pp for pp in _all_prices(text) if link.end() <= pp[0] < zone_end]
            if here:
                if not (q.get("price") and any(link.end() <= pp[0] < zone_end and pp[1] == q["price"]
                                              for pp in _all_prices(text))):
                    st, iron, per, raw0, e0 = here[0]
                    unit = _unit_of(per, text, e0)
                    q = {"price": iron, "unit": unit or "piece", "norm": iron, "raw": raw0, "ql": q.get("ql"), "how": ""}
            elif q.get("price") and q.get("raw"):
                qa = next((pp[0] for pp in _all_prices(text) if pp[3] == q["raw"] and pp[1] == q["price"]
                           and pp[0] >= ti0), text.find(q["raw"], ti0))
                if qa < 0:
                    # the price quote_for chose is before this item: look for a shared price after the neighbouring links
                    nxt = [pp for pp in _all_prices(text) if pp[0] >= zone_end]
                    if nxt and not re.sub(r"\[[^\]]*\]", "", text[zone_end:nxt[0][0]]).strip() and \
                            re.search(r"\b(?:ea|each)\b|\bfor both\b", text[nxt[0][0]:nxt[0][4] + 10], re.I):
                        st, iron, per, raw0, e0 = nxt[0]
                        q = {"price": iron, "unit": "piece", "norm": iron, "raw": raw0, "ql": q.get("ql"), "how": ""}
                        qa = st
                shared = qa >= zone_end and re.search(r"\beach\b|\bea\b|\bfor both\b|\beach\b",
                                                      text[zone_end:qa + len(q["raw"]) + 8], re.I)
                if qa < link.start() or (qa >= zone_end and not shared):
                    return {"price": None, "unit": "", "norm": None, "raw": "", "ql": q.get("ql"), "how": ""}
    raw = q.get("raw") or ""
    same = [pp[0] for pp in _all_prices(text) if pp[3] == raw]
    at = (next((x for x in same if ti0 >= 0 and x >= ti0), same[0]) if same else text.find(raw)) if raw else -1
    if at < 0:
        return q
    end_at = at + len(raw)
    none = {"price": None, "unit": "", "norm": None, "raw": "", "ql": q.get("ql"), "how": ""}
    if re.search(r"\biron\s*$", raw, re.I) and _IRON_ITEM.match(text[end_at:]):
        return none
    tl = (term or "").lower().strip()
    ti = text.lower().find(tl)
    words = set(tl.split())
    if ti >= 0:
        bounds = _segments(text)
        seg_s = max(b for b in bounds if b <= ti)
        seg_e = min(b for b in bounds if b > ti)
        between = text[min(end_at, ti):max(at, ti)]
        if not (seg_s <= at < seg_e) or (at < ti and ("[" in between or "]" in between)):
            gap0 = text[ti + len(tl):at] if at >= ti else text[end_at:ti]
            gap = gap0
            gap = re.sub(r"\[[^\]]*\]", lambda m: m.group(0) if tl in m.group(0).lower() else " ", gap)
            others = [w for w in _WORD.findall(gap) if w.lower() not in words and not _STACK_WORD.fullmatch(w)
                      and w.lower() not in ("silver", "copper", "gold", "iron")]
            if at >= ti:
                # price after the item: ignore it when another item is named in between, unless the items are joined
                # by '&' and share one price ('1k sandstone bricks & mortar for 4s')
                if others and not ("&" in gap and re.search(r"\bfor\b", gap, re.I)):
                    return none
            else:
                # price before the item: it belongs to whatever was listed before, unless it is this item's own link
                links = list(re.finditer(r"\[[^\]]*\]", text))
                own = any(l.start() <= at and ti < l.end() for l in links)
                if not own and (others or "[" in gap0 or "]" in gap0):
                    if not any(l.start() <= ti < l.end() and l.start() <= at for l in links):
                        return none
    how = q.get("how") or ""
    m = re.fullmatch(r"for (\d+)", how)
    if m and ti >= 0:
        n = m.group(1)
        near = re.search(r"(?<!\d)%s\s*(?:x|pcs?|pieces?)?\s*(?:%s)" % (re.escape(n), re.escape(tl.split()[0])), text, re.I) or \
            re.search(r"%s\s*(?:x|pcs?)?\s*%s(?!\d)" % (re.escape(tl.split()[-1]), re.escape(n)), text, re.I) or \
            re.search(r"(?<![\w.])x\s*%s(?!\d)" % re.escape(n), text, re.I)
        says = re.search(r"\b(?:for|all)\b", text, re.I)
        if not near and not says:
            q.update(unit="piece", norm=q["price"], how="")
    if _PER_1000.match(text[end_at:].lstrip()):
        q.update(unit="1k", norm=q["price"], how="")
    return q


def _term_forms(term: str) -> List[str]:
    t = term.lower().strip()
    forms = {t}
    if t.endswith("s") and len(t) > 3:
        forms.add(t[:-1])
    else:
        forms.add(t + "s")
    if t.endswith("es") and len(t) > 4:
        forms.add(t[:-2])
    return sorted(forms, key=len, reverse=True)


def mentions(text: str, term: str) -> str:
    """The form of `term` (or its singular/plural) found in text, '' when not mentioned."""
    low = text.lower()
    for f in _term_forms(term):
        if f and f in low:
            return f
    return ""


@dataclass
class Listing:
    ts: float
    speaker: str
    text: str                 # message without the speaker, server tag kept
    character: str = ""       # which watched character's log it came from (first seen)
    cluster: str = ""         # NFI / SFI / Epic / '' (unknown: no Event-log server line for that time)


@dataclass
class Match:
    ts: float
    speaker: str
    side: str
    price: Optional[int]      # normalised unit price (iron) or None
    unit: str                 # '1k' | 'piece' | '100' | 'kg' | ''
    raw: str
    how: str
    ql: Optional[float]
    text: str
    cluster: str = ""         # NFI / SFI / Epic / '' (unknown)


class TradeIndex:
    """All Trade-chat messages seen in the watched characters' Trade logs, deduplicated across accounts."""

    def __init__(self):
        self.lock = threading.RLock()
        self.msgs: List[Listing] = []
        self._keys: Dict[tuple, Listing] = {}
        self.stamp = 0.0
        self.files_read: List[str] = []

    @staticmethod
    def key(ts: float, speaker: str, text: str):
        return (int(round(ts)), speaker.strip().lower(), " ".join(text.split()).lower())

    def add(self, ts: float, speaker: str, text: str, character: str = "", cluster: str = "") -> bool:
        """Add one post.  A post already known (the same post in another account's log) is not added again; if it had no
        known cluster and this copy has one, it takes this copy's cluster.  Returns True when the post is new."""
        text = " ".join((text or "").split())
        if not text:
            return False
        k = self.key(ts, speaker, text)
        with self.lock:
            old = self._keys.get(k)
            if old is not None:
                if cluster and not old.cluster:
                    old.cluster = cluster
                    self.stamp = time.time()
                return False
            m = Listing(float(ts), speaker.strip(), text, character, cluster or UNKNOWN)
            self._keys[k] = m
            self.msgs.append(m)
            if len(self.msgs) > MAX_MSGS:
                gone = self.msgs[: len(self.msgs) - MAX_MSGS]
                self.msgs = self.msgs[len(gone):]
                for o in gone:
                    self._keys.pop(self.key(o.ts, o.speaker, o.text), None)
            self.stamp = time.time()
        return True

    def cluster_counts(self) -> Dict[str, int]:
        """{cluster: number of posts}; unknown posts are counted under ''."""
        out: Dict[str, int] = collections.defaultdict(int)
        with self.lock:
            for m in self.msgs:
                out[m.cluster or UNKNOWN] += 1
        return dict(out)

    def __len__(self):
        return len(self.msgs)

    # ------------------------------------------------------------ search
    def search(self, term: str, side: str = "All", days: int = 0, now: Optional[float] = None,
               limit: int = 2000, cluster: str = "") -> List[Match]:
        """cluster '' = all clusters (NFI, SFI, Epic and unknown); 'NFI' / 'SFI' / 'Epic' = only posts tagged with it."""
        term = (term or "").strip()
        if len(term) < 2:
            return []
        now = now if now is not None else time.time()
        since = now - days * 86400 if days else 0.0
        side = (side or "All").upper()
        with self.lock:
            msgs = list(self.msgs)
        out: List[Match] = []
        for m in msgs:
            if m.ts < since:
                continue
            if cluster and m.cluster != cluster:
                continue
            form = mentions(m.text, term)
            if not form:
                continue
            s = side_for(m.text, form)
            if side in ("WTS", "WTB") and s != side:
                continue
            q = quote_for_item(m.text, form)
            out.append(Match(m.ts, m.speaker, s, q.get("norm"), q.get("unit") or "", q.get("raw") or "", q.get("how") or "",
                             q.get("ql"), m.text, m.cluster))
        out.sort(key=lambda r: -r.ts)
        return out[:limit]

    @staticmethod
    def stats(rows: Iterable[Match]) -> Dict[Tuple[str, str], dict]:
        """{(side, unit): {low, median, avg, high, count, newest}} for priced rows, WTS/WTB apart and per unit apart."""
        groups: Dict[Tuple[str, str], List[Match]] = collections.defaultdict(list)
        for r in rows:
            if r.price and r.side in ("WTS", "WTB"):
                groups[(r.side, r.unit or "piece")].append(r)
        out = {}
        for k, g in groups.items():
            vals = [r.price for r in g]
            out[k] = {"low": min(vals), "median": _median(vals), "avg": int(round(sum(vals) / len(vals))),
                      "high": max(vals), "count": len(vals), "newest": max(r.ts for r in g)}
        return out


# ------------------------------------------------------------ reading Trade log files
def iter_trade_file(path: str) -> Iterable[Tuple[float, str, str]]:
    """(epoch, speaker, message) for every Trade message in one log file.  Long posts that the game wrapped onto the
    next line(s) (no '[hh:mm:ss]' prefix) are joined back onto their message."""
    day = None
    last = None
    cur = None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return
    for raw in lines:
        raw = raw.lstrip("\ufeff")
        m = re.match(r"^Logging started (\d{4}-\d{2}-\d{2})", raw)
        if m:
            if cur:
                yield cur
                cur = None
            try:
                day = date.fromisoformat(m.group(1))
            except ValueError:
                day = None
            last = None
            continue
        lm = LINE_RE.match(raw)
        if not lm:
            if cur and raw.strip():
                cur = (cur[0], cur[1], cur[2] + " " + raw.strip())
            continue
        if cur:
            yield cur
            cur = None
        if day is None:
            continue
        hms = (int(lm.group(1)), int(lm.group(2)), int(lm.group(3)))
        if last is not None and hms < last:
            day = day + timedelta(days=1)
        last = hms
        try:
            ts = datetime(day.year, day.month, day.day, *hms).timestamp()
        except ValueError:
            continue
        cm = CHAT_LINE.match(lm.group(4))
        if not cm:
            continue
        cur = (float(ts), cm.group(1).strip(), cm.group(2).strip())
    if cur:
        yield cur


# ------------------------------------------------------------ projects and watchlist
@dataclass
class ProjectLine:
    item: str
    qty: float = 1.0
    unit: str = "each"                 # one of UNITS
    basis: str = "wts_median"          # one of BASIS
    manual_unit_price: Optional[int] = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])


@dataclass
class CostProject:
    name: str
    lines: List[ProjectLine] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])


@dataclass
class WatchRule:
    keyword: str
    side: str = "Any"
    max_price: Optional[int] = None
    enabled: bool = True
    sound: bool = True
    popup: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])


def unit_factor(qty: float, unit: str) -> float:
    """How many priced units a quantity buys: 5000 weight of a per-1k good = 5 units; per 100 -> qty / 100."""
    if unit == "per 1k":
        return float(qty) / 1000.0
    if unit == "per 100":
        return float(qty) / 100.0
    return float(qty)


class TradeMarket:
    """Shared by every watched character: one Trade index, the saved cost projects and the watchlist."""

    def __init__(self, path: str = "", clock: Callable[[], float] = time.time):
        self.clock = clock
        self.index = TradeIndex()
        self.file = JsonFile(path, clock, every=0.0)
        self.projects: List[CostProject] = []
        self.watchlist: List[WatchRule] = []
        self.current_project = ""
        self.cluster_filter = ""               # Market tab Cluster selector: '' = all clusters, or NFI / SFI / Epic
        self.timelines: Dict[str, ServerTimeline] = {}     # character (lower case) -> that character's own server timeline
        self.stamp = 0.0
        self._seen_live: "collections.OrderedDict[tuple, float]" = collections.OrderedDict()
        self._partial: Dict[str, Tuple[float, str, List[str], float]] = {}     # character -> message still being wrapped
        self._lock = threading.RLock()
        self.alerts: List[dict] = []           # recent watchlist hits (for the Watchlist page)
        d = self.file.load({}) if path else {}
        for p in (d or {}).get("projects", []):
            try:
                lines = [ProjectLine(**{k: v for k, v in ln.items() if k in ProjectLine.__dataclass_fields__})
                         for ln in p.get("lines", [])]
                self.projects.append(CostProject(p.get("name") or "Project", lines, p.get("id") or uuid.uuid4().hex[:10]))
            except (TypeError, AttributeError):
                pass
        for w in (d or {}).get("watchlist", []):
            try:
                self.watchlist.append(WatchRule(**{k: v for k, v in w.items() if k in WatchRule.__dataclass_fields__}))
            except TypeError:
                pass
        self.current_project = (d or {}).get("current_project", "") or (self.projects[0].id if self.projects else "")
        cf = (d or {}).get("cluster_filter", "") or ""
        self.cluster_filter = cf if cf in (NFI, SFI, EPIC) else ""

    # ------------------------------------------------------------ persistence
    def save(self):
        if self.file.path:
            self.file.save({"version": 1, "current_project": self.current_project, "cluster_filter": self.cluster_filter,
                            "projects": [asdict(p) for p in self.projects],
                            "watchlist": [asdict(w) for w in self.watchlist]})
        self.stamp = time.time()

    # ------------------------------------------------------------ clusters
    def set_cluster_filter(self, cluster: str):
        cluster = cluster if cluster in (NFI, SFI, EPIC) else ""
        if cluster != self.cluster_filter:
            self.cluster_filter = cluster
            self.save()

    def timeline(self, character: str) -> ServerTimeline:
        key = (character or "").strip().lower()
        with self._lock:
            tl = self.timelines.get(key)
            if tl is None:
                tl = self.timelines[key] = ServerTimeline()
            return tl

    def cluster_at(self, character: str, ts: float) -> str:
        """Cluster this character was on at the given time, from that character's own Event logs only ('' = unknown)."""
        return self.timeline(character).cluster_at(ts)

    def note_event_line(self, character: str, text: str, hms=None, now: Optional[float] = None) -> str:
        """A live Event-log line of this character.  When it names the server, the character's timeline gets it, so the
        Trade posts that follow are tagged with the new cluster.  Returns the server name or ''."""
        srv = server_of_event(text)
        if not srv:
            return ""
        now = now if now is not None else self.clock()
        self.timeline(character).add(stamp_live(hms, now), srv)
        self.stamp = time.time()
        return srv

    def current_cluster(self, character: str) -> str:
        return cluster_of_server(self.timeline(character).current_server)

    # ------------------------------------------------------------ projects
    def project(self, pid: str = "") -> Optional[CostProject]:
        pid = pid or self.current_project
        return next((p for p in self.projects if p.id == pid), None)

    def new_project(self, name: str) -> CostProject:
        p = CostProject((name or "").strip() or "Project %d" % (len(self.projects) + 1))
        self.projects.append(p)
        self.current_project = p.id
        self.save()
        return p

    def rename_project(self, pid: str, name: str):
        p = self.project(pid)
        if p and (name or "").strip():
            p.name = name.strip()
            self.save()

    def delete_project(self, pid: str):
        self.projects = [p for p in self.projects if p.id != pid]
        if self.current_project == pid:
            self.current_project = self.projects[0].id if self.projects else ""
        self.save()

    def add_line(self, pid: str, item: str, qty: float = 1.0, unit: str = "", basis: str = "wts_median",
                 manual_unit_price: Optional[int] = None) -> Optional[ProjectLine]:
        p = self.project(pid)
        item = (item or "").strip()
        if p is None or not item:
            return None
        if unit not in UNITS:
            unit = self.detect_unit(item)
        if basis not in BASIS:
            basis = "wts_median"
        ln = ProjectLine(item, float(qty or 0), unit, basis, manual_unit_price)
        p.lines.append(ln)
        self.save()
        return ln

    def update_line(self, pid: str, lid: str, **kw):
        p = self.project(pid)
        if not p:
            return
        for ln in p.lines:
            if ln.id == lid:
                for k, v in kw.items():
                    if k in ("item", "qty", "unit", "basis", "manual_unit_price"):
                        setattr(ln, k, v)
        self.save()

    def remove_line(self, pid: str, lid: str):
        p = self.project(pid)
        if p:
            p.lines = [ln for ln in p.lines if ln.id != lid]
            self.save()

    def detect_unit(self, item: str) -> str:
        """The unit most Trade quotes for this item use (per 1k for bulk goods, each for single items)."""
        rows = [r for r in self.index.search(item, cluster=self.cluster_filter) if r.price]
        if not rows:
            return "per 1k" if _BULK_WORD.search(item or "") else "each"
        c = collections.Counter(r.unit or "piece" for r in rows)
        return KEY_UNIT.get(c.most_common(1)[0][0], "each")

    def price_line(self, ln: ProjectLine, days: int = 0, cluster: Optional[str] = None) -> dict:
        """Low / projected / high unit price and line totals for one project line.  cluster None = the selected
        Market cluster filter ('' = all clusters)."""
        cluster = self.cluster_filter if cluster is None else cluster
        key = UNIT_KEY.get(ln.unit, "piece")
        rows = [r for r in self.index.search(ln.item, days=days, cluster=cluster) if r.price and (r.unit or "piece") == key]
        st = TradeIndex.stats(rows)
        wts, wtb = st.get(("WTS", key)), st.get(("WTB", key))
        side_stats = wtb if ln.basis == "wtb_median" else wts
        low = high = proj = None
        count = 0
        note = ""
        if side_stats:
            low, high, count = side_stats["low"], side_stats["high"], side_stats["count"]
            proj = {"wts_median": side_stats["median"], "wts_avg": side_stats["avg"], "wts_low": side_stats["low"],
                    "wts_high": side_stats["high"], "wtb_median": side_stats["median"]}.get(ln.basis, side_stats["median"])
            note = "from %d %s quotes" % (count, "WTB" if ln.basis == "wtb_median" else "WTS")
        elif ln.basis != "manual":
            other = wts or wtb
            if other is None and rows:          # priced quotes without a WTS/WTB word
                vals = [r.price for r in rows]
                low, high, count = min(vals), max(vals), len(vals)
                proj = _median(vals)
                note = "from %d quotes" % count
        manual = ln.manual_unit_price
        if ln.basis == "manual" or proj is None:
            if manual is not None and manual > 0:
                proj = int(manual)
                low = low if low is not None else proj
                high = high if high is not None else proj
                note = "manual" + (" (no quotes)" if not count else "")
            elif proj is None:
                note = "no quotes - manual price needed"
        f = unit_factor(ln.qty, ln.unit)
        tot = lambda v: int(round(v * f)) if v is not None else None
        return {"unit_low": low, "unit_proj": proj, "unit_high": high, "count": count, "note": note,
                "low": tot(low), "proj": tot(proj), "high": tot(high), "priced": proj is not None,
                "wts": wts, "wtb": wtb}

    def project_summary(self, pid: str = "", cluster: Optional[str] = None) -> dict:
        p = self.project(pid)
        out = {"name": p.name if p else "", "low": 0, "proj": 0, "high": 0, "unpriced": 0, "lines": []}
        if not p:
            return out
        for ln in p.lines:
            r = self.price_line(ln, cluster=cluster)
            out["lines"].append((ln, r))
            if not r["priced"]:
                out["unpriced"] += 1
                continue
            out["low"] += r["low"] or 0
            out["proj"] += r["proj"] or 0
            out["high"] += r["high"] or 0
        return out

    def summary_text(self, pid: str = "") -> str:
        s = self.project_summary(pid)
        if not s["name"] and not s["lines"]:
            return ""
        m = lambda v: fmt_money(v) if v is not None else "-"
        out = ["Cost projection: %s" % s["name"]]
        if self.cluster_filter:
            out[0] += " (%s prices)" % self.cluster_filter
        for ln, r in s["lines"]:
            out.append("- %s x%g (%s): %s %s -> %s%s" % (
                ln.item, ln.qty, ln.unit, m(r["unit_proj"]), ln.unit, m(r["proj"]),
                "  [low %s / high %s]" % (m(r["low"]), m(r["high"])) if r["priced"] else "  (%s)" % r["note"]))
        out.append("Low %s | Projected %s | High %s%s" % (m(s["low"]), m(s["proj"]), m(s["high"]),
                                                        " | %d unpriced" % s["unpriced"] if s["unpriced"] else ""))
        return "\n".join(out)

    # ------------------------------------------------------------ watchlist
    def add_watch(self, keyword: str, side: str = "Any", max_price: Optional[int] = None, sound: bool = True,
                  popup: bool = True) -> Optional[WatchRule]:
        keyword = (keyword or "").strip()
        if not keyword:
            return None
        w = WatchRule(keyword, side if side in SIDES else "Any", max_price, True, bool(sound), bool(popup))
        self.watchlist.append(w)
        self.save()
        return w

    def update_watch(self, wid: str, **kw):
        for w in self.watchlist:
            if w.id == wid:
                for k, v in kw.items():
                    if k in ("keyword", "side", "max_price", "enabled", "sound", "popup"):
                        setattr(w, k, v)
        self.save()

    def remove_watch(self, wid: str):
        self.watchlist = [w for w in self.watchlist if w.id != wid]
        self.save()

    def watch_hits(self, text: str) -> List[Tuple[WatchRule, str, Optional[int]]]:
        hits = []
        for w in list(self.watchlist):
            if not w.enabled:
                continue
            form = mentions(text, w.keyword)
            if not form:
                continue
            side = side_for(text, form)
            if w.side in ("WTS", "WTB") and side != w.side:
                continue
            price = quote_for_item(text, form).get("norm")
            if w.max_price is not None and (price is None or price > w.max_price):
                continue
            hits.append((w, side, price))
        return hits

    # ------------------------------------------------------------ log input
    def backfill(self, log_dir: str, character: str = "") -> int:
        """Read every Trade.*.txt of one character's log folder (read-only).  Returns new messages added.
        Each post is tagged with the cluster this character was on at that time, from this character's own
        _Event.*.txt logs in the same folder."""
        if not log_dir or not os.path.isdir(log_dir):
            return 0
        tl = self.timeline(character)
        tl.read_logs(log_dir)
        n = 0
        for path in sorted(glob.glob(os.path.join(log_dir, "Trade.*.txt"))):
            for ts, speaker, text in iter_trade_file(path):
                if self.index.add(ts, speaker, text, character, tl.cluster_at(ts)):
                    n += 1
            self.index.files_read.append(path)
        self.index.stamp = time.time()
        self.stamp = time.time()
        return n

    def _flush_partial(self, character: str) -> List[Tuple[float, str, str]]:
        p = self._partial.pop(character, None)
        return [(p[0], p[1], " ".join(p[2]))] if p else []

    def live_line(self, character: str, hms, sender: str, message: str, now: Optional[float] = None
                  ) -> List[Tuple[str, str, str]]:
        """One live Trade chat event.  Returns alert hits [(title, text, character)] - a wrapped post is held briefly
        until its continuation arrives or the next message starts."""
        now = now if now is not None else self.clock()
        out: List[Tuple[str, str, str]] = []
        with self._lock:
            if not sender:
                p = self._partial.get(character)
                if p and message.strip():
                    p[2].append(message.strip())
                    self._partial[character] = (p[0], p[1], p[2], now)
                return out
            for ts, sp, tx in self._flush_partial(character):
                out += self._live_message(character, ts, sp, tx, now)
            ts = stamp_live(hms, now)
            self._partial[character] = (ts, sender, [message.strip()], now)
        return out

    def flush_partials(self, max_age: float = 2.0, now: Optional[float] = None) -> List[Tuple[str, str, str]]:
        """Finish wrapped posts that got no continuation (called from the controller tick)."""
        now = now if now is not None else self.clock()
        out = []
        with self._lock:
            for ch, p in list(self._partial.items()):
                if now - p[3] >= max_age:
                    del self._partial[ch]
                    out += self._live_message(ch, p[0], p[1], " ".join(p[2]), now)
        return out

    def _live_message(self, character: str, ts: float, speaker: str, text: str, now: float) -> List[Tuple[str, str, str]]:
        self.index.add(ts, speaker, text, character, self.cluster_at(character, ts))
        k = TradeIndex.key(ts, speaker, text)
        for old, t in list(self._seen_live.items()):
            if now - t > 6 * 3600:
                self._seen_live.pop(old, None)
        if k in self._seen_live:
            return []                                  # the same post, already seen through another watched account
        self._seen_live[k] = now
        res = []
        for w, side, price in self.watch_hits(text):
            title = "Trade watch: %s" % w.keyword
            body = "<%s> %s" % (speaker, text)
            if price:
                body = "%s%s\n%s" % (fmt_money(price), "", body)
            res.append((title, body, character, w.sound, w.popup))
            self.alerts.append({"ts": ts, "keyword": w.keyword, "speaker": speaker, "text": text, "side": side,
                                "price": price, "character": character,
                                "cluster": self.cluster_at(character, ts)})
            del self.alerts[:-200]
        self.stamp = time.time()
        return res
