"""Tile stamp (0.4.1).  Prospect and analyse log lines carry NO coordinates, so the user tells the Map tab which tile he is
facing: click that tile on the map (or press I = "I'm here" first) and press X (arm).  The next prospect / analyse readings
from his own log within ``window`` seconds are attached to that tile as ``prospect_log`` records.  Readings that arrive while
nothing is armed wait in a queue (kept across restarts) and can be assigned to a tile later.  Undo (Ctrl+Z / button) removes
the last stamp's records and puts its readings back in the queue.

Reads only the user's own log lines (already parsed events).  Nothing is sent to the game.

Layer: a surface prospect is a 'surface' reading and a cave-tile prospect is a 'cave' reading; an analyse line is treated as
'cave' unless the stamp layer says 'surface' (UNVERIFIED: the logs do not say where the analyse was done).
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional, Tuple

from ..events import Event, Kind, TRACE_DISTANCE, ore_name, prospect_veins
from .nodedb import NodeDB, NodeRecord, confidence_for, iso

MAX_QUEUE = 200
MAX_UNDO = 20
QUALITY_WINDOW = 15.0          # the 'It is of ... quality.' line must follow the cave prospect line within this many seconds


@dataclass
class Reading:
    ts: float
    ore: str
    shape: str                      # tile | area | ring
    layer: str                      # surface | cave
    quality: str = ""
    distance: int = 0
    direction: str = ""
    text: str = ""
    server: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])

    def label(self) -> str:
        q = (" (%s)" % self.quality) if self.quality else ""
        what = {"tile": "tile", "area": "7x7 area", "ring": "%d tile(s) away%s" % (self.distance, (" " + self.direction) if self.direction else "")}[self.shape]
        return "%s %s%s %s - %s" % (time.strftime("%H:%M:%S", time.localtime(self.ts)), self.ore, q, what, self.layer)


def readings_from_event(ev: Event, now: float, default_layer: str = "cave") -> List[Reading]:
    """Parsed log event -> 0..n readings.  (TILE_QUALITY is handled by the Stamper, it modifies the previous reading.)"""
    k = ev.kind
    if k == Kind.PROSPECT_NEARBY:
        return [Reading(now, ore_name(o), "area", "surface", q, text=ev.text) for o, q in prospect_veins(ev.text)]
    if k == Kind.PROSPECT_TILE:
        ore = ore_name(ev.data.get("what", ""))
        if ore == "rock":                       # plain rock is not a node
            return []
        return [Reading(now, ore, "tile", "cave", text=ev.text)]
    if k == Kind.ANALYSE_TRACE:
        direction = ev.data.get("direction", "")
        return [Reading(now, ore_name(ev.data.get("ore", "")), "ring", default_layer, ev.data.get("quality", ""),
                        TRACE_DISTANCE.get(ev.data.get("strength", ""), 1), direction if direction not in ("up", "down") else "",
                        ev.text)]
    return []


class Stamper:
    def __init__(self, db: NodeDB, path: str = "", clock: Callable[[], float] = time.time, server: Callable[[], str] = lambda: "Cadence"):
        self.db, self.path, self.clock, self.server = db, path, clock, server
        self.window = 45.0                                  # seconds an armed stamp keeps accepting readings
        self.layer = "cave"                                 # layer used for analyse readings
        self.armed: Optional[Tuple[int, int]] = None
        self.armed_at = 0.0
        self.queue: List[Reading] = []
        self.undo_stack: List[dict] = []                    # {"records": [ids], "readings": [Reading dicts]}
        self.stamp = 0.0
        self._last_tile_reading: Optional[Reading] = None   # a cave-tile reading still waiting for its quality line
        self._last_tile_rec: Optional[str] = None
        self.load()

    # ---- persistence
    def load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self.queue = [Reading(**r) for r in d.get("queue", []) if isinstance(r, dict)][-MAX_QUEUE:]
        self.undo_stack = d.get("undo", [])[-MAX_UNDO:]
        self.window = float(d.get("window", self.window)); self.layer = d.get("layer", self.layer)

    def save(self):
        self.stamp = self.clock()
        if not self.path:
            return
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"schema_version": 1, "window": self.window, "layer": self.layer,
                       "queue": [asdict(r) for r in self.queue], "undo": self.undo_stack[-MAX_UNDO:]}, f)
        os.replace(tmp, self.path)

    # ---- arming
    def arm(self, tile: Tuple[int, int]):
        """Keystroke / button: the next readings within ``window`` seconds belong to this tile."""
        self.armed, self.armed_at = (int(tile[0]), int(tile[1])), self.clock()
        self.stamp = self.clock()

    def disarm(self):
        self.armed = None; self.stamp = self.clock()

    def remaining(self) -> float:
        if self.armed is None:
            return 0.0
        return max(0.0, self.armed_at + self.window - self.clock())

    def is_armed(self) -> bool:
        return self.remaining() > 0

    # ---- records
    def _record(self, r: Reading, tile: Tuple[int, int]) -> NodeRecord:
        x, y = tile
        conf = confidence_for(r.shape, r.distance, r.direction, bool(r.quality))
        rec = NodeRecord(x, y, "prospect_log", r.layer, "", None, conf, iso(r.ts), r.ore, r.quality, r.shape,
                         7 if r.shape == "area" else 1, 7 if r.shape == "area" else 1, r.distance, r.direction,
                         r.server or self.server() or "", "stamped by user", r.text, "st-" + r.id)
        return rec

    def _attach(self, r: Reading, tile: Tuple[int, int], batch: dict) -> NodeRecord:
        rec = self.db.add(self._record(r, tile))
        batch["records"].append(rec.id); batch["readings"].append(asdict(r))
        return rec

    def feed(self, ev: Event) -> int:
        """One parsed log event.  Returns the number of readings stamped now (0 when queued or unrelated)."""
        now = self.clock()
        if ev.kind == Kind.TILE_QUALITY:
            r, rid = self._last_tile_reading, self._last_tile_rec
            self._last_tile_reading = self._last_tile_rec = None
            if r is not None and now - r.ts <= QUALITY_WINDOW:
                r.quality = ev.data.get("quality", "")
                if rid:
                    rec = self.db.get(rid)
                    if rec is not None:
                        rec.quality = r.quality
                        rec.confidence = confidence_for("tile", 0, "", True)
                        self.db._changed()
                elif r in self.queue:
                    self.save()
            return 0
        rs = readings_from_event(ev, now, self.layer)
        if not rs:
            if ev.kind != Kind.UNKNOWN:
                self._last_tile_reading = self._last_tile_rec = None
            return 0
        for r in rs:
            r.server = self.server() or ""
        self._last_tile_reading = self._last_tile_rec = None
        if self.is_armed():
            batch = self._open_batch(now)
            for r in rs:
                rec = self._attach(r, self.armed, batch)
                if r.shape == "tile":
                    self._last_tile_reading, self._last_tile_rec = r, rec.id
            self.save()
            return len(rs)
        self.queue.extend(rs)
        self.queue = self.queue[-MAX_QUEUE:]
        for r in rs:
            if r.shape == "tile":
                self._last_tile_reading, self._last_tile_rec = r, None
        self.save()
        return 0

    def _open_batch(self, now: float) -> dict:
        """Readings stamped within the same arming share one undo step."""
        if self.undo_stack and self.undo_stack[-1].get("armed_at") == self.armed_at and self.undo_stack[-1].get("tile") == list(self.armed):
            return self.undo_stack[-1]
        batch = {"records": [], "readings": [], "armed_at": self.armed_at, "tile": list(self.armed)}
        self.undo_stack.append(batch)
        self.undo_stack = self.undo_stack[-MAX_UNDO:]
        return batch

    # ---- queue
    def assign(self, reading_ids: List[str], tile: Tuple[int, int]) -> int:
        """Attach queued readings to a tile later (one undo step)."""
        take = [r for r in self.queue if r.id in set(reading_ids)]
        if not take:
            return 0
        batch = {"records": [], "readings": [], "armed_at": 0, "tile": [int(tile[0]), int(tile[1])]}
        for r in take:
            self._attach(r, tile, batch)
        self.queue = [r for r in self.queue if r.id not in set(reading_ids)]
        self.undo_stack.append(batch); self.undo_stack = self.undo_stack[-MAX_UNDO:]
        self.save()
        return len(take)

    def discard(self, reading_ids: List[str]):
        self.queue = [r for r in self.queue if r.id not in set(reading_ids)]
        self.save()

    def undo(self) -> int:
        """Undo the last stamp: its records are deleted and its readings go back to the front of the queue.  Returns the count."""
        if not self.undo_stack:
            return 0
        batch = self.undo_stack.pop()
        for rid in batch["records"]:
            self.db.remove(rid, save=False)
        self.db._changed()
        back = [Reading(**r) for r in batch["readings"]]
        self.queue = (back + self.queue)[-MAX_QUEUE:]
        self._last_tile_reading = self._last_tile_rec = None
        self.save()
        return len(batch["records"])
