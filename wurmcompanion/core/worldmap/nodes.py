"""Ore "node" providers for the Map tab.

A provider is anything that can list :class:`Node` objects.  Built in:
  * :class:`LogOreProvider`  - readings from the user's OWN Event log (surface prospect, cave prospect, analyse), placed at the
    position the user marked with "I'm here".
  * :class:`FileNodeProvider` - a JSON / CSV file of nodes (x, y, type, quality) the user imports.
To add another source later, subclass :class:`NodeProvider` (``id``, ``label``, ``nodes()``) and register it with
:func:`register_provider` (or ``MapTab.add_provider``).  The map draws whatever ``nodes()`` returns.
"""
from __future__ import annotations

import csv
import io
import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from ..events import Event, Kind, QUALITY_RANGE, TRACE_DISTANCE, ore_name, prospect_veins
from .coords import analyse_candidates, prospect_box

ORE_COLORS = {"iron": "#c0562b", "copper": "#3e9a8b", "tin": "#8a9a5b", "zinc": "#7fa3b3", "lead": "#6b6a62",
              "silver": "#d0d0d0", "gold": "#ffd800", "marble": "#f4f4f4", "slate": "#3a3a3a", "sandstone": "#d2b48c",
              "rock salt": "#f0e6ff", "salt": "#ffffff", "flint": "#555555", "adamantine": "#3a5bd0",
              "glimmersteel": "#b0ffff", "rock": "#9e9e9e", "unknown": "#ff4fd8"}


def ore_color(ore: str) -> str:
    return ORE_COLORS.get((ore or "").lower(), "#ff4fd8")


@dataclass
class Node:
    x: int
    y: int
    ore: str
    quality: str = ""              # band ('normal', 'good', ...) or a number as text
    kind: str = "tile"             # tile = exact tile | area = somewhere in w x h box at x,y | ring = analyse candidates
    w: int = 1
    h: int = 1
    distance: int = 0              # analyse trace distance (tiles)
    direction: str = ""
    candidates: List[Tuple[int, int]] = field(default_factory=list)
    source: str = ""
    text: str = ""
    ts: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    server: str = ""               # '' = shown on every server (imports without a server column)
    count: int = 0                 # 0.3.2: kind 'mined' = ore mined at this tile (vein mining, from the log)
    # 0.4.1 node contract (set for records coming from NodeDB; defaults for the other providers)
    confidence: float = -1.0       # -1 = not a contract record
    observed: str = ""             # ISO8601
    layer: str = ""                # 'surface' | 'cave'
    n_superseded: int = 0          # older / lower-priority records kept behind this one
    superseded: bool = False       # this record itself was superseded (shown only when the user asks)
    superseded_by: str = ""

    def on(self, server: str) -> bool:
        return not self.server or self.server.lower() == (server or "").lower()

    @property
    def color(self) -> str:
        return ore_color(self.ore)

    def describe(self) -> str:
        q = (" (%s quality)" % self.quality) if self.quality else ""
        if self.kind == "mined":
            return "%s - %d mined here [%s]" % (self.ore, self.count, self.source or "log")
        where = {"area": "somewhere in this %dx%d area" % (self.w, self.h),
                 "ring": "%d tile(s) away%s" % (self.distance, (" to the " + self.direction) if self.direction else ""),
                 }.get(self.kind, "this tile")
        out = "%s%s - %s [%s]" % (self.ore, q, where, self.source or "?")
        if self.confidence >= 0:
            from .nodedb import age_text
            out += "\nsource: %s   confidence: %.0f%%   %s   layer: %s" % (self.source, self.confidence * 100, age_text(self.observed),
                                                                         self.layer or "?")
            if self.superseded:
                out += "\nSUPERSEDED by a newer / stronger record (kept, not deleted)"
            elif self.n_superseded:
                out += "\n%d superseded record(s) kept behind this one" % self.n_superseded
        return out


def node_from_dict(d: dict) -> Optional[Node]:
    try:
        n = Node(x=int(float(d["x"])), y=int(float(d["y"])), ore=str(d.get("ore") or d.get("type") or "unknown").strip().lower(),
                 quality=str(d.get("quality") or d.get("ql") or "").strip())
    except (KeyError, ValueError, TypeError):
        return None
    for k in ("kind", "source", "text", "direction", "id", "server"):
        if d.get(k):
            setattr(n, k, str(d[k]))
    for k in ("w", "h", "distance", "count"):
        if d.get(k) not in (None, ""):
            setattr(n, k, int(float(d[k])))
    if d.get("ts"):
        n.ts = float(d["ts"])
    if isinstance(d.get("candidates"), list):
        n.candidates = [(int(a), int(b)) for a, b in d["candidates"]]
    return n


class NodeProvider:
    id = "base"
    label = "Nodes"

    def nodes(self) -> List[Node]:
        return []

    def changed_since(self, stamp: float) -> bool:       # cheap redraw check
        return True


def node_from_record(r, n_sup: int = 0) -> Node:
    """A NodeDB record -> the Map tab's display node.  Ring candidates are derived from distance + direction."""
    n = Node(r.x, r.y, r.ore, r.quality, kind=r.shape, w=r.w, h=r.h, distance=r.distance, direction=r.direction,
             source=r.source, text=r.text, ts=r.ts, id=r.id, server=r.server, confidence=r.confidence, observed=r.observed_at,
             layer=r.tile_kind, n_superseded=n_sup, superseded=r.superseded, superseded_by=r.superseded_by)
    if r.shape == "ring":
        n.candidates = analyse_candidates(r.x, r.y, r.distance, r.direction)
    elif r.shape == "area":
        n.x, n.y, n.w, n.h = prospect_box(r.x, r.y, max(0, (r.w - 1) // 2)) if r.w > 1 else (r.x, r.y, 1, 1)
    if r.note and not n.text:
        n.text = r.note
    return n


class FileNodeProvider(NodeProvider):
    """The 'Imported nodes' layer, backed by the 0.4.1 node contract (:mod:`nodedb`): every source (public map import, stamped
    prospect / analyse readings, manual ore pins) lives in one versioned file with merge rules.  Imports accept the schema-2 JSON /
    CSV and the old x, y, type, quality sheets (migrated)."""
    id = "imported"
    label = "Imported nodes"

    def __init__(self, store_path: str, db=None):
        from .nodedb import NodeDB
        self.store_path = store_path
        self.db = db or NodeDB(store_path)
        self.show_superseded = False
        self.last_result = None
        self.stamp = time.time()

    @property
    def stamp(self) -> float:
        return max(self._stamp, self.db.stamp)

    @stamp.setter
    def stamp(self, v: float):
        self._stamp = v

    def load(self):
        self.db.load(); self.stamp = time.time()

    def save(self):
        self.db.save()

    def import_file(self, path: str, replace: bool = False) -> int:
        res = self.db.import_file(path, replace=replace)
        self.last_result = res
        self.stamp = time.time()
        return res.added + res.updated

    def export_file(self, path: str, include_superseded: bool = True):
        self.db.export_file(path, include_superseded)

    def clear(self):
        self.db.clear(); self.stamp = time.time()

    def nodes(self) -> List[Node]:
        counts: Dict[str, int] = {}
        for r in self.db.records:
            if r.superseded_by:
                counts[r.superseded_by] = counts.get(r.superseded_by, 0) + 1
        return [node_from_record(r, counts.get(r.id, 0)) for r in self.db.records
                if r.source != "public_deeds" and (self.show_superseded or not r.superseded)]

    def changed_since(self, stamp: float) -> bool:
        return self.stamp > stamp


class LogOreProvider(NodeProvider):
    """Turns the user's own prospecting / analyse log lines into nodes at the position set with "I'm here".

    * Surface prospect 'There is iron (normal quality) ... nearby.' -> one 7x7 'area' node per vein listed.
    * Cave prospect 'You would mine iron ore here.' (+ the following 'It is of acceptable quality.') -> one 'tile' node.
    * Analyse 'You notice a slight trace of iron ore (south of west).' -> one 'ring' node with the candidate tiles.
    Readings that arrive while no position is set wait in ``pending`` until the user sets "I'm here".
    """
    id = "log"
    label = "Ore (from my log)"

    def __init__(self, store_path: str = "", here: Callable[[], Optional[Tuple[int, int]]] = lambda: None,
                 clock: Callable[[], float] = time.time, server: Callable[[], str] = lambda: "Cadence"):
        self.store_path = store_path
        self.here = here
        self.server = server
        self.clock = clock
        self._nodes: List[Node] = []
        self.pending: List[Node] = []
        self.stamp = 0.0
        self._last_tile: Optional[Node] = None
        self._analysing = False
        self.mined_enabled: Callable[[], bool] = lambda: True     # 0.3.2: Settings.map_mined_ore
        self.mined_unplaced = 0                                     # ore mined while no "I'm here" was set
        self.advance_prompt = ""                                    # 'the wall broke - step forward and press I'
        self._saved_at = 0.0
        self._dirty = False
        self.load()

    # ---- persistence
    def load(self):
        if not self.store_path:
            return
        try:
            with open(self.store_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        self._nodes = [n for n in (node_from_dict(d) for d in data.get("nodes", [])) if n]
        self.pending = [n for n in (node_from_dict(d) for d in data.get("pending", [])) if n]
        self.stamp = self.clock()

    def save(self):
        if not self.store_path:
            return
        tmp = self.store_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "nodes": [asdict(n) for n in self._nodes],
                       "pending": [asdict(n) for n in self.pending]}, f, indent=1)
        os.replace(tmp, self.store_path)

    def nodes(self) -> List[Node]:
        return list(self._nodes)

    def changed_since(self, stamp: float) -> bool:
        return self.stamp > stamp

    def clear(self):
        self._nodes, self.pending = [], []
        self.save(); self.stamp = self.clock()

    def remove(self, node_id: str):
        self._nodes = [n for n in self._nodes if n.id != node_id]
        self.save(); self.stamp = self.clock()

    # ---- placing
    def _place(self, n: Node, pos: Tuple[int, int]):
        x, y = pos
        if n.kind == "area":
            n.x, n.y, n.w, n.h = prospect_box(x, y)
        elif n.kind == "ring":
            n.x, n.y = x, y
            n.candidates = analyse_candidates(x, y, n.distance, n.direction)
        else:
            n.x, n.y = x, y

    def _add(self, n: Node):
        n.server = n.server or (self.server() or "")
        pos = self.here()
        if pos is None:
            self.pending.append(n)
        else:
            self._place(n, pos)
            self._nodes.append(n)
        self.save(); self.stamp = self.clock()

    def place_pending(self, pos: Tuple[int, int]) -> int:
        k = len(self.pending)
        for n in self.pending:
            self._place(n, pos)
            self._nodes.append(n)
        self.pending = []
        if k:
            self.save(); self.stamp = self.clock()
        return k

    def flush(self):
        if self._dirty:
            self.save(); self._dirty = False; self._saved_at = self.clock()

    def clear_prompt(self):
        self.advance_prompt = ""

    def _mined(self, ev: Event, now: float) -> int:
        """One 'You mine some ore.' at the "I'm here" tile: one 'mined' node per tile with a running count (saved every 30 s)."""
        if not self.mined_enabled():
            return 0
        pos = self.here()
        if pos is None:
            self.mined_unplaced += 1
            return 0
        server = self.server() or ""
        ore = ore_name(ev.data.get("metal", "")) if ev.data.get("metal") else "ore"
        for n in self._nodes:
            if n.kind == "mined" and (n.x, n.y) == tuple(pos) and n.server == server and n.ore == ore:
                n.count += 1; n.ts = now
                break
        else:
            self._nodes.append(Node(pos[0], pos[1], ore, kind="mined", count=1, source="vein mining", ts=now, server=server))
        self._dirty = True
        if now - self._saved_at >= 30:
            self.flush()
        self.stamp = now
        return 1

    # ---- events
    def feed(self, ev: Event) -> int:
        """Feed one parsed log event.  Returns how many readings it produced (0 for unrelated lines)."""
        k, now = ev.kind, self.clock()
        if k == Kind.MINE_ORE:
            return self._mined(ev, now)
        if k == Kind.WALL_BREAKS:
            self.advance_prompt = ("The wall broke at %s - step forward one tile, click your new tile and press I (I'm here)" %
                                   time.strftime("%H:%M", time.localtime(now)))
            self.stamp = now
            return 0
        if k == Kind.PROSPECT_NEARBY:
            veins = prospect_veins(ev.text)
            for ore, q in veins:
                self._add(Node(0, 0, ore_name(ore), q, kind="area", w=7, h=7, source="surface prospect", text=ev.text, ts=now))
            return len(veins)
        if k == Kind.PROSPECT_TILE:
            n = Node(0, 0, ore_name(ev.data.get("what", "")), "", kind="tile", source="cave prospect", text=ev.text, ts=now)
            if n.ore == "rock":
                self._last_tile = None
                return 0
            self._last_tile = n
            self._add(n)
            return 1
        if k == Kind.TILE_QUALITY:
            n = self._last_tile
            self._last_tile = None
            if n is not None and now - n.ts <= 15:
                n.quality = ev.data.get("quality", "")
                self.save(); self.stamp = self.clock()
            return 0
        if k == Kind.ANALYSE_START:
            self._analysing = True
            return 0
        if k == Kind.ANALYSE_END:
            self._analysing = False
            return 0
        if k == Kind.ANALYSE_TRACE:
            d = TRACE_DISTANCE.get(ev.data.get("strength", ""), 1)
            direction = ev.data.get("direction", "")
            n = Node(0, 0, ore_name(ev.data.get("ore", "")), ev.data.get("quality", ""), kind="ring", distance=d,
                     direction=direction if direction not in ("up", "down") else "", source="analyse", text=ev.text, ts=now)
            self._add(n)
            return 1
        if k != Kind.UNKNOWN:
            self._last_tile = None          # the quality line must follow the 'You would mine ... here.' line directly
        return 0


_REGISTRY: Dict[str, Callable[..., NodeProvider]] = {}


def register_provider(provider_id: str, factory: Callable[..., NodeProvider]):
    """Register a factory for an extra node source (called by the Map tab with the map cache directory)."""
    _REGISTRY[provider_id] = factory


def registered_providers() -> Dict[str, Callable[..., NodeProvider]]:
    return dict(_REGISTRY)


def quality_range(q: str):
    return QUALITY_RANGE.get((q or "").lower())
