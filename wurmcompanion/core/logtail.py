"""Tail Wurm client logs (monthly files) and turn new lines into events.

Wurm writes ``_Event.YYYY-MM.txt`` / ``_Skills.YYYY-MM.txt`` / ``PM__<name>.YYYY-MM.txt`` in
``<wurm>/players/<character>/logs``.  We start at the *end* of each file (history is never
replayed), follow rollover to a new month, and poll (the game keeps files open, so
file-system notifications are unreliable on Windows).
"""
from __future__ import annotations

from datetime import date, timedelta

import glob
import os
import re
import threading
import time
from typing import Callable, Dict, Optional

from .events import Event, Kind, parse_line

Callback = Callable[[Event], None]


class _Follow:
    def __init__(self, path: str, source: str, from_start: bool):
        self.path = path
        self.source = source
        self.pos = 0 if from_start else os.path.getsize(path)
        self.buf = b""
        self.day = None                    # skills logs: date from the last 'Logging started' line, plus midnight rollovers
        self.previous = None
        if source == "skills" and self.pos:
            self._scan_dates_before(self.pos)


    _START = re.compile(r"^Logging started (\d{4})-(\d\d)-(\d\d)")
    _HMS = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]")

    def _note_date(self, raw: str):
        """Follow the date of a skills-log line: 'Logging started YYYY-MM-DD', and a clock that jumps back past midnight."""
        raw = raw.lstrip("\ufeff")
        m = self._START.match(raw)
        if m:
            try:
                self.day = date(*(int(v) for v in m.groups()))
            except ValueError:
                self.day = None
            self.previous = None
            return
        m = self._HMS.match(raw)
        if not m or self.day is None:
            return
        seconds = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        if self.previous is not None and seconds < self.previous - 3600:
            self.day += timedelta(days=1)
        self.previous = seconds

    def _scan_dates_before(self, pos: int):
        """Starting at the end of an existing file: learn the date from the lines before the start position."""
        try:
            with open(self.path, "rb") as f:
                head = f.read(pos)
        except OSError:
            return
        for ln in head.split(b"\n"):
            self._note_date(ln.decode("utf-8", "replace"))

    def read_new(self):
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return []
        if size < self.pos:           # truncated / rotated in place
            self.pos = 0
            self.buf = b""
            self.day = None
            self.previous = None
        if size == self.pos:
            return []
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            chunk = f.read(size - self.pos)
        self.pos += len(chunk)
        data = self.buf + chunk
        *lines, self.buf = data.split(b"\n")
        out = []
        for ln in lines:
            raw = ln.decode("utf-8", "replace")
            if self.source == "chan:Trade" and raw.strip() and not self._HMS.match(raw.lstrip("\ufeff")) \
                    and not raw.startswith("Logging started"):
                # a long Trade post wrapped onto the next line: hand it on without a time or sender
                out.append(Event(Kind.CHAT, raw.strip(), self.source, None, {"sender": "", "message": raw.strip(),
                                                                            "channel": "Trade", "continuation": True}))
                continue
            if self.source == "skills":
                self._note_date(raw)
            ev = parse_line(raw, self.source)
            if ev:
                if self.source == "skills" and self.day is not None:
                    ev.data["day"] = self.day.isoformat()
                if self.source == "pm":                    # the conversation partner = the file name: PM__<Name>.<yyyy-mm>.txt
                    ev.data["partner"] = os.path.basename(self.path)[4:].rsplit(".", 2)[0]
                out.append(ev)
        return out


def read_recent(log_dir: str, n: int = 400):
    """Parse the last ``n`` lines of the newest ``_Event.*.txt`` (read-only; used to learn what the game last said)."""
    files = sorted(glob.glob(os.path.join(log_dir, "_Event.*.txt")))
    out = []
    for path in reversed(files):
        try:
            with open(path, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 64 * 1024))
                lines = f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for ln in lines[-n:]:
            ev = parse_line(ln, "event")
            if ev:
                out.append(ev)
        if out:
            break
    return out[-n:]


class LogTailer:
    def __init__(self, log_dir: str, callback: Callback, poll: float = 0.15,
                 watch_pm: bool = True, channels=()):
        self.log_dir = log_dir
        self.callback = callback
        self.poll = poll
        self.watch_pm = watch_pm
        self.channels = [c for c in channels if c]   # chat-channel files to follow, e.g. ["_Local", "_Support", "CA_HELP"]
        self._follows: Dict[str, _Follow] = {}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._first_scan = True
        self.last_activity = 0.0       # time of the newest line seen

    # -- discovery
    def _wanted(self):
        ym = time.strftime("%Y-%m")
        yield os.path.join(self.log_dir, "_Event.%s.txt" % ym), "event"
        yield os.path.join(self.log_dir, "_Skills.%s.txt" % ym), "skills"
        if self.watch_pm:
            for p in glob.glob(os.path.join(self.log_dir, "PM__*.%s.txt" % ym)):
                yield p, "pm"
        for ch in self.channels:
            yield os.path.join(self.log_dir, "%s.%s.txt" % (ch, ym)), "chan:" + ch

    def _scan(self):
        for path, src in self._wanted():
            if path in self._follows:
                continue
            if os.path.exists(path):
                # files that appear *after* start are read from the beginning
                self._follows[path] = _Follow(path, src, from_start=not self._first_scan)
        self._first_scan = False

    def poll_once(self):
        self._scan()
        n = 0
        for f in list(self._follows.values()):
            for ev in f.read_new():
                n += 1
                self.last_activity = time.time()
                try:
                    self.callback(ev)
                except Exception:      # a bad consumer must never kill the tailer
                    pass
        return n

    def _run(self):
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception:
                pass
            self._stop.wait(self.poll)

    def start(self):
        self._scan()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="LogTailer", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
