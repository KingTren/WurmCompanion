"""Glue between the Companion window, the log tailer and the read-only tools (no Qt imports, never sends input).

It offers exactly what the shared tabs (Info, Map, Deed, Tools, Log source) ask of a controller; every part of it only READS: the
user's own log files, public web pages the user asked for, and the user's own deed plan exports."""
from __future__ import annotations

import os
import threading
import time
from typing import Callable, Deque, List, Optional

import collections

from wurmcompanion.core import logsource
from wurmcompanion.core.alarm import play_alarm
from wurmcompanion.core.events import Event, Kind
from wurmcompanion.core.logtail import LogTailer
from wurmcompanion.core.tools import ToolsHub

from .settings import CompanionSettings


class CompanionController:
    def __init__(self, settings: CompanionSettings, save: bool = True, log_dir_override: str = "", settings_path: str = ""):
        self.settings = settings
        self.save_enabled = save
        self.settings_path = settings_path
        self.log_dir_override = log_dir_override
        self.tailer: Optional[LogTailer] = None
        self.notices: Deque[str] = collections.deque(maxlen=50)
        self.last_event_time = 0.0
        self.event_count = 0
        self.listeners: List[Callable[[Event], None]] = []             # every log event (tools, info, the map's "I'm here")
        self.log_source_listeners: List[Callable] = []                  # called (no args) after the log source changed or was removed
        self._deed_plan = None
        self._deed_tried = False
        from wurmcompanion.core import alarm as _alarm
        _alarm.set_muted(bool(settings.mute_sounds))
        self.tools = ToolsHub(persist=save, sound=self._tools_sound, me=settings.character, skill_source=self.log_dir)
        self.listeners.append(self.tools.feed)
        from wurmcompanion.core.journal import JournalHub
        from wurmcompanion.core.tools.store import tools_dir
        self.journal = JournalHub(os.path.join(tools_dir(), "journal.json") if save else "", notify=self._journal_notice)
        from wurmcompanion.core import areafeed as _areafeed
        self.journal.area_feed.urls = lambda: _areafeed.feed_urls(self.settings.area_feed_urls)
        self.journal.area_feed.archive_base = lambda: self.settings.area_archive_base
        self.listeners.append(self.journal.feed)
        from wurmcompanion.core.animal_husbandry import AnimalHusbandry, default_path
        self.animal_husbandry = AnimalHusbandry(default_path() if save else "")
        self.listeners.append(self.animal_husbandry.feed)
        from wurmcompanion.core.info.service import InfoService
        self.info = InfoService(persist=save)

        def _info_feed(ev, _k=Kind):
            if ev.kind == _k.WURM_TIME:
                self.info.note_log_time(ev.text)
            elif ev.kind in (_k.FARM_HARVEST_OK, _k.FARM_NOT_READY, _k.FARM_HARVEST_EARLY):
                self.info.note_harvest(ev.kind.value, ev.text, str(ev.data.get("what") or ""))
            elif ev.kind in (_k.BANK_BALANCE, _k.MARKS, _k.RIFT_POINTS, _k.BANK_NOW, _k.BANK_EMPTY):
                self.info.note_currency(ev.text)
        self.listeners.append(_info_feed)
        if save and self.log_dir:
            try:
                self.info.seed_currency(self.log_dir)
            except OSError:
                pass

    # ------------------------------------------------------------ lifecycle
    @property
    def log_dir(self) -> str:
        return self.log_dir_override or self.settings.log_dir

    def start_services(self):
        self.restart_tailer()
        if self.settings.tools_backfill:
            self.backfill_skills(background=True)
        self.backfill_journal(background=True)
        self.backfill_animal_husbandry(background=True)

    def backfill_animal_husbandry(self, background: bool = True):
        """Rebuild Animal Husbandry's log data from your own _Event logs."""
        d = self.log_dir
        if background:
            threading.Thread(target=self.animal_husbandry.backfill, args=(d,), name="AnimalHusbandryBackfill",
                             daemon=True).start()
        else:
            self.animal_husbandry.backfill(d)

    def _journal_notice(self, title: str, text: str):
        """A friend logged in / a deed disband warning: same sound and popup path as the Tools alerts."""
        try:
            self.tools._alert_fired(title, text, True, True)
        except Exception:
            pass

    def backfill_journal(self, background: bool = True):
        """Rebuild the Journal from your own _Event and _Friends logs."""
        d = self.log_dir
        if not d or not os.path.isdir(d):
            return
        if background:
            threading.Thread(target=self._journal_backfill, args=(d,), name="JournalBackfill", daemon=True).start()
        else:
            self._journal_backfill(d)

    def _journal_backfill(self, d: str):
        try:
            self.journal.backfill(d)
        except Exception:
            pass
        self.refresh_area_feed()

    def _tools_sound(self):
        if self.settings.tools_sound:
            play_alarm(pattern=[(880, 160), (1320, 160)] * 2)

    def shutdown(self):
        if self.tailer:
            self.tailer.stop()
            self.tailer = None
        try:
            self.tools.shutdown()
        except Exception:
            pass
        self.save()

    def save(self):
        if self.save_enabled:
            try:
                self.settings.save(self.settings_path)
            except OSError as e:
                self.notices.append("could not save settings: %s" % e)

    # ------------------------------------------------------------ log reading
    def _on_event(self, ev: Event):
        self.last_event_time = time.time()
        self.event_count += 1
        for fn in list(self.listeners):
            try:
                fn(ev)
            except Exception:
                pass

    def restart_tailer(self):
        if self.tailer:
            self.tailer.stop()
            self.tailer = None
        d = self.log_dir
        if d:
            if os.path.isdir(d):
                self.tailer = LogTailer(d, self._on_event, watch_pm=True, channels=self.journal.CHANNELS)
                self.tailer.start()
            else:
                self.notices.append("Log folder not found: %s" % d)

    def backfill_skills(self, background: bool = True):
        """Read the old _Skills logs (your own log files only) into the skill history."""
        d = self.log_dir
        if not d or not os.path.isdir(d):
            return 0
        if background:
            threading.Thread(target=self.tools.backfill, args=(d,), name="SkillBackfill", daemon=True).start()
            return -1
        return self.tools.backfill(d)

    def backfill_market(self) -> int:
        """Import merchant charges / upkeep / delivery lines from your old _Event logs (own log files only)."""
        d = self.log_dir
        if not d or not os.path.isdir(d):
            return 0
        return self.tools.backfill_market(d)

    def switch_log_source(self, wurm_dir: str, character: str, save: bool = True) -> "logsource.LogCheck":
        """Follow another Wurm folder / character.  Nothing changes when the choice is invalid (the returned check says why)."""
        chk = logsource.check(wurm_dir, character)
        if not chk.ok:
            return chk
        old = self.tailer
        try:
            def on_new_event(event):
                if self.tailer is new:
                    self._on_event(event)
            new = LogTailer(chk.log_dir, on_new_event, watch_pm=True, channels=self.journal.CHANNELS)
            new.start()
        except Exception as e:
            chk.ok, chk.error = False, "Could not start reading %s: %s" % (chk.log_dir, e)
            return chk
        s = self.settings
        s.wurm_dir, s.character = chk.wurm_dir, chk.character
        self.log_dir_override = ""
        if old:
            old.stop()
        self.tools.set_character(chk.character, chk.log_dir)
        self.tailer = new
        self.animal_husbandry.backfill(self.log_dir)
        self.event_count = 0
        self.last_event_time = 0.0
        self.backfill_journal(background=True)
        if self.settings.tools_backfill:
            self.backfill_skills(background=True)
        if save:
            self.save()
        self.notices.append("Now reading the logs of %s (%s)" % (chk.character, chk.log_dir))
        self._log_source_changed()
        return chk

    def clear_log_source(self, save: bool = True):
        """Forget a stale choice: stop following any folder and blank wurm_dir / character."""
        if self.tailer:
            self.tailer.stop()
            self.tailer = None
        s = self.settings
        s.wurm_dir, s.character = "", ""
        self.log_dir_override = ""
        self.tools.set_character("")
        if save:
            self.save()
        self.notices.append("Log folder removed - choose one in 'Log source'")
        self._log_source_changed()

    def _log_source_changed(self):
        for fn in list(self.log_source_listeners):
            try:
                fn()
            except Exception:
                pass

    # ------------------------------------------------------------ deed plan import (read-only)
    def wurm_folder(self) -> str:
        """The Wurm folder used to look for deed.*.MAP exports: the configured one, else the first one found."""
        d = (self.settings.wurm_dir or "").strip().strip('"')
        if d and os.path.isdir(d):
            return d
        if self.save_enabled:                        # real runs only; tests never go looking in the home folder
            try:
                from wurmcompanion.core import discovery
                c = discovery.candidate_wurm_dirs()
                if c:
                    return c[0]
            except Exception:
                pass
        return d

    def current_deed(self):
        """The deed plan in use: the last one opened, else the newest export found (loaded once, never raises)."""
        if self._deed_plan is None and not self._deed_tried:
            self._deed_tried = True
            try:
                from wurmcompanion.core import deedplan
                pick = deedplan.pick_default(deedplan.list_deed_files(self.wurm_folder()), self.settings.deed_file)
                if pick:
                    self._deed_plan = deedplan.load_file(pick.path)
            except Exception as e:
                self.notices.append("deed plan not loaded: %s" % e)
        return self._deed_plan

    def set_deed(self, plan) -> None:
        self._deed_plan = plan
        self._deed_tried = True
        if plan is not None and plan.path and self.settings.deed_file != plan.path:
            self.settings.deed_file = plan.path
            self.save()

    # ---------------------------------------------------------------- Area events: official server message feed
    def area_servers(self) -> List[str]:
        from wurmcompanion.core.areafeed import feed_urls
        if self.journal.user.get("area_all_servers"):
            return list(feed_urls(self.settings.area_feed_urls))
        srv = self.journal.area.server
        return [srv] if srv else []

    def refresh_area_feed(self, force: bool = False):
        """Fetch the official server message feed(s), at most once every 5 minutes per server."""
        try:
            self.journal.area_feed.refresh(self.area_servers(), force=force)
        except Exception:
            pass
