"""Skill tracker: every '<Skill> increased by <d> to <v>' line (the _Skills log, VERIFIED format) -> per-skill history,
gains per hour, time to the next whole level, and a chart series.  History can be back-filled from the _Skills log files
('Logging started YYYY-MM-DD' header lines give the date; VERIFIED)."""
from __future__ import annotations

import collections
from datetime import date, datetime, timedelta
from functools import lru_cache
import glob
import math
import os
import re
import time
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional, Tuple

from ..events import SKILL_RE, Event, Kind
from .store import JsonFile

MAX_POINTS = 4000                  # per skill on disk / in memory
_START_RE = re.compile(r"^Logging started (\d{4})-(\d\d)-(\d\d)")
_LINE_RE = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]\s?(.*?)\s*$")
_DUMP_FILE = re.compile(r"skills\.(\d{8})\.(\d{4})\.txt", re.I)
_DUMP_ROW = re.compile(r"\s+([^:]+):\s*(-?\d+(?:[.,]\d+)?)(?:\s+-?\d+(?:[.,]\d+)?){0,2}\s*")


@lru_cache(maxsize=4)
def _read_dump(path, modified_ns, size):
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        if not stream.readline().startswith("Skills dumped at"):
            return {}
        levels = {}
        for line in stream:
            row = _DUMP_ROW.fullmatch(line)
            if row:
                levels[row[1].strip()] = row[2].replace(",", ".")
        return levels


def latest_skill_dump(log_dir):
    if log_dir:
        folder = Path(log_dir).parent / "dumps"
        for path in sorted(folder.glob("skills.*.txt"), reverse=True):
            match = _DUMP_FILE.fullmatch(path.name)
            if not match:
                continue
            try:
                minute = datetime.strptime("".join(match.groups()), "%Y%m%d%H%M").timestamp()
                stat = path.stat()
                stamp = stat.st_mtime if minute <= stat.st_mtime < minute + 60 else minute
                levels = _read_dump(path, stat.st_mtime_ns, stat.st_size)
                if levels:
                    return stamp, levels
            except (OSError, ValueError, OverflowError):
                continue
    return 0, {}


class Skill:
    def __init__(self, name: str):
        self.name = name
        self.points: Deque[Tuple[float, float]] = collections.deque(maxlen=MAX_POINTS)   # (epoch, value)
        self.session_gain = 0.0
        self.session_start: Optional[float] = None

    @property
    def value(self) -> float:
        return self.points[-1][1] if self.points else 0.0

    def add(self, ts: float, value: float, delta: float, live: bool):
        if self.points and ts < self.points[-1][0]:
            return False                                   # older than what we have (back-fill overlap)
        if self.points and ts == self.points[-1][0] and abs(value - self.points[-1][1]) < 1e-9:
            return False
        self.points.append((ts, value))
        if live:
            if self.session_start is None:
                self.session_start = ts
            self.session_gain += delta
        return True

    def rate(self, now: float, window: float = 3600.0) -> float:
        """Skill points per hour over the last ``window`` seconds (the value change between the first and the last point)."""
        pts = [p for p in self.points if p[0] >= now - window]
        if len(pts) < 2:
            return 0.0
        dt = pts[-1][0] - pts[0][0]
        if dt < 60:
            return 0.0
        return (pts[-1][1] - pts[0][1]) * 3600.0 / dt

    def time_to_next(self, now: float, window: float = 3600.0) -> Optional[float]:
        r = self.rate(now, window)
        if r <= 0:
            return None
        target = math.floor(self.value) + 1
        return (target - self.value) / r * 3600.0

    def series(self, since: float = 0.0) -> List[Tuple[float, float]]:
        return [p for p in self.points if p[0] >= since]


class SkillTracker:
    def __init__(self, path: str = "", clock: Callable[[], float] = time.time):
        self.clock = clock
        self.file = JsonFile(path, clock)
        self.skills: Dict[str, Skill] = {}
        self.stamp = 0.0
        d = self.file.load({}) if path else {}
        for name, pts in (d.get("skills") or {}).items():
            s = self.skills.setdefault(name, Skill(name))
            for ts, v in pts[-MAX_POINTS:]:
                s.points.append((float(ts), float(v)))

    def to_dict(self) -> dict:
        return {"version": 1, "skills": {n: [list(p) for p in s.points] for n, s in self.skills.items()}}

    def save(self, force: bool = False):
        return self.file.maybe_save(self.to_dict, force)

    def feed(self, ev: Event) -> bool:
        if ev.kind not in (Kind.SKILL_GAIN, Kind.SKILL_LOSS):
            return False
        name, delta, value = ev.data["skill"].strip(), float(ev.data["delta"]), float(ev.data["value"])
        s = self.skills.setdefault(name, Skill(name))
        ok = s.add(self._stamp_of(ev), value, delta, live=True)
        if ok:
            self.file.dirty = True
            self.stamp = self.clock()
            self.save()
        return ok

    def _stamp_of(self, ev: Event) -> float:
        """The line's own [hh:mm:ss] on today's date (so live points and back-filled points are identical)."""
        now = self.clock()
        if not ev.hms:
            return now
        lt = time.localtime(now)
        ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, ev.hms[0], ev.hms[1], ev.hms[2], 0, 0, -1))
        if ts > now + 120:                  # line from before midnight read just after it
            ts -= 86400
        if now - ts > 6 * 3600:             # clock/odd stamps: trust the clock instead
            ts = now
        return float(ts)

    def backfill(self, log_dir: str) -> int:
        """Read every _Skills.*.txt in the log folder and merge it into the history.  Returns how many new points were added."""
        found = {}
        for path in sorted(glob.glob(os.path.join(log_dir, "_Skills.*.txt"))):
            day = None
            previous = None
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()
            except OSError:
                continue
            for ln in lines:
                m = _START_RE.match(ln)
                if m:
                    day = date(*(int(v) for v in m.groups()))
                    previous = None
                    continue
                m = _LINE_RE.match(ln)
                if not m or day is None:
                    continue
                sm = SKILL_RE.match(m.group(4))
                if not sm:
                    continue
                hour, minute, second = map(int, m.groups()[:3])
                seconds = hour * 3600 + minute * 60 + second
                if previous is not None and seconds < previous - 3600:
                    day += timedelta(days=1)
                previous = seconds
                ts = time.mktime((day.year, day.month, day.day, hour, minute, second, 0, 0, -1))
                found.setdefault(sm.group("skill").strip(), {})[(ts, float(sm.group("value")))] = None
        n = 0
        for name, pts in found.items():
            s = self.skills.setdefault(name, Skill(name))
            have = set(s.points)
            merged = sorted([point for point in s.points if point not in pts] + list(pts),
                            key=lambda point: point[0])[-MAX_POINTS:]
            if merged != list(s.points):
                n += len(set(merged) - have)
                s.points.clear(); s.points.extend(merged)
                self.file.dirty = True
        if self.file.dirty:
            self.file.dirty = True
            self.save(force=True)
            self.stamp = self.clock()
        return n

    def table(self, now: Optional[float] = None) -> List[dict]:
        now = self.clock() if now is None else now
        rows = []
        for s in self.skills.values():
            ttl = s.time_to_next(now)
            rows.append({"skill": s.name, "value": s.value, "session_gain": s.session_gain, "per_hour": s.rate(now),
                         "next_level": math.floor(s.value) + 1, "eta_seconds": ttl, "last": s.points[-1][0] if s.points else 0})
        rows.sort(key=lambda r: (-r["session_gain"], -r["last"]))
        return rows


# Skill groups: parent skills and their sub-skills, from the "List of Skills" table on Wurmpedia (Skills), plus the
# characteristics.  Used only to group the skill list.
SKILL_GROUPS = {
    "Characteristics": ["Body", "Body stamina", "Body control", "Body strength", "Mind", "Mind logic", "Mind speed",
                        "Soul", "Soul depth", "Soul strength"],
    "Alchemy": ["Alchemy", "Natural substances"],
    "Archaeology": ["Archaeology", "Restoration"],
    "Archery": ["Archery", "Long bow", "Reflex bow", "Short bow"],
    "Axes": ["Axes", "Hatchet", "Huge axe", "Large axe", "Small axe"],
    "Carpentry": ["Carpentry", "Bowyery", "Fine carpentry", "Fletching", "Ship building", "Toy making"],
    "Clubs": ["Clubs", "Huge club"],
    "Cooking": ["Cooking", "Baking", "Beverages", "Butchering", "Dairy food making", "Hot food cooking"],
    "Fighting": ["Fighting", "Aggressive fighting", "Defensive fighting", "Normal fighting", "Shield bashing", "Taunting",
                 "Weaponless fighting"],
    "Hammers": ["Hammers", "Warhammer"],
    "Healing": ["Healing", "First aid"],
    "Knives": ["Knives", "Butchering knife", "Carving knife"],
    "Masonry": ["Masonry", "Stone cutting"],
    "Mauls": ["Mauls", "Large maul", "Medium maul", "Small maul"],
    "Miscellaneous items": ["Miscellaneous items", "Hammer", "Pickaxe", "Rake", "Repairing", "Saw", "Scythe", "Shovel",
                            "Sickle", "Stone chisel"],
    "Nature": ["Nature", "Animal husbandry", "Animal taming", "Botanizing", "Farming", "Fishing", "Foraging", "Forestry",
               "Gardening", "Meditating", "Milking", "Papyrusmaking"],
    "Polearms": ["Polearms", "Halberd", "Long spear", "Staff"],
    "Religion": ["Religion", "Channeling", "Exorcism", "Prayer", "Faith"],
    "Shields": ["Shields", "Large metal shield", "Medium metal shield", "Small metal shield", "Large wooden shield",
                "Medium wooden shield", "Small wooden shield"],
    "Smithing": ["Smithing", "Weapon smithing", "Blades smithing", "Weapon heads smithing", "Armour smithing",
                 "Chain armour smithing", "Plate armour smithing", "Shield smithing", "Blacksmithing", "Jewelry smithing",
                 "Locksmithing", "Metallurgy"],
    "Swords": ["Swords", "Longsword", "Shortsword", "Two handed sword"],
    "Tailoring": ["Tailoring", "Cloth tailoring", "Leatherworking"],
    "Thievery": ["Thievery", "Lockpicking", "Stealing", "Traps"],
    "Toys": ["Toys", "Puppeteering", "Yoyo"],
    "War machines": ["War machines", "Catapults", "Trebuchet"],
}
_GROUP_OF = {n.lower(): g for g, names in SKILL_GROUPS.items() for n in names}


def skill_group(name: str) -> str:
    """Parent-skill group of a skill; a skill with no parent is its own group; unknown names -> 'Other'."""
    low = name.strip().lower()
    if low in _GROUP_OF:
        return _GROUP_OF[low]
    return name.strip()[:1].upper() + name.strip()[1:] if low else "Other"


def value_at(points, ts: float) -> Optional[float]:
    """The skill value as of ts (the last recorded point at or before ts), or None."""
    v = None
    for t, val in points:
        if t <= ts:
            v = val
        else:
            break
    return v


def gain_since(points, since: float) -> float:
    """Skill gained since 'since': the current value minus the value at 'since'.  If the first recorded point is
    later than 'since' the first recorded value is the baseline."""
    if not points:
        return 0.0
    base = value_at(points, since)
    if base is None:
        base = points[0][1]
    return max(0.0, points[-1][1] - base)


def session_starts(all_points, gap: float = 7200.0) -> List[float]:
    """Start times of play sessions, from the gain times of all skills: a gap of more than 'gap' seconds starts a new one."""
    starts: List[float] = []
    prev = None
    for t in sorted(all_points):
        if prev is None or t - prev > gap:
            starts.append(t)
        prev = t
    return starts
