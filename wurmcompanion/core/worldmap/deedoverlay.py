"""Deed plan overlay: lay the user's own deed plan export (deed.<name>.<date>.<time>.MAP) over the world map.

The export has its own tile grid (x grows east, y grows NORTH, see core/deedplan.py); the world map's tiles have x east and y
SOUTH.  The two are tied together by one tile the user knows on both: the deed token.  The user clicks the token tile on the
plan (picked for the user when the export has the token object) and gives that tile's world coordinates (a community map link
such as https://cadence.yaga.host/#1234,567, typed "x, y", or a click on the map).  From then on

    world x = token world x + (plan x - token plan x)
    world y = token world y - (plan y - token plan y)

A later export of the same deed reuses the saved world tile of the token: the token is found again in the new export, so the
overlay stays right when the deed grows or shrinks and the export's own grid moves.

Pure logic only (no Qt, no network): it reads files the player exported and a small JSON file in the map folder.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

from .. import deedplan as dp

SCHEMA = 1
TOKEN_IDS = ("token",)
MAX_DEPTH = 4                      # how deep to look for exports below the Wurm folder
_SKIP_DIRS = {"logs", "dumps", "screenshots", "cache", "packs", "sound", "graphics", "temp", "tmp"}


# ------------------------------------------------------------------ finding exports
def find_exports(wurm_dir: str, max_depth: int = MAX_DEPTH) -> List[dp.DeedFile]:
    """Every deed.*.MAP in the Wurm folder and its sub folders, newest first."""
    out: List[dp.DeedFile] = []
    root = (wurm_dir or "").strip().strip('"')
    if not root or not os.path.isdir(root):
        return out
    root = os.path.normpath(root)
    base_depth = root.count(os.sep)
    for d, dirs, files in os.walk(root):
        depth = os.path.normpath(d).count(os.sep) - base_depth
        if depth >= max_depth:
            dirs[:] = []
        else:
            dirs[:] = [x for x in dirs if x.lower() not in _SKIP_DIRS and not x.startswith(".")]
        for fn in files:
            low = fn.lower()
            if not low.startswith("deed.") or not low.endswith(".map"):
                continue
            p = os.path.join(d, fn)
            name, st = dp.parse_filename(p)
            if not name:
                continue
            try:
                sz = os.path.getsize(p)
                if not st:
                    st = os.path.getmtime(p)
            except OSError:
                continue
            out.append(dp.DeedFile(p, name, st, sz))
    seen, uniq = set(), []
    for f in sorted(out, key=lambda f: (f.stamp, f.path), reverse=True):
        k = os.path.normcase(f.path)
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return uniq


def deed_key(name: str) -> str:
    """The key an alignment is saved under: the deed name from the file name, case, spaces and underscores ignored."""
    return re.sub(r"[\s_]+", " ", (name or "").strip()).casefold()


def newest_for(files: List[dp.DeedFile], name: str) -> Optional[dp.DeedFile]:
    k = deed_key(name)
    best = [f for f in files if deed_key(f.name) == k]
    return max(best, key=lambda f: (f.stamp, f.path)) if best else None


# ------------------------------------------------------------------ token and coordinates
def token_tiles(plan: dp.DeedPlan) -> List[Tuple[int, int]]:
    """Plan tiles holding the settlement token object (normally exactly one)."""
    out = []
    for (x, y), t in plan.tiles.items():
        if any(o.id.lower() in TOKEN_IDS for o in t.objects()):
            out.append((x, y))
    return sorted(out)


_LINK_RE = re.compile(r"#\s*(-?\d+)\s*,\s*(-?\d+)")
_PAIR_RE = re.compile(r"^\s*\(?\s*(-?\d+)\s*(?:[,;]\s*|\s+)(-?\d+)\s*\)?\s*$")


def parse_location(text: str, size: int = 0) -> Optional[Tuple[int, int]]:
    """World tile from a community map link (https://cadence.yaga.host/#x,y or womaps.yaga.info/?cadence#x,y), '#x,y',
    'x, y' or 'x y'.  None when it is not a location, or it is outside a map of 'size' tiles."""
    t = (text or "").strip()
    if not t:
        return None
    m = _LINK_RE.search(t) or _PAIR_RE.match(t)
    if not m:
        return None
    x, y = int(m.group(1)), int(m.group(2))
    if x < 0 or y < 0 or (size and (x >= size or y >= size)):
        return None
    return (x, y)


def map_link(server: str, x: int, y: int) -> str:
    """The community map, centred on a tile."""
    s = (server or "Cadence").strip()
    if s.lower() == "cadence":
        return "https://cadence.yaga.host/#%d,%d" % (x, y)
    return "https://womaps.yaga.info/?%s#%d,%d" % (s.lower(), x, y)


@dataclass
class Alignment:
    """Where a deed's export sits on a server's map: the token's tile on the plan and in the world."""
    server: str = "Cadence"
    world_x: int = 0
    world_y: int = 0
    plan_x: int = 0
    plan_y: int = 0
    name: str = ""                 # deed name from the export's file name (kept only in the user's own data folder)
    saved: float = 0.0

    def plan_to_world(self, px: float, py: float) -> Tuple[float, float]:
        """World tile of plan tile (px, py)."""
        return (self.world_x + (px - self.plan_x), self.world_y - (py - self.plan_y))

    def world_to_plan(self, wx: float, wy: float) -> Tuple[float, float]:
        return (self.plan_x + (wx - self.world_x), self.plan_y - (wy - self.world_y))

    def corner_to_scene(self, cx: float, cy: float) -> Tuple[float, float]:
        """Scene point (1 unit = 1 tile, y south) of plan corner (cx, cy).  Plan corner (x, y) is the SOUTH-WEST corner of
        plan tile (x, y); world tile (wx, wy) covers the scene square wx..wx+1 / wy..wy+1."""
        return (self.world_x + (cx - self.plan_x), self.world_y - (cy - self.plan_y) + 1)

    def with_token(self, plan_x: int, plan_y: int) -> "Alignment":
        a = Alignment(**asdict(self))
        a.plan_x, a.plan_y = plan_x, plan_y
        return a

    def moved(self, dx: int, dy: int) -> "Alignment":
        a = Alignment(**asdict(self))
        a.world_x += dx
        a.world_y += dy
        return a


@dataclass
class Placement:
    """An alignment applied to one export: the token used, and how sure we are."""
    alignment: Alignment
    status: str = "ok"             # ok | token-moved | no-token | several-tokens
    note: str = ""

    def scene_rect(self, x0: float, y0: float, x1: float, y1: float) -> Tuple[float, float, float, float]:
        """Scene rectangle (left, top, width, height) of plan corners x0..x1 / y0..y1."""
        ax, ay = self.alignment.corner_to_scene(x0, y1)            # north-west corner
        bx, by = self.alignment.corner_to_scene(x1, y0)            # south-east corner
        return (ax, ay, bx - ax, by - ay)

    def deed_rect(self, plan: dp.DeedPlan) -> Tuple[float, float, float, float]:
        """Scene rectangle of the deed (the deed line; the whole export when it has none)."""
        d = plan.deed or dp.detect_deed_line(plan)
        if d and d.status != "none" and d.width and d.height:
            return self.scene_rect(d.x0, d.y0, d.x1, d.y1)
        return self.export_rect(plan)

    def export_rect(self, plan: dp.DeedPlan) -> Tuple[float, float, float, float]:
        x0, y0, x1, y1 = plan.bounds()
        return self.scene_rect(x0, y0, x1 + 1, y1 + 1)

    def deed_tiles(self, plan: dp.DeedPlan) -> Tuple[int, int, int, int]:
        """World tiles of the deed: (west x, north y, east x, south y), inclusive."""
        l, t, w, h = self.deed_rect(plan)
        return (int(round(l)), int(round(t)), int(round(l + w)) - 1, int(round(t + h)) - 1)


def place(plan: dp.DeedPlan, alignment: Alignment) -> Placement:
    """Apply a saved alignment to an export (the same one, or a newer export of the same deed).

    The token found in this export wins (a re-export after the deed grew moves the plan grid, not the token); with no token
    object the saved plan tile is used as it is."""
    toks = token_tiles(plan)
    if (alignment.plan_x, alignment.plan_y) in toks:
        return Placement(alignment, "ok")
    if len(toks) == 1:
        return Placement(alignment.with_token(*toks[0]), "token-moved",
                         "The token is on another tile of this export; the plan was moved to match.")
    if not toks:
        return Placement(alignment, "no-token",
                         "This export has no deed token, so the overlay uses the tile you picked. Line it up again if a new export looks off.")
    return Placement(alignment, "several-tokens",
                     "This export has %d tokens; the tile picked last time is used. Line it up again if it is off." % len(toks))


# ------------------------------------------------------------------ saved alignments
class AlignmentStore:
    """deed-overlay.json in the map folder: {"schema": 1, "deeds": {key: alignment}, "file": the export chosen by hand}."""

    def __init__(self, path: str):
        self.path = path
        self.deeds: Dict[str, Alignment] = {}
        self.file = ""
        self.newer_schema = False
        self.load()

    def load(self):
        self.deeds, self.file, self.newer_schema = {}, "", False
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        try:
            self.newer_schema = int(raw.get("schema") or 0) > SCHEMA
        except (TypeError, ValueError):
            pass
        self.file = str(raw.get("file") or "")
        deeds = raw.get("deeds")
        for k, v in (deeds.items() if isinstance(deeds, dict) else ()):
            if not isinstance(v, dict):
                continue
            try:
                self.deeds[str(k)] = Alignment(server=str(v.get("server") or "Cadence"), world_x=int(v["world_x"]),
                                               world_y=int(v["world_y"]), plan_x=int(v["plan_x"]), plan_y=int(v["plan_y"]),
                                               name=str(v.get("name") or ""), saved=float(v.get("saved") or 0))
            except (KeyError, TypeError, ValueError):
                continue

    def save(self):
        if self.newer_schema:
            raise OSError("this file was written by a newer version of Wurm Companion")
        data = {"schema": SCHEMA, "file": self.file, "deeds": {k: asdict(a) for k, a in self.deeds.items()}}
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, self.path)

    def get(self, name: str) -> Optional[Alignment]:
        return self.deeds.get(deed_key(name))

    def set(self, name: str, alignment: Alignment):
        alignment.name = name
        alignment.saved = time.time()
        self.deeds[deed_key(name)] = alignment
        self.save()

    def remove(self, name: str):
        if self.deeds.pop(deed_key(name), None) is not None:
            self.save()

    def set_file(self, path: str):
        self.file = path or ""
        self.save()
