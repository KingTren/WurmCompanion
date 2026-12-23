"""Log alerts: sound + popup when a line from YOUR log matches a rule.  Independent of anything else.  Message text of private/chat lines is never stored: an alert for a
PM records only the sender and time.

Built-in rules (status of the wording):
* Private message received     - PM log files (VERIFIED format)
* Unique / dragon slain        - 'The venerable diseased black dragon has been slain.' (VERIFIED, one line in your logs)
* Forge fire fading            - VERIFIED
* You must rest                - VERIFIED
* Moment of inspiration        - 'You have a moment of inspiration...' (VERIFIED, sample event log + events.py)
* Custom                       - any regex you add
"""
from __future__ import annotations

import collections
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable, Deque, List

from ..events import Event, Kind
from .store import JsonFile


@dataclass
class Rule:
    name: str
    pattern: str = ""                  # regex on the line text ('' + source 'pm' = any private message)
    source: str = "event"              # event | pm | chat | any
    enabled: bool = True
    sound: bool = True
    popup: bool = True
    cooldown: float = 30.0             # seconds between two alerts of the same rule
    verified: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])


DEFAULT_RULES = [
    Rule("Private message received", "", "pm", verified=True, cooldown=5),
    Rule("Unique / dragon slain", r"^The .+ has been slain\.$", "event", verified=True),
    Rule("Forge fire fading", r"^The fire within the forge(?: \(.*?\))? is starting to fade\.", "event", verified=True),
    Rule("You must rest", r"^You must rest\.$", "event", verified=True, enabled=False),
    Rule("Moment of inspiration", r"^You have a moment of inspiration", "event", verified=True, cooldown=5),
]
# Built-in rules added after the first release of the alerts file.  Each is added once to an existing alerts.json
# (recorded in "added_defaults"), so a user who removes it does not get it back, and the user's own rules are untouched.
LATER_DEFAULTS = ["Moment of inspiration"]


@dataclass
class Fired:
    ts: float
    rule: str
    text: str                          # the line, or 'from <sender>' for PM/chat (never the message text)


class AlertRules:
    def __init__(self, path: str = "", clock: Callable[[], float] = time.time, notify: Callable[[str, str, bool, bool], None] = None):
        self.clock = clock
        self.notify = notify or (lambda title, text, sound, popup: None)
        self.file = JsonFile(path, clock, every=0.0)
        d = self.file.load({}) if path else {}
        if not isinstance(d, dict):
            d = {}
        self._had_file = bool(d.get("rules"))
        self._added_defaults = [x for x in d.get("added_defaults", []) if isinstance(x, str)]
        self.rules: List[Rule] = []
        for r in d.get("rules", []):
            try:
                self.rules.append(Rule(**r))
            except TypeError:
                pass
        # drop the guessed default rules shipped by earlier versions (never verified against a log line)
        self.rules = [r for r in self.rules if "(UNVERIFIED wording)" not in r.name]
        if not self.rules:
            self.rules = [Rule(**asdict(r)) for r in DEFAULT_RULES]
            self._added_defaults = list(LATER_DEFAULTS)
        elif self._had_file:
            changed = False
            for dflt in DEFAULT_RULES:
                if dflt.name not in LATER_DEFAULTS or dflt.name in self._added_defaults:
                    continue
                if not any(r.name == dflt.name for r in self.rules):
                    self.rules.append(Rule(**asdict(dflt)))
                self._added_defaults.append(dflt.name)
                changed = True
            if changed and path:
                self.save()
        self.history: Deque[Fired] = collections.deque(maxlen=200)
        self._last = {}
        self._rx = {}

    def save(self):
        self.file.dirty = True
        self.file.maybe_save(lambda: {"version": 1, "rules": [asdict(r) for r in self.rules],
                                      "added_defaults": list(self._added_defaults)}, force=True)

    def add(self, name: str, pattern: str, source: str = "event") -> Rule:
        re.compile(pattern)
        r = Rule(name, pattern, source)
        self.rules.append(r); self.save()
        return r

    def _match(self, r: Rule, ev: Event) -> bool:
        src = "pm" if ev.source == "pm" else ("chat" if ev.kind == Kind.CHAT else ev.source)
        if r.source != "any" and r.source != src:
            return False
        if src == "pm":
            sender = (ev.data.get("sender") or "").strip().lower()
            if sender in ("system", "server") or ev.text.strip().lower() == "chat opened.":
                return False
            me = getattr(self, "me", "").lower()
            if me and sender == me:
                return False
        if not r.pattern:
            return src in ("pm", "chat")
        rx = self._rx.get(r.pattern)
        if rx is None:
            try:
                rx = self._rx[r.pattern] = re.compile(r.pattern)
            except re.error:
                return False
        text = ev.data.get("message", ev.text) if src in ("pm", "chat") else ev.text
        return bool(rx.search(text))

    def feed(self, ev: Event) -> int:
        n = 0
        now = self.clock()
        for r in self.rules:
            if not r.enabled or not self._match(r, ev):
                continue
            if now - self._last.get(r.id, -1e18) < r.cooldown:
                continue
            self._last[r.id] = now
            if ev.source == "pm" or ev.kind == Kind.CHAT:
                who = ev.data.get("sender") or ev.data.get("partner") or "someone"
                text = "from %s" % who
            else:
                text = ev.text
            self.history.append(Fired(now, r.name, text))
            self.notify(r.name, text, r.sound, r.popup)
            n += 1
        return n
