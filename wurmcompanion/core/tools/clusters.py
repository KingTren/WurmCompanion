"""Per-character server -> cluster timeline for the Trade Market.

Wurm's Trade chat logs do not say which server or cluster the character was on, but Trade chat is shared by a whole
cluster, and the character's own Event log (_Event.YYYY-MM.txt) names the server on every login and every server
change (portal, border or reconnect):

    [14:48:47] 17 other players are online. You are on Exodus (714 totally in Wurm).
    [15:06:57] Welcome back, <name>! The hammers strike in Cadence.
    [20:30:56] Welcome back, <name>! A harmonious Melody...

The "You are on <server>" line always names the server, so it is the main source; the welcome line just before it is
used as well (it names the server for most servers, and the distinctive Melody greeting is recognised too).
Everything here only reads log files.
"""
from __future__ import annotations

import bisect
import glob
import os
import re
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

from ..areafeed import S_ON, S_WAITING, S_WELCOME
from ..events import LINE_RE

NFI, SFI, EPIC, UNKNOWN = "NFI", "SFI", "Epic", ""

# User-verified: NFI = Cadence, Harmony, Melody.  SFI = Independence, Deliverance, Exodus, Celebration, Pristine,
# Release, Xanadu.  Wurmpedia "Server types": Chaos is the PvP server of the Southern Freedom Isles (reached by sailing
# west from Independence, Deliverance or Exodus); Defiance is the PvP server of the Northern Freedom Isles.
# Elevation, Affliction, Desertion and Serenity are the Epic Islands (their own PvP cluster).
CLUSTERS: Dict[str, Tuple[str, ...]] = {
    NFI: ("Cadence", "Harmony", "Melody"),
    SFI: ("Independence", "Deliverance", "Exodus", "Celebration", "Pristine", "Release", "Xanadu"),
}
PVP_OF_CLUSTER = {"Chaos": SFI, "Defiance": NFI}
EPIC_SERVERS = ("Elevation", "Affliction", "Desertion", "Serenity")
# Other servers whose welcome line does not name them: mapped by a forum report that Guidance shares the SFI Trade chat.
LINKED = {"Guidance": SFI}
CLUSTER_NAME = {NFI: "Northern Freedom Isles", SFI: "Southern Freedom Isles", EPIC: "Epic Islands"}

_SERVER_CLUSTER: Dict[str, str] = {}
for _c, _servers in CLUSTERS.items():
    for _s in _servers:
        _SERVER_CLUSTER[_s.lower()] = _c
for _s, _c in PVP_OF_CLUSTER.items():
    _SERVER_CLUSTER[_s.lower()] = _c
for _s in EPIC_SERVERS:
    _SERVER_CLUSTER[_s.lower()] = EPIC
for _s, _c in LINKED.items():
    _SERVER_CLUSTER[_s.lower()] = _c

# Welcome greetings that do not spell the server name (seen in logs / reported on the forum).
GREETINGS = (
    (re.compile(r"^A harmonious Melody\b", re.I), "Melody"),
    (re.compile(r"^All is Pristine\b", re.I), "Pristine"),
    (re.compile(r"^Xanadu\b.*mystery", re.I), "Xanadu"),
)
_GREETING = re.compile(r"^(?:Welcome back|Reconnecting),?\s+.+?!\s*(.*)$", re.I)
_START = re.compile(r"^Logging started (\d{4}-\d{2}-\d{2})")

GRACE_SECONDS = 10.0     # a Trade line written just before the login banner of the same connection


def cluster_of_server(server: str) -> str:
    return _SERVER_CLUSTER.get((server or "").strip().lower(), UNKNOWN)


def server_of_event(text: str) -> str:
    """The server this Event-log line says the character is on now, '' if it is not a server line."""
    text = (text or "").strip()
    m = S_ON.match(text)
    if m:
        return m.group(1).strip()
    for rx in (S_WELCOME, S_WAITING):
        m = rx.match(text)
        if m:
            return m.group(1).strip()
    m = _GREETING.match(text)
    if m:
        rest = m.group(1).strip()
        for rx, srv in GREETINGS:
            if rx.match(rest):
                return srv
        # any other greeting that names a known server ("... in Harmony.", "... Deliverance ...")
        low = rest.lower()
        for srv in _SERVER_CLUSTER:
            if re.search(r"\b%s\b" % re.escape(srv), low):
                return srv.capitalize()
    return ""


def iter_event_servers(path: str) -> Iterable[Tuple[float, str]]:
    """(epoch, server) for every server line in one _Event log file, with dates from 'Logging started' headers and
    midnight rollovers (same rules as the Trade log reader)."""
    day: Optional[date] = None
    last = None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return
    for raw in lines:
        raw = raw.lstrip("\ufeff")
        m = _START.match(raw)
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
        srv = server_of_event(lm.group(4))
        if not srv:
            continue
        try:
            yield float(datetime(day.year, day.month, day.day, *hms).timestamp()), srv
        except (ValueError, OverflowError, OSError):
            continue


class ServerTimeline:
    """One character's server changes over time, from that character's own Event logs (plus live Event lines)."""

    def __init__(self):
        self.points: List[Tuple[float, str]] = []      # sorted (ts, server)
        self._keys: set = set()

    def add(self, ts: float, server: str):
        k = (float(ts), server)
        if k in self._keys:
            return
        self._keys.add(k)
        bisect.insort(self.points, k)

    def read_logs(self, log_dir: str) -> int:
        n = 0
        for path in sorted(glob.glob(os.path.join(log_dir, "_Event.*.txt"))):
            for ts, srv in iter_event_servers(path):
                self.add(ts, srv)
                n += 1
        return n

    def server_at(self, ts: float, grace: float = GRACE_SECONDS) -> str:
        if not self.points:
            return ""
        i = bisect.bisect_right(self.points, (float(ts), "\uffff")) - 1
        if i >= 0:
            return self.points[i][1]
        # before the first known server line: use it if it follows within the grace window (login banner)
        if self.points[0][0] - ts <= grace:
            return self.points[0][1]
        return ""

    def cluster_at(self, ts: float, grace: float = GRACE_SECONDS) -> str:
        return cluster_of_server(self.server_at(ts, grace))

    @property
    def current_server(self) -> str:
        return self.points[-1][1] if self.points else ""
