"""ToolsHub: wires the tools to the Controller's log events (every event the tailer reads)."""
from __future__ import annotations

import hashlib
import os
import threading
import time
from typing import Callable, List

from ..events import Event
from .alerts import AlertRules
from .market import MarketLog
from .session import SessionStats
from .skills import SkillTracker
from .store import tools_dir
from .timers import TimerManager


class ToolsHub:
    def __init__(self, base: str = "", clock: Callable[[], float] = time.time, persist: bool = True,
                 sound: Callable[[], None] = None, me: str = "", skill_source: str = ""):
        d = tools_dir(base) if persist else ""
        p = (lambda n: os.path.join(d, n)) if d else (lambda n: "")
        self.clock = clock
        self.sound = sound or (lambda: None)
        self.listeners: List[Callable[[str, str], None]] = []      # GUI popups (title, text) - called on the caller's thread
        self._data_dir = d
        self.skill_source = skill_source
        self.skills = self._skill_tracker(skill_source)
        self.timers = TimerManager(p("timers.json"), clock, notify=self._timer_fired)
        self.alerts = AlertRules(p("alerts.json"), clock, notify=self._alert_fired)
        self.alerts.me = me
        self.session = SessionStats(clock)
        self.market = MarketLog(p("market.json"), clock)
        self._lock = threading.Lock()

    def _skill_tracker(self, source):
        path = ""
        if self._data_dir and source:
            key = hashlib.sha256(os.fsencode(os.path.normcase(os.path.abspath(source)))).hexdigest()
            path = os.path.join(self._data_dir, "skills-" + key + ".json")
            legacy = os.path.join(self._data_dir, "skills.json")
            if not os.path.exists(path) and os.path.exists(legacy):
                marker = legacy + ".migrated"
                if not os.path.exists(marker):             # first start after 2.4.0: keep the history from the shared file,
                    try:                                   # once, for the log folder opened first (it cannot say whose it was)
                        import shutil
                        shutil.copy2(legacy, path)
                        with open(marker, "w") as f:
                            f.write("")
                    except OSError:
                        pass
        return SkillTracker(path, self.clock)

    def set_character(self, name: str, source: str = ""):
        """Another character's logs are now followed: the PM alert ignores that character's own lines and the session starts over."""
        with self._lock:
            if source != self.skill_source:
                self.skills.save(force=True)
                self.skills = self._skill_tracker(source)
                self.skill_source = source
            self.alerts.me = name
            self.session.reset()

    def _popup(self, title: str, text: str):
        for fn in list(self.listeners):
            try:
                fn(title, text)
            except Exception:
                pass

    def _timer_fired(self, title: str, text: str):
        self.sound(); self._popup(title, text)

    def _alert_fired(self, title: str, text: str, sound: bool, popup: bool):
        if sound:
            self.sound()
        if popup:
            self._popup(title, text)

    def feed(self, ev: Event):
        """Called on the log-tailer thread for every event.  Never raises."""
        with self._lock:
            for fn in (self.skills.feed, self.timers.feed, self.alerts.feed, self.session.feed, self.market.feed):
                try:
                    fn(ev)
                except Exception:
                    pass

    def backfill(self, log_dir: str) -> int:
        with self._lock:
            if self.skill_source != log_dir:
                return 0
            try:
                return self.skills.backfill(log_dir)
            except Exception:
                return 0

    def backfill_market(self, log_dir: str) -> int:
        with self._lock:
            try:
                return self.market.backfill(log_dir)
            except Exception:
                return 0

    def tick(self):
        with self._lock:
            try:
                self.timers.tick()
            except Exception:
                pass
            try:
                self.skills.save()
                if self.market.file.dirty and self.clock() - self.market.file._saved >= self.market.file.every:
                    self.market.flush()
            except Exception:
                pass

    def shutdown(self):
        with self._lock:
            self.skills.save(force=True)
            self.market.flush()
