"""Where the app reads the game logs from: validate a Wurm folder + character and describe it in plain English (no Qt).

A Wurm folder is the one that contains ``players``; inside it every character has ``players/<name>/logs`` with files such as
``_Event.2026-12.txt``.  Read-only: this module only lists folders and looks at file times."""
from __future__ import annotations

import glob
import os
import time
from dataclasses import dataclass, field
from typing import List, Optional

from . import discovery, paths


@dataclass
class LogCheck:
    ok: bool = False
    error: str = ""                                    # plain-English reason when not ok
    warnings: List[str] = field(default_factory=list)
    wurm_dir: str = ""
    character: str = ""
    log_dir: str = ""
    characters: List[str] = field(default_factory=list)
    event_file: str = ""                               # _Event.<yyyy-mm>.txt for this month
    event_exists: bool = False
    event_age: Optional[float] = None                  # seconds since the newest _Event file was written
    newest_event: str = ""

    def live_text(self) -> str:
        """One line for the live check."""
        if not self.log_dir:
            return ""
        if self.event_exists:
            return "%s exists - last written %s" % (os.path.basename(self.event_file), age_text(self.event_age))
        if self.newest_event:
            return "No %s yet this month (newest: %s, last written %s). That is normal until you log in this month." % (
                os.path.basename(self.event_file), self.newest_event, age_text(self.event_age))
        return "No _Event log files in this folder yet - log in with this character once, then check again."


def age_text(sec: Optional[float]) -> str:
    if sec is None:
        return "never"
    if sec < 90:
        return "just now"
    if sec < 5400:
        return "%d min ago" % round(sec / 60)
    if sec < 2 * 86400:
        return "%d h ago" % round(sec / 3600)
    return "%d days ago" % round(sec / 86400)


def check(wurm_dir: str, character: str = "", now: Optional[float] = None) -> LogCheck:
    """Validate a choice without changing anything.  ``ok`` means the app can follow that folder now."""
    now = now if now is not None else time.time()
    c = LogCheck(wurm_dir=(wurm_dir or "").strip().strip('"'), character=(character or "").strip())
    d = c.wurm_dir
    if not d:
        c.error = "Choose your Wurm folder - the one that contains a folder called 'players'."
        return c
    if not os.path.exists(d):
        c.error = "That folder does not exist: %s. Check the spelling, or use Browse / Auto-detect." % d
        return c
    if not os.path.isdir(d):
        c.error = "That is a file, not a folder: %s. Choose the Wurm folder itself." % d
        return c
    players = os.path.join(d, "players")
    if not os.path.isdir(players):
        sub = next((s for s in ("wurm", "Wurm") if os.path.isdir(os.path.join(d, s, "players"))), "")
        c.error = ("This folder has no 'players' folder, so it is not the Wurm folder%s." %
                   ((" - did you mean %s?" % os.path.join(d, sub)) if sub else
                    ". Pick the folder that contains 'players' (often %s)" % paths.wurm_folder_example()))
        return c
    if not os.access(players, os.R_OK):
        c.error = "%s does not let this app read %s. Check the folder's permissions." % (paths.os_name(), players)
        return c
    c.characters = discovery.list_characters(d)
    if not c.characters:
        c.error = ("No character in %s has a 'logs' folder yet. Log in to Wurm once with that character, then press Check again." % players)
        return c
    if not c.character:
        c.error = "Choose your character from the list (%d found)." % len(c.characters)
        return c
    match = next((n for n in c.characters if n.lower() == c.character.lower()), "")
    if not match:
        c.error = "There is no character '%s' with logs in this Wurm folder. Found: %s." % (c.character, ", ".join(c.characters[:8]))
        return c
    c.character = match
    c.log_dir = os.path.join(players, match, "logs")
    if not os.access(c.log_dir, os.R_OK):
        c.error = "%s does not let this app read %s." % (paths.os_name(), c.log_dir)
        c.log_dir = ""
        return c
    c.event_file = os.path.join(c.log_dir, "_Event.%s.txt" % time.strftime("%Y-%m", time.localtime(now)))
    c.event_exists = os.path.isfile(c.event_file)
    files = glob.glob(os.path.join(c.log_dir, "_Event.*.txt"))
    newest = max(files, key=lambda p: os.path.getmtime(p), default="")
    if newest:
        c.newest_event = os.path.basename(newest)
        c.event_age = max(0.0, now - os.path.getmtime(c.event_file if c.event_exists else newest))
    if not c.event_exists:
        c.warnings.append(c.live_text())
    elif c.event_age is not None and c.event_age > 6 * 3600:
        c.warnings.append("The log was last written %s - if the game is running with this character, check that it is the right one." %
                          age_text(c.event_age))
    c.ok = True
    return c


def detect() -> List[str]:
    """Wurm folders found in the usual places (each contains 'players')."""
    return discovery.candidate_wurm_dirs()
