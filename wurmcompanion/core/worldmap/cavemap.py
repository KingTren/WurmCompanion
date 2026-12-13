"""Cave Map (2.3.0): a hand-kept map of tunnels and mines on the Wurm tile grid.

The cave layer uses the same tiles as the surface (1 tile = 1 scene unit, x grows east, y grows south).  Everything here is
entered by the user: the "you are here" position is typed or clicked, and tiles are marked by hand.  The user's own log is
used only to suggest which ore was just mined ("You mine some iron ore." -> iron); it gives no position.

Projects are small JSON files in <data folder>/cavemap/projects/; the same format is used to export and import a map.
Surface images (optional) are the public map dumps for each server, downloaded only when the user asks and cached in
<data folder>/cavemap/surface/.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from .. import net
from .coords import SERVERS, ServerSpec

FORMAT = "wurmcompanion-cavemap"
VERSION = 1
MAX_IMPORT_TILES = 2_000_000
MAX_NOTE = 200

# key, label, colour, hotkey.  Order = palette order.
TILE_TYPES: List[Tuple[str, str, str, str]] = [
    ("tunnel", "Open tunnel", "#d9c9a3", "1"),
    ("reinforced", "Reinforced", "#8f7a5a", "2"),
    ("wall_soon", "Wall nearly open", "#d78339", ""),
    ("rock", "Rock (unmined)", "#5b5e66", "3"),
    ("iron", "Iron", "#b5523b", "4"),
    ("copper", "Copper", "#2fa58a", "5"),
    ("tin", "Tin", "#a9b4bf", "6"),
    ("gold", "Gold", "#f2c230", "7"),
    ("silver", "Silver", "#e8eef5", "8"),
    ("zinc", "Zinc", "#7aa0c9", "9"),
    ("lead", "Lead", "#4f4a7a", "0"),
    ("marble", "Marble", "#f3efe6", ""),
    ("slate", "Slate", "#2d3540", ""),
    ("sandstone", "Sandstone", "#d6a35c", ""),
    ("rocksalt", "Rock salt", "#f2b8c6", ""),
    ("water", "Water", "#2f6fd1", ""),
]
TYPE_KEYS = [t[0] for t in TILE_TYPES]
TYPE_LABEL = {t[0]: t[1] for t in TILE_TYPES}
TYPE_COLOR = {t[0]: t[2] for t in TILE_TYPES}
ORE_TYPES = ("iron", "copper", "tin", "gold", "silver", "zinc", "lead")

# Servers the Cave Map offers: the Map tab's servers plus the PvP servers that have public map dumps.
CAVE_SERVER_SIZES = {"Chaos": 4096, "Defiance": 4096}
CAVE_SERVERS: Dict[str, int] = {n: s.size for n, s in SERVERS.items()}
CAVE_SERVERS.update(CAVE_SERVER_SIZES)

# Surface images, tried in this order (1 pixel = 1 tile, north up, one PNG per server and map type):
#  1. Yaga's community maps (womaps.yaga.info, (c) Substr & Yaga) - the same host the Map tab uses; terrain and topographic.
#  2. cadence.yaga.host, the older Cadence-only copy of the Yaga map.
#  3. The official Wurm Online map dumps ((c) Code Club AB) served by WurmMaps - the only source for Chaos and Defiance.
#     wurmmaps.com is WurmMaps' new address (it redirects to wurmmaps.xyz for now); .xyz is the last fallback.
SURFACE_KINDS = (("terrain", "Terrain"), ("topo", "Topographic"))
SURFACE_SOURCES = (
    {"name": "Yaga map (womaps.yaga.info)", "url": "https://womaps.yaga.info/{slug}-{kind}.png", "skip": ["chaos", "defiance"]},
    {"name": "Yaga map (cadence.yaga.host)", "url": "https://cadence.yaga.host/{slug}-{kind}.png", "servers": ["cadence"]},
    {"name": "WurmMaps (official map dump)", "url": "https://wurmmaps.com/{server}/{kind}.png"},
    {"name": "WurmMaps (official map dump)", "url": "https://wurmmaps.xyz/{server}/{kind}.png"},
)
SURFACE_CREDIT = ("Surface maps: Yaga's community maps (womaps.yaga.info, (c) Substr & Yaga); for servers Yaga does not "
                  "cover, the official Wurm Online map dumps ((c) Code Club AB) via WurmMaps. Deeds and highways: the Yaga "
                  "map data. Everything is downloaded only when you ask, then kept on your computer.")


def surface_urls(server: str, kind: str) -> List[Tuple[str, str]]:
    """[(source name, url)] to try in order for one server's map image."""
    slug = server.lower()
    out = []
    for src in SURFACE_SOURCES:
        if slug in src.get("skip", ()) or ("servers" in src and slug not in src["servers"]):
            continue
        out.append((src["name"], src["url"].format(slug=slug, server=server, kind=kind)))
    return out


IDEA_CREDIT = "Cave mapping idea by Batty"


def server_size(name: str) -> int:
    return CAVE_SERVERS.get(name, 4096)


def server_spec(name: str) -> ServerSpec:
    if name in SERVERS:
        return SERVERS[name]
    size = server_size(name)
    return ServerSpec(name=name, size=size, grid_cells=0, min_zoom=round(0.1 * 4096 / size, 4))


def cave_dir(base: str = "") -> str:
    if not base:
        from .. import paths
        base = os.path.join(paths.user_data_dir(), "cavemap")
    os.makedirs(base, exist_ok=True)
    return base


def clamp(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else hi if v > hi else v


# ---------------------------------------------------------------- coordinate math
def scene_to_tile(x: float, y: float) -> Tuple[int, int]:
    """Scene point -> tile it falls in (tile n covers [n, n+1))."""
    return int(math.floor(x)), int(math.floor(y))


def tile_center(tx: int, ty: int) -> Tuple[float, float]:
    return tx + 0.5, ty + 0.5


STEPS = {"n": (0, -1), "s": (0, 1), "e": (1, 0), "w": (-1, 0)}


def step(pos: Tuple[int, int], direction: str, size: int) -> Tuple[int, int]:
    dx, dy = STEPS[direction]
    return clamp(pos[0] + dx, 0, size - 1), clamp(pos[1] + dy, 0, size - 1)


def parse_tile(text: str, size: int) -> Optional[Tuple[int, int]]:
    """'1234, 2345' / '1234 2345' / '[1234,2345]' -> (x, y) when inside the server, else None."""
    m = re.match(r"^\s*\[?\s*(\d+)\s*[,; ]\s*(\d+)\s*\]?\s*$", text or "")
    if not m:
        return None
    x, y = int(m.group(1)), int(m.group(2))
    return (x, y) if 0 <= x < size and 0 <= y < size else None


# ---------------------------------------------------------------- calibration (user's own map image)
@dataclass
class Calibration:
    """tile = offset + pixel * scale, per axis (north-up image, no rotation)."""
    sx: float = 1.0
    sy: float = 1.0
    ox: float = 0.0
    oy: float = 0.0

    def to_tile(self, px: float, py: float) -> Tuple[float, float]:
        return self.ox + px * self.sx, self.oy + py * self.sy

    def to_pixel(self, tx: float, ty: float) -> Tuple[float, float]:
        return (tx - self.ox) / self.sx, (ty - self.oy) / self.sy

    def to_dict(self) -> dict:
        return {"sx": self.sx, "sy": self.sy, "ox": self.ox, "oy": self.oy}

    @staticmethod
    def from_dict(d) -> Optional["Calibration"]:
        try:
            c = Calibration(float(d["sx"]), float(d["sy"]), float(d["ox"]), float(d["oy"]))
        except (KeyError, TypeError, ValueError):
            return None
        return c if c.sx > 0 and c.sy > 0 and all(map(math.isfinite, (c.sx, c.sy, c.ox, c.oy))) else None

    @staticmethod
    def whole_server(img_w: int, img_h: int, size: int) -> "Calibration":
        """An image that covers the whole server (like a map dump of any resolution)."""
        return Calibration(size / float(img_w), size / float(img_h), 0.0, 0.0)


def calibrate(p1: Tuple[float, float], t1: Tuple[float, float], p2: Tuple[float, float], t2: Tuple[float, float],
              min_px: float = 4.0) -> Calibration:
    """Two image pixels with their known tiles -> Calibration.  Each axis gets its own scale when the two points differ
    enough along it; otherwise that axis uses the other axis' scale (square pixels).  Raises ValueError when the points
    are too close, or the tiles run the other way than the pixels (the image must be north-up)."""
    dpx, dpy = p2[0] - p1[0], p2[1] - p1[1]
    dtx, dty = t2[0] - t1[0], t2[1] - t1[1]
    sx = dtx / dpx if abs(dpx) >= min_px else None
    sy = dty / dpy if abs(dpy) >= min_px else None
    if sx is None and sy is None:
        raise ValueError("The two points are too close together. Pick two points far apart on the image.")
    if sx is None:
        sx = sy
    if sy is None:
        sy = sx
    if sx <= 0 or sy <= 0:
        raise ValueError("The tiles do not match the image direction. The image must have north up, and the tile numbers "
                         "must grow to the east (x) and to the south (y).")
    return Calibration(sx, sy, t1[0] - p1[0] * sx, t1[1] - p1[1] * sy)


# ---------------------------------------------------------------- log ore suggestion
_MINE_RX = re.compile(r"^(?:\[\d\d:\d\d:\d\d\]\s*)?You mine (?:some |an? )?(.+?)\.\s*$", re.I)
_WORDS = [("rock salt", "rocksalt"), ("rocksalt", "rocksalt"), ("salt", "rocksalt"), ("sandstone", "sandstone"),
          ("marble", "marble"), ("slate", "slate"), ("iron", "iron"), ("copper", "copper"), ("tin", "tin"), ("gold", "gold"), ("silver", "silver"),
          ("zinc", "zinc"), ("lead", "lead"), ("stone", "rock"), ("rock", "rock")]


def suggest_from_line(text: str) -> Optional[str]:
    """'You mine some iron ore.' -> 'iron'; 'You mine some marble shards.' -> 'marble'; 'You mine some stone shards.'
    -> 'rock'.  Other players' lines ('Bob mines ...') and unknown yields -> None."""
    m = _MINE_RX.match((text or "").strip())
    if not m:
        return None
    what = m.group(1).lower()
    for word, key in _WORDS:
        if re.search(r"\b%s\b" % re.escape(word), what):
            return key
    return None


# ---------------------------------------------------------------- projects
def _now() -> float:
    return time.time()


@dataclass
class CaveProject:
    name: str = "New mine"
    server: str = "Cadence"
    id: str = ""
    tiles: Dict[Tuple[int, int], str] = field(default_factory=dict)
    notes: Dict[Tuple[int, int], str] = field(default_factory=dict)
    here: Optional[Tuple[int, int]] = None
    start: Optional[Tuple[int, int]] = None           # the mine's start / entrance tile (server tile coordinates)
    view: dict = field(default_factory=dict)          # {"x", "y", "zoom", "mode"}
    created: float = 0.0
    modified: float = 0.0

    def __post_init__(self):
        if not self.id:
            self.id = uuid.uuid4().hex[:12]
        if not self.created:
            self.created = _now()
        if not self.modified:
            self.modified = self.created

    @property
    def size(self) -> int:
        return server_size(self.server)

    def inside(self, x: int, y: int) -> bool:
        return 0 <= x < self.size and 0 <= y < self.size

    def bounds(self) -> Optional[Tuple[int, int, int, int]]:
        """(x0, y0, x1, y1) inclusive of every tile and note, or None when empty."""
        keys = list(self.tiles) + list(self.notes)
        if not keys:
            return None
        xs = [k[0] for k in keys]; ys = [k[1] for k in keys]
        return min(xs), min(ys), max(xs), max(ys)

    def counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for t in self.tiles.values():
            out[t] = out.get(t, 0) + 1
        return out

    # ---- JSON
    def to_dict(self, include_view: bool = True) -> dict:
        by_type: Dict[str, List[int]] = {}
        for (x, y), t in sorted(self.tiles.items()):
            by_type.setdefault(t, []).extend((x, y))
        d = {"format": FORMAT, "version": VERSION, "name": self.name, "server": self.server, "id": self.id,
             "created": round(self.created, 1), "modified": round(self.modified, 1), "tiles": by_type,
             "notes": [[x, y, s] for (x, y), s in sorted(self.notes.items())]}
        if include_view:
            d["here"] = list(self.here) if self.here else None
            d["view"] = dict(self.view)
        d["start"] = list(self.start) if self.start else None
        return d

    @staticmethod
    def from_dict(d: dict, strict: bool = False) -> "CaveProject":
        """Builds a project from saved / imported JSON.  Unknown tile types, tiles outside the server and bad notes are
        dropped.  strict=True (imports) raises ValueError on a file that is not a cave map at all."""
        if not isinstance(d, dict) or (strict and d.get("format") != FORMAT):
            raise ValueError("This file is not a Wurm Companion cave map.")
        server = str(d.get("server") or "Cadence")
        if server not in CAVE_SERVERS:
            if strict:
                raise ValueError("Unknown server '%s' in this cave map." % server[:40])
            server = "Cadence"
        p = CaveProject(name=str(d.get("name") or "Imported mine")[:80], server=server, id=str(d.get("id") or "")[:40],
                        created=_num(d.get("created")), modified=_num(d.get("modified")))
        size = p.size
        tiles = d.get("tiles") or {}
        total = 0
        if isinstance(tiles, dict):
            for t, flat in tiles.items():
                if t not in TYPE_COLOR or not isinstance(flat, list):
                    continue
                total += len(flat) // 2
                if total > MAX_IMPORT_TILES:
                    raise ValueError("This cave map has too many tiles.")
                for i in range(0, len(flat) - 1, 2):
                    try:
                        x, y = int(flat[i]), int(flat[i + 1])
                    except (TypeError, ValueError):
                        continue
                    if 0 <= x < size and 0 <= y < size:
                        p.tiles[(x, y)] = t
        for n in d.get("notes") or []:
            try:
                x, y, s = int(n[0]), int(n[1]), str(n[2])
            except (TypeError, ValueError, IndexError):
                continue
            if 0 <= x < size and 0 <= y < size and s.strip():
                p.notes[(x, y)] = s.strip()[:MAX_NOTE]
        h = d.get("here")
        try:
            if h and 0 <= int(h[0]) < size and 0 <= int(h[1]) < size:
                p.here = (int(h[0]), int(h[1]))
        except (TypeError, ValueError, IndexError):
            pass
        if isinstance(d.get("view"), dict):
            p.view = {k: v for k, v in d["view"].items() if k in ("x", "y", "zoom", "mode")}
        st_ = d.get("start")
        try:
            if st_ and 0 <= int(st_[0]) < size and 0 <= int(st_[1]) < size:
                p.start = (int(st_[0]), int(st_[1]))
        except (TypeError, ValueError, IndexError):
            pass
        return p


def _num(v) -> float:
    try:
        f = float(v)
        return f if math.isfinite(f) and f > 0 else 0.0
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- edits with undo / redo
Change = Tuple[int, int, Optional[str], Optional[str]]          # x, y, old, new


class EditHistory:
    """Undo / redo of tile changes.  One action = one list of changes (a single mark, or a whole brush stroke)."""

    def __init__(self, limit: int = 500):
        self.limit = limit
        self.undo_stack: List[List[Change]] = []
        self.redo_stack: List[List[Change]] = []
        self._open: Optional[List[Change]] = None

    def begin(self):
        self._open = []

    def end(self):
        if self._open:
            self._push(self._open)
        self._open = None

    def record(self, changes: List[Change]):
        if not changes:
            return
        if self._open is not None:
            self._open.extend(changes)
        else:
            self._push(changes)

    def push_start(self, entry: tuple):
        self._push([entry])

    def _push(self, changes):
        self.undo_stack.append(changes)
        del self.undo_stack[:-self.limit]
        self.redo_stack.clear()

    def clear(self):
        self.undo_stack.clear(); self.redo_stack.clear(); self._open = None


def set_tiles(project: CaveProject, cells: Iterable[Tuple[int, int]], value: Optional[str]) -> List[Change]:
    """Set (value = type key) or erase (None) tiles; returns the changes actually made."""
    out: List[Change] = []
    for x, y in cells:
        if not project.inside(x, y):
            continue
        old = project.tiles.get((x, y))
        if old == value:
            continue
        if value is None:
            del project.tiles[(x, y)]
        else:
            project.tiles[(x, y)] = value
        out.append((x, y, old, value))
    if out:
        project.modified = _now()
    return out


def apply_changes(project: CaveProject, changes: List[Change], reverse: bool) -> List[Tuple[int, int]]:
    cells = []
    for x, y, old, new in (reversed(changes) if reverse else changes):
        v = old if reverse else new
        if v is None:
            project.tiles.pop((x, y), None)
        else:
            project.tiles[(x, y)] = v
        cells.append((x, y))
    project.modified = _now()
    return cells


def undo(project: CaveProject, h: EditHistory) -> List[Tuple[int, int]]:
    if not h.undo_stack:
        return []
    ch = h.undo_stack.pop(); h.redo_stack.append(ch)
    return apply_changes(project, ch, reverse=True)


def redo(project: CaveProject, h: EditHistory) -> List[Tuple[int, int]]:
    if not h.redo_stack:
        return []
    ch = h.redo_stack.pop(); h.undo_stack.append(ch)
    return apply_changes(project, ch, reverse=False)


# ---------------------------------------------------------------- footprint (overview outline)
def footprint_cells(project: CaveProject, cell: int = 4) -> List[Tuple[int, int]]:
    """Coarse cells (cell x cell tiles) that hold at least one marked tile: the mine's footprint on the overview."""
    return sorted({(x // cell, y // cell) for (x, y) in project.tiles})


# ---------------------------------------------------------------- the project store
def _safe_id(pid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", pid or "")[:40]


class ProjectStore:
    """<base>/projects/<id>.json + <base>/state.json (last project per server, surface settings, calibrations)."""

    def __init__(self, base: str = ""):
        self.base = cave_dir(base)
        self.pdir = os.path.join(self.base, "projects")
        self.sdir = os.path.join(self.base, "surface")
        os.makedirs(self.pdir, exist_ok=True)
        os.makedirs(self.sdir, exist_ok=True)

    # ---- state
    def state(self) -> dict:
        try:
            with open(os.path.join(self.base, "state.json"), "r", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_state(self, d: dict):
        _write_json(os.path.join(self.base, "state.json"), d)

    def update_state(self, **kw):
        d = self.state(); d.update(kw); self.save_state(d)

    # ---- projects
    def path(self, pid: str) -> str:
        return os.path.join(self.pdir, "%s.json" % _safe_id(pid))

    def list(self, server: str = "") -> List[CaveProject]:
        out = []
        for fn in sorted(os.listdir(self.pdir)):
            if not fn.endswith(".json"):
                continue
            p = self.load(fn[:-5])
            if p is not None and (not server or p.server == server):
                out.append(p)
        out.sort(key=lambda p: (p.name.lower(), p.created))
        return out

    def load(self, pid: str) -> Optional[CaveProject]:
        try:
            with open(self.path(pid), "r", encoding="utf-8") as f:
                p = CaveProject.from_dict(json.load(f))
        except (OSError, ValueError):
            return None
        p.id = _safe_id(pid)
        return p

    def save(self, p: CaveProject):
        p.id = _safe_id(p.id) or uuid.uuid4().hex[:12]
        _write_json(self.path(p.id), p.to_dict(), compact=True)

    def delete(self, pid: str):
        try:
            os.remove(self.path(pid))
        except OSError:
            pass

    def unique_name(self, name: str, server: str) -> str:
        names = {p.name.lower() for p in self.list(server)}
        if name.lower() not in names:
            return name
        i = 2
        while ("%s (%d)" % (name, i)).lower() in names:
            i += 1
        return "%s (%d)" % (name, i)

    def create(self, name: str, server: str) -> CaveProject:
        p = CaveProject(name=self.unique_name(name.strip() or "New mine", server), server=server)
        self.save(p)
        return p

    # ---- export / import
    def export(self, p: CaveProject, path: str):
        _write_json(path, p.to_dict(include_view=False), compact=True)

    def import_file(self, path: str) -> CaveProject:
        if os.path.getsize(path) > 64 * 1024 * 1024:
            raise ValueError("This file is too big to be a cave map.")
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError, UnicodeDecodeError):
            raise ValueError("This file is not a Wurm Companion cave map.")
        p = CaveProject.from_dict(d, strict=True)
        p.id = uuid.uuid4().hex[:12]                     # an import never overwrites an existing project
        p.name = self.unique_name(p.name, p.server)
        p.modified = _now()
        self.save(p)
        return p

    # ---- surface images
    def surface_path(self, server: str, kind: str) -> str:
        return os.path.join(self.sdir, "%s-%s.png" % (server.lower(), kind))

    def surface_source(self, server: str, kind: str) -> str:
        return str((self.state().get("surface_source") or {}).get("%s-%s" % (server.lower(), kind)) or "")

    def custom_path(self, server: str) -> str:
        return os.path.join(self.sdir, "custom-%s.png" % server.lower())

    def calibration(self, server: str) -> Optional[Calibration]:
        return Calibration.from_dict((self.state().get("calibration") or {}).get(server.lower()))

    def set_calibration(self, server: str, cal: Calibration):
        d = self.state()
        cals = dict(d.get("calibration") or {}); cals[server.lower()] = cal.to_dict()
        d["calibration"] = cals
        self.save_state(d)

    def download_surface(self, server: str, kind: str, fetch=None, log=lambda s: None) -> str:
        """User-pressed download of one public map dump.  Returns the cached path; raises with a readable reason."""
        fetch = fetch or _http_get
        errors = []
        for name, url in surface_urls(server, kind):
            try:
                log("Downloading the %s map of %s..." % (dict(SURFACE_KINDS).get(kind, kind).lower(), server))
                data = fetch(url)
                if not data.startswith(b"\x89PNG"):
                    raise ValueError("not a PNG")
                p = self.surface_path(server, kind)
                tmp = "%s.%d.tmp" % (p, os.getpid())
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, p)
                src = dict(self.state().get("surface_source") or {}); src["%s-%s" % (server.lower(), kind)] = name
                self.update_state(surface_source=src)
                try:
                    SurfaceRefresh(self).note_download(server, kind)
                except Exception:
                    pass
                return p
            except Exception as e:
                from .store import _why
                errors.append("%s: %s" % (url.split("/")[2], _why(e)))
        raise OSError("; ".join(errors))


def _write_json(path: str, data, compact: bool = False):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(data, f, separators=(",", ":"))
        else:
            json.dump(data, f, indent=1)
    os.replace(tmp, path)


def _http_get(url: str, timeout: float = 120.0) -> bytes:
    import urllib.request
    from .. import paths as _paths
    req = urllib.request.Request(url, headers={"User-Agent": _paths.user_agent("cave map surface download (user-initiated)")})
    with net.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- keeping the cached surface maps current
REFRESH_SECONDS = 3 * 24 * 3600.0          # check a surface map in use at most once every 3 days


@dataclass
class FetchResult:
    status: int
    headers: Dict[str, str] = field(default_factory=dict)   # lower-case names
    body: bytes = b""


def _header_request(url: str, method: str, headers: Dict[str, str], timeout: float = 60.0) -> FetchResult:
    """One HTTP request that also reports 304 (urllib follows redirects, e.g. wurmmaps.com -> wurmmaps.xyz)."""
    import urllib.error
    import urllib.request
    from .. import paths as _paths
    h = {"User-Agent": _paths.user_agent("cave map surface check (background)")}
    h.update(headers)
    req = urllib.request.Request(url, headers=h, method=method)
    try:
        with net.urlopen(req, timeout=timeout) as r:
            body = r.read() if method == "GET" else b""
            return FetchResult(int(getattr(r, "status", 200) or 200), {k.lower(): v for k, v in r.headers.items()}, body)
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return FetchResult(304, {k.lower(): v for k, v in (e.headers or {}).items()}, b"")
        raise


def _validators(h: Dict[str, str]) -> Dict[str, str]:
    out = {}
    for k in ("last-modified", "etag", "content-length"):
        if h.get(k):
            out[k] = str(h[k]).strip()
    return out


def _when(header: str) -> float:
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(header).timestamp()
    except (TypeError, ValueError, IndexError):
        return 0.0


def _date(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else ""


def source_label(name: str) -> str:
    """'Yaga map (womaps.yaga.info)' -> 'Yaga'; 'WurmMaps (official map dump)' -> 'WurmMaps'."""
    if (name or "").startswith("Yaga"):
        return "Yaga"
    if (name or "").startswith("WurmMaps"):
        return "WurmMaps"
    return "the map host"


class SurfaceRefresh:
    """Checks whether a cached surface map has a newer version on its host, and replaces it only when it changed.

    Records per server + map type live in state.json under "surface_check":
      url, source, headers (last-modified / etag / content-length as served), checked (last successful check),
      updated (when the cached image was downloaded or replaced), failed (last failed check).
    """

    def __init__(self, store: "ProjectStore", request=None, now=time.time):
        self.store = store
        self.request = request or _header_request
        self.now = now

    @staticmethod
    def key(server: str, kind: str) -> str:
        return "%s-%s" % (server.lower(), kind)

    def records(self) -> dict:
        r = self.store.state().get("surface_check") or {}
        return r if isinstance(r, dict) else {}

    def record(self, server: str, kind: str) -> dict:
        d = self.records().get(self.key(server, kind))
        return dict(d) if isinstance(d, dict) else {}

    def _save(self, server: str, kind: str, rec: dict):
        st = self.store.state()
        allr = dict(st.get("surface_check") or {})
        allr[self.key(server, kind)] = rec
        st["surface_check"] = allr
        self.store.save_state(st)

    def enabled(self) -> bool:
        return bool(self.store.state().get("surface_auto_refresh", True))

    def cached_file(self, server: str, kind: str, shown: str = "") -> str:
        """The file to check: the Cave Map's own copy, or a copy of the Map tab's Yaga image made on first use (the Map
        tab's file itself is never replaced by the Cave Map)."""
        own = self.store.surface_path(server, kind)
        if os.path.exists(own):
            return own
        if shown and os.path.exists(shown) and os.path.abspath(shown) != os.path.abspath(own):
            import shutil
            shutil.copyfile(shown, own)
            rec = self.record(server, kind)
            url = (surface_urls(server, kind) or [("", "")])[0]
            rec.update(url=url[1], source=url[0] or "Yaga map (womaps.yaga.info)", updated=os.path.getmtime(shown))
            self._save(server, kind, rec)
            return own
        return ""

    def due(self, server: str, kind: str) -> bool:
        rec = self.record(server, kind)
        now = self.now()
        if now - float(rec.get("checked") or 0) < REFRESH_SECONDS:
            return False
        if now - float(rec.get("failed") or 0) < REFRESH_SECONDS:
            return False                                  # a failed check also counts: at most one check per period
        return True

    def _known_url(self, server: str, kind: str, rec: dict) -> str:
        known = rec.get("url") or ""
        if not known:
            name = self.store.surface_source(server, kind)
            known = next((u for n, u in surface_urls(server, kind) if n == name), "")
        return known

    def _candidates(self, server: str, kind: str, rec: dict) -> List[Tuple[str, str]]:
        urls = surface_urls(server, kind)
        known = rec.get("url") or ""
        if not known:
            name = self.store.surface_source(server, kind)
            known = next((u for n, u in urls if n == name), "")
        if known and any(u == known for _n, u in urls):
            return [(n, u) for n, u in urls if u == known] + [(n, u) for n, u in urls if u != known]
        return urls

    def check(self, server: str, kind: str, shown: str = "", force: bool = False) -> dict:
        """Check one surface map (network; call from a background thread).  Returns
        {"result": "unchanged" | "updated" | "failed" | "skipped" | "none", "source": str, "checked": ts, "updated": ts, "error": str}."""
        path = self.cached_file(server, kind, shown)
        if not path:
            return {"result": "none", "source": "", "checked": 0.0, "updated": 0.0, "error": ""}
        rec = self.record(server, kind)
        known = self._known_url(server, kind, rec)
        if not force and not self.due(server, kind):
            return self._out("skipped", rec)
        errors = []
        for name, url in self._candidates(server, kind, rec):
            try:
                changed, data, headers = self._probe(url, rec if url == rec.get("url") or not rec.get("url") else {})
                now = self.now()
                if changed:
                    if not data.startswith(b"\x89PNG"):
                        raise ValueError("not a PNG")
                    tmp = "%s.%d.refresh.tmp" % (path, os.getpid())
                    with open(tmp, "wb") as f:
                        f.write(data)
                    os.replace(tmp, path)                      # atomic swap; the old file stays if anything above failed
                    rec.update(updated=now, refreshed=now)
                rec.update(url=url, source=name, headers=headers or rec.get("headers") or {}, checked=now)
                rec.pop("failed", None)
                self._save(server, kind, rec)
                if changed:
                    src = dict(self.store.state().get("surface_source") or {})
                    src[self.key(server, kind)] = name
                    self.store.update_state(surface_source=src)
                return self._out("updated" if changed else "unchanged", rec)
            except Exception as e:
                from .store import _why
                errors.append("%s: %s" % (url.split("/")[2], _why(e)))
                if known:
                    break                                  # the map came from this host: keep it, try again later
        rec["failed"] = self.now()
        self._save(server, kind, rec)
        out = self._out("failed", rec)
        out["error"] = "; ".join(errors)
        return out

    def _probe(self, url: str, rec: dict) -> Tuple[bool, bytes, Dict[str, str]]:
        """-> (changed, new bytes or b'', headers).  Conditional GET with the saved validators; without saved validators,
        a HEAD compared with the cached file, and a GET only when that says it changed."""
        saved = dict(rec.get("headers") or {})
        if saved.get("etag") or saved.get("last-modified"):
            cond = {}
            if saved.get("etag"):
                cond["If-None-Match"] = saved["etag"]
            if saved.get("last-modified"):
                cond["If-Modified-Since"] = saved["last-modified"]
            r = self.request(url, "GET", cond)
            if r.status == 304:
                return False, b"", _validators(r.headers) or saved
            if r.status != 200:
                raise OSError("HTTP %s" % r.status)
            return True, r.body, _validators(r.headers)
        h = self.request(url, "HEAD", {})
        if h.status != 200:
            raise OSError("HTTP %s" % h.status)
        hv = _validators(h.headers)
        size = rec.get("size")
        same = False
        if not hv.get("last-modified") and not hv.get("etag") and hv.get("content-length") and size is not None:
            same = str(size) == hv["content-length"]          # the host gives only a size: compare it
        if hv.get("last-modified") and rec.get("updated"):
            # no validators saved yet: the cached file is current if the host's Last-Modified is not newer than our copy
            same = _when(hv["last-modified"]) <= float(rec["updated"]) + 1
            if same and hv.get("content-length") and size is not None:
                same = str(size) == hv["content-length"]
        if same:
            return False, b"", hv
        g = self.request(url, "GET", {})
        if g.status != 200:
            raise OSError("HTTP %s" % g.status)
        return True, g.body, _validators(g.headers) or hv

    def _out(self, result: str, rec: dict) -> dict:
        return {"result": result, "source": str(rec.get("source") or ""), "checked": float(rec.get("checked") or 0),
                "updated": float(rec.get("updated") or 0), "error": ""}

    def status_text(self, server: str, kind: str) -> str:
        rec = self.record(server, kind)
        parts = []
        if rec.get("checked"):
            parts.append("Map checked %s" % _date(float(rec["checked"])))
        if rec.get("refreshed") and abs(float(rec["refreshed"]) - float(rec.get("checked") or 0)) < 5:
            parts.append("Updated from %s %s" % (source_label(rec.get("source", "")), _date(float(rec["updated"]))))
        elif rec.get("updated"):
            parts.append("Downloaded %s" % _date(float(rec["updated"])))
        if rec.get("failed") and float(rec["failed"]) > float(rec.get("checked") or 0):
            parts.append("Last check failed %s, kept the cached map" % _date(float(rec["failed"])))
        return ". ".join(parts) + ("." if parts else "")

    def note_download(self, server: str, kind: str):
        """After the user's own Download map: remember when and start with no validators (the next check sends a HEAD)."""
        p = self.store.surface_path(server, kind)
        if not os.path.exists(p):
            return
        name = self.store.surface_source(server, kind)
        url = next((u for n, u in surface_urls(server, kind) if n == name), "")
        rec = self.record(server, kind)
        rec.update(updated=self.now(), checked=self.now(), size=os.path.getsize(p), source=name or rec.get("source", ""),
                   url=url or rec.get("url", ""))
        rec.pop("headers", None); rec.pop("failed", None)
        self._save(server, kind, rec)


def clear_pieces(pieces_dir: str):
    """Remove the split pieces of a surface image so they are made again from the new file."""
    import shutil
    shutil.rmtree(pieces_dir, ignore_errors=True)
