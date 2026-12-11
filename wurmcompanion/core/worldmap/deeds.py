"""Disbanded-deed layer (0.4.5).

On each community-map refresh we snapshot the yaga / womaps deed list, remember every name we have ever
seen with its last tile, and treat names that vanished since the previous snapshot as disbanded (date = first
time we noticed them missing).  ``The settlement of X has just been disbanded[ by Y].`` lines from the user's
own _Event log are joined onto that last known tile and, when present, give a better date.  A later
``... has just been founded by ...`` line, or the name reappearing on the live sheet, drops it from the layer
(the deed was re-founded).

WurmMaps' community "disbanded" flags are an optional supplement (off by default) and are credited when used.

Records are also written to the node DB with source ``public_deeds`` (name, last x,y, date first missing).
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, Iterable, List, Optional

from .nodedb import NodeDB, NodeRecord, iso, make_id, parse_iso

WURMMAPS_MARKERS = "https://wurmmaps.xyz/APIs/marker-delegate.php?map={map}&type=marker&action=read"
WURMMAPS_CREDIT = "Disbanded flags: WurmMaps (wurmmaps.xyz), community-maintained"
AGE_CHOICES = (("7 days", 7), ("30 days", 30), ("90 days", 90), ("All", 0))


def norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).lower()


@dataclass
class DisbandedDeed:
    name: str
    x: int
    y: int
    disappeared_at: float
    last_seen: float = 0.0
    source: str = "sheet_diff"          # sheet_diff | event_log | wurmmaps
    by: str = ""
    server: str = "Cadence"
    note: str = ""

    def key(self) -> str:
        return norm_name(self.name)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "DisbandedDeed":
        return DisbandedDeed(name=str(d.get("name") or ""), x=int(d.get("x") or 0), y=int(d.get("y") or 0),
                             disappeared_at=float(d.get("disappeared_at") or 0), last_seen=float(d.get("last_seen") or 0),
                             source=str(d.get("source") or "sheet_diff"), by=str(d.get("by") or ""),
                             server=str(d.get("server") or "Cadence"), note=str(d.get("note") or ""))


class DeedTracker:
    """Per-server history + current disbanded list, stored next to the map cache."""

    def __init__(self, path: str, server: str = "Cadence", nodedb: Optional[NodeDB] = None):
        self.path = path
        self.server = server
        self.nodedb = nodedb
        self.locations: Dict[str, dict] = {}      # norm name -> {name, x, y, last_seen}
        self.snapshots: List[dict] = []           # last few {fetched_at, source, names}
        self.disbanded: Dict[str, DisbandedDeed] = {}
        self.logs_seeded = False
        self.wurmmaps_used = False
        self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self.locations = {norm_name(k): v for k, v in (d.get("locations") or {}).items() if isinstance(v, dict)}
        self.snapshots = [s for s in (d.get("snapshots") or []) if isinstance(s, dict)]
        self.disbanded = {}
        for item in d.get("disbanded") or []:
            if isinstance(item, dict) and item.get("name"):
                rec = DisbandedDeed.from_dict(item)
                self.disbanded[rec.key()] = rec
        self.logs_seeded = bool(d.get("logs_seeded"))
        self.wurmmaps_used = bool(d.get("wurmmaps_used"))

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        data = {
            "server": self.server,
            "locations": self.locations,
            "snapshots": self.snapshots[-5:],
            "disbanded": [d.to_dict() for d in sorted(self.disbanded.values(), key=lambda x: (-x.disappeared_at, x.name.lower()))],
            "logs_seeded": self.logs_seeded,
            "wurmmaps_used": self.wurmmaps_used,
        }
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, self.path)
        self._sync_nodedb()

    def _sync_nodedb(self):
        if self.nodedb is None:
            return
        self.nodedb.records = [r for r in self.nodedb.records
                               if not (r.source == "public_deeds" and r.server.lower() == self.server.lower())]
        for d in self.disbanded.values():
            rec = NodeRecord(x=d.x, y=d.y, source="public_deeds", tile_kind="surface",
                             ore="deed:%s" % d.name, note=d.name, server=self.server,
                             observed_at=iso(d.disappeared_at or time.time()), confidence=0.6,
                             text="disbanded %s (%s)" % (d.name, d.source),
                             id=make_id("public_deeds", self.server, d.key()))
            self.nodedb.add(rec, save=False)
        try:
            self.nodedb.save()
        except OSError:
            pass

    def remember(self, name: str, x: int, y: int, when: float):
        k = norm_name(name)
        if not k:
            return
        prev = self.locations.get(k)
        if prev and when < float(prev.get("last_seen") or 0) and (prev.get("x"), prev.get("y")) != (x, y):
            return
        if not prev or when >= float(prev.get("last_seen") or 0):
            self.locations[k] = {"name": name.strip(), "x": int(x), "y": int(y), "last_seen": float(when)}

    def lookup(self, name: str) -> Optional[dict]:
        return self.locations.get(norm_name(name))

    def apply_sheet(self, deeds: Iterable, fetched_at: float, source: str = "") -> List[DisbandedDeed]:
        """Snapshot the live deed list and mark names that vanished since the previous snapshot.  Idempotent for the same fetch."""
        current = {}
        for d in deeds:
            name = getattr(d, "name", None) or (d.get("name") if isinstance(d, dict) else "")
            if not name:
                continue
            x = int(getattr(d, "x", None) if not isinstance(d, dict) else d["x"])
            y = int(getattr(d, "y", None) if not isinstance(d, dict) else d["y"])
            current[norm_name(name)] = {"name": name.strip(), "x": x, "y": y}
            # Hidden deeds still count as present (do not treat a hide-flag as a disband).
            self.remember(name, x, y, fetched_at)
        # re-founded: on the live sheet again
        for k in list(self.disbanded):
            if k in current:
                del self.disbanded[k]
        new: List[DisbandedDeed] = []
        prev = self.snapshots[-1] if self.snapshots else None
        if prev and abs(float(prev.get("fetched_at") or 0) - fetched_at) < 1:
            return new
        if prev:
            prev_names = set(prev.get("names") or [])
            for k, info in list(self.locations.items()):
                if k in prev_names and k not in current:
                    rec = self.disbanded.get(k)
                    if rec is None:
                        rec = DisbandedDeed(name=info["name"], x=int(info["x"]), y=int(info["y"]),
                                            disappeared_at=fetched_at, last_seen=float(info.get("last_seen") or fetched_at),
                                            source="sheet_diff", server=self.server)
                        self.disbanded[k] = rec
                        new.append(rec)
                    else:
                        rec.x, rec.y = int(info["x"]), int(info["y"])
        self.snapshots.append({"fetched_at": fetched_at, "source": source, "names": sorted(current)})
        self.snapshots = self.snapshots[-5:]
        self.save()
        return new

    def apply_events(self, events: Iterable) -> int:
        """Join parsed settlement events (objects with .kind/.data/.hms or dicts) onto last known tiles.

        ``when`` on each event is epoch seconds.  A disband with no known location is skipped (kept only once a
        snapshot has seen that name).  A later founded event removes the disbanded mark.
        """
        from ..events import Kind
        added = 0
        rows = []
        for ev in events:
            if hasattr(ev, "kind"):
                kind, data, when = ev.kind, ev.data or {}, float(getattr(ev, "when", 0) or 0)
            else:
                kind, data, when = ev.get("kind"), ev.get("data") or {}, float(ev.get("when") or 0)
            name = (data.get("name") or "").strip()
            if not name or not when:
                continue
            rows.append((when, kind, name, (data.get("by") or "").strip()))
        rows.sort()
        for when, kind, name, by in rows:
            k = norm_name(name)
            if kind == Kind.SETTLEMENT_FOUNDED or kind == "settlement_founded":
                if k in self.disbanded and when >= self.disbanded[k].disappeared_at:
                    del self.disbanded[k]
                continue
            if kind not in (Kind.SETTLEMENT_DISBANDED, "settlement_disbanded"):
                continue
            live = set((self.snapshots[-1] or {}).get("names") or []) if self.snapshots else set()
            if k in live:
                # still on the current public sheet (re-founded, or the disband never stuck)
                if k in self.disbanded:
                    del self.disbanded[k]
                continue
            loc = self.lookup(name)
            if not loc:
                continue
            rec = self.disbanded.get(k)
            if rec is None:
                self.disbanded[k] = DisbandedDeed(name=loc["name"], x=int(loc["x"]), y=int(loc["y"]),
                                                  disappeared_at=when, last_seen=float(loc.get("last_seen") or when),
                                                  source="event_log", by=by, server=self.server)
                added += 1
            else:
                # log date is better (and usually earlier) than "first missing on a later snapshot"
                if when <= rec.disappeared_at or rec.source == "sheet_diff":
                    rec.disappeared_at = when
                    rec.source = "event_log"
                    rec.by = by or rec.by
        if rows:
            self.save()
        return added

    def apply_wurmmaps(self, markers: Iterable[dict], now: Optional[float] = None) -> int:
        """Optional supplement: WurmMaps type=1 + kingdom=0 markers.  Does not overwrite a better event_log date."""
        now = time.time() if now is None else now
        added = 0
        for m in markers:
            if str(m.get("type")) != "1" or str(m.get("kingdom")) != "0":
                continue
            name = (m.get("name") or "").strip()
            if not name:
                continue
            try:
                x = int(m.get("xpos", m.get("x")))
                y = int(m.get("ypos", m.get("y")))
            except (KeyError, TypeError, ValueError):
                continue
            self.remember(name, x, y, now)
            k = norm_name(name)
            if k not in self.disbanded:
                self.disbanded[k] = DisbandedDeed(name=name, x=x, y=y, disappeared_at=now, last_seen=now,
                                                  source="wurmmaps", server=self.server, note=WURMMAPS_CREDIT)
                added += 1
            else:
                rec = self.disbanded[k]
                if rec.x == 0 and rec.y == 0:
                    rec.x, rec.y = x, y
        self.wurmmaps_used = True
        self.save()
        return added

    def visible(self, now: Optional[float] = None, days: int = 0) -> List[DisbandedDeed]:
        now = time.time() if now is None else now
        rows = [d for d in self.disbanded.values() if d.x or d.y]
        if days and days > 0:
            cut = now - days * 86400
            rows = [d for d in rows if d.disappeared_at >= cut]
        rows.sort(key=lambda d: (-d.disappeared_at, d.name.lower()))
        return rows


def parse_log_dir(log_dir: str, parse_line: Optional[Callable] = None) -> List[dict]:
    """Read _Event (and Freedom) log files and return settlement events with a reconstructed epoch time."""
    from datetime import date, datetime, timedelta
    from ..events import LINE_RE, Kind, parse_line as _parse
    parse_line = parse_line or _parse
    out: List[dict] = []
    if not log_dir or not os.path.isdir(log_dir):
        return out
    files = []
    for name in os.listdir(log_dir):
        if re.match(r"^(_Event|Freedom)\..+\.txt$", name, re.I):
            files.append(os.path.join(log_dir, name))
    files.sort()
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
            ev = parse_line(raw, source="event")
            if ev is None or ev.kind not in (Kind.SETTLEMENT_DISBANDED, Kind.SETTLEMENT_FOUNDED):
                continue
            if current_day is None:
                continue
            try:
                when = datetime(current_day.year, current_day.month, current_day.day, hms[0], hms[1], hms[2]).timestamp()
            except ValueError:
                continue
            out.append({"kind": ev.kind, "data": ev.data, "when": when, "text": ev.text})
    out.sort(key=lambda r: r["when"])
    return out
