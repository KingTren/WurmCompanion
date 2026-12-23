"""Animal Husbandry: herds, animal records and a breeding advisor, built from your own Wurm event logs.

Read-only: this module only reads the lines of your own _Event log files (handed to it by the controller) and its own
local file animal_husbandry.json in the Wurm Companion data folder.  It never reads the screen, never sends input and
never touches the game.

How the data is kept
--------------------
* The log-derived part (animals seen in examines, breeding, pregnancy, births, grooming, deaths) is rebuilt from the log
  files every time they are read, so it is never stored twice.
* Everything you change yourself (herds, names, tags, notes, manual traits, mates, cooldowns, manual animals, merges,
  presets, advisor options) is stored in animal_husbandry.json and laid over the log data.
"""
from __future__ import annotations

import copy
import csv
import glob
import hashlib
import io
import json
import math
import os
import re
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from .journal import iter_dated, stamp_live
from .tools.store import JsonFile

FILE_NAME = "animal_husbandry.json"
DEFAULT_HERD = "Default herd"

NAME_WINDOW = 120.0          # a name line up to this many seconds before an examine can name the animal
BREED_LINK_WINDOW = 90.0     # a pregnancy estimate this soon after "get intimate" belongs to that breeding
NOT_IN_MOOD = 45 * 60.0      # breeding cooldown of the male (and of both after a failed breeding)
POST_BIRTH = 24 * 3600.0     # a female is not in the mood for 24 h after giving birth
BLOCK_GAP = 3.0              # examine lines belong together when they are at most this far apart
AFTER_WINDOW = 120.0         # a smile / hug up to this many seconds AFTER an examine can still name it
LEGACY_UNNAMED = re.compile(r"^unnamed:\d+$")


def _R(p: str, flags: int = 0):
    return re.compile(p, flags)


# ====================================================================== trait catalog (public Wurm Online traits)
# key, the sentence the game prints, short name, category, negative?
TRAIT_CATALOG: List[Tuple[str, str, str, str, bool]] = [
    ("fight_fiercely", "It will fight fiercely", "Fierce fight", "Combat", False),
    ("fleeter_movement", "It has fleeter movement than normal", "Fleet move", "Speed", False),
    ("tough_bugger", "It is a tough bugger", "Tough bugger", "Combat", False),
    ("strong_body", "It has a strong body", "Strong body", "Draft", False),
    ("lightning_movement", "It has lightning movement", "Light move", "Speed", False),
    ("carry_more", "It can carry more than average", "Carry more", "Draft", False),
    ("very_strong_legs", "It has very strong leg muscles", "V. strong legs", "Speed", False),
    ("keen_senses", "It has keen senses", "Keen senses (old)", "Misc", False),
    ("accustomed_to_water", "It seems accustomed to water", "Loves water", "Speed", False),
    ("unbelievably_fast", "It is unbelievably fast", "Unbelievably fast", "Speed", False),
    ("malformed_hindlegs", "It has malformed hindlegs", "Malf. hindlegs", "Negative", True),
    ("different_length_legs", "The legs are of different length", "Diff. legs", "Negative", True),
    ("overly_aggressive", "It seems overly aggressive", "Aggressive", "Negative", True),
    ("very_unmotivated", "It looks very unmotivated", "Unmotivated", "Negative", True),
    ("strong_willed", "It is unusually strong-willed", "Strong will", "Negative", True),
    ("some_illness", "It has some illness", "Illness", "Negative", True),
    ("constantly_hungry", "It looks constantly hungry", "Hungry", "Negative", True),
    ("feeble_unhealthy", "It looks feeble and unhealthy", "Feeble", "Negative", True),
    ("extremely_sick", "It looks extremely sick", "Extremely sick", "Negative", True),
    ("shabby_frail", "It looks shabby and frail", "Shabby n frail", "Negative", True),
    ("dislikes_steep", "It seems to dislike steep terrain", "Dislike slopes", "Negative", True),
    ("strong_and_healthy", "It looks unusually strong and healthy", "Healthy", "Misc", False),
    ("certain_spark", "It has a certain spark in its eyes", "Spark", "Misc", False),
    ("extremely_tame", "It seems extremely tame", "Extremely tame", "Combat", False),
    ("more_friendly", "It seems more friendly", "More friendly", "Combat", False),
    ("more_friendly_than_normal", "It looks more friendly than normal", "Abnormally friendly", "Combat", False),
    ("especially_loyal", "It is especially loyal", "Especially loyal", "Combat", False),
    ("stronger_than_normal", "It seems stronger than normal", "Stronger", "Draft", False),
    ("more_nimble", "It seems more nimble than normal", "More nimble", "Draft", False),
    ("easy_on_gear", "It is easy on its gear", "Easy on gear", "Draft", False),
    ("strong_legs", "It has strong legs", "Strong legs", "Draft", False),
    ("bred_in_captivity", "It has been bred in captivity", "Bred captive", "Misc", False),
    ("produce_twins", "It has a chance to produce twins", "Produce twins", "Misc", False),
    ("immortal", "It seems immortal", "Immortal", "Misc", False),
    ("color_is_trait", "Horse's color is considered a trait", "Color is trait", "Misc", False),
    ("corrupted", "It has been corrupted", "Corrupted", "Misc", False),
    ("slow_metabolism", "It has a slow metabolism", "Slow metabolism", "Misc", False),
    ("stationary", "It looks stationary", "Stationary", "Misc", False),
    ("graceful_eater", "It seems to be a graceful eater", "Graceful eater", "Misc", False),
    ("very_good_genes", "It has very good genes", "Good genes", "Output", False),
    ("pick_stuff_up", "It seems to pick stuff up", "Picks stuff", "Output", False),
    ("vibrant", "It seems vibrant", "Vibrant", "Output", False),
    ("prize_winning", "It seems prize winning", "Prize winning", "Output", False),
    ("more_resources", "It gives more resources", "More resources", "Output", False),
    ("plump_butcher", "It looks plump and ready to butcher", "Rdy to butcher", "Output", False),
]
TRAITS: Dict[str, dict] = {k: {"key": k, "text": t, "short": s, "category": c, "negative": n}
                           for k, t, s, c, n in TRAIT_CATALOG}
# Granger (Wurm Assistant) trait numbers, only used to read imported Granger XML files
GRANGER_TRAIT_IDS: Dict[int, str] = {
    1: "fight_fiercely", 2: "fleeter_movement", 3: "tough_bugger", 4: "strong_body", 5: "lightning_movement",
    6: "carry_more", 7: "very_strong_legs", 8: "keen_senses", 9: "malformed_hindlegs", 10: "different_length_legs",
    11: "overly_aggressive", 12: "very_unmotivated", 13: "strong_willed", 14: "some_illness", 15: "constantly_hungry",
    16: "feeble_unhealthy", 17: "strong_and_healthy", 18: "certain_spark", 19: "extremely_tame", 20: "more_friendly",
    21: "more_friendly_than_normal", 22: "especially_loyal", 23: "stronger_than_normal", 24: "more_nimble",
    25: "easy_on_gear", 26: "strong_legs", 27: "bred_in_captivity", 28: "produce_twins", 29: "immortal",
    30: "color_is_trait", 31: "corrupted", 32: "slow_metabolism", 33: "stationary", 34: "graceful_eater",
    35: "extremely_sick", 36: "shabby_frail", 37: "dislikes_steep", 38: "very_good_genes", 39: "pick_stuff_up",
    40: "vibrant", 41: "prize_winning", 42: "more_resources", 43: "plump_butcher", 44: "accustomed_to_water",
    45: "unbelievably_fast",
}


def traits_in_line(line: str) -> List[str]:
    """Trait keys whose sentence appears in this log line (trait sentences are printed together on one line)."""
    low = line.lower()
    return [k for k, t in TRAITS.items() if t["text"].lower() in low]


# ====================================================================== names, ages, species
AGE_STAGES = ("young foal", "adolescent foal", "young", "adolescent", "mature", "aged", "old", "venerable")
_PREFIX = (r"(?:young foal|adolescent foal|young|adolescent|mature|aged|old|venerable|fat|starving|underweight|very|"
           r"scrawny|diseased|champion|greenish|lagging|alert|slow|strong|tough|nimble|fierce|angry|hardened|raging|"
           r"scared|sly|angry|feeble)")
_PREFIXES_RX = _R(r"^(?:(?:the|a|an)\s+)?(?:%s\s+)*" % _PREFIX, re.I)
_ARTICLE_RX = _R(r"^(?:the|a|an)\s+", re.I)
_AGE_RX = _R(r"\b(young foal|adolescent foal|young|adolescent|mature|aged|old|venerable)\b", re.I)


def split_brand(name: str) -> Tuple[str, str]:
    """'aged fat Sadhorse \'Blue\'' -> ('aged fat Sadhorse', 'Blue')."""
    m = re.match(r"^(.*?)\s*'([^']*)'(.*)$", name.strip())
    if m:
        return m.group(1).strip(), (m.group(2) + m.group(3)).strip()
    return name.strip(), ""


def normalize_name(name: str) -> str:
    """Drop the article, age / condition adjectives and the branded '...' part: 'the aged fat Sadhorse \'Blue\'' -> 'Sadhorse'."""
    base, _brand = split_brand((name or "").strip().rstrip(".!"))
    base = _PREFIXES_RX.sub("", base).strip()
    return base


def name_key(name: str) -> str:
    return normalize_name(name).lower()


def prefixes_of(name: str) -> Tuple[str, List[str]]:
    """(age stage, condition words) from the adjectives in front of a creature name."""
    base, _ = split_brand(name or "")
    base = _ARTICLE_RX.sub("", base.strip())
    words = []
    while True:
        m = re.match(r"^(%s)\s+" % _PREFIX, base, re.I)
        if not m:
            break
        words.append(m.group(1).lower())
        base = base[m.end():]
    age = ""
    joined = " ".join(words)
    m = _AGE_RX.search(joined)
    if m:
        age = m.group(1).lower()
    cond = [w for w in words if w in ("fat", "starving", "diseased")]
    return age, cond


SPECIES_WORDS = ("hell horse", "horse", "unicorn", "bison", "cow", "bull", "calf", "foal", "sheep", "ram", "lamb", "pig",
                 "hen", "rooster", "chicken", "deer", "dog", "cat", "camel", "donkey", "goat", "bear", "wolf", "seal")
SPECIES_LINES = [  # examine description -> species
    (_R(r"^Horses like this one have many uses\."), "horse"),
    (_R(r"^The bison are impressive creatures"), "bison"),
    (_R(r"unicorn", re.I), "unicorn"),
    (_R(r"hell horse", re.I), "hell horse"),
    (_R(r"^A foal skips around here merrily"), "foal"),
    (_R(r"^This calf looks happy and free"), "calf"),
    (_R(r"^A small cuddly ball of fluff"), "lamb"),
]
FOAL_LINES = ("A foal skips around here merrily", "This calf looks happy and free", "A small cuddly ball of fluff",
              "foal with a budding horn")


def species_from_line(line: str) -> str:
    for rx, sp in SPECIES_LINES:
        if rx.search(line):
            return sp
    low = line.lower()
    if len(line) < 120 and not line.startswith("You "):
        for sp in sorted(SPECIES_WORDS, key=len, reverse=True):
            if re.search(r"\b%ss?\b" % re.escape(sp), low) and re.match(r"^(a|an|the|this)\b", low):
                return sp
    return ""


# ====================================================================== log patterns
TRAIT_POINTS = _R(r"^(He|She|It) has a total of (\d+) trait points\.$")
PARENTS = _R(r"^(?:His|Her|Its) mother (?:is|was) (?:the |a |an )?(.+?)\.(?:\s+(?:His|Her|Its) father (?:is|was) (?:the |a |an )?(.+?)\.)?\s*$")
FATHER_ONLY = _R(r"^(?:His|Her|Its) father (?:is|was) (?:the |a |an )?(.+?)\.\s*$")
COLOUR = _R(r"^(?:His|Her|Its) colou?r is (.+?)\.$")
BRAND = _R(r"^(?:He|She|It) has been branded by and belongs to the settlement of (.+?)\.$")
CARE = _R(r"^(?:He|She|It) is being taken care of by (.+?)\.$")
PREG = _R(r"^(?:You (?:are absolutely certain|make an educated guess that|predict|feel very confident|feel confident|guess that)\s+)?"
          r"(?:(?:she|he|it)\s+)?(?:(?:will|might)\s+)?(?:give birth|deliver) in (?:less than |about )?(.+?)\.$", re.I)
FAT_LINE = _R(r"^(?:He|She|It) (?:is very strong and has a good reserve of fat|is extremely well nourished)\.$")
STARVE_LINE = _R(r"^(?:He|She|It) (?:is starving|looks starved|is very hungry and starving)\.$", re.I)

# name hints: (regex, confirmed?)  - smile / hug are the examine itself; the others only suggest which animal it was
NAME_HINTS = [
    (_R(r"^You smile at (.+?)\.$"), True),
    (_R(r"^You hug (.+?)\.$"), True),
    (_R(r"^You start leading (.+?)\.$"), False),
    (_R(r"^You stop leading (.+?)\.$"), False),
    (_R(r"^You have now tended to (.+?) and (?:he|she|it) seems pleased\.$"), False),
    (_R(r"^You start tending to (.+?)\.$"), False),
    (_R(r"^You groom (.+?)\.$"), False),
    (_R(r"^You mount on (.+?)(?: as the driver| as a passenger)?\.$"), False),
    (_R(r"^You dismount (?:from )?(.+?)\.$"), False),
    (_R(r"^You leave the ((?:%s\s+).+?)\.$" % _PREFIX), False),            # getting off a mount
    (_R(r"^You feed (.+?)\.$"), False),
    (_R(r"^You brand (.+?)\.$"), False),
    (_R(r"^You pet (.+?)\.$"), False),
]
NAMED_ACTION = _R(r"^(?:The|An?)\s+((?:%s\s+)+.+?)\s+(?:grazes|eats .+|is grazing.*|.+ grazes)\.$" % _PREFIX)

INTIMATE = _R(r"^The (.+) and the (.+) get intimate\.$")
PROBABLY_BIRTH = _R(r"^The (.+) will probably give birth in a while\.?$")
SHYS_AWAY = _R(r"^(?:The )?(.+?) shys away and interrupts the action\.?$")
NOT_MOOD = _R(r"^(?:The )?(.+?) doesn't seem to be in the mood right now\.?$")
DEAD = _R(r"^(.+?) is dead\. R\.I\.P\.$")
BURY = _R(r"^You bury the corpse of (.+?)\.$")
TENDED = _R(r"^You have now tended to (.+?) and (?:he|she|it) seems pleased\.$")
GIVE_BIRTH = _R(r"^(.+?) gives? birth to (.+?)!$")
GROOM_NEED = _R(r"^(?:He|She|It) could use some grooming\.$")


def parse_duration(text: str) -> Optional[float]:
    """'6 days, 9 hours' -> seconds.  None when no number is found."""
    total, found = 0.0, False
    for n, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(day|hour|minute|week|month)s?", text or "", re.I):
        found = True
        total += float(n) * {"minute": 60, "hour": 3600, "day": 86400, "week": 7 * 86400, "month": 30 * 86400}[unit.lower()]
    return total if found else None


def pregnancy_estimate(text: str) -> Optional[str]:
    m = PREG.match((text or "").strip())
    if not m:
        return None
    s = m.group(1).strip()
    return s if parse_duration(s) is not None else None


def new_animal(aid: str, name: str = "") -> dict:
    return {"id": aid, "name": name, "name_source": "", "brand_name": "", "species": "", "sex": "", "age": "",
            "trait_points": None, "traits": [], "traits_seen": False, "colour": "", "mother": "", "father": "",
            "brand": "", "care": "", "tags": [], "herd": "", "notes": "", "mate": "", "not_in_mood_until": 0.0,
            "pregnant_until": 0.0, "pregnant_estimate": "", "pregnant_seen": 0.0, "pregnant_mate": "",
            "last_birth": 0.0, "last_groomed": 0.0, "last_bred": 0.0, "first_seen": 0.0, "last_seen": 0.0,
            "manual": False, "server": "", "birth_date": 0.0}


_ANIMAL_HINT_RX = _R(r"^(?:(?:the|a|an)\s+|(?:%s)\s+)" % _PREFIX, re.I)


def looks_like_animal(raw: str) -> bool:
    """'the aged fat Star' / 'mature horse' look like a creature; a bare player name ('Bob') does not.
    Used only for a smile / hug AFTER an examine, where a smile at a nearby player must not name the animal."""
    return bool(_ANIMAL_HINT_RX.match((raw or "").strip()))


def unnamed_id(b: dict) -> str:
    """Stable id of an examine that could not be named: its time plus a fingerprint of what the examine showed.
    Unlike a running number it does not change when older log files are deleted."""
    fp = "|".join(str(b.get(k) if b.get(k) is not None else "") for k in
                  ("species", "sex", "colour", "trait_points", "mother", "father", "brand", "care"))
    fp += "|" + ",".join(sorted(b.get("traits") or []))
    return "unnamed:%d:%s" % (int(round(b["ts"])), hashlib.sha1(fp.encode("utf-8")).hexdigest()[:10])


def compatible(a: dict, b: dict) -> bool:
    """False when two records (or a record and an examine block) disagree on species, sex, colour, parents,
    trait points or traits.  Missing values never disagree."""
    for k in ("species", "sex", "colour", "mother", "father"):
        x, y = (a.get(k) or "").strip().lower(), (b.get(k) or "").strip().lower()
        if x and y and x != y:
            return False
    x, y = a.get("trait_points"), b.get("trait_points")
    if x is not None and y is not None and x != y:
        return False
    ta, tb = set(a.get("traits") or []), set(b.get("traits") or [])
    if ta and tb and ta != tb:
        return False
    return True


def _strong_overlap(a: dict, b: dict) -> bool:
    """Enough shared detail to believe two unnamed examines are the same animal: the same parents, or the same
    colour and trait points."""
    if (a.get("mother") and b.get("mother")) or (a.get("father") and b.get("father")):
        return compatible(a, b)
    return bool(a.get("colour") and b.get("colour") and a.get("trait_points") is not None
                and b.get("trait_points") is not None and compatible(a, b))


def _has_detail(b: dict) -> bool:
    return any(b.get(k) for k in ("species", "colour", "mother", "father", "traits")) or b.get("trait_points") is not None


# ====================================================================== log scanner
class LogScanner:
    """Turns _Event lines into animal observations.  feed() lines in time order, then finish()."""

    def __init__(self):
        self.animals: Dict[str, dict] = {}
        self.births: List[dict] = []
        self.breedings: List[dict] = []
        self._hints: List[Tuple[float, str, bool, str]] = []      # (ts, raw name, confirmed, source text)
        self._block: Optional[dict] = None
        self._last_block_ts = 0.0
        self._pending_breed: Optional[dict] = None
        self._unnamed = 0
        self._pending_hints: List[Tuple[float, str, bool, str]] = []   # smile / hug lines after an unnamed examine
        self._open_unnamed: List[dict] = []      # unnamed examines still waiting for a smile after them / a re-examine match
        self._last_named: Optional[str] = None   # id of the last animal named by an examine
        self._after_smiles: List[Tuple[float, str]] = []   # smiles that came after an unnamed examine, not yet tied to an examine
        self.legacy_unnamed: Dict[str, str] = {} # old positional id ("unnamed:3") -> stable id, in this scan
        self.merges: Dict[str, str] = {}          # unnamed id folded into a named animal -> that animal's id
        self._last_ts = 0.0

    # ---------------------------------------------------------------- helpers
    def _find(self, name: str) -> Optional[dict]:
        k = name_key(name)
        if not k:
            return None
        for a in self.animals.values():
            if a.get("_key") == k:
                return a
        return None

    def _get_or_create(self, name: str, ts: float) -> Optional[dict]:
        a = self._find(name)
        if a is None:
            k = name_key(name)
            if not k:
                return None
            a = new_animal("log:" + k, normalize_name(name))
            a["_key"] = k
            a["first_seen"] = ts
            _b, brand = split_brand(name)
            a["brand_name"] = brand
            self.animals[a["id"]] = a
        return a

    def _close_block(self):
        b = self._block
        if b is None:
            return
        self._block = None
        ts = b["ts"]
        self._settle(ts, force=False)
        hint = None
        for h in reversed(self._hints):
            if 0 <= ts - h[0] <= NAME_WINDOW:
                hint = h
                break
            if ts - h[0] > NAME_WINDOW:
                break
        if hint is not None:
            raw, confirmed = hint[1], hint[2]
            a = self._get_or_create(raw, ts)
            src = "confirmed" if confirmed else "inferred"
            if a is None:
                return
            self._apply(a, b, hint, src)
            self._last_named = a["id"]
            # unnamed examines before this smile belong to this animal when they agree with it
            before = [p for p in self._open_unnamed if p["id"] in self.animals and p["end"] <= hint[0]
                      and 0 <= ts - p["end"] <= AFTER_WINDOW + NAME_WINDOW]
            for p in before:
                if compatible(a, p["block"]):
                    self._fold_into(p["id"], a)
            kept = {p["id"] for p in before}
            self._open_unnamed = [p for p in self._open_unnamed if p["id"] not in kept and p["id"] in self.animals]
            self._after_smiles = [x for x in self._after_smiles if x[0] > ts]
            return
        # no name before the examine: keep it unnamed for now; a smile right after it, or a later re-examine
        # without a smile, can still tie it to a known animal (see _after_hint / _settle)
        aid = unnamed_id(b)
        n = 2
        while aid in self.animals:
            aid = "%s:%d" % (unnamed_id(b), n)
            n += 1
        self._unnamed += 1
        a = new_animal(aid, "(unnamed examine %d)" % self._unnamed)
        a["_key"] = ""
        a["first_seen"] = ts
        self.animals[aid] = a
        self.legacy_unnamed["unnamed:%d" % self._unnamed] = aid
        self._apply(a, b, None, "unnamed")
        self._open_unnamed.append({"id": aid, "block": dict(b), "end": b.get("end", ts), "ts": ts})
        later = [h for h in self._pending_hints if h[0] >= ts]
        self._pending_hints = []
        for h in later:
            self._after_smiles.append((h[0], h[1]))

    def _apply(self, a: dict, b: dict, hint, src: str):
        if hint is not None:
            age, cond = prefixes_of(hint[1])
            if age:
                a["age"] = age
            for c in cond:
                if c not in a["tags"]:
                    a["tags"].append(c)
            _b, brand = split_brand(hint[1])
            if brand:
                a["brand_name"] = brand
            if a["name_source"] != "confirmed" or hint[2]:
                a["name_source"] = src if a["name_source"] != "confirmed" else "confirmed"
        elif a.get("name_source") != "confirmed":
            a["name_source"] = a.get("name_source") or "unnamed"
            if a["id"].startswith("unnamed:"):
                a["name_source"] = "unnamed"
        for k in ("sex", "species", "colour", "mother", "father", "brand", "care", "age"):
            if b.get(k):
                a[k] = b[k]
        if b.get("trait_points") is not None:
            a["trait_points"] = b["trait_points"]
        if b.get("traits"):
            a["traits"] = sorted(set(a["traits"]) | set(b["traits"]))
            a["traits_seen"] = True
        elif b.get("trait_points") is not None:
            a["traits_seen"] = a["traits_seen"] or False
        for c in b.get("cond", []):
            if c not in a["tags"]:
                a["tags"].append(c)
        if b.get("due"):
            self._set_pregnant(a, b["ts_due"], b["due"])
        a["last_seen"] = max(a["last_seen"], b.get("end", b["ts"]))

    # ---------------------------------------------------------------- unnamed examines
    def _fold_into(self, src_id: str, dst: dict):
        """Move an unnamed examine's record into animal dst (dst keeps its own non-empty values where they conflict)."""
        src = self.animals.pop(src_id, None)
        if src is None:
            return
        for k, v in src.items():
            if k in ("id", "name", "name_source", "_key", "first_seen", "last_seen"):
                continue
            if k == "tags":
                dst["tags"] = list(dst.get("tags") or []) + [t for t in v if t not in (dst.get("tags") or [])]
            elif k == "traits":
                dst["traits"] = sorted(set(dst.get("traits") or []) | set(v or []))
            elif k in ("last_groomed", "last_bred", "not_in_mood_until", "last_birth"):
                dst[k] = max(dst.get(k) or 0, v or 0)
            elif k == "pregnant_seen":
                if (v or 0) > (dst.get(k) or 0):
                    dst["pregnant_seen"] = v
                    dst["pregnant_until"] = src.get("pregnant_until", 0.0)
                    dst["pregnant_estimate"] = src.get("pregnant_estimate", "")
            elif k in ("pregnant_until", "pregnant_estimate"):
                continue
            elif dst.get(k) in ("", None, 0, 0.0) and v not in ("", None):
                dst[k] = v
        dst["first_seen"] = min([x for x in (dst.get("first_seen"), src.get("first_seen")) if x] or [0])
        dst["last_seen"] = max(dst.get("last_seen") or 0, src.get("last_seen") or 0)
        self.merges[src_id] = dst["id"]
        for k, v in list(self.merges.items()):
            if v == src_id:
                self.merges[k] = dst["id"]

    def _named_animals(self) -> List[dict]:
        return [a for a in self.animals.values() if not a["id"].startswith("unnamed:")]

    def _after_hint(self, ts: float, raw: str):
        """A smile / hug with no examine after it: if an examine with no name came just before it, that examine was this animal."""
        if not self._open_unnamed or not looks_like_animal(raw):
            return
        pend = [p for p in self._open_unnamed if p["id"] in self.animals and 0 <= ts - p["end"] <= AFTER_WINDOW]
        if not pend:
            return
        target = self._get_or_create(raw, ts)
        if target is None:
            return
        group = [p for p in pend if compatible(target, p["block"])]
        if not group:
            return
        ids = {p["id"] for p in group}
        for p in group:
            self._fold_into(p["id"], target)
        age, cond = prefixes_of(raw)
        if age:
            target["age"] = age
        for c in cond:
            if c not in target["tags"]:
                target["tags"].append(c)
        _b, brand = split_brand(raw)
        if brand:
            target["brand_name"] = brand
        target["name_source"] = "confirmed"
        self._last_named = target["id"]
        self._open_unnamed = [p for p in self._open_unnamed if p["id"] not in ids]

    def _match_known(self, group: List[dict]) -> Optional[dict]:
        """Which known animal an unnamed examine (or several of the same animal) belongs to, if it is clear."""
        blocks = [p["block"] for p in group]
        if not all(_has_detail(b) for b in blocks):
            return None
        last = self.animals.get(self._last_named or "")
        if last is not None and all(compatible(last, b) for b in blocks):
            return last
        cands = [a for a in self._named_animals() if all(compatible(a, b) for b in blocks)]
        return cands[0] if len(cands) == 1 else None

    def _settle(self, now: float, force: bool = False):
        """Unnamed examines whose 'smile after' window has passed: tie them to a known animal when that is clear,
        otherwise leave them as separate unnamed rows."""
        still = []
        for sts, raw in self._after_smiles:
            if force or now - sts > NAME_WINDOW:
                self._after_hint(sts, raw)
            else:
                still.append((sts, raw))
        self._after_smiles = still
        if not self._open_unnamed:
            return
        keep, ready = [], []
        for p in self._open_unnamed:
            if p["id"] not in self.animals:
                continue
            (ready if (force or now - p["end"] > AFTER_WINDOW) else keep).append(p)
        self._open_unnamed = keep
        if not ready:
            return
        groups: List[List[dict]] = []
        for p in ready:
            for g in groups:
                if all(compatible(q["block"], p["block"]) for q in g) and any(
                        (q["block"].get(k) and p["block"].get(k)) for q in g for k in ("colour", "mother", "species")):
                    g.append(p)
                    break
            else:
                groups.append([p])
        for g in groups:
            target = self._match_known(g)
            if target is not None:
                for p in g:
                    self._fold_into(p["id"], target)
                    target["last_seen"] = max(target["last_seen"], p["block"].get("end", p["ts"]))
            else:
                # no known named animal fits: repeated unnamed examines of one animal (same details) share one row
                ids = {p["id"] for p in g}
                blocks = [p["block"] for p in g]
                earlier = [a for a in self.animals.values() if a["id"].startswith("unnamed:") and a["id"] not in ids
                           and a["id"] not in {q["id"] for q in self._open_unnamed}]
                fit = [a for a in earlier if all(compatible(a, b) for b in blocks) and _strong_overlap(a, blocks[0])]
                first = fit[0] if len(fit) == 1 else (self.animals.get(g[0]["id"]) if len(g) > 1 else None)
                if first is not None and _strong_overlap(first, blocks[0]):
                    for p in g:
                        if p["id"] != first["id"]:
                            self._fold_into(p["id"], first)

    def _set_pregnant(self, a: dict, ts: float, est: str):
        secs = parse_duration(est)
        if secs is None:
            return
        if ts >= a.get("pregnant_seen", 0.0):
            a["pregnant_until"] = ts + secs
            a["pregnant_estimate"] = est
            a["pregnant_seen"] = ts
            if a["sex"] == "":
                a["sex"] = "female"

    # ---------------------------------------------------------------- lines
    def feed(self, ts: float, text: str):
        text = (text or "").strip()
        if not text:
            return
        if self._block is not None and ts - self._last_block_ts > BLOCK_GAP:
            self._close_block()
        if self._pending_breed is not None and ts - self._pending_breed["ts"] > BREED_LINK_WINDOW:
            self._pending_breed = None

        self._last_ts = max(self._last_ts, ts)
        smiled = None
        for rx, confirmed in NAME_HINTS:
            m = rx.match(text)
            if m:
                self._hints.append((ts, m.group(1), confirmed, text))
                self._hints = self._hints[-50:]
                if confirmed:
                    smiled = m.group(1)
                break
        if self._block is None:
            self._settle(ts)
        if smiled is not None and self._block is None and self._open_unnamed:
            self._after_smiles.append((ts, smiled))
        elif smiled is not None and self._block is not None:
            self._pending_hints.append((ts, smiled, True, text))

        if TRAIT_POINTS.match(text):
            self._close_block()
            m = TRAIT_POINTS.match(text)
            self._block = {"ts": ts, "end": ts, "trait_points": int(m.group(2)),
                           "sex": {"he": "male", "she": "female"}.get(m.group(1).lower(), ""), "lines": []}
            # look back over the block that led to the trait-points line
            for t, s in self._recent_before(ts):
                self._scan_block_line(self._block, s)
            self._recent = []
            self._last_block_ts = ts
            self._after(ts, text)
            return
        if self._block is not None:
            self._scan_block_line(self._block, text)
            self._block["end"] = ts
            self._last_block_ts = ts
            if PARENTS.match(text) or FATHER_ONLY.match(text):
                self._close_block()
        else:
            self._recent = [(t, s) for t, s in getattr(self, "_recent", []) if ts - t <= BLOCK_GAP]
            self._recent.append((ts, text))
        self._after(ts, text)

    def _recent_before(self, ts: float) -> List[Tuple[float, str]]:
        return [(t, s) for t, s in getattr(self, "_recent", []) if ts - t <= BLOCK_GAP]

    def _scan_block_line(self, b: dict, s: str):
        m = BRAND.match(s)
        if m:
            b["brand"] = m.group(1); return
        m = CARE.match(s)
        if m:
            b["care"] = m.group(1); return
        m = COLOUR.match(s)
        if m:
            b["colour"] = m.group(1); return
        m = PARENTS.match(s)
        if m:
            b["mother"] = normalize_name(m.group(1))
            if m.group(2):
                b["father"] = normalize_name(m.group(2))
            return
        m = FATHER_ONLY.match(s)
        if m:
            b["father"] = normalize_name(m.group(1)); return
        est = pregnancy_estimate(s)
        if est and s.lower().startswith(("you ", "she ", "it ", "he ")):
            b["due"] = est; b["ts_due"] = b["ts"]; return
        tr = traits_in_line(s)
        if tr and not s.startswith("You "):
            b.setdefault("traits", []).extend(tr)
        if FAT_LINE.match(s):
            b.setdefault("cond", []).append("fat")
        sp = species_from_line(s)
        if sp and not b.get("species"):
            b["species"] = sp
        if any(s.startswith(f) or f in s for f in FOAL_LINES) and not b.get("age"):
            b["age"] = "young foal"
        m = re.match(r"^(He|She|It) ", s)
        if m and not b.get("sex"):
            b["sex"] = {"he": "male", "she": "female"}.get(m.group(1).lower(), "")

    def _after(self, ts: float, text: str):
        """Events that are not part of an examine block."""
        m = INTIMATE.match(text)
        if m:
            a, b = normalize_name(m.group(1)), normalize_name(m.group(2))
            self._pending_breed = {"ts": ts, "a": a, "b": b, "a_raw": m.group(1), "b_raw": m.group(2)}
            for raw in (m.group(1), m.group(2)):
                an = self._get_or_create(raw, ts)
                if an is not None:
                    an["last_bred"] = ts
                    age, cond = prefixes_of(raw)
                    if age:
                        an["age"] = age
            return
        est = pregnancy_estimate(text)
        if est and self._block is None and text.lower().startswith("you "):
            pb = self._pending_breed
            if pb is not None:
                self._pending_breed = None
                self._link_breeding(pb, ts, est)
            return
        m = PROBABLY_BIRTH.match(text)
        if m:
            an = self._get_or_create(m.group(1), ts)
            if an is not None:
                an["sex"] = an["sex"] or "female"
                if not an["pregnant_until"] or an["pregnant_until"] < ts:
                    an["pregnant_until"] = ts + 8 * 86400
                    an["pregnant_estimate"] = "about 8 days (breeding message, examine for a better estimate)"
                    an["pregnant_seen"] = ts
            return
        m = SHYS_AWAY.match(text) or NOT_MOOD.match(text)
        if m:
            pb = self._pending_breed
            names = [m.group(1)]
            if pb is not None:
                names = [pb["a_raw"], pb["b_raw"]]
                self._pending_breed = None
            for raw in names:
                an = self._find(raw)
                if an is not None:
                    an["not_in_mood_until"] = max(an["not_in_mood_until"], ts + NOT_IN_MOOD)
            return
        m = TENDED.match(text)
        if m:
            an = self._get_or_create(m.group(1), ts)
            if an is not None:
                an["last_groomed"] = ts
                age, _c = prefixes_of(m.group(1))
                if age:
                    an["age"] = age
            return
        m = GIVE_BIRTH.match(text)
        if m:
            mother = self._find(m.group(1))
            self.births.append({"ts": ts, "mother": normalize_name(m.group(1)), "young": m.group(2)})
            if mother is not None:
                mother["pregnant_until"] = 0.0
                mother["pregnant_estimate"] = ""
                mother["last_birth"] = ts
                mother["not_in_mood_until"] = max(mother["not_in_mood_until"], ts + POST_BIRTH)
            return
        m = DEAD.match(text) or BURY.match(text)
        if m:
            an = self._find(m.group(1))
            if an is not None and "dead" not in an["tags"]:
                an["tags"].append("dead")
            return

    def _link_breeding(self, pb: dict, ts: float, est: str):
        A, B = self._get_or_create(pb["a_raw"], pb["ts"]), self._get_or_create(pb["b_raw"], pb["ts"])
        if A is None or B is None:
            return
        female, male = None, None
        if A["sex"] == "female" or B["sex"] == "male":
            female, male = A, B
        if B["sex"] == "female" or A["sex"] == "male":
            female, male = B, A
        if female is None:                        # sexes unknown: the animal that was led is listed first
            female, male = A, B
        self._set_pregnant(female, ts, est)
        female["pregnant_mate"] = male["name"]
        female["sex"] = "female"
        male["sex"] = male["sex"] or "male"
        male["not_in_mood_until"] = max(male["not_in_mood_until"], pb["ts"] + NOT_IN_MOOD)
        self.breedings.append({"ts": pb["ts"], "female": female["name"], "male": male["name"], "estimate": est,
                               "due": ts + (parse_duration(est) or 0.0),
                               "sexes_known": bool(A["sex"] or B["sex"])})

    def settle_now(self, now: float):
        """Live use: let unnamed examines whose 'smile after' window has passed be matched (wall clock)."""
        if self._block is None:
            self._settle(now)

    def finish(self):
        self._close_block()
        self._settle(self._last_ts, force=True)
        for a in self.animals.values():
            a.pop("_key", None)
        return self


# ====================================================================== advisor options and presets
DEFAULT_OPTIONS = {
    "skip_not_in_mood": True, "skip_pregnant": True, "skip_recent_birth": True, "skip_foals_young": True,
    "skip_adolescent": False, "skip_dead_sold": True, "skip_other_herds": False, "skip_paired": False,
    "discard_bad_traits": False, "discard_inbreeding": True,
}
STARTER_TEMPLATES = {
    "Speed": {"unbelievably_fast": 5, "lightning_movement": 4, "very_strong_legs": 3, "fleeter_movement": 2,
              "accustomed_to_water": 1},
    "Draft": {"carry_more": 5, "strong_body": 4, "strong_legs": 3, "stronger_than_normal": 3, "more_nimble": 2,
              "easy_on_gear": 1},
    "War": {"fight_fiercely": 5, "tough_bugger": 4, "especially_loyal": 2, "extremely_tame": 1},
    "Output": {"very_good_genes": 4, "more_resources": 4, "vibrant": 3, "prize_winning": 3, "plump_butcher": 2},
    "General": {},
}
for _t in STARTER_TEMPLATES.values():
    for _k, _v in TRAITS.items():
        if _v["negative"]:
            _t.setdefault(_k, -3)


def default_preset() -> dict:
    return {"weights": {k: 0 for k in TRAITS}, "bad_weight": 1.0, "prefer_unique": False, "unique_weight": 3.0,
            "inbreeding_penalty": 5.0, "color_weights": {}}


# ====================================================================== the store
class AnimalHusbandry:
    def __init__(self, path: str = "", clock: Callable[[], float] = time.time):
        self.path = path
        self.clock = clock
        self.file = JsonFile(path, clock, every=0.0)
        self.lock = threading.RLock()
        self.user = self.file.load({}) or {}
        self._defaults()
        self.scanner = LogScanner()
        self.log_dir = ""
        self.loaded = False
        self._live_recent: List[Tuple[float, str]] = []

    def _defaults(self):
        u = self.user
        u.setdefault("version", 1)
        u.setdefault("herds", [DEFAULT_HERD])
        if DEFAULT_HERD not in u["herds"]:
            u["herds"].insert(0, DEFAULT_HERD)
        u.setdefault("active_herd", DEFAULT_HERD)
        u.setdefault("animals", {})          # id -> user overlay
        u.setdefault("manual", {})           # id -> manual animal base record
        u.setdefault("aliases", {})          # merged id -> kept id
        u.setdefault("removed", [])
        u.setdefault("presets", {"Default": default_preset()})
        u.setdefault("preset", "Default")
        opts = dict(DEFAULT_OPTIONS)
        opts.update(u.get("options") or {})
        u["options"] = opts

    def save(self):
        if self.path:
            self.file.save(self.user)

    # ---------------------------------------------------------------- logs
    def backfill(self, log_dir: str):
        sc = LogScanner()
        if log_dir and os.path.isdir(log_dir):
            for p in sorted(glob.glob(os.path.join(log_dir, "_Event.*"))):
                for ts, body in iter_dated(p):
                    sc.feed(ts, body)
        sc.finish()
        with self.lock:
            self.scanner = sc
            self.log_dir = log_dir
            self.loaded = True
            self._live_recent = []

    def feed(self, ev):
        """A live log event from the tailer (only _Event lines are used)."""
        if getattr(ev, "source", "") != "event":
            return
        text = getattr(ev, "text", "") or ""
        ts = stamp_live(getattr(ev, "hms", None), self.clock())
        with self.lock:
            key = (round(ts), text)
            if key in self._live_recent:
                return
            self._live_recent.append(key)
            self._live_recent = self._live_recent[-300:]
            self.scanner.feed(ts, text)

    # ---------------------------------------------------------------- records
    def _legacy_unnamed_map(self) -> Dict[str, str]:
        """Old positional unnamed ids ("unnamed:2") saved by earlier versions -> stable unnamed ids.

        Worked out once, the first time the logs are read after the upgrade, and stored in animal_husbandry.json.
        After that the stored map is used, so deleting old log files later never moves those edits to another animal.
        A legacy id whose examine is no longer in the logs is not mapped (its edits simply stay unused)."""
        keys = set(self.user.get("animals", {})) | set(self.user.get("manual", {})) | set(self.user.get("aliases", {})) \
            | set(self.user["aliases"].values()) | set(self.user.get("removed", [])) | set(self.user.get("animal_herds", {}))
        legacy = {k for k in keys if isinstance(k, str) and LEGACY_UNNAMED.match(k)}
        if not legacy:
            return {}
        stored = self.user.get("legacy_unnamed")
        if not isinstance(stored, dict):
            if not self.loaded:
                return {}
            stored = {k: self.scanner.legacy_unnamed[k] for k in sorted(legacy) if k in self.scanner.legacy_unnamed}
            self.user["legacy_unnamed"] = stored
            self.save()
        out = {}
        for k in legacy:
            if k in stored:
                target = stored[k]
                target = self.scanner.merges.get(target, target)
                out[k] = self._resolve(target)
        return out

    def _resolve(self, aid: str) -> str:
        seen = set()
        while aid in self.user["aliases"] and aid not in seen:
            seen.add(aid)
            aid = self.user["aliases"][aid]
        return aid

    def animals(self) -> List[dict]:
        """All animals: log data + manual animals + your edits."""
        with self.lock:
            base: Dict[str, dict] = {}
            for aid, a in self.scanner.animals.items():
                base[aid] = copy.deepcopy(a)
            for aid, a in self.user["manual"].items():
                base[aid] = copy.deepcopy(a)
            # legacy positional unnamed:N edits / merges / removals saved by earlier versions: map them to the
            # matching stable unnamed id (when that id is not already used directly)
            legacy_map = self._legacy_unnamed_map()

            def _map_id(x: str) -> str:
                return legacy_map.get(x, self.scanner.merges.get(x, x))

            # merges: fold merged records into the kept one
            for src, dst in list(self.user["aliases"].items()):
                src = _map_id(src)
                dst = _map_id(self._resolve(dst))
                if src == dst:
                    continue
                if src in base:
                    rec = base.pop(src)
                    if dst in base:
                        _fold(base[dst], rec)
                    else:
                        rec["id"] = dst
                        base[dst] = rec

            removed = {_map_id(x) for x in self.user["removed"]}
            # collect user overlays for legacy unnamed:N ids whose stable id has no overlay yet
            legacy_ov: Dict[str, dict] = {}
            for old_id, target in legacy_map.items():
                if old_id in self.user["animals"] and target not in self.user["animals"] and target not in legacy_ov:
                    legacy_ov[target] = self.user["animals"][old_id]
            out = []
            changed = False
            for aid, a in base.items():
                if aid in removed:
                    continue
                ov = self.user["animals"].get(aid) or legacy_ov.get(aid) or {}
                for k, v in ov.items():
                    if k == "tags":
                        a["tags"] = list(v)
                    elif k == "traits":
                        a["traits"] = list(v)
                        a["traits_manual"] = True
                    else:
                        a[k] = v
                if not a.get("herd"):
                    herds_of = self.user.setdefault("animal_herds", {})
                    if aid not in herds_of:          # newly discovered: goes to the active herd, and stays there
                        herds_of[aid] = self.user["active_herd"]
                        changed = True
                    a["herd"] = herds_of[aid]
                elif a["herd"] not in self.user["herds"]:
                    a["herd"] = DEFAULT_HERD
                out.append(a)
            if changed:
                self.save()
            by_id = {a["id"]: a for a in out}
            for a in out:
                if a.get("mate") and a["mate"] not in by_id:
                    a["mate"] = ""
            return sorted(out, key=lambda a: (a["name"].lower()))

    def animal(self, aid: str) -> Optional[dict]:
        aid = self._resolve(aid)
        for a in self.animals():
            if a["id"] == aid:
                return a
        return None

    def by_name(self, name: str) -> Optional[dict]:
        k = name_key(name)
        for a in self.animals():
            if name_key(a["name"]) == k:
                return a
        return None

    # ---------------------------------------------------------------- herds
    @property
    def herds(self) -> List[str]:
        return list(self.user["herds"])

    def add_herd(self, name: str) -> bool:
        name = (name or "").strip()
        with self.lock:
            if not name or any(h.lower() == name.lower() for h in self.user["herds"]):
                return False
            self.user["herds"].append(name)
            self.save()
            return True

    def rename_herd(self, old: str, new: str) -> bool:
        new = (new or "").strip()
        with self.lock:
            if old not in self.user["herds"] or not new or old == DEFAULT_HERD:
                return False
            if any(h.lower() == new.lower() for h in self.user["herds"] if h != old):
                return False
            self.user["herds"][self.user["herds"].index(old)] = new
            for aid in set(list(self.user["animals"]) + list(self.user["manual"])):
                for d in (self.user["animals"].get(aid), self.user["manual"].get(aid)):
                    if d is not None and d.get("herd") == old:
                        d["herd"] = new
            if self.user["active_herd"] == old:
                self.user["active_herd"] = new
            self.save()
            return True

    def delete_herd(self, name: str) -> bool:
        """Delete a herd; its animals move to the default herd."""
        with self.lock:
            if name not in self.user["herds"] or name == DEFAULT_HERD:
                return False
            for a in self.animals():
                if a["herd"] == name:
                    self.user["animals"].setdefault(a["id"], {})["herd"] = DEFAULT_HERD
            self.user["herds"].remove(name)
            if self.user["active_herd"] == name:
                self.user["active_herd"] = DEFAULT_HERD
            self.save()
            return True

    def set_active_herd(self, name: str):
        with self.lock:
            if name in self.user["herds"]:
                self.user["active_herd"] = name
                self.save()

    def move_to_herd(self, ids: Iterable[str], herd: str):
        with self.lock:
            if herd not in self.user["herds"]:
                return
            for aid in ids:
                self.user["animals"].setdefault(self._resolve(aid), {})["herd"] = herd
            self.save()

    # ---------------------------------------------------------------- editing
    EDITABLE = ("name", "species", "sex", "age", "trait_points", "colour", "mother", "father", "notes", "herd",
                "brand", "care", "birth_date", "server")

    def add_animal(self, name: str, herd: str = "", **fields) -> str:
        aid = "manual:" + uuid.uuid4().hex[:10]
        with self.lock:
            a = new_animal(aid, normalize_name(name) or name)
            a["manual"] = True
            a["name_source"] = "manual"
            a["herd"] = herd if herd in self.user["herds"] else self.user["active_herd"]
            a["first_seen"] = a["last_seen"] = self.clock()
            for k, v in fields.items():
                if k in self.EDITABLE or k in ("traits", "tags"):
                    a[k] = v
            self.user["manual"][aid] = a
            self.save()
        return aid

    def edit_animal(self, aid: str, **fields):
        with self.lock:
            aid = self._resolve(aid)
            ov = self.user["animals"].setdefault(aid, {})
            for k, v in fields.items():
                if k in self.EDITABLE:
                    if k in ("mother", "father") and isinstance(v, str):
                        v = normalize_name(v)
                    if k == "trait_points" and v in ("", None):
                        v = None
                    ov[k] = v
                elif k in ("traits", "tags"):
                    ov[k] = list(v)
            if "name" in fields:
                ov["name_source"] = "manual"
            self.save()

    def set_tag(self, aid: str, tag: str, on: bool):
        a = self.animal(aid)
        if a is None:
            return
        tags = [t for t in a["tags"] if t != tag] + ([tag] if on else [])
        self.edit_animal(aid, tags=tags)

    def set_not_in_mood(self, aid: str, seconds: float):
        with self.lock:
            self.user["animals"].setdefault(self._resolve(aid), {})["not_in_mood_until"] = \
                (self.clock() + seconds) if seconds > 0 else 0.0
            self.save()

    def set_mates(self, a: str, b: str):
        with self.lock:
            a, b = self._resolve(a), self._resolve(b)
            if a == b:
                return
            for x, y in ((a, b), (b, a)):
                self.user["animals"].setdefault(x, {})["mate"] = y
            self.save()

    def clear_mate(self, aid: str):
        with self.lock:
            aid = self._resolve(aid)
            mate = (self.user["animals"].get(aid) or {}).get("mate")
            self.user["animals"].setdefault(aid, {})["mate"] = ""
            if mate:
                self.user["animals"].setdefault(mate, {})["mate"] = ""
            self.save()

    def merge(self, keep: str, other: str) -> bool:
        """Merge duplicate rows: 'other' is folded into 'keep' (kept values win, missing ones are filled)."""
        with self.lock:
            keep, other = self._resolve(keep), self._resolve(other)
            if keep == other:
                return False
            self.user["aliases"][other] = keep
            self.save()
            return True

    def remove_animal(self, aid: str):
        with self.lock:
            aid = self._resolve(aid)
            if aid not in self.user["removed"]:
                self.user["removed"].append(aid)
            self.save()

    # ---------------------------------------------------------------- presets
    def preset(self, name: str = "") -> dict:
        p = copy.deepcopy(default_preset())
        src = self.user["presets"].get(name or self.user["preset"]) or {}
        for k, v in src.items():
            if k == "weights":
                p["weights"].update({kk: vv for kk, vv in v.items() if kk in TRAITS})
            else:
                p[k] = v
        return p

    def save_preset(self, name: str, data: dict):
        with self.lock:
            self.user["presets"][name] = copy.deepcopy(data)
            self.save()

    def delete_preset(self, name: str) -> bool:
        with self.lock:
            if name == "Default" or name not in self.user["presets"]:
                return False
            del self.user["presets"][name]
            if self.user["preset"] == name:
                self.user["preset"] = "Default"
            self.save()
            return True

    def set_preset(self, name: str):
        with self.lock:
            if name in self.user["presets"]:
                self.user["preset"] = name
                self.save()

    def apply_template(self, preset_name: str, template: str):
        if template not in STARTER_TEMPLATES:
            return
        p = self.preset(preset_name)
        p["weights"] = {k: 0 for k in TRAITS}
        p["weights"].update(STARTER_TEMPLATES[template])
        self.save_preset(preset_name, p)

    def set_options(self, **opts):
        with self.lock:
            for k, v in opts.items():
                if k in DEFAULT_OPTIONS:
                    self.user["options"][k] = bool(v)
            self.save()

    # ---------------------------------------------------------------- advisor
    def advise(self, aid: str, preset: str = "", now: Optional[float] = None, options: Optional[dict] = None) -> List[dict]:
        now = self.clock() if now is None else now
        me = self.animal(aid)
        if me is None:
            return []
        p = self.preset(preset)
        o = dict(self.user["options"])
        o.update(options or {})
        out = []
        for c in self.animals():
            if c["id"] == me["id"]:
                continue
            r = evaluate_pair(me, c, p, o, now)
            if r is None:
                continue
            r["animal"] = c
            out.append(r)
        out.sort(key=lambda r: (r["status"] != "ok", r["status"] == "skipped",
                                -(r["value"] if r["value"] is not None and math.isfinite(r["value"]) else -1e18),
                                r["animal"]["name"].lower()))
        return out

    # ---------------------------------------------------------------- pregnancies / births
    def pregnancies(self, now: Optional[float] = None) -> List[dict]:
        now = self.clock() if now is None else now
        out = []
        for a in self.animals():
            if a.get("pregnant_until") and a["pregnant_until"] > now - 86400 and "dead" not in a["tags"]:
                if a.get("last_birth") and a["last_birth"] >= a.get("pregnant_seen", 0):
                    continue
                out.append(a)
        return sorted(out, key=lambda a: a["pregnant_until"])

    def births(self) -> List[dict]:
        return list(reversed(self.scanner.births))

    # ---------------------------------------------------------------- import / export
    CSV_COLUMNS = ["Name", "Herd", "Species", "Sex", "Age", "Trait points", "Traits", "Colour", "Mother", "Father",
                   "Tags", "Mate", "Pregnant until", "Not in mood until", "Last groomed", "Brand", "Cared by", "Notes"]

    def export_csv(self, path: str, herd: str = "") -> int:
        rows = [a for a in self.animals() if not herd or a["herd"] == herd]
        names = {a["id"]: a["name"] for a in self.animals()}
        fmt = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else ""
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(self.CSV_COLUMNS)
            for a in rows:
                w.writerow([a["name"], a["herd"], a["species"], a["sex"], a["age"],
                            "" if a["trait_points"] is None else a["trait_points"],
                            "; ".join(TRAITS[t]["short"] for t in a["traits"] if t in TRAITS), a["colour"], a["mother"],
                            a["father"], ", ".join(a["tags"]), names.get(a.get("mate", ""), ""),
                            fmt(a.get("pregnant_until")), fmt(a.get("not_in_mood_until")), fmt(a.get("last_groomed")),
                            a["brand"], a["care"], a["notes"]])
        return len(rows)

    def import_granger_xml(self, path: str, herd_name: str = "") -> Tuple[str, int]:
        """Import a herd exported by Wurm Assistant's Granger (XML).  Returns (herd name, animals imported)."""
        if os.path.getsize(path) > 20 * 1024 * 1024:
            raise ValueError("file too large to be a herd export")
        with open(path, "rb") as f:
            raw = f.read()
        if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
            raise ValueError("XML with a DOCTYPE or ENTITY declaration is not accepted")
        root = ET.fromstring(raw)
        if root.tag != "Herd":
            raise ValueError("not a Granger herd export (root element is not <Herd>)")
        herd = (herd_name or root.get("OriginalHerdName") or "Imported herd").strip()
        if herd not in self.user["herds"]:
            self.add_herd(herd)
        n = 0
        for el in list(root.findall("Creature")) + list(root.findall("Horse")):
            g = lambda tag: (el.findtext(tag) or "").strip()
            name = g("Name")
            if not name:
                continue
            traits = []
            tx = el.find("Traits")
            if tx is not None:
                for t in tx.findall("Trait"):
                    try:
                        k = GRANGER_TRAIT_IDS.get(int(t.get("TraitId", "0")))
                    except ValueError:
                        k = None
                    if k:
                        traits.append(k)
            sex = g("Gender").lower()
            age = _granger_age(g("Age"))
            colour = g("CreatureColorId")
            if colour.startswith("d:"):
                colour = re.sub(r"(?<!^)(?=[A-Z])", " ", colour[2:]).lower()
            if colour == "unknown":
                colour = ""
            tags = [t.strip().lower() for t in g("Tags").split(",") if t.strip()]
            existing = self.by_name(name)
            fields = dict(species="", sex=sex if sex in ("male", "female") else "", age=age, colour=colour,
                          mother=normalize_name(g("Mother")), father=normalize_name(g("Father")),
                          notes=g("Comments"), traits=sorted(set(traits)), tags=tags, herd=herd)
            if existing is not None:
                self.edit_animal(existing["id"], **{k: v for k, v in fields.items() if v not in ("", [], None)})
                aid = existing["id"]
            else:
                aid = self.add_animal(name, herd, **{k: v for k, v in fields.items() if k != "herd"})
                self.edit_animal(aid, herd=herd)
            pu = _parse_dt(g("PregnantUntil"))
            nim = _parse_dt(g("NotInMoodUntil"))
            gr = _parse_dt(g("GroomedOn"))
            with self.lock:
                ov = self.user["animals"].setdefault(self._resolve(aid), {})
                if pu:
                    ov["pregnant_until"] = pu
                    ov["pregnant_seen"] = pu
                if nim:
                    ov["not_in_mood_until"] = nim
                if gr:
                    ov["last_groomed"] = gr
                self.save()
            n += 1
        return herd, n


def _fold(dst: dict, src: dict):
    for k, v in src.items():
        if k in ("id",):
            continue
        if k == "tags":
            dst["tags"] = list(dst.get("tags") or []) + [t for t in v if t not in (dst.get("tags") or [])]
        elif k == "traits":
            dst["traits"] = sorted(set(dst.get("traits") or []) | set(v or []))
        elif k in ("last_seen", "last_groomed", "last_bred", "not_in_mood_until", "pregnant_until", "last_birth"):
            dst[k] = max(dst.get(k) or 0, v or 0)
        elif k == "first_seen":
            dst[k] = min([x for x in (dst.get(k), v) if x] or [0])
        elif dst.get(k) in ("", None, 0, 0.0) and v not in ("", None):
            dst[k] = v
    if dst.get("name_source") != "confirmed" and src.get("name_source") == "confirmed":
        dst["name_source"] = "confirmed"


def _granger_age(s: str) -> str:
    m = {"youngfoal": "young foal", "adolescentfoal": "adolescent foal", "young": "young", "adolescent": "adolescent",
         "mature": "mature", "aged": "aged", "old": "old", "venerable": "venerable",
         "100": "young foal", "200": "adolescent foal", "300": "young", "400": "adolescent", "500": "mature",
         "600": "aged", "700": "old", "800": "venerable"}
    return m.get((s or "").strip().lower(), "")


def _parse_dt(s: str) -> float:
    s = (s or "").strip()
    if not s:
        return 0.0
    from datetime import datetime
    for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return 0.0


# ====================================================================== pair evaluation
def inbreeding_relation(a: dict, b: dict) -> str:
    """'parent/child', 'siblings' or '' - uses normalized parent names."""
    an, bn = name_key(a["name"]), name_key(b["name"])
    ap = {name_key(x) for x in (a.get("mother"), a.get("father")) if x}
    bp = {name_key(x) for x in (b.get("mother"), b.get("father")) if x}
    if bn and bn in ap or an and an in bp:
        return "parent/child"
    if ap & bp:
        return "siblings"
    return ""


def _negative(traits: Iterable[str], p: dict) -> List[str]:
    out = []
    for t in traits:
        w = p["weights"].get(t, 0)
        if w < 0 or (w == 0 and TRAITS.get(t, {}).get("negative")):
            out.append(t)
    return out


def evaluate_pair(me: dict, c: dict, p: dict, o: dict, now: float) -> Optional[dict]:
    """Score candidate c as a mate for 'me'.  None = not a candidate (same sex)."""
    if me.get("sex") and c.get("sex") and me["sex"] == c["sex"]:
        return None
    reasons = []
    tags = set(c.get("tags") or [])
    if o.get("skip_dead_sold") and tags & {"dead", "sold"}:
        reasons.append("dead/sold")
    if o.get("skip_not_in_mood") and (c.get("not_in_mood_until") or 0) > now:
        reasons.append("not in mood")
    if o.get("skip_pregnant") and (c.get("pregnant_until") or 0) > now:
        reasons.append("pregnant")
    if o.get("skip_recent_birth") and c.get("last_birth") and now - c["last_birth"] < POST_BIRTH:
        reasons.append("gave birth < 24 h")
    if o.get("skip_foals_young") and (c.get("age") in ("young foal", "adolescent foal", "young")
                                      or c.get("species") in ("foal", "calf", "lamb")):
        reasons.append("foal/young")
    if o.get("skip_adolescent") and c.get("age") == "adolescent":
        reasons.append("adolescent")
    if o.get("skip_other_herds") and c.get("herd") != me.get("herd"):
        reasons.append("other herd")
    if o.get("skip_paired") and c.get("mate") and c.get("mate") != me["id"]:
        reasons.append("already paired")
    rel = inbreeding_relation(me, c)
    bad = _negative(c.get("traits") or [], p)
    if o.get("discard_bad_traits") and bad:
        reasons.append("bad traits")
    traits_known = bool(me.get("traits")) or bool(c.get("traits"))
    value = 0.0
    parts = []
    if traits_known:
        allt = list(me.get("traits") or []) + list(c.get("traits") or [])
        base = 0.0
        for t in allt:
            w = float(p["weights"].get(t, 0))
            base += w * float(p.get("bad_weight", 1.0)) if w < 0 else w
        parts.append(("trait values", base))
        value += base
        if p.get("prefer_unique"):
            bonus = 0.0
            for t in set(allt):
                if allt.count(t) == 1:
                    w = float(p["weights"].get(t, 0))
                    if w > 0:
                        bonus += w * float(p.get("unique_weight", 3.0)) - w
            parts.append(("unique traits", bonus))
            value += bonus
    pts_me, pts_c = me.get("trait_points"), c.get("trait_points")
    pts = (pts_me or 0) + (pts_c or 0)
    parts.append(("trait points", pts))
    value += pts
    cw = p.get("color_weights") or {}
    if cw and value > 0:
        f = (float(cw.get((me.get("colour") or "").lower(), 1.0)) + float(cw.get((c.get("colour") or "").lower(), 1.0))) / 2
        parts.append(("colour factor", f))
        value *= f
    status = "ok"
    if rel:
        if o.get("discard_inbreeding", True):
            status = "discarded"
            value = float("-inf")
        else:
            pen = -abs(float(p.get("inbreeding_penalty", 5.0)))
            parts.append(("inbreeding penalty", pen))
            value += pen
    if reasons and status == "ok":
        status = "skipped"
    combined = sorted(set(me.get("traits") or []) | set(c.get("traits") or []))
    return {"value": value, "status": status, "reasons": reasons, "inbreeding": rel, "parts": parts,
            "combined": combined, "traits_known": traits_known,
            "shared": sorted(set(me.get("traits") or []) & set(c.get("traits") or []))}


def value_text(v: Optional[float]) -> str:
    if v is None:
        return ""
    if v == float("-inf"):
        return "-inf"
    return "%.0f" % v if abs(v - round(v)) < 0.05 else "%.1f" % v


def default_path() -> str:
    from .tools.store import tools_dir
    return os.path.join(os.path.dirname(tools_dir()), FILE_NAME)
