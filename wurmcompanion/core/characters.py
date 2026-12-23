"""Per-character data folders for watching several characters in one Wurm Companion window.

Layout (inside the Wurm Companion data folder):
    tools/timers.json, tools/alerts.json, tools/market.json, tools/journal.json, animal_husbandry.json
        the files of earlier single-character versions.  They belong to the character that was chosen before the
        upgrade (the "legacy owner").
    characters/<name>/tools/timers.json, alerts.json, market.json, journal.json, and
    characters/<name>/animal_husbandry.json
        one folder per watched character.

The first time a character's folder is needed, the legacy files are COPIED into it when that character is the legacy
owner (never moved or deleted, so an older version still finds its data).  Any other character starts empty, so two
characters never share timers, journal marks or animal notes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from typing import Optional

from . import paths

LEGACY_OWNER_FILE = "legacy_owner.json"
PER_CHARACTER_FILES = ("timers.json", "alerts.json", "market.json", "journal.json")
AH_FILE = "animal_husbandry.json"


def safe_name(character: str) -> str:
    """A folder name that is safe on Windows and macOS and unique per character (case-insensitive on Windows)."""
    raw = (character or "").strip()
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", raw).strip("_.") or "character"
    digest = hashlib.sha1(raw.lower().encode("utf-8")).hexdigest()[:8]
    return "%s-%s" % (base[:40], digest)


def characters_dir(base: str = "") -> str:
    return os.path.join(base or paths.user_data_dir(), "characters")


def character_dir(character: str, base: str = "") -> str:
    return os.path.join(characters_dir(base), safe_name(character))


def legacy_owner(base: str = "", fallback: str = "") -> str:
    """The character the legacy single-character files belong to: recorded once, the first time it is asked for."""
    root = base or paths.user_data_dir()
    p = os.path.join(characters_dir(root), LEGACY_OWNER_FILE)
    try:
        with open(p, encoding="utf-8") as f:
            got = json.load(f).get("character", "")
        if isinstance(got, str) and got:
            return got
        if isinstance(got, str) and not fallback:
            return ""
    except (OSError, ValueError, AttributeError):
        pass
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"character": fallback or ""}, f)
        os.replace(tmp, p)
    except OSError:
        pass
    return fallback or ""


def _copy_once(src: str, dst: str) -> None:
    if os.path.isfile(src) and not os.path.exists(dst):
        try:
            shutil.copy2(src, dst)
        except OSError:
            pass


def prepare_character_dir(character: str, base: str = "", owner: Optional[str] = None) -> str:
    """The character's data folder, created if needed, with the legacy files copied in for the legacy owner."""
    root = base or paths.user_data_dir()
    d = character_dir(character, root)
    os.makedirs(d, exist_ok=True)
    if owner is None:
        owner = legacy_owner(root, character)
    if character and owner and character.lower() == owner.lower():
        marker = os.path.join(d, ".migrated")
        if not os.path.exists(marker):
            os.makedirs(os.path.join(d, "tools"), exist_ok=True)
            for n in PER_CHARACTER_FILES:
                _copy_once(os.path.join(root, "tools", n), os.path.join(d, "tools", n))
            _copy_once(os.path.join(root, AH_FILE), os.path.join(d, AH_FILE))
            try:                                   # skill history files (skills-<hash>.json, legacy skills.json)
                for n in os.listdir(os.path.join(root, "tools")):
                    if n.startswith("skills") and (n.endswith(".json") or n.endswith(".migrated")):
                        _copy_once(os.path.join(root, "tools", n), os.path.join(d, "tools", n))
            except OSError:
                pass
            try:
                with open(marker, "w") as f:
                    f.write("")
            except OSError:
                pass
    return d


# ------------------------------------------------------------------ per-character sounds and colours
SOUND_PRESETS = ("classic", "high_ping", "low_double", "triple_rise", "soft_bell")
COLORS = {
    "teal": "#1f9e8f",
    "amber": "#d9920b",
    "violet": "#8a5cd1",
    "coral": "#e0604d",
    "sky": "#2f86d6",
    "sage": "#6f9a4a",
}
COLOR_ORDER = ["teal", "amber", "violet", "coral", "sky", "sage"]
COLOR_LABELS = {"teal": "Teal", "amber": "Amber", "violet": "Violet", "coral": "Coral", "sky": "Sky", "sage": "Sage"}


def _lookup(d, name):
    if not isinstance(d, dict):
        return ""
    for k, v in d.items():
        if isinstance(k, str) and k.lower() == (name or "").lower():
            return v if isinstance(v, str) else ""
    return ""


def _set(d, name, value):
    for k in [k for k in d if isinstance(k, str) and k.lower() == name.lower()]:
        del d[k]
    d[name] = value


def assign_defaults(settings, names) -> bool:
    """Give watched characters that have no choice yet a distinct sound preset and colour.  Returns True if changed.
    Choices the user already made are kept."""
    names = [n for n in names if n]
    changed = False
    for attr, choices in (("character_sounds", list(SOUND_PRESETS)), ("character_colors", COLOR_ORDER)):
        d = getattr(settings, attr, None)
        if not isinstance(d, dict):
            d = {}
            setattr(settings, attr, d)
        valid = set(choices) | ({"custom"} if attr == "character_sounds" else set())
        used = {_lookup(d, n) for n in names if _lookup(d, n) in valid}
        for i, n in enumerate(names):
            if _lookup(d, n) in valid:
                continue
            pick = next((c for c in choices if c not in used), choices[i % len(choices)])
            used.add(pick)
            _set(d, n, pick)
            changed = True
    return changed


def sound_for(settings, name):
    """(preset, wav path) for a character; the classic chime when nothing is chosen."""
    preset = _lookup(getattr(settings, "character_sounds", {}), name) or "classic"
    if preset not in list(SOUND_PRESETS) + ["custom"]:
        preset = "classic"
    return preset, _lookup(getattr(settings, "character_sound_files", {}), name)


def color_key_for(settings, name) -> str:
    key = _lookup(getattr(settings, "character_colors", {}), name)
    if key not in COLORS:
        names = list(getattr(settings, "watched_characters", []) or [])
        idx = next((i for i, n in enumerate(names) if n.lower() == (name or "").lower()), 0)
        key = COLOR_ORDER[idx % len(COLOR_ORDER)]
    return key


def color_for(settings, name) -> str:
    return COLORS[color_key_for(settings, name)]
