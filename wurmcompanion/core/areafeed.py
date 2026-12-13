"""Area events (1.1.2): the official per-server message feed plus matching lines from your own event log.

Official feed (Wurmpedia, Wurm Server Release Notes 2023: "an active list of the last 50 server messages"):
    https://<server>.game.wurmonline.com/battles/server_feed.xml
    <?xml ...?><server_feed><generated>EPOCH</generated><messages><message text="..." time="EPOCH"/>...
It holds at most 50 messages and is cleared on every server restart, so every message is appended to a local history
file (area_history.json in the app's data folder).  Read-only network access, like the Info tab's server stats.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from typing import Callable, Dict, Iterable, List, Optional, Tuple

FEED_URL = "https://%s.game.wurmonline.com/battles/server_feed.xml"
# Defaults follow Wurmpedia "Server types" > "Server Information Links" (checked 2026-12-11).  Users can change or add
# entries with the "area_feed_urls" key in settings.json (server name -> full feed URL).
DEFAULT_FEED_URLS = {
    "cadence": "https://cadence.game.wurmonline.com/battles/server_feed.xml",
    "harmony": "https://harmony.game.wurmonline.com/battles/server_feed.xml",
    "melody": "https://melody.game.wurmonline.com/battles/server_feed.xml",
    "independence": "https://independence.game.wurmonline.com/battles/server_feed.xml",
    "deliverance": "https://deliverance.game.wurmonline.com/battles/server_feed.xml",
    "exodus": "https://exodus.game.wurmonline.com/battles/server_feed.xml",
    "celebration": "https://celebration.game.wurmonline.com/battles/server_feed.xml",
    "pristine": "https://pristine.game.wurmonline.com/battles/server_feed.xml",
    "release": "https://release.game.wurmonline.com/battles/server_feed.xml",
    "xanadu": "https://xanadu.game.wurmonline.com/battles/server_feed.xml",
    "chaos": "https://chaos.game.wurmonline.com/battles/server_feed.xml",
    "elevation": "https://elevation.game.wurmonline.com/battles/server_feed.xml",
    "affliction": "https://affliction.game.wurmonline.com/battles/server_feed.xml",
    "desertion": "https://desertion.game.wurmonline.com/battles/server_feed.xml",
    "serenity": "https://serenity.game.wurmonline.com/battles/server_feed.xml",
    "jackal": "https://jackal.game.wurmonline.com/battles/server_feed.xml",
    "defiance": "https://defiance.game.wurmonline.com/battles/server_feed.xml",
}
FEED_SERVERS = tuple(DEFAULT_FEED_URLS)
# Guidance is left out on purpose: its server feed returns the Chaos server's messages.
# Shared archive (community copy of the feeds, far more than 50 messages): <base>/<server>.json
DEFAULT_ARCHIVE_BASE = "https://raw.githubusercontent.com/KingTren/wurm-server-feeds/main/data"
ARCHIVE_MAX_AGE = 3600.0         # the archive is stale when index.json's "updated" (its last run) is over 60 minutes old;
                                 # a per-server "updated" only changes when new messages arrive, so it is not used
REFRESH_SECONDS = 300.0          # never more often than every 5 minutes
MIN_RETRY = REFRESH_SECONDS      # after a failed fetch, wait the normal 5 minutes before trying again
TIMEOUT = 10.0

F_FOUND = re.compile(r"^The settlement of (.+?) has just been founded by (.+?)\.$", re.I)
F_DIS_BY = re.compile(r"^The settlement of (.+?) has just been disbanded by (.+?)\.$", re.I)
F_DIS = re.compile(r"^The settlement of (.+?) has just been disbanded\.$", re.I)
F_SLAYERS = re.compile(r"^(.+?) slayed The (.+?)\.?$", re.I)
F_SLAIN = re.compile(r"^The (.+?) has been slain\.$", re.I)
F_RIFT_NEW = re.compile(r"^A new Rift has been reported!", re.I)
F_RIFT_SHUT = re.compile(r"^The Rift that has plagued (.+?) has been shut!", re.I)
F_RIFT_TRIB = re.compile(r"^A Tribute to (.+?) has been completed at the rift!", re.I)

S_ON = re.compile(r"^\d+ other players? (?:is|are) online\. You are on (.+?) \(", re.I)      # V
S_WELCOME = re.compile(r"^Welcome back, .+?! The hammers strike in (.+?)\.$", re.I)           # V
S_WAITING = re.compile(r"^Welcome back, .+?! The (.+?) server has been waiting for you\.$", re.I)   # V

TYPES = {"founded": "Settlement founded", "disbanded": "Settlement disbanded", "slain": "Unique slain",
         "rift": "Rift", "warning": "Disband warning", "stopped": "Disbanding stopped"}


def server_of_line(text: str) -> str:
    for rx in (S_ON, S_WELCOME, S_WAITING):
        m = rx.match(text)
        if m:
            return m.group(1).strip()
    return ""


def host_of(server: str) -> str:
    return server.strip().lower().replace(" ", "")


def parse_feed(data: bytes) -> List[Tuple[float, str]]:
    """[(epoch, text)] from a server_feed.xml document; [] when it is not that document."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []
    if root.tag != "server_feed":
        return []
    out = []
    for m in root.iter("message"):
        try:
            out.append((float(m.get("time", "")), (m.get("text") or "").strip()))
        except ValueError:
            continue
    return out


def feed_urls(overrides: Optional[dict] = None) -> Dict[str, str]:
    """Default server -> feed URL map, with valid http(s) overrides from settings applied (keys lower case)."""
    urls = dict(DEFAULT_FEED_URLS)
    for k, v in (overrides or {}).items():
        if isinstance(k, str) and isinstance(v, str) and v.strip().lower().startswith(("https://", "http://")):
            urls[k.strip().lower()] = v.strip()
    return urls


def feed_url_for(server: str, urls: Optional[Dict[str, str]] = None) -> str:
    key = server.strip().lower()
    urls = urls if urls is not None else DEFAULT_FEED_URLS
    return urls.get(key) or urls.get(host_of(server)) or FEED_URL % host_of(server)


def _get(url: str, accept: str) -> bytes:
    from . import paths
    req = urllib.request.Request(url, headers={"User-Agent": paths.user_agent("(desktop; Area events)"), "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def fetch_feed(server: str, urls: Optional[Dict[str, str]] = None) -> List[Tuple[float, str]]:
    from . import paths
    req = urllib.request.Request(feed_url_for(server, urls),
                                 headers={"User-Agent": paths.user_agent("(desktop; Area events)"), "Accept": "application/xml"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return parse_feed(r.read())


def classify(text: str) -> Optional[Tuple[str, str, str]]:
    """(kind, settlement/creature, players) for the message types shown, else None."""
    m = F_FOUND.match(text)
    if m:
        return ("founded", m.group(1), m.group(2))
    m = F_DIS_BY.match(text)
    if m:
        return ("disbanded", m.group(1), m.group(2))
    m = F_DIS.match(text)
    if m:
        return ("disbanded", m.group(1), "")
    m = F_SLAYERS.match(text)
    if m:
        return ("slain", m.group(2), m.group(1))
    m = F_SLAIN.match(text)
    if m:
        return ("slain", m.group(1), "")
    if F_RIFT_NEW.match(text):
        return ("rift", "new rift reported", "")
    m = F_RIFT_SHUT.match(text)
    if m:
        return ("rift", "rift shut", "")
    m = F_RIFT_TRIB.match(text)
    if m:
        return ("rift", "tribute at the rift (%s)" % m.group(1), "")
    return None


def parse_archive(data: bytes) -> Tuple[Optional[float], str, List[Tuple[float, str]]]:
    """(updated, server, [(unix_utc_seconds, text)]) from a shared-archive <server>.json; (None, "", []) if not that file."""
    try:
        d = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "", []
    if not isinstance(d, dict) or not isinstance(d.get("messages"), list):
        return None, "", []
    try:
        updated = float(d.get("updated"))
    except (TypeError, ValueError):
        updated = None
    out = []
    for m in d["messages"]:
        try:
            out.append((float(m["time"]), str(m["text"]).strip()))
        except (KeyError, TypeError, ValueError):
            continue
    return updated, str(d.get("server") or ""), out


def fetch_archive(server: str, base: str = DEFAULT_ARCHIVE_BASE) -> Tuple[Optional[float], str, List[Tuple[float, str]]]:
    return parse_archive(_get(base.rstrip("/") + "/" + host_of(server) + ".json", "application/json"))


def parse_index(data: bytes) -> Tuple[Optional[float], Dict[str, dict]]:
    """(updated, servers) from the shared archive's index.json; (None, {}) if it is not that file."""
    try:
        d = json.loads(data.decode("utf-8"))
        updated = float(d.get("updated"))
    except (ValueError, TypeError, AttributeError, UnicodeDecodeError):
        return None, {}
    srv = d.get("servers")
    return updated, (srv if isinstance(srv, dict) else {})


def fetch_index(base: str = DEFAULT_ARCHIVE_BASE) -> Tuple[Optional[float], Dict[str, dict]]:
    return parse_index(_get(base.rstrip("/") + "/index.json", "application/json"))


class AreaHistory:
    """Local history of feed messages, de-duplicated on (server, time, text)."""

    def __init__(self, path: str = ""):
        self.path = path
        self.msgs: Dict[Tuple[str, int, str], dict] = {}
        self.lock = threading.RLock()
        self.load()

    def load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        for d in data.get("messages", []) if isinstance(data, dict) else []:
            try:
                self.msgs[(d["server"].lower(), int(d["time"]), d["text"])] = d
            except (KeyError, TypeError, ValueError):
                continue

    def save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "messages": sorted(self.msgs.values(), key=lambda d: d["time"])}, f,
                          separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass

    def add(self, server: str, msgs: Iterable[Tuple[float, str]]) -> List[Tuple[float, str]]:
        """Adds messages; returns the ones that were new."""
        new = []
        with self.lock:
            for ts, text in msgs:
                k = (server.lower(), int(ts), text)
                if k not in self.msgs:
                    self.msgs[k] = {"server": server, "time": int(ts), "text": text}
                    new.append((ts, text))
            if new:
                self.save()
        return new

    def all(self) -> List[dict]:
        with self.lock:
            return list(self.msgs.values())


def merge_rows(feed: List[dict], log_events: List[dict], default_server: str = "") -> List[dict]:
    """Rows for the table, newest first.  Feed rows and log rows of the same event (same type and name within 3 minutes)
    become one row labelled with both sources; the 'slayed' and 'has been slain' feed lines become one row."""
    rows: List[dict] = []
    for d in feed:
        c = classify(d["text"])
        if not c:
            continue
        kind, name, who = c
        rows.append({"ts": float(d["time"]), "server": d["server"], "kind": kind, "name": name, "who": who,
                     "sources": {"server feed"}, "text": d["text"]})
    # join the two slaying lines
    joined: List[dict] = []
    for r in sorted(rows, key=lambda r: r["ts"]):
        if r["kind"] == "slain":
            twin = next((x for x in joined if x["kind"] == "slain" and x["server"] == r["server"]
                         and x["name"].lower() == r["name"].lower() and abs(x["ts"] - r["ts"]) <= 5), None)
            if twin is not None:
                twin["who"] = twin["who"] or r["who"]
                continue
        joined.append(r)
    for e in log_events:
        srv = e.get("server") or default_server
        twin = next((x for x in joined if x["kind"] == e["kind"] and x["name"].lower() == e["name"].lower()
                     and abs(x["ts"] - e["ts"]) <= 180 and (not srv or not x["server"] or x["server"].lower() == srv.lower())),
                    None)
        if twin is not None:
            twin["sources"].add("event log")
            if not twin["who"] and e.get("who") and e["kind"] != "warning":
                twin["who"] = e["who"]
            continue
        who = e.get("who", "")
        if e["kind"] == "warning":
            who = e.get("who", "")
        joined.append({"ts": e["ts"], "server": srv, "kind": e["kind"], "name": e["name"], "who": who,
                       "sources": {"event log"}, "text": ""})
    for r in joined:
        r["type"] = TYPES.get(r["kind"], r["kind"])
        r["source"] = " + ".join(s for s in ("server feed", "event log") if s in r["sources"])
    return sorted(joined, key=lambda r: -r["ts"])


class AreaFeed:
    """Keeps the local history up to date: fetch on request, never more often than every 5 minutes per server."""

    def __init__(self, path: str = "", fetch: Optional[Callable[[str], List[Tuple[float, str]]]] = None,
                 clock: Callable[[], float] = time.time, notify: Optional[Callable[[str, str], None]] = None,
                 alerts_on: Callable[[], bool] = lambda: False):
        self.history = AreaHistory(path)
        self.fetch = fetch                           # None: official feed through feed_url_for (tests pass their own)
        self.clock = clock
        self.urls: Callable[[], Dict[str, str]] = lambda: dict(DEFAULT_FEED_URLS)
        self.archive_base: Callable[[], str] = lambda: DEFAULT_ARCHIVE_BASE
        self.fetch_archive: Optional[Callable[[str, str], Tuple[Optional[float], str, List[Tuple[float, str]]]]] = fetch_archive
        self.fetch_index: Optional[Callable[[str], Tuple[Optional[float], Dict[str, dict]]]] = None
        self.last_sources: Dict[str, str] = {}
        self.archive_note = ""                       # why the shared archive was not used, if it was not
        self.notify = notify
        self.alerts_on = alerts_on
        self.last_fetch: Dict[str, float] = {}      # last attempt
        self.last_ok: Dict[str, float] = {}          # last successful fetch
        self.status = ""
        self.stamp = 0.0
        self._lock = threading.Lock()
        self._busy = False
        self._primed: set = set()
        # creatures already announced (e.g. from your own event log while online): name -> epoch
        self.recent_slain: Callable[[], List[Tuple[str, float]]] = lambda: []

    def due(self, servers: List[str]) -> bool:
        now = self.clock()
        return any(now - self.last_ok.get(s.lower(), 0.0) >= REFRESH_SECONDS
                   and now - self.last_fetch.get(s.lower(), 0.0) >= MIN_RETRY for s in servers)

    def refresh(self, servers: List[str], force: bool = False, background: bool = True):
        servers = [s for s in servers if s]
        if not servers or self._busy:
            return
        if not force:
            now = self.clock()
            servers = [s for s in servers if now - self.last_ok.get(s.lower(), 0.0) >= REFRESH_SECONDS
                       and now - self.last_fetch.get(s.lower(), 0.0) >= MIN_RETRY]
            if not servers:
                return
        if force:
            now = self.clock()
            servers = [s for s in servers if now - self.last_fetch.get(s.lower(), 0.0) >= 30.0]   # manual: at most every 30 s
            if not servers:
                return
        if background:
            threading.Thread(target=self._run, args=(servers,), name="AreaFeed", daemon=True).start()
        else:
            self._run(servers)

    def _archive_fresh(self, base: str, cache: Dict[str, object]) -> bool:
        """True when index.json can be read and its top-level "updated" is at most 60 minutes old."""
        if cache.get("base") != base:
            cache.clear()
            cache["base"] = base
            try:
                updated, servers = (self.fetch_index or fetch_index)(base)
            except Exception:                        # 404, offline
                updated, servers = None, {}
            cache["servers"] = servers
            cache["updated"] = updated
            cache["fresh"] = updated is not None and -300.0 <= self.clock() - updated <= ARCHIVE_MAX_AGE
        return bool(cache.get("fresh"))

    def _run(self, servers: List[str]):
        with self._lock:
            self._busy = True
            ok, fail, added = 0, [], 0
            index_cache: Dict[str, object] = {}       # index.json read at most once per refresh
            self.archive_note = ""
            try:
                for s in servers:
                    self.last_fetch[s.lower()] = self.clock()
                    msgs, source = None, ""
                    base = ""
                    try:
                        base = (self.archive_base() or "").strip()
                    except Exception:
                        base = ""
                    fresh = bool(base) and self.fetch_archive is not None and self._archive_fresh(base, index_cache)
                    if base and not fresh:
                        upd = index_cache.get("updated")
                        if upd is None:
                            self.archive_note = "shared archive not reachable"
                        else:
                            self.archive_note = "shared archive last updated %d min ago" % max(
                                0, int((self.clock() - float(upd)) // 60))
                    if fresh:
                        info = index_cache.get("servers", {}).get(s.strip().lower())
                        if not (isinstance(info, dict) and info.get("ok") is False):
                            try:
                                _upd, _srv, amsgs = self.fetch_archive(s, base)
                                if _upd is not None or amsgs:
                                    msgs, source = amsgs, "shared archive"
                            except Exception:        # 404, offline, bad file
                                pass
                    if msgs is None:
                        try:
                            msgs = self.fetch(s) if self.fetch is not None else fetch_feed(s, self.urls())
                            source = "official server feed"
                        except Exception:            # offline, timeout
                            fail.append(s)
                            continue
                    self.last_sources[s.lower()] = source
                    self.last_ok[s.lower()] = self.clock()
                    ok += 1
                    new = self.history.add(s.title() if s.islower() else s, msgs)
                    added += len(new)
                    if s.lower() in self._primed and self.alerts_on() and self.notify:
                        seen = set()
                        for ts, text in new:
                            c = classify(text)
                            if c and c[0] == "slain" and c[1].lower() not in seen and not any(
                                    n.lower() == c[1].lower() and abs(t - ts) <= 600 for n, t in self.recent_slain()):
                                seen.add(c[1].lower())
                                self.notify("Unique slain", "The %s has been slain on %s." % (c[1], s.title()))
                    self._primed.add(s.lower())
                when = time.strftime("%H:%M", time.localtime(self.clock()))
                self.status = "Server feed checked %s: %d new message%s." % (when, added, "" if added == 1 else "s")
                used = []
                for s2 in servers:
                    src = self.last_sources.get(s2.lower())
                    if src and src not in used and s2 not in fail:
                        used.append(src)
                if used:
                    self.status += "  Source: %s." % " and ".join(used)
                if self.archive_note and "shared archive" not in used:
                    self.status += "  (%s)" % self.archive_note
                if fail:
                    self.status += "  Could not read: %s." % ", ".join(fail)
                self.stamp = self.clock()
            finally:
                self._busy = False
