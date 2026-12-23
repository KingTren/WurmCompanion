"""Wurm Companion settings: settings.json in the WurmCompanion data folder (%APPDATA%\\WurmCompanion on Windows, ~/Library/Application Support/WurmCompanion on macOS) (only the few read-only options this program has).

A fresh install starts with an empty Wurm folder and character.  The first start looks for the Wurm folder on this computer
and then asks the user in the setup dialog; nothing is taken from any other program."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field

from . import APP_NAME


def data_dir() -> str:
    from .core import paths
    d = os.path.join(paths.user_data_base(), APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def settings_path() -> str:
    return os.path.join(data_dir(), "settings.json")


@dataclass
class CompanionSettings:
    first_run_done: bool = False
    wurm_dir: str = ""                      # the Wurm folder (contains 'players')
    character: str = ""
    # Several characters watched at the same time in this one window.  "character" is the one currently shown.
    # An older settings.json without this list watches just "character" (see load()).
    watched_characters: list = field(default_factory=list)
    # Per-character alert sound: character -> preset key (classic, high_ping, low_double, triple_rise, soft_bell, custom)
    # and, for "custom", character -> path of a .wav file.  Missing = the classic chime (single character) or an
    # automatically assigned distinct preset (several characters watched).
    character_sounds: dict = field(default_factory=dict)
    character_sound_files: dict = field(default_factory=dict)
    # Per-character accent colour: character -> colour key (teal, amber, violet, coral, sky, sage)
    character_colors: dict = field(default_factory=dict)
    deed_file: str = ""                     # last deed plan export that was opened
    mute_sounds: bool = False               # no timer / alert sound at all
    tools_sound: bool = True                # sound for timers / log alerts
    tools_backfill: bool = True             # read old _Skills logs into the skill history on start
    map_mined_ore: bool = True              # count mined ore at the "I'm here" tile on the Map
    map_wurmmaps_disbanded: bool = False    # optional WurmMaps disbanded-flag supplement (off by default)
    ui_theme: str = "forge"                 # forge (default: iron frame, parchment pages) | modern | fantasy | classic
    # Area events: server -> official server message feed URL.  Empty = the built-in defaults; add or change entries
    # here to override, e.g. {"cadence": "https://cadence.game.wurmonline.com/battles/server_feed.xml"}
    area_feed_urls: dict = field(default_factory=dict)
    # Area events: shared archive base URL (<base>/<server>.json); "" turns the archive off
    area_archive_base: str = "https://raw.githubusercontent.com/KingTren/wurm-server-feeds/main/data"
    update_check_on_launch: bool = True     # look for a newer release on start (at most once a day); nothing installs without a click
    update_last_check: float = 0.0          # when the last check was made (epoch seconds)
    update_skipped_version: str = ""        # a release tag the user chose "Skip this version" for
    look_version: int = 3                   # 3 = the forge look exists; older files still on an earlier default switch to it once
    whats_new_seen_version: str = ""        # the version for which the What's new page was last shown / recorded
    whats_new_auto: bool = True             # open What's new once on its own after the app was updated

    @property
    def log_dir(self) -> str:
        if self.wurm_dir and self.character:
            return os.path.join(self.wurm_dir, "players", self.character, "logs")
        return ""

    @classmethod
    def load(cls, path: str = "") -> "CompanionSettings":
        """Read ``path`` (default: the companion's settings file).  A missing or unreadable file gives fresh defaults."""
        path = path or settings_path()
        s = cls()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    if hasattr(s, k) and isinstance(v, type(getattr(s, k))):
                        setattr(s, k, v)
                if int(data.get("look_version", 1) or 1) < 3:
                    # one-time move from the earlier default looks to the new default; every look stays in Settings > Look
                    if s.ui_theme in ("fantasy", "modern"):
                        s.ui_theme = "forge"
                    s.look_version = 3
        except (OSError, ValueError):
            pass
        s.normalize_watched()
        return s

    def normalize_watched(self) -> None:
        """Keep watched_characters and character consistent: the shown character is always watched, names are unique."""
        out: list = []
        for n in self.watched_characters if isinstance(self.watched_characters, list) else []:
            if isinstance(n, str) and n.strip() and n.strip().lower() not in [o.lower() for o in out]:
                out.append(n.strip())
        if self.character and self.character.lower() not in [o.lower() for o in out]:
            out.insert(0, self.character)
        if not self.character and out:
            self.character = out[0]
        self.watched_characters = out

    def save(self, path: str = "") -> None:
        path = path or settings_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)
        os.replace(tmp, path)
