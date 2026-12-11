"""Tile coordinates, the server grid and analyse geometry.

Scene units = tiles (1 scene unit = 1 tile, origin top-left, x grows east, y grows SOUTH - the map dumps are north-up).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

LETTERS = "BCDEFGHIJKLMNOPQRSTUVWXYZ"


@dataclass(frozen=True)
class ServerSpec:
    name: str = "Cadence"
    size: int = 4096                      # tiles per side (Cadence: 4096 - heightmap is 4096x4096, Wurmpedia "Tiles: 4096x4096")
    grid_spacing: float = 203.0           # the community map's grid (same values as womaps.yaga.info / cadence.yaga.host map.js)
    grid_offset: Tuple[float, float] = (-35.0, -20.0)
    grid_first_number: int = 7
    grid_cells: int = 20
    min_zoom: float = 0.1                 # view pixels per tile
    max_zoom: float = 12.0
    scale_factor: float = 1.5             # the site's SCALE_FACTOR (symbol / label size): 1.0 on 2048, 1.5 on 4096, 2.0 on 8192
    heightmap_url: str = ""               # fallback base: wurmmaps.xyz heightmap (rendered locally); '' = derived from the name

    @property
    def slug(self) -> str:
        """The name the map hosts use: '?cadence', 'cadence-terrain.png'."""
        return self.name.lower()

    @property
    def heightmap(self) -> str:
        return self.heightmap_url or "https://wurmmaps.xyz/%s/heightmap.png" % self.name


def _spec(name, size, offx, offy, spacing):
    return ServerSpec(name=name, size=size, grid_spacing=spacing, grid_offset=(float(offx), float(offy)),
                      min_zoom=round(0.1 * 4096 / size, 4), scale_factor={2048: 1.0, 4096: 1.5, 8192: 2.0}.get(size, 1.5))


# Grid constants per server, copied from the community map's map.js (womaps.yaga.info, Dec 2026).  Deliverance's values are
# the script's defaults; Celebration / Exodus / Pristine have no override there, so they use those defaults too.
SERVERS = {s.name: s for s in (
    _spec("Cadence", 4096, -35, -20, 203.0),
    _spec("Harmony", 4096, -26, -40, 203.0),
    _spec("Melody", 2048, 5, -20, 102.0),
    _spec("Independence", 4096, -125, -110, 212.0),
    _spec("Xanadu", 8192, -40, -45, 407.0),
    _spec("Release", 2048, -10, -20, 102.0),
    _spec("Deliverance", 2048, -10, -15, 102.0),
    _spec("Celebration", 2048, -10, -15, 102.0),
    _spec("Exodus", 2048, -10, -15, 102.0),
    _spec("Pristine", 2048, -10, -15, 102.0),
)}
DEFAULT_SERVER = "Cadence"

# Where the public community map lives.  '{server}' = the server's slug.  A source with a "servers" list only serves those.
# womaps.yaga.info is the main multi-server host; cadence.yaga.host is the older Cadence-only copy (fallback).
DEFAULT_SOURCES = [
    {"name": "womaps.yaga.info", "url": "https://womaps.yaga.info/?{server}"},
    {"name": "cadence.yaga.host", "url": "https://cadence.yaga.host/", "servers": ["cadence"]},
]


def source_pages(spec: ServerSpec, sources=None, prefer: str = "auto") -> List[Tuple[str, str]]:
    """[(source name, page url)] to try in order for this server.  ``prefer`` = 'auto' (list order) or a source name
    (that one only)."""
    out = []
    for src in (sources or DEFAULT_SOURCES):
        url = str(src.get("url") or "")
        servers = [str(x).lower() for x in (src.get("servers") or [])]
        if not url or (servers and spec.slug not in servers):
            continue
        name = str(src.get("name") or url)
        if prefer not in ("", "auto") and name != prefer:
            continue
        out.append((name, url.replace("{server}", spec.slug)))
    return out


def site_image_url(page_url: str, spec: ServerSpec, kind: str) -> str:
    """The host's own rendered map image next to its page: <dir>/<server>-terrain.png / -topo.png."""
    from urllib.parse import urljoin
    return urljoin(page_url, "%s-%s.png" % (spec.slug, "terrain" if kind == "terrain" else "topo"))


def clamp_tile(spec: ServerSpec, x: float, y: float) -> Tuple[int, int]:
    return (min(spec.size - 1, max(0, int(math.floor(x)))), min(spec.size - 1, max(0, int(math.floor(y)))))


def grid_label(spec: ServerSpec, x: float, y: float) -> str:
    """Grid square like the in-game map ('Q21').  '' outside the grid."""
    col = int(math.floor((x - spec.grid_offset[0]) / spec.grid_spacing))
    row = int(math.floor((y - spec.grid_offset[1]) / spec.grid_spacing))
    if not (0 <= row < min(spec.grid_cells, len(LETTERS)) and 0 <= col < spec.grid_cells):
        return ""
    return "%s%d" % (LETTERS[row], col + spec.grid_first_number)


def grid_center(spec: ServerSpec, label: str) -> Optional[Tuple[float, float]]:
    label = (label or "").strip().upper().replace(" ", "")
    if len(label) < 2 or label[0] not in LETTERS or not label[1:].isdigit():
        return None
    row = LETTERS.index(label[0]); col = int(label[1:]) - spec.grid_first_number
    if not (0 <= row < spec.grid_cells and 0 <= col < spec.grid_cells):
        return None
    return (spec.grid_offset[0] + (col + 0.5) * spec.grid_spacing, spec.grid_offset[1] + (row + 0.5) * spec.grid_spacing)


def format_xy(x: float, y: float) -> str:
    return "%d, %d" % (int(math.floor(x)), int(math.floor(y)))


def parse_xy(text: str) -> Optional[Tuple[int, int]]:
    import re
    m = re.match(r"^\s*\[?\s*(-?\d+)\s*[,; ]\s*(-?\d+)\s*\]?\s*$", text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def clamp_zoom(spec: ServerSpec, z: float) -> float:
    return max(spec.min_zoom, min(spec.max_zoom, z))


# ---------------------------------------------------------------- analyse / prospect geometry
# 16 compass directions used by Analyse (Wurmpedia "Analyse > Direction"), as bearings in degrees (0 = north, clockwise).
BEARINGS = {
    "north": 0.0, "east of north": 22.5, "northeast": 45.0, "north of east": 67.5, "east": 90.0, "south of east": 112.5,
    "southeast": 135.0, "east of south": 157.5, "south": 180.0, "west of south": 202.5, "southwest": 225.0,
    "south of west": 247.5, "west": 270.0, "north of west": 292.5, "northwest": 315.0, "west of north": 337.5,
}


def direction_of(dx: int, dy: int) -> str:
    """Analyse direction name for a tile offset (dy > 0 = south).  '' for the tile itself."""
    if dx == 0 and dy == 0:
        return ""
    ns = "north" if dy < 0 else "south"
    ew = "east" if dx > 0 else "west"
    if dx == 0:
        return ns
    if dy == 0:
        return ew
    if abs(dx) == abs(dy):
        return ns + ew
    if abs(dy) > abs(dx):
        return "%s of %s" % (ew, ns)
    return "%s of %s" % (ns, ew)


def ring_tiles(d: int) -> List[Tuple[int, int]]:
    """Offsets at Chebyshev distance d (the square ring Wurmpedia shows for trace distance d)."""
    if d <= 0:
        return [(0, 0)]
    out = []
    for dx in range(-d, d + 1):
        for dy in range(-d, d + 1):
            if max(abs(dx), abs(dy)) == d:
                out.append((dx, dy))
    return out


def analyse_candidates(x: int, y: int, d: int, direction: str = "") -> List[Tuple[int, int]]:
    """Tiles that can hold the vein reported by one Analyse line: the ring at distance d, narrowed by the direction if given."""
    direction = (direction or "").strip().lower()
    tiles = ring_tiles(d)
    if direction in BEARINGS:
        tiles = [t for t in tiles if direction_of(*t) == direction]
    return [(x + dx, y + dy) for dx, dy in tiles]


def prospect_box(x: int, y: int, r: int = 3) -> Tuple[int, int, int, int]:
    """Surface prospect area: 7x7 tiles centred on the prospected tile -> (x0, y0, w, h) in tiles."""
    return (x - r, y - r, 2 * r + 1, 2 * r + 1)
