"""Deed plan importer (0.4.12).

Reads the ``deed.<name>.<yyyymmdd>.<hhmm>.MAP`` files the game's own "export deed plan" writes into the
Wurm folder (Deed Planner style XML).  Nothing here touches the running game: it only parses a file the
player exported.

What the exports contain (catalogued from real files, see docs/game-notes.md 0.4.12):

* ``<map width= height=>`` then one ``<tile x= y= height=>`` per grid point.  The records run 0..width and
  0..height inclusive, so a ``width=64 height=49`` header comes with 65 x 50 = 3,250 records.  The header is
  the largest index, not the count.  ``tile height`` is the (NW corner) terrain height in export units.
* inside a tile: ``<ground id=/>`` and one ``<level value=>`` per floor level (0 = ground, 1 = upper floor).
* inside a level: ``<object id position rotation/>`` (trees, bushes, the deed token), ``<hWall>``/``<vWall>``
  (walls, fences, hedges, arches; optional ``reversed``), ``<hBorder>``/``<vBorder>`` (the deed line, id
  ``bkdl``), ``<roof>``.
* Axes follow Deed Planner.  Deed Planner 3 places tile corner (x, y) at the SOUTH-WEST corner of tile (x, y)
  and (x, y+1) at its NORTH-WEST corner (``Map.GetCornerHeight`` / ``CaveCorner``), and its top-down camera
  (``TopCameraController``: position (x, 10000, z), rotation Euler(90, 0, 0)) looks straight down with screen-up
  = world +Z = +y and screen-right = world +X = +x.  So y grows NORTHWARDS and x grows eastwards; the renderer
  puts the largest y at the top and never mirrors x.
* ``h*`` elements (hWall / hBorder) lie on the SOUTH edge of tile (x, y), running east; ``v*`` elements on the
  WEST edge, running north.  Deed Planner 2 drops an hwall stored on x == width and a vwall stored on
  y == height ("edge of visible area"), i.e. the segments that would stick out past the last corner.  The
  house in the 2026-12-06 export agrees: roof on rows y=35..37, horizontal walls on y=35 (south wall) and
  y=38 (north wall, the south edge of row 38).
* Deed Planner 3 saves write objects as ``<object x= y= id= rotation/>`` with x, y in tile units (0..4;
  2/3 = left/bottom third, 2 = centre, 10/3 = right/top third) instead of ``position="TOP_LEFT"``.

Anything else (a tag or attribute this code does not know) is kept on the tile and counted in
``DeedPlan.unknown`` / ``unknown_attrs``; it never raises.
"""
from __future__ import annotations

import glob
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

import xml.etree.ElementTree as ET

MAX_BYTES = 50 * 1024 * 1024

KNOWN_TILE_CHILDREN = {"ground", "level", "cave"}          # <cave> = Deed Planner 3 save
KNOWN_LEVEL_CHILDREN = {"object", "hBorder", "vBorder", "hWall", "vWall", "roof"}
KNOWN_ATTRS = {
    "map": {"width", "height", "exporter"},                  # exporter="DeedPlanner 3.1.1 ALPHA"
    "tile": {"x", "y", "height", "caveHeight", "caveSize"},  # cave* = Deed Planner 3 save
    "ground": {"id", "dir"},                                 # dir = road corner direction (NE/NW/SE/SW)
    "level": {"value"},
    "object": {"id", "position", "rotation", "x", "y"},      # x / y = Deed Planner 3 free position
    "hBorder": {"id"}, "vBorder": {"id"},
    "hWall": {"id", "reversed"}, "vWall": {"id", "reversed"},
    "roof": {"id"},
}

# ------------------------------------------------------------------ vocabulary
# Names and colours come from Deed Planner 3.1.1 ALPHA's data file (see wurmcompanion/core/deedcatalog.py).  Nothing is
# guessed: an id missing from the catalogue is reported as "Unknown (id ...)" and drawn hatched.
from . import deedcatalog as catalog

GROUND_NAMES = {k: v[0] for k, v in catalog.GROUNDS.items()}
GROUND_COLORS = {k: v[1] for k, v in catalog.GROUNDS.items()}
TREE_BASES = {b: catalog.OBJECTS[b].replace(" tree", "") for b in (
    "maple", "lemon", "fir", "cherry", "app", "birch", "pine", "walnut", "orange", "olive", "cedar", "linden",
    "chestnut", "will", "oak")}
CONIFERS = {"fir", "pine", "cedar"}
FRUIT = {"lemon", "cherry", "app", "orange", "olive", "walnut", "chestnut"}
BUSH_BASES = {b: catalog.OBJECTS[b].replace(" bush", "") for b in ("cam", "laven", "grape", "olea", "rose", "thorn")}
MARKER_IDS = {"token": catalog.OBJECTS["token"]}
WALL_NAMES = dict(catalog.WALLS)
ROOF_NAMES = dict(catalog.ROOFS)
UNKNOWN_GROUND_BASE = "#8a8a8a"      # base of the hatched "unknown" fill (diagonal stripes over it)
POSITIONS = {  # position name -> (fx, fy) inside the tile
    "TOP_LEFT": (0.2, 0.2), "TOP_CENTER": (0.5, 0.2), "TOP_RIGHT": (0.8, 0.2),
    "MIDDLE_LEFT": (0.2, 0.5), "MIDDLE_CENTER": (0.5, 0.5), "MIDDLE_RIGHT": (0.8, 0.5),
    "BOTTOM_LEFT": (0.2, 0.8), "BOTTOM_CENTER": (0.5, 0.8), "BOTTOM_RIGHT": (0.8, 0.8),
}

TILE_UNITS = 4.0          # Deed Planner tile size; free object x / y run 0..4 from the south-west corner


def object_fraction(attrs: Dict[str, str]) -> Tuple[float, float]:
    """Where an object sits inside its tile, as (fx, fy) with fx from the west edge and fy from the NORTH edge
    (screen fractions, north up).  Accepts ``position="TOP_LEFT"`` (game export) or numeric ``x`` / ``y``
    (Deed Planner 3 save, units from the south-west corner, so y counts northwards)."""
    pos = attrs.get("position", "")
    if pos in POSITIONS:
        return POSITIONS[pos]
    try:
        ox = float(attrs["x"]); oy = float(attrs["y"])
    except (KeyError, TypeError, ValueError):
        return (0.5, 0.5)
    fx = min(1.0, max(0.0, ox / TILE_UNITS))
    fy = 1.0 - min(1.0, max(0.0, oy / TILE_UNITS))
    return (fx, fy)


def ground_name(gid: str) -> str:
    return catalog.ground_name(gid)


def ground_known(gid: str) -> bool:
    return catalog.ground_known(gid)


def ground_color(gid: str) -> Optional[str]:
    """Sampled Deed Planner texture colour, or None when the id is unknown (draw it hatched)."""
    return catalog.ground_color(gid)


def classify_object(oid: str) -> Tuple[str, str, str]:
    """-> (kind, base id, variant).  kind: tree | bush | marker | other.  variant is the trailing B / S (meaning
    B = "(big)" / S = "(small)" in the Deed Planner catalogue) or ''."""
    oid = oid or ""
    for table, kind in ((TREE_BASES, "tree"), (BUSH_BASES, "bush")):
        if oid in table:
            return kind, oid, ""
        if len(oid) > 1 and oid[-1] in "BS" and oid[:-1] in table:
            return kind, oid[:-1], oid[-1]
    if oid in MARKER_IDS:
        return "marker", oid, ""
    return "other", oid, ""


def object_label(oid: str) -> str:
    kind, base, var = classify_object(oid)
    if oid in catalog.OBJECTS:
        return catalog.OBJECTS[oid]
    if kind in ("tree", "bush", "marker"):
        name = TREE_BASES.get(base) or BUSH_BASES.get(base) or MARKER_IDS.get(base) or oid
        return name + ((" (%s)" % {"B": "big", "S": "small"}.get(var, var)) if var else "")
    return catalog.unknown_label(oid)


def wall_category(wid: str) -> str:
    w = wid or ""
    if "Hedge" in w:
        return "hedge"
    if "Plan" in w:
        return "plan"
    if "Fence" in w:
        return "gate" if w.endswith("G") else "fence"
    if w.startswith("ds"):
        return "arch"
    return "wall"


def tag_category(tag: str) -> str:
    """Best-effort category for a level child this code was not written for (by tag name only)."""
    t = (tag or "").lower()
    if "floor" in t:
        return "floor"
    if "roof" in t:
        return "roof"
    if "wall" in t or "fence" in t:
        return "wall"
    return "other"


# ------------------------------------------------------------------ model
class DeedParseError(ValueError):
    pass


@dataclass
class Elem:
    tag: str
    attrs: Dict[str, str]

    @property
    def id(self) -> str:
        return self.attrs.get("id", "")


@dataclass
class Level:
    value: int = 0
    objects: List[Elem] = field(default_factory=list)
    hborders: List[Elem] = field(default_factory=list)
    vborders: List[Elem] = field(default_factory=list)
    hwalls: List[Elem] = field(default_factory=list)
    vwalls: List[Elem] = field(default_factory=list)
    roofs: List[Elem] = field(default_factory=list)
    floors: List[Elem] = field(default_factory=list)      # unknown tags whose name says "floor"
    other: List[Elem] = field(default_factory=list)       # everything else we did not recognise


@dataclass
class Tile:
    x: int
    y: int
    height: float
    ground: str = ""
    levels: List[Level] = field(default_factory=list)
    other: List[Elem] = field(default_factory=list)       # unknown direct children of <tile>
    cave: str = ""                                        # <cave id=> of a Deed Planner 3 save (cave wall / vein)

    def all_levels(self):
        return self.levels

    def objects(self) -> List[Elem]:
        return [o for lv in self.levels for o in lv.objects]


@dataclass
class DeedPlan:
    path: str = ""
    name: str = ""                       # deed name from the file name, underscores kept
    stamp: float = 0.0                   # epoch seconds from the file name (or the file time)
    header_w: int = 0
    header_h: int = 0
    tiles: Dict[Tuple[int, int], Tile] = field(default_factory=dict)
    unknown: Counter = field(default_factory=Counter)             # "level/floor" -> count
    unknown_attrs: Counter = field(default_factory=Counter)       # "hWall@style" -> count
    unknown_samples: Dict[str, Dict[str, str]] = field(default_factory=dict)
    bad_tiles: int = 0
    duplicate_tiles: int = 0
    warnings: List[str] = field(default_factory=list)
    deed: "DeedLine" = None                                       # filled by detect_deed_line

    @property
    def display_name(self) -> str:
        return (self.name or os.path.basename(self.path) or "deed").replace("_", " ")

    def bounds(self) -> Tuple[int, int, int, int]:
        """(min x, min y, max x, max y) over the records (inclusive)."""
        if not self.tiles:
            return (0, 0, 0, 0)
        xs = [k[0] for k in self.tiles]
        ys = [k[1] for k in self.tiles]
        return (min(xs), min(ys), max(xs), max(ys))

    def size_tiles(self) -> Tuple[int, int]:
        x0, y0, x1, y1 = self.bounds()
        return (x1 - x0 + 1, y1 - y0 + 1) if self.tiles else (0, 0)

    def get(self, x: int, y: int) -> Optional[Tile]:
        return self.tiles.get((x, y))


@dataclass
class DeedLine:
    """The deed line recovered from the ``bkdl`` border segments."""
    status: str = "none"                 # closed | partial | none
    x0: int = 0
    y0: int = 0
    x1: int = 0                          # exclusive
    y1: int = 0                          # exclusive
    border_id: str = ""
    segments: int = 0
    coverage: float = 0.0
    stray: int = 0

    @property
    def width(self) -> int:
        return max(0, self.x1 - self.x0)

    @property
    def height(self) -> int:
        return max(0, self.y1 - self.y0)

    @property
    def tiles(self) -> int:
        return self.width * self.height

    def contains(self, x: int, y: int) -> bool:
        return self.status != "none" and self.x0 <= x < self.x1 and self.y0 <= y < self.y1


# ------------------------------------------------------------------ parsing
_NAME_RE = re.compile(r"^deed\.(?P<name>.+)\.(?P<date>\d{8})\.(?P<time>\d{4})\.MAP$", re.I)


def parse_filename(path: str) -> Tuple[str, float]:
    base = re.split(r"[\\/]", path or "")[-1]
    m = _NAME_RE.match(base)
    if m:
        try:
            st = time.mktime(time.strptime(m.group("date") + m.group("time"), "%Y%m%d%H%M"))
            return m.group("name"), st
        except (ValueError, OverflowError):
            return m.group("name"), 0.0
    return "", 0.0


def _to_int(v, default=None):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def _to_float(v, default=None):
    try:
        f = float(str(v).strip())
        return f if f == f and abs(f) != float("inf") else default
    except (TypeError, ValueError):
        return default


def _note_unknown(plan: DeedPlan, key: str, e: ET.Element):
    plan.unknown[key] += 1
    plan.unknown_samples.setdefault(key, dict(e.attrib))


def parse_text(data, path: str = "") -> DeedPlan:
    """Parse the bytes / text of a deed plan.  Raises DeedParseError only when it is not a deed plan at all."""
    if isinstance(data, str):
        raw = data.encode("utf-8", "replace")
    else:
        raw = bytes(data)
    if len(raw) > MAX_BYTES:
        raise DeedParseError("file is larger than %d MB" % (MAX_BYTES // (1024 * 1024)))
    head = raw[:4096].lower()
    if b"<!doctype" in raw[:65536].lower() or b"<!entity" in raw[:65536].lower():
        raise DeedParseError("refusing an XML file with a DOCTYPE / entity declaration")
    if not raw.strip():
        raise DeedParseError("file is empty")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as ex:
        raise DeedParseError("not valid XML: %s" % ex)
    if root.tag != "map":
        raise DeedParseError("not a deed plan: the root element is <%s>, expected <map>" % root.tag)
    plan = DeedPlan(path=path)
    plan.name, plan.stamp = parse_filename(path)
    plan.header_w = _to_int(root.get("width"), 0) or 0
    plan.header_h = _to_int(root.get("height"), 0) or 0
    for k in root.attrib:
        if k not in KNOWN_ATTRS["map"]:
            plan.unknown_attrs["map@" + k] += 1
    for child in root:
        if child.tag != "tile":
            _note_unknown(plan, "map/" + child.tag, child)
            continue
        x, y = _to_int(child.get("x")), _to_int(child.get("y"))
        h = _to_float(child.get("height"))
        if x is None or y is None or x < 0 or y < 0:
            plan.bad_tiles += 1
            continue
        if h is None:
            h = 0.0
            plan.warnings.append("tile %d,%d has no usable height; used 0" % (x, y))
        for k in child.attrib:
            if k not in KNOWN_ATTRS["tile"]:
                plan.unknown_attrs["tile@" + k] += 1
        t = Tile(x, y, h)
        for c in child:
            if c.tag == "ground":
                t.ground = c.get("id", "")
                for k in c.attrib:
                    if k not in KNOWN_ATTRS["ground"]:
                        plan.unknown_attrs["ground@" + k] += 1
            elif c.tag == "level":
                lv = Level(value=_to_int(c.get("value"), 0) or 0)
                for k in c.attrib:
                    if k not in KNOWN_ATTRS["level"]:
                        plan.unknown_attrs["level@" + k] += 1
                for e in c:
                    el = Elem(e.tag, dict(e.attrib))
                    if e.tag == "object":
                        lv.objects.append(el)
                    elif e.tag == "hBorder":
                        lv.hborders.append(el)
                    elif e.tag == "vBorder":
                        lv.vborders.append(el)
                    elif e.tag == "hWall":
                        lv.hwalls.append(el)
                    elif e.tag == "vWall":
                        lv.vwalls.append(el)
                    elif e.tag == "roof":
                        lv.roofs.append(el)
                    else:
                        _note_unknown(plan, "level/" + e.tag, e)
                        (lv.floors if tag_category(e.tag) == "floor" else lv.other).append(el)
                        continue
                    for k in e.attrib:
                        if k not in KNOWN_ATTRS.get(e.tag, ()):
                            plan.unknown_attrs["%s@%s" % (e.tag, k)] += 1
                    if len(e):
                        _note_unknown(plan, e.tag + "/(children)", e)
                t.levels.append(lv)
            elif c.tag == "cave":
                t.cave = c.get("id", "")
            else:
                _note_unknown(plan, "tile/" + c.tag, c)
                t.other.append(Elem(c.tag, dict(c.attrib)))
        if not t.levels:
            t.levels.append(Level(0))
        if (x, y) in plan.tiles:
            plan.duplicate_tiles += 1
        plan.tiles[(x, y)] = t
    if not plan.tiles:
        raise DeedParseError("the file has a <map> but no usable <tile> records")
    plan.deed = detect_deed_line(plan)
    return plan


def load_file(path: str) -> DeedPlan:
    try:
        size = os.path.getsize(path)
    except OSError as ex:
        raise DeedParseError("cannot read %s: %s" % (path, ex))
    if size > MAX_BYTES:
        raise DeedParseError("file is larger than %d MB" % (MAX_BYTES // (1024 * 1024)))
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as ex:
        raise DeedParseError("cannot read %s: %s" % (path, ex))
    plan = parse_text(data, path)
    if not plan.stamp:
        try:
            plan.stamp = os.path.getmtime(path)
        except OSError:
            pass
    return plan


# ------------------------------------------------------------------ deed line
def detect_deed_line(plan: DeedPlan) -> DeedLine:
    """Find the deed rectangle from the h/vBorder segments (the most frequent border id, 'bkdl' in real files).

    h borders sit on the north edge of tile (x, y), v borders on the west edge, so a deed covering tiles
    x0..x1-1 and y0..y1-1 has h borders on y0 and y1 for x in x0..x1-1 and v borders on x0 and x1 for y0..y1-1."""
    by_id: Dict[str, int] = Counter()
    hs: Dict[str, set] = {}
    vs: Dict[str, set] = {}
    for (x, y), t in plan.tiles.items():
        for lv in t.levels:
            if lv.value != 0:
                continue
            for e in lv.hborders:
                by_id[e.id] += 1
                hs.setdefault(e.id, set()).add((x, y))
            for e in lv.vborders:
                by_id[e.id] += 1
                vs.setdefault(e.id, set()).add((x, y))
    if not by_id:
        return DeedLine()
    bid = max(by_id, key=lambda k: by_id[k])
    H, V = hs.get(bid, set()), vs.get(bid, set())
    if not H or not V:
        return DeedLine(status="none", border_id=bid, segments=by_id[bid])
    # the two busiest horizontal lines and the two busiest vertical lines (a stray segment must not move the box)
    ycount, xcount = Counter(y for _, y in H), Counter(x for x, _ in V)
    ys = sorted(y for y, _ in ycount.most_common(2))
    xs = sorted(x for x, _ in xcount.most_common(2))
    if len(ys) < 2 or len(xs) < 2:
        return DeedLine(status="none", border_id=bid, segments=by_id[bid])
    y0, y1, x0, x1 = ys[0], ys[1], xs[0], xs[1]
    if y1 <= y0 or x1 <= x0:
        return DeedLine(status="none", border_id=bid, segments=by_id[bid])
    expected_h = {(x, y) for y in (y0, y1) for x in range(x0, x1)}
    expected_v = {(x, y) for x in (x0, x1) for y in range(y0, y1)}
    have = len(expected_h & H) + len(expected_v & V)
    need = len(expected_h) + len(expected_v)
    stray = len(H - expected_h) + len(V - expected_v)
    cov = have / float(need) if need else 0.0
    status = "closed" if (have == need and stray == 0) else ("partial" if cov >= 0.5 else "none")
    return DeedLine(status=status, x0=x0, y0=y0, x1=x1, y1=y1, border_id=bid, segments=by_id[bid],
                    coverage=cov, stray=stray)


# ------------------------------------------------------------------ summary
@dataclass
class DeedSummary:
    scope: str = "all"
    tile_count: int = 0
    ground: Counter = field(default_factory=Counter)
    trees: Dict[str, Counter] = field(default_factory=dict)       # base -> Counter(variant -> n)
    bushes: Dict[str, Counter] = field(default_factory=dict)
    tree_total: int = 0
    bush_total: int = 0
    markers: Counter = field(default_factory=Counter)
    other_objects: Counter = field(default_factory=Counter)
    walls: Counter = field(default_factory=Counter)               # id -> n (h + v)
    borders: Counter = field(default_factory=Counter)             # id -> n (segments)
    roofs: Counter = field(default_factory=Counter)               # "id@level" -> n
    floors: Counter = field(default_factory=Counter)
    upper_level_tiles: int = 0
    h_min: float = 0.0
    h_max: float = 0.0
    h_avg: float = 0.0
    h_min_at: Tuple[int, int] = (0, 0)
    h_max_at: Tuple[int, int] = (0, 0)

    @property
    def wall_total(self) -> int:
        return sum(self.walls.values())

    @property
    def structure_total(self) -> int:
        return self.wall_total + sum(self.roofs.values()) + sum(self.floors.values())


def summarize(plan: DeedPlan, scope: str = "all") -> DeedSummary:
    """Counts over the whole export (scope 'all') or only the tiles inside the deed line (scope 'deed')."""
    s = DeedSummary(scope=scope)
    line = plan.deed
    use_line = scope == "deed" and line is not None and line.status != "none"
    hs: List[float] = []
    for (x, y), t in plan.tiles.items():
        if use_line and not line.contains(x, y):
            continue
        s.tile_count += 1
        s.ground[t.ground] += 1
        hs.append(t.height)
        if len(hs) == 1 or t.height < s.h_min:
            s.h_min, s.h_min_at = t.height, (x, y)
        if len(hs) == 1 or t.height > s.h_max:
            s.h_max, s.h_max_at = t.height, (x, y)
        for lv in t.levels:
            if lv.value != 0 and (lv.roofs or lv.floors or lv.hwalls or lv.vwalls or lv.objects):
                s.upper_level_tiles += 1
            for o in lv.objects:
                kind, base, var = classify_object(o.id)
                if kind == "tree":
                    s.trees.setdefault(base, Counter())[var] += 1
                    s.tree_total += 1
                elif kind == "bush":
                    s.bushes.setdefault(base, Counter())[var] += 1
                    s.bush_total += 1
                elif kind == "marker":
                    s.markers[o.id] += 1
                else:
                    s.other_objects[o.id] += 1
            for e in lv.hwalls + lv.vwalls:
                s.walls[e.id] += 1
            for e in lv.hborders + lv.vborders:
                s.borders[e.id] += 1
            for e in lv.roofs:
                s.roofs["%s@%d" % (e.id, lv.value)] += 1
            for e in lv.floors:
                s.floors["%s:%s@%d" % (e.tag, e.id, lv.value)] += 1
    if hs:
        s.h_avg = sum(hs) / len(hs)
    return s


def upkeep_size(plan: DeedPlan) -> Optional[Tuple[int, int, str]]:
    """(width, height, note) to prefill the upkeep calculator, or None.  Only a CLOSED deed line counts: the
    export area itself is bigger than the deed (it includes the surroundings)."""
    d = plan.deed
    if d is None or d.status != "closed" or not (1 <= d.width <= 500 and 1 <= d.height <= 500):
        return None
    return d.width, d.height, "deed line (%s) in the export" % (d.border_id or "border")


# ------------------------------------------------------------------ files
@dataclass
class DeedFile:
    path: str
    name: str
    stamp: float
    size: int

    @property
    def display(self) -> str:
        return "%s  -  %s  (%d KB)" % (self.name.replace("_", " "), time.strftime("%Y-%m-%d %H:%M", time.localtime(self.stamp)),
                                       max(1, self.size // 1024))


def list_deed_files(wurm_dir: str) -> List[DeedFile]:
    out: List[DeedFile] = []
    d = (wurm_dir or "").strip().strip('"')
    if not d or not os.path.isdir(d):
        return out
    for p in glob.glob(os.path.join(d, "deed.*.MAP")) + glob.glob(os.path.join(d, "deed.*.map")):
        name, st = parse_filename(p)
        if not name:
            continue
        try:
            sz = os.path.getsize(p)
            if not st:
                st = os.path.getmtime(p)
        except OSError:
            continue
        out.append(DeedFile(p, name, st, sz))
    seen, uniq = set(), []
    for f in sorted(out, key=lambda f: (f.stamp, f.path), reverse=True):
        key = os.path.normcase(f.path)
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return uniq


def newest_per_deed(files: Iterable[DeedFile]) -> Dict[str, DeedFile]:
    best: Dict[str, DeedFile] = {}
    for f in files:
        k = f.name.lower()
        if k not in best or (f.stamp, f.path) > (best[k].stamp, best[k].path):
            best[k] = f
    return best


def older_exports(files: Iterable[DeedFile], current: DeedFile) -> List[DeedFile]:
    return sorted((f for f in files if f.name.lower() == current.name.lower() and f.path != current.path),
                  key=lambda f: (f.stamp, f.path), reverse=True)


def pick_default(files: List[DeedFile], saved_path: str = "") -> Optional[DeedFile]:
    """The export to open at start: the newest export of the deed that was open last time, else the newest overall."""
    if not files:
        return None
    best = newest_per_deed(files)
    if saved_path:
        name, _ = parse_filename(saved_path)
        if name and name.lower() in best:
            return best[name.lower()]
    return max(best.values(), key=lambda f: (f.stamp, f.path))


# ------------------------------------------------------------------ compare
@dataclass
class DeedDiff:
    old_name: str = ""
    new_name: str = ""
    offset: Tuple[int, int] = (0, 0)          # added to OLD coordinates to line them up with NEW
    size_old: Tuple[int, int] = (0, 0)
    size_new: Tuple[int, int] = (0, 0)
    compared_tiles: int = 0
    ground_changes: Counter = field(default_factory=Counter)      # (old, new) -> n
    tree_delta: Counter = field(default_factory=Counter)          # object id -> new - old
    structure_delta: Counter = field(default_factory=Counter)     # "wall:id" ... -> new - old
    height_changed: int = 0
    height_avg_delta: float = 0.0
    changed_tiles: set = field(default_factory=set)               # NEW coordinates with any change
    only_new: int = 0
    only_old: int = 0

    def lines(self) -> List[str]:
        out = []
        if self.size_old != self.size_new:
            out.append("Deed line: %d x %d -> %d x %d tiles." % (self.size_old + self.size_new))
        elif self.size_new != (0, 0):
            out.append("Deed line unchanged at %d x %d tiles." % self.size_new)
        if self.offset != (0, 0):
            out.append("Aligned by the deed corner (shift %+d, %+d)." % self.offset)
        out.append("%d overlapping tiles compared; %d tiles changed in some way." % (self.compared_tiles, len(self.changed_tiles)))
        gc = sum(self.ground_changes.values())
        if gc:
            top = ", ".join("%s -> %s x%d" % (ground_name(a), ground_name(b), n) for (a, b), n in self.ground_changes.most_common(6))
            out.append("Ground changed on %d tiles: %s." % (gc, top))
        else:
            out.append("Ground: no changes.")
        add = [(k, v) for k, v in self.tree_delta.items() if v > 0]
        rem = [(k, v) for k, v in self.tree_delta.items() if v < 0]
        if add or rem:
            out.append("Trees / bushes: %+d net (%s)." % (sum(self.tree_delta.values()), ", ".join(
                "%s %+d" % (object_label(k), v) for k, v in sorted(self.tree_delta.items(), key=lambda kv: -abs(kv[1]))[:8])))
        else:
            out.append("Trees / bushes: no changes.")
        if any(self.structure_delta.values()):
            out.append("Structures: " + ", ".join("%s %+d" % (k, v) for k, v in sorted(
                self.structure_delta.items(), key=lambda kv: -abs(kv[1])) if v))
        else:
            out.append("Structures: no changes.")
        if self.height_changed:
            out.append("Height changed on %d tiles (average %+.1f)." % (self.height_changed, self.height_avg_delta))
        if self.only_new or self.only_old:
            out.append("%d tiles only in the newer export, %d only in the older." % (self.only_new, self.only_old))
        return out


def _tile_signature(t: Tile):
    objs = sorted((lv.value, o.id, o.attrs.get("position", "")) for lv in t.levels for o in lv.objects)
    walls = sorted((lv.value, "h", e.id) for lv in t.levels for e in lv.hwalls) + \
        sorted((lv.value, "v", e.id) for lv in t.levels for e in lv.vwalls)
    roofs = sorted((lv.value, e.id) for lv in t.levels for e in lv.roofs)
    floors = sorted((lv.value, e.tag, e.id) for lv in t.levels for e in lv.floors)
    return (t.ground, tuple(objs), tuple(walls), tuple(roofs), tuple(floors))


def diff_plans(old: DeedPlan, new: DeedPlan) -> DeedDiff:
    """What changed from ``old`` to ``new`` (two exports of the same deed).  Tiles are lined up by deed corner when
    both exports have a closed deed line, else by raw coordinates."""
    d = DeedDiff(old_name=old.display_name, new_name=new.display_name)
    ol, nl = old.deed, new.deed
    if ol and nl and ol.status != "none" and nl.status != "none":
        d.offset = (nl.x0 - ol.x0, nl.y0 - ol.y0)
    if ol and ol.status != "none":
        d.size_old = (ol.width, ol.height)
    if nl and nl.status != "none":
        d.size_new = (nl.width, nl.height)
    dx, dy = d.offset
    oldmap = {(x + dx, y + dy): t for (x, y), t in old.tiles.items()}
    hdelta: List[float] = []
    for pos, nt in new.tiles.items():
        ot = oldmap.get(pos)
        if ot is None:
            d.only_new += 1
            d.changed_tiles.add(pos)
            for lv in nt.levels:
                for o in lv.objects:
                    if classify_object(o.id)[0] in ("tree", "bush"):
                        d.tree_delta[o.id] += 1
            continue
        d.compared_tiles += 1
        if _tile_signature(ot) != _tile_signature(nt):
            d.changed_tiles.add(pos)
        if ot.ground != nt.ground:
            d.ground_changes[(ot.ground, nt.ground)] += 1
        if ot.height != nt.height:
            d.height_changed += 1
            hdelta.append(nt.height - ot.height)
        for lv in nt.levels:
            for o in lv.objects:
                if classify_object(o.id)[0] in ("tree", "bush"):
                    d.tree_delta[o.id] += 1
        for lv in ot.levels:
            for o in lv.objects:
                if classify_object(o.id)[0] in ("tree", "bush"):
                    d.tree_delta[o.id] -= 1
        for sign, t in ((1, nt), (-1, ot)):
            for lv in t.levels:
                for e in lv.hwalls + lv.vwalls:
                    d.structure_delta["%s" % (WALL_NAMES.get(e.id) or e.id)] += sign
                for e in lv.roofs:
                    d.structure_delta["roof %s" % e.id] += sign
                for e in lv.floors:
                    d.structure_delta["%s %s" % (e.tag, e.id)] += sign
    for pos in oldmap:
        if pos not in new.tiles:
            d.only_old += 1
    d.tree_delta = Counter({k: v for k, v in d.tree_delta.items() if v})
    d.structure_delta = Counter({k: v for k, v in d.structure_delta.items() if v})
    if hdelta:
        d.height_avg_delta = sum(hdelta) / len(hdelta)
    return d
