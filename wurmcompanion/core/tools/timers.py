"""Timers + alarms.  Absolute due times (survive an app restart), optional repeat, optional log trigger (regex that (re)starts
the timer when a line from YOUR log matches; '{1}' in the name is replaced by the first regex group).

Preset durations are ESTIMATES - Wurm does not print a 'done' line for most of them; adjust to your own experience:
* Forge fuel:   Wurmpedia 'Forge': a QL74 forge burns ~2 h 40 min on 20 kg of fuel, QL60 ~30 min on 1 kindling. Default 2 h.
                Trigger (VERIFIED): 'The fire within the forge (...) is starting to fade.' -> 'Forge: add fuel' now-alarm.
* Crops:        Wurmpedia 'Farming': 'several real-life days', tend about once a day. Defaults: tend 24 h, ripe 72 h (estimate).
* Animal care:  'You have now tended to <animal> and he/she seems pleased.' (VERIFIED) -> 24 h timer per animal (estimate).
* Breeding:     no pregnancy wording in your logs; manual timer, default 72 h (estimate).
* Food decay:   manual, default 24 h (estimate; food bins on a deed stop decay).
"""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional

from ..events import Event
from .store import JsonFile

PRESETS = [
    dict(name="Forge fuel", seconds=2 * 3600, repeat=False, trigger="", note="estimate (Wurmpedia: QL74 forge ~2h40 on 20 kg)"),
    dict(name="Forge: add fuel", seconds=0, repeat=False, trigger=r"^The fire within the forge(?: \(.*?\))? is starting to fade\.",
         note="VERIFIED log line - alarm right away"),
    dict(name="Tend crops", seconds=24 * 3600, repeat=True, trigger="", note="estimate: about once a real day"),
    dict(name="Crops ripe", seconds=72 * 3600, repeat=False, trigger="", note="estimate: 'several days' (Wurmpedia)"),
    dict(name="Care for {1}", seconds=24 * 3600, repeat=False, trigger=r"^You have now tended to (.+?) and (?:he|she|it) seems pleased\.",
         note="VERIFIED trigger; 24 h is an estimate"),
    dict(name="Breeding: birth due", seconds=72 * 3600, repeat=False, trigger="", note="estimate - no pregnancy line in your logs"),
    dict(name="Food decay check", seconds=24 * 3600, repeat=True, trigger="", note="estimate"),
]


@dataclass
class Timer:
    name: str
    seconds: float
    repeat: bool = False
    trigger: str = ""                  # regex on your own event-log lines; empty = manual
    note: str = ""
    due: float = 0.0                   # epoch; 0 = not running
    fired: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    template: bool = False             # a trigger template: each match creates its own timer named from the match

    def remaining(self, now: float) -> Optional[float]:
        return None if not self.due else self.due - now


class TimerManager:
    def __init__(self, path: str = "", clock: Callable[[], float] = time.time, notify: Callable[[str, str], None] = lambda t, x: None):
        self.clock, self.notify = clock, notify
        self.file = JsonFile(path, clock, every=0.0)
        self.timers: List[Timer] = []
        self.stamp = 0.0
        for d in (self.file.load({}) if path else {}).get("timers", []):
            try:
                self.timers.append(Timer(**d))
            except TypeError:
                pass

    def save(self):
        self.file.dirty = True
        self.file.maybe_save(lambda: {"version": 1, "timers": [asdict(t) for t in self.timers]}, force=True)
        self.stamp = self.clock()

    def add(self, name: str, seconds: float, repeat: bool = False, trigger: str = "", note: str = "", start: bool = True) -> Timer:
        if trigger:
            re.compile(trigger)                              # bad regex -> re.error for the UI
        t = Timer(name, float(seconds), repeat, trigger, note, template="{1}" in name and bool(trigger))
        if start and not trigger:
            t.due = self.clock() + t.seconds
        self.timers.append(t)
        self.save()
        return t

    def add_preset(self, i: int) -> Timer:
        p = PRESETS[i]
        return self.add(p["name"], p["seconds"], p["repeat"], p["trigger"], p["note"])

    def start(self, tid: str):
        for t in self.timers:
            if t.id == tid:
                t.due, t.fired = self.clock() + t.seconds, False
        self.save()

    def stop(self, tid: str):
        for t in self.timers:
            if t.id == tid:
                t.due, t.fired = 0.0, False
        self.save()

    def remove(self, tid: str):
        self.timers = [t for t in self.timers if t.id != tid]
        self.save()

    def feed(self, ev: Event) -> int:
        """Log trigger: (re)start matching timers.  Template timers ('{1}') create/restart one timer per match."""
        if ev.source != "event":
            return 0
        n = 0
        for t in list(self.timers):
            if not t.trigger:
                continue
            m = re.search(t.trigger, ev.text)
            if not m:
                continue
            n += 1
            if t.template:
                name = t.name.replace("{1}", (m.group(1) if m.groups() else "").strip())
                child = next((c for c in self.timers if c.name == name and not c.template), None)
                if child is None:
                    child = Timer(name, t.seconds, t.repeat, "", "from: " + t.name)
                    self.timers.append(child)
                child.due, child.fired = self.clock() + child.seconds, False
            else:
                t.due, t.fired = self.clock() + t.seconds, False
        if n:
            self.save()
        return n

    def tick(self) -> List[Timer]:
        """Fire due timers (notify once; repeat ones restart).  Returns the timers fired now."""
        now = self.clock()
        fired = []
        for t in self.timers:
            if t.due and not t.fired and now >= t.due:
                fired.append(t)
                self.notify("Timer: %s" % t.name, t.note or "time is up")
                if t.repeat and t.seconds > 0:
                    t.due = now + t.seconds
                else:
                    t.fired = True
        if fired:
            self.save()
        return fired
