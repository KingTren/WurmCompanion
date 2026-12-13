"""Fetch / cache / refresh for the Info tab.  Network only, read-only; never talks to the game client."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Callable, List, Optional

from .calendar import CREDIT, SPEED, Anchor, harvest_windows, parse_time_text, season_at
from .currency import Currency, HINT as CURRENCY_HINT, apply_update, parse_line_text, scan_log_dir
from .population import Population, parse_official_html, parse_official_xml, parse_wurmnode_json


OFFICIAL_HOSTS = (
    "https://cadence.game.wurmonline.com/battles/stats.xml",
    "https://jenn001.game.wurmonline.com/battles/stats.xml",
    "https://harmony.game.wurmonline.com/battles/stats.xml",
    "https://cadence.game.wurmonline.com/battles/stats.html",
    "https://jenn001.game.wurmonline.com/battles/stats.html",
)
WURMNODE_STATUS = "https://www.wurmnode.com/api/v1/serverstatus"
from wurmcompanion import __version__
from .. import net
USER_AGENT = "WurmCompanion/%s (desktop; Info tab)" % __version__
REFRESH_SECONDS = 180.0
TOLERANCE_REAL = 120.0        # a later Wurm-time reading within 2 real minutes (16 Wurm minutes) of the running clock agrees
MAX_CHECKS = 20
MAX_HARVEST = 50
MIN_REFRESH = 120.0
TIMEOUT = 10.0


def cache_path(base: str = "") -> str:
    if not base:
        from .. import paths
        base = paths.user_data_dir()
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "info_cache.json")


def _http_get(url: str, timeout: float = TIMEOUT) -> bytes:
    from .. import paths as _paths
    req = urllib.request.Request(url, headers={"User-Agent": _paths.user_agent("(desktop; Info tab)"), "Accept": "*/*"})
    with net.urlopen(req, timeout=timeout) as r:
        return r.read()


class InfoService:
    def __init__(self, base: str = "", fetch: Optional[Callable[[str], bytes]] = None, clock=time.time,
                 persist: bool = True):
        self.base = base
        self.fetch = fetch or _http_get
        self.clock = clock
        self.persist = persist
        self.population: Optional[Population] = None
        self.anchor: Optional[Anchor] = None
        self.currency: Optional[Currency] = None
        self.error: str = ""
        self.offline: bool = False
        self.checks: List[dict] = []          # sanity checks of later Wurm-time readings against the running anchor
        self.harvest_log: List[dict] = []     # harvest log lines seen, with what the calendar predicted at that time
        if persist:
            self._load()

    def _load(self):
        try:
            with open(cache_path(self.base), "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(d.get("population"), dict):
            self.population = Population.from_dict(d["population"])
        self.anchor = Anchor.from_dict(d.get("anchor") or {})
        self.checks = [c for c in (d.get("checks") or []) if isinstance(c, dict)][-MAX_CHECKS:]
        self.harvest_log = [c for c in (d.get("harvest_log") or []) if isinstance(c, dict)][-MAX_HARVEST:]
        self.currency = Currency.from_dict(d.get("currency") or {})

    def save(self):
        if not self.persist:
            return
        data = {"population": self.population.to_dict() if self.population else None,
                "anchor": self.anchor.to_dict() if self.anchor else None,
                "currency": self.currency.to_dict() if self.currency else None,
                "checks": self.checks[-MAX_CHECKS:],
                "harvest_log": self.harvest_log[-MAX_HARVEST:]}
        p = cache_path(self.base)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, p)

    def note_log_time(self, text: str, when: Optional[float] = None) -> bool:
        """Use an _Event 'It is ...' line as a clock anchor (the line just arrived, or its reconstructed time)."""
        w = parse_time_text(text)
        if not w:
            return False
        self._set_anchor(Anchor(w.absolute, self.clock() if when is None else when, "log"))
        try:
            self.save()
        except OSError:
            pass
        return True

    def note_currency(self, text: str, when: Optional[float] = None) -> bool:
        """Fold one _Event currency line (bank / marks / rift / word-form bank update)."""
        got = parse_line_text(text)
        if not got:
            return False
        when = self.clock() if when is None else when
        self.currency = apply_update(self.currency, got[0], got[1], when)
        try:
            self.save()
        except OSError:
            pass
        return True

    def seed_currency(self, log_dir: str) -> bool:
        """If the event log has a later reading than the cache (or the cache is empty), take it.  Read-only on logs."""
        found = scan_log_dir(log_dir)
        if not found:
            return False
        have = self.currency.as_of() if self.currency else 0.0
        if found.as_of() < have:
            return False
        self.currency = found
        try:
            self.save()
        except OSError:
            pass
        return True

    def _set_anchor(self, a: Anchor):
        """One anchor runs the clock.  A later reading is only a sanity check: if it agrees within TOLERANCE_REAL seconds
        (real time) the anchor is kept; if it disagrees by more, the clock resyncs to the new reading and the check is
        recorded so the Info tab can warn.  A reading older than the anchor is ignored."""
        if self.anchor is None:
            self.anchor = a
            return
        if a.real + 1 < self.anchor.real:
            return
        diff = (a.wurm - self.anchor.wurm_at(a.real)) / SPEED      # real seconds the new reading is ahead (+) or behind (-)
        agree = abs(diff) <= TOLERANCE_REAL
        self.checks.append({"real": a.real, "source": a.source, "diff": diff, "agree": agree, "resynced": not agree})
        del self.checks[:-MAX_CHECKS]
        if not agree:
            self.anchor = a

    def last_check(self) -> Optional[dict]:
        return self.checks[-1] if self.checks else None

    def note_harvest(self, kind_value: str, text: str, what: str = "", when: Optional[float] = None) -> None:
        """Record a harvest log line together with the calendar's prediction at that moment (confirmation, not a guess)."""
        now = self.clock() if when is None else when
        predicted = []
        if self.anchor:
            from .calendar import harvest_windows
            predicted = [w.name for w in harvest_windows(self.anchor, now, horizon_days=0) if w.state(now) == "now"]
        self.harvest_log.append({"real": now, "kind": kind_value, "text": text[:200], "what": what,
                                 "predicted": predicted})
        del self.harvest_log[:-MAX_HARVEST]
        try:
            self.save()
        except OSError:
            pass

    def due(self, force: bool = False) -> bool:
        if force or self.population is None:
            return True
        return self.clock() - (self.population.fetched_at or 0) >= (MIN_REFRESH if force else REFRESH_SECONDS)

    def refresh(self, force: bool = False) -> bool:
        """Fetch official stats (XML then HTML); fall back to WurmNode JSON.  Returns True if population was updated."""
        if not self.due(force):
            return False
        now = self.clock()
        errors = []
        for url in OFFICIAL_HOSTS:
            try:
                raw = self.fetch(url).decode("utf-8", "replace")
                pop = parse_official_xml(raw) if url.endswith(".xml") or raw.lstrip().startswith("<?xml") else parse_official_html(raw)
                if not pop.servers:
                    raise ValueError("no servers in the response")
                pop.fetched_at = now
                pop.host = url
                pop.source = "official"
                self.population = pop
                self.error = ""
                self.offline = False
                w = parse_time_text(pop.wurm_time)
                if w:
                    self._set_anchor(Anchor(w.absolute, now, "official"))
                self.save()
                return True
            except Exception as e:
                errors.append("%s: %s" % (url.split("/")[2], _why(e)))
        try:
            raw = self.fetch(WURMNODE_STATUS).decode("utf-8", "replace")
            pop = parse_wurmnode_json(raw)
            if not pop.servers:
                raise ValueError("no servers in the response")
            pop.fetched_at = now
            pop.host = WURMNODE_STATUS
            self.population = pop
            self.error = "Official stats unreachable (%s); using WurmNode (does not list Jackal / Guidance / Haven / Epic cluster)." % "; ".join(errors[:2])
            self.offline = False
            # wurmtime in this feed uses its own epoch (see research); do not use it as a clock anchor.
            self.save()
            return True
        except Exception as e:
            errors.append("wurmnode: %s" % _why(e))
        self.error = "Could not refresh players online (%s)." % "; ".join(errors[:3])
        self.offline = True
        return False

    def snapshot(self, now: Optional[float] = None) -> dict:
        now = self.clock() if now is None else now
        a = self.anchor
        cur = nxt = ""
        nxt_at = 0.0
        date = ""
        harvests = []
        if a:
            from .calendar import from_absolute
            date = from_absolute(a.wurm_at(now)).text()
            cur, nxt, nxt_at = season_at(a, now)
            harvests = harvest_windows(a, now)
        return {
            "now": now,
            "date": date,
            "season": cur,
            "next_season": nxt,
            "next_season_at": nxt_at,
            "harvests": harvests,
            "population": self.population,
            "anchor": a,
            "anchor_age": (now - a.real) if a else None,
            "check": self.last_check(),
            "harvest_log": list(self.harvest_log[-5:]),
            "error": self.error,
            "offline": self.offline,
            "credit": CREDIT,
            "currency": self.currency,
            "currency_hint": CURRENCY_HINT,
        }


def _why(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return "HTTP %s" % e.code
    if isinstance(e, urllib.error.URLError):
        if net.is_cert_error(e):
            return net.cert_error_text(e)
        return str(getattr(e, "reason", e))
    return str(e)
