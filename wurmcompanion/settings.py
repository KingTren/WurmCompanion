"""Wurm Companion settings: %APPDATA%\\WurmCompanion\\settings.json (only the few read-only options this program has).

A fresh install starts with an empty Wurm folder and character.  The first start looks for the Wurm folder on this computer
and then asks the user in the setup dialog; nothing is taken from any other program."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass

from . import APP_NAME


def data_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def settings_path() -> str:
    return os.path.join(data_dir(), "settings.json")


@dataclass
class CompanionSettings:
    first_run_done: bool = False
    wurm_dir: str = ""                      # the Wurm folder (contains 'players')
    character: str = ""
    deed_file: str = ""                     # last deed plan export that was opened
    mute_sounds: bool = False               # no timer / alert sound at all
    tools_sound: bool = True                # sound for timers / log alerts
    tools_backfill: bool = True             # read old _Skills logs into the skill history on start
    map_mined_ore: bool = True              # count mined ore at the "I'm here" tile on the Map
    map_wurmmaps_disbanded: bool = False    # optional WurmMaps disbanded-flag supplement (off by default)
    ui_theme: str = "fantasy"               # fantasy (dark forge) | classic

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
        except (OSError, ValueError):
            pass
        return s

    def save(self, path: str = "") -> None:
        path = path or settings_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)
        os.replace(tmp, path)
