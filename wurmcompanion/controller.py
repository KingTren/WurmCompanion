"""Glue between the Companion window, the log tailer and the read-only tools (no Qt imports, never sends input).

It offers exactly what the shared tabs (Info, Map, Deed, Tools, Log source) ask of a controller; every part of it only READS: the
user's own log files, public web pages the user asked for, and the user's own deed plan exports.

Several characters can be watched at the same time in this one window.  Each watched character has its own live
"bundle" (log tailer, tools hub, journal, animal husbandry).  `tools`, `journal`, `animal_husbandry` and `tailer` always
mean the bundle of the character currently shown, so the tabs keep working unchanged; the other watched characters keep
reading their logs in the background."""
from __future__ import annotations

import os
import threading
import time
from typing import Callable, Deque, Dict, List, Optional

import collections

from wurmcompanion.core import logsource
from wurmcompanion.core.alarm import play_alarm
from wurmcompanion.core.events import Event, Kind
from wurmcompanion.core.logtail import LogTailer
from wurmcompanion.core.tools import ToolsHub

from .settings import CompanionSettings


class CharacterBundle:
    """Everything that belongs to one watched character."""

    def __init__(self, name: str, log_dir: str, tools: ToolsHub, journal, animal_husbandry, data_dir: str = ""):
        self.name = name
        self.log_dir = log_dir
        self.tools = tools
        self.journal = journal
        self.animal_husbandry = animal_husbandry
        self.data_dir = data_dir
        self.tailer: Optional[LogTailer] = None
        self.event_count = 0
        self.last_event_time = 0.0
        self.started = False

    def stop(self):
        if self.tailer:
            self.tailer.stop()
            self.tailer = None
        try:
            self.tools.shutdown()
        except Exception:
            pass


class _ActiveView:
    """Attribute access goes to the bundle of the character currently shown (looked up on every access)."""

    def __init__(self, ctl: "CompanionController", attr: str):
        object.__setattr__(self, "_ctl", ctl)
        object.__setattr__(self, "_attr", attr)

    def _target(self):
        return getattr(object.__getattribute__(self, "_ctl").active_bundle(), object.__getattribute__(self, "_attr"))

    def __getattr__(self, name):
        return getattr(self._target(), name)

    def __setattr__(self, name, value):
        setattr(self._target(), name, value)

    def __repr__(self):
        return "<active %s: %r>" % (object.__getattribute__(self, "_attr"), self._target())


class CompanionController:
    def __init__(self, settings: CompanionSettings, save: bool = True, log_dir_override: str = "", settings_path: str = ""):
        self.settings = settings
        self.save_enabled = save
        self.settings_path = settings_path
        self.log_dir_override = log_dir_override
        self.notices: Deque[str] = collections.deque(maxlen=50)
        self.listeners: List[Callable[[Event], None]] = []             # every log event of the SHOWN character (info, the map's "I'm here")
        self.log_source_listeners: List[Callable] = []                  # called (no args) after the log source changed or was removed
        self.alert_listeners: List[Callable[[str, str], None]] = []      # timer / alert / journal popups of EVERY watched character
        self._deed_plan = None
        self._deed_tried = False
        from wurmcompanion.core import alarm as _alarm
        _alarm.set_muted(bool(settings.mute_sounds))
        settings.normalize_watched()
        self.bundles: Dict[str, CharacterBundle] = {}                  # character name (lower case) -> bundle
        self._legacy_owner = ""
        self._data_root = ""
        if save:
            try:
                from wurmcompanion.core import characters as _chars
                from wurmcompanion.core.tools.store import tools_dir
                # a separate --settings-file keeps its character data next to it
                self._data_root = os.path.dirname(tools_dir())
                if settings_path and os.path.normcase(os.path.dirname(os.path.abspath(settings_path))) != \
                        os.path.normcase(os.path.abspath(self._data_root)):
                    self._data_root = os.path.dirname(os.path.abspath(settings_path))
                self._legacy_owner = _chars.legacy_owner(self._data_root, settings.character)
            except Exception as e:
                self.notices.append("character data folders not available: %s" % e)
        self._views = {k: _ActiveView(self, k) for k in ("tools", "journal", "animal_husbandry")}
        # Trade Market (shared by every watched character: Trade chat is the same chat for all of them)
        from wurmcompanion.core.tools.trade_market import TradeMarket
        mpath = os.path.join(self._data_root, "market_projects.json") if (save and self._data_root) else ""
        self.trade_market = TradeMarket(mpath)
        self._trade_backfilled: set = set()
        from wurmcompanion.core.info.service import InfoService
        self.info = InfoService(persist=save)

        def _info_feed(ev, _k=Kind):
            if ev.kind == _k.WURM_TIME:
                self.info.note_log_time(ev.text)
            elif ev.kind in (_k.FARM_HARVEST_OK, _k.FARM_NOT_READY, _k.FARM_HARVEST_EARLY):
                self.info.note_harvest(ev.kind.value, ev.text, str(ev.data.get("what") or ""))
        self.listeners.append(_info_feed)
        self._ensure_bundles()
        self._assign_account_styles()
        if save and self.log_dir:
            try:
                self.info.seed_currency(self.log_dir)
            except OSError:
                pass

    # ------------------------------------------------------------ characters
    @staticmethod
    def _key(name: str) -> str:
        return (name or "").strip().lower()

    def watched_characters(self) -> List[str]:
        s = self.settings
        names = list(s.watched_characters)
        if s.character and self._key(s.character) not in [self._key(n) for n in names]:
            names.insert(0, s.character)
        return names

    def active_character(self) -> str:
        return self.settings.character

    def multi(self) -> bool:
        return len(self.watched_characters()) > 1

    def _log_dir_for(self, name: str) -> str:
        if self.log_dir_override and self._key(name) == self._key(self.settings.character):
            return self.log_dir_override
        if self.settings.wurm_dir and name:
            return os.path.join(self.settings.wurm_dir, "players", name, "logs")
        return ""

    def _make_bundle(self, name: str) -> CharacterBundle:
        save = self.save_enabled
        log_dir = self._log_dir_for(name)
        base, ah_path, data_dir = "", "", ""
        if save:
            if name and self._data_root:
                from wurmcompanion.core import characters as _chars
                data_dir = _chars.prepare_character_dir(name, self._data_root, self._legacy_owner)
                base = data_dir
                ah_path = os.path.join(data_dir, _chars.AH_FILE)
            else:
                from wurmcompanion.core.animal_husbandry import default_path
                from wurmcompanion.core.tools.store import tools_dir
                base = os.path.dirname(tools_dir())
                ah_path = default_path()
        tools = ToolsHub(base=base, persist=save, sound=lambda _n=name: self._character_sound(_n), me=name,
                         skill_source=log_dir)
        tools.listeners = self.alert_listeners                          # one popup path for every character
        tag = lambda title, _n=name: ("[%s] %s" % (_n, title)) if (_n and self.multi()) else title
        tools._tag_title = tag
        from wurmcompanion.core.journal import JournalHub
        from wurmcompanion.core.tools.store import tools_dir
        jpath = os.path.join(tools_dir(base) if base else "", "journal.json") if save else ""
        journal = JournalHub(jpath, notify=lambda t, x, _n=name: self._journal_notice(_n, t, x))
        from wurmcompanion.core import areafeed as _areafeed
        journal.area_feed.urls = lambda: _areafeed.feed_urls(self.settings.area_feed_urls)
        journal.area_feed.archive_base = lambda: self.settings.area_archive_base
        from wurmcompanion.core.animal_husbandry import AnimalHusbandry
        ah = AnimalHusbandry(ah_path if save else "")
        b = CharacterBundle(name, log_dir, tools, journal, ah, data_dir)
        self._wire_popups(b)
        return b

    def _wire_popups(self, b: CharacterBundle):
        """Prefix popups with [Character] while more than one character is watched (checked when the popup fires)."""
        tools = b.tools
        if getattr(tools, "_wc_tagged", False):
            return
        tools._wc_tagged = True
        orig_popup = tools._popup

        def popup(title, text, _b=b, _orig=orig_popup):
            _orig(self._tag(_b.name, title), text)
        tools._popup = popup

    def _tag(self, name: str, title: str) -> str:
        return "[%s] %s" % (name, title) if (name and self.multi()) else title

    def bundle(self, name: str) -> Optional[CharacterBundle]:
        return self.bundles.get(self._key(name))

    def active_bundle(self) -> CharacterBundle:
        b = self.bundles.get(self._key(self.settings.character))
        if b is None:
            b = self._ensure_active()
        return b

    def _ensure_active(self) -> CharacterBundle:
        name = self.settings.character
        k = self._key(name)
        if k not in self.bundles:
            if not name and "" in self.bundles:
                return self.bundles[""]
            self.bundles[k] = self._make_bundle(name)
        return self.bundles[k]

    def _ensure_bundles(self):
        """Create bundles for every watched character; drop bundles of characters no longer watched."""
        want = self.watched_characters()
        keys = {self._key(n) for n in want}
        if not want:
            keys.add("")
            want = [""]
        for n in want:
            k = self._key(n)
            if k not in self.bundles:
                self.bundles[k] = self._make_bundle(n)
            else:
                self.bundles[k].log_dir = self._log_dir_for(n) or self.bundles[k].log_dir
        for k in list(self.bundles):
            if k not in keys:
                self.bundles.pop(k).stop()
        self._ensure_active()

    # ---- the shown character's parts (same names as before, so every tab keeps working)
    @property
    def tools(self) -> ToolsHub:
        return self._views["tools"]

    @tools.setter
    def tools(self, value):
        self.active_bundle().tools = value

    @property
    def journal(self):
        return self._views["journal"]

    @journal.setter
    def journal(self, value):
        self.active_bundle().journal = value

    @property
    def animal_husbandry(self):
        return self._views["animal_husbandry"]

    @animal_husbandry.setter
    def animal_husbandry(self, value):
        self.active_bundle().animal_husbandry = value

    @property
    def tailer(self) -> Optional[LogTailer]:
        return self.active_bundle().tailer

    @tailer.setter
    def tailer(self, value):
        self.active_bundle().tailer = value

    @property
    def last_event_time(self) -> float:
        return self.active_bundle().last_event_time

    @last_event_time.setter
    def last_event_time(self, v):
        self.active_bundle().last_event_time = v

    @property
    def event_count(self) -> int:
        return self.active_bundle().event_count

    @event_count.setter
    def event_count(self, v):
        self.active_bundle().event_count = v

    # ------------------------------------------------------------ lifecycle
    @property
    def log_dir(self) -> str:
        return self.log_dir_override or self.settings.log_dir

    def start_services(self):
        self.restart_tailer()
        for b in list(self.bundles.values()):
            self._backfill_bundle(b)

    def _backfill_bundle(self, b: CharacterBundle):
        if self.settings.tools_backfill:
            self._backfill_skills(b, background=True)
        self._backfill_journal(b, background=True)
        self._backfill_ah(b, background=True)
        self._backfill_trade(b, background=True)
        if self.save_enabled and b.log_dir and b is self.active_bundle():
            try:
                self.info.seed_currency(b.log_dir)
            except OSError:
                pass

    def backfill_animal_husbandry(self, background: bool = True):
        """Rebuild Animal Husbandry's log data from your own _Event logs."""
        self._backfill_ah(self.active_bundle(), background)

    def _backfill_ah(self, b: CharacterBundle, background: bool = True):
        d = b.log_dir
        if background:
            threading.Thread(target=b.animal_husbandry.backfill, args=(d,), name="AnimalHusbandryBackfill",
                             daemon=True).start()
        else:
            b.animal_husbandry.backfill(d)

    def _journal_notice(self, name: str, title: str, text: str):
        """A friend logged in / a deed disband warning: same sound and popup path as the Tools alerts."""
        try:
            b = self.bundle(name) or self.active_bundle()
            b.tools._alert_fired(title, text, True, True)
        except Exception:
            pass

    def backfill_journal(self, background: bool = True):
        """Rebuild the Journal from your own _Event and _Friends logs."""
        self._backfill_journal(self.active_bundle(), background)

    def _backfill_journal(self, b: CharacterBundle, background: bool = True):
        d = b.log_dir
        if not d or not os.path.isdir(d):
            return
        if background:
            threading.Thread(target=self._journal_backfill, args=(b, d), name="JournalBackfill", daemon=True).start()
        else:
            self._journal_backfill(b, d)

    def _journal_backfill(self, b: CharacterBundle, d: str):
        try:
            b.journal.backfill(d)
        except Exception:
            pass
        if b is self.active_bundle():
            self.refresh_area_feed()

    def _tools_sound(self):
        self._character_sound(self.settings.character)

    def _character_sound(self, name: str):
        """The alert sound chosen for this character (classic chime when none)."""
        if not self.settings.tools_sound:
            return
        from wurmcompanion.core import alarm
        from wurmcompanion.core import characters as _chars
        preset, wav = _chars.sound_for(self.settings, name)
        if not self.multi() and not _chars._lookup(self.settings.character_sounds, name):
            preset, wav = "classic", ""
        alarm.play_sound(preset, wav)

    def play_character_sound(self, name: str, preset: str = "", wav: str = ""):
        """Test button: play a character's sound now (still silent when muted)."""
        from wurmcompanion.core import alarm
        from wurmcompanion.core import characters as _chars
        if not preset:
            preset, wav = _chars.sound_for(self.settings, name)
        alarm.play_sound(preset, wav)

    def character_color(self, name: str = "") -> str:
        from wurmcompanion.core import characters as _chars
        return _chars.color_for(self.settings, name or self.settings.character)

    def _assign_account_styles(self):
        from wurmcompanion.core import characters as _chars
        try:
            if _chars.assign_defaults(self.settings, self.watched_characters()):
                self.save()
        except Exception:
            pass

    def tick(self):
        """Once a second from the window: fire due timers of EVERY watched character and save their data."""
        for b in list(self.bundles.values()):
            try:
                b.tools.tick()
            except Exception:
                pass
        try:
            self._trade_alerts(self.trade_market.flush_partials())
        except Exception:
            pass

    def shutdown(self):
        try:
            self._trade_alerts(self.trade_market.flush_partials(max_age=0.0))
        except Exception:
            pass
        for b in list(self.bundles.values()):
            b.stop()
        self.save()

    def save(self):
        if self.save_enabled:
            try:
                self.settings.save(self.settings_path)
            except OSError as e:
                self.notices.append("could not save settings: %s" % e)

    # ------------------------------------------------------------ log reading
    def _on_event(self, b, ev: Optional[Event] = None):
        if ev is None:                                   # old call shape _on_event(ev): the shown character
            b, ev = self.active_bundle(), b
        b.last_event_time = time.time()
        b.event_count += 1
        active = b is self.active_bundle()
        if not active and ev.kind == Kind.WURM_TIME:          # the game clock is the same for every character
            try:
                self.info.note_log_time(ev.text)
            except Exception:
                pass
        try:
            b.tools.feed(ev)
        except Exception:
            pass
        try:
            b.journal.feed(ev)
        except Exception:
            pass
        try:
            b.animal_husbandry.feed(ev)
        except Exception:
            pass
        if getattr(ev, "source", "") == "event":
            try:                                  # server lines: which cluster this character's Trade posts belong to
                self.trade_market.note_event_line(b.name, ev.text, getattr(ev, "hms", None))
            except Exception:
                pass
        if getattr(ev, "source", "") == "chan:Trade":
            try:
                d = getattr(ev, "data", None) or {}
                hits = self.trade_market.live_line(b.name, getattr(ev, "hms", None), d.get("sender") or "",
                                                  d.get("message") or "")
                self._trade_alerts(hits)
            except Exception:
                pass
        if ev.kind in (Kind.BANK_BALANCE, Kind.MARKS, Kind.RIFT_POINTS, Kind.BANK_NOW, Kind.BANK_EMPTY) and active:
            try:
                self.info.note_currency(ev.text)
            except Exception:
                pass
        if active:
            for fn in list(self.listeners):
                try:
                    fn(ev)
                except Exception:
                    pass

    def _start_bundle_tailer(self, b: CharacterBundle):
        if b.tailer:
            b.tailer.stop()
            b.tailer = None
        d = b.log_dir
        if d:
            if os.path.isdir(d):
                b.tailer = LogTailer(d, lambda ev, _b=b: self._on_event(_b, ev), watch_pm=True,
                                     channels=tuple(b.journal.CHANNELS) + ("Trade",))
                b.tailer.start()
            elif b is self.active_bundle() or b.name:
                self.notices.append("Log folder not found: %s" % d)
        b.started = True

    def restart_tailer(self):
        self._ensure_bundles()
        for b in list(self.bundles.values()):
            self._start_bundle_tailer(b)

    def backfill_skills(self, background: bool = True):
        """Read the old _Skills logs (your own log files only) into the skill history."""
        return self._backfill_skills(self.active_bundle(), background)

    def _backfill_skills(self, b: CharacterBundle, background: bool = True):
        d = b.log_dir
        if not d or not os.path.isdir(d):
            return 0
        if background:
            threading.Thread(target=b.tools.backfill, args=(d,), name="SkillBackfill", daemon=True).start()
            return -1
        return b.tools.backfill(d)

    def _trade_alerts(self, hits):
        for title, text, character, sound, popup in hits:
            try:
                b = self.bundle(character) or self.active_bundle()
                b.tools._alert_fired(title, text, bool(sound), bool(popup))
            except Exception:
                pass

    def backfill_trade(self, background: bool = True):
        for b in list(self.bundles.values()):
            self._backfill_trade(b, background)

    def _backfill_trade(self, b: CharacterBundle, background: bool = True):
        """Read this character's Trade.*.txt logs (all months) into the shared Trade Market index."""
        d = b.log_dir
        if not d or not os.path.isdir(d):
            return
        key = (b.name.lower(), os.path.normcase(os.path.abspath(d)))
        if key in self._trade_backfilled:
            return
        self._trade_backfilled.add(key)
        if background:
            threading.Thread(target=self.trade_market.backfill, args=(d, b.name), name="TradeBackfill",
                             daemon=True).start()
        else:
            self.trade_market.backfill(d, b.name)

    def backfill_market(self) -> int:
        """Import merchant charges / upkeep / delivery lines from your old _Event logs (own log files only)."""
        b = self.active_bundle()
        d = b.log_dir
        if not d or not os.path.isdir(d):
            return 0
        return b.tools.backfill_market(d)

    def switch_log_source(self, wurm_dir: str, character: str, save: bool = True) -> "logsource.LogCheck":
        """Follow another Wurm folder / character.  Nothing changes when the choice is invalid (the returned check says why).

        With one watched character this replaces it (as before).  With several watched characters, the chosen one is
        added to the watched characters (if needed) and shown; the others keep being watched."""
        chk = logsource.check(wurm_dir, character)
        if not chk.ok:
            return chk
        s = self.settings
        folder_changed = os.path.normcase(os.path.abspath(chk.wurm_dir)) != os.path.normcase(os.path.abspath(s.wurm_dir or chk.wurm_dir))
        watched = self.watched_characters()
        if folder_changed or len(watched) <= 1:
            new_watched = [chk.character]
        else:
            new_watched = list(watched)
            if self._key(chk.character) not in [self._key(n) for n in new_watched]:
                new_watched.append(chk.character)
        old_dirs = {k: b.log_dir for k, b in self.bundles.items()}
        s.wurm_dir, s.character = chk.wurm_dir, chk.character
        s.watched_characters = new_watched
        self.log_dir_override = ""
        self._ensure_bundles()
        self._assign_account_styles()
        for k, b in list(self.bundles.items()):
            if b.tailer is None or old_dirs.get(k) != b.log_dir or not b.started:
                self._start_bundle_tailer(b)
                self._backfill_bundle(b)
        act = self.active_bundle()
        act.event_count = 0
        act.last_event_time = 0.0
        if self.save_enabled and act.log_dir:
            try:
                self.info.seed_currency(act.log_dir)
            except OSError:
                pass
        if save:
            self.save()
        self.notices.append("Now reading the logs of %s (%s)" % (chk.character, chk.log_dir))
        self._log_source_changed()
        return chk

    def set_watched_characters(self, names: List[str], active: str = "", save: bool = True) -> List[str]:
        """Watch exactly these characters (from the current Wurm folder) at the same time; show `active`."""
        s = self.settings
        clean: List[str] = []
        for n in names:
            n = (n or "").strip()
            if n and self._key(n) not in [self._key(c) for c in clean]:
                clean.append(n)
        if active and self._key(active) not in [self._key(c) for c in clean]:
            clean.insert(0, active)
        if not clean:
            return self.watched_characters()
        s.watched_characters = clean
        if active:
            s.character = active
        elif self._key(s.character) not in [self._key(c) for c in clean]:
            s.character = clean[0]
        before = dict(self.bundles)
        self._ensure_bundles()
        self._assign_account_styles()
        for k, b in list(self.bundles.items()):
            if k not in before or b.tailer is None:
                self._start_bundle_tailer(b)
                self._backfill_bundle(b)
        if save:
            self.save()
        self.notices.append("Watching %s" % ", ".join(clean))
        self._log_source_changed()
        return clean

    def set_active_character(self, name: str, save: bool = True) -> bool:
        """Show another watched character.  No log reader is stopped: every watched character keeps running."""
        b = self.bundle(name)
        if b is None:
            return False
        if self._key(name) == self._key(self.settings.character):
            return True
        self.settings.character = b.name
        if self.save_enabled and b.log_dir:
            try:
                self.info.seed_currency(b.log_dir)
            except OSError:
                pass
        if save:
            self.save()
        self._log_source_changed()
        return True

    def clear_log_source(self, save: bool = True):
        """Forget a stale choice: stop following any folder and blank wurm_dir / character."""
        s = self.settings
        s.wurm_dir, s.character = "", ""
        s.watched_characters = []
        self.log_dir_override = ""
        for b in list(self.bundles.values()):
            b.stop()
        self.bundles.clear()
        self._ensure_bundles()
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
