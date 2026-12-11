"""Node import contract (0.4.1): ONE record format for every ore / node source on the Map tab, a versioned JSON / CSV file
format, and deterministic merge rules.

Record::

    {tile: {x, y, kind: 'surface'|'cave', id?, height?},
     source: 'public_cadence'|'prospect_log'|'manual_pin'|'hook'|'public_deeds',
     confidence: 0..1, observed_at: ISO8601, ...payload (ore, quality, shape, w, h, distance, direction, server, note)}

Merge rules (``resolve``; recomputed from ALL records every time, so the result never depends on import order):
  * Records compete when they describe the same server + layer + tile + ore.
  * Manual pins beat everything: the newest manual_pin is current, every other record there is superseded.
  * Otherwise the newest record of each source wins inside that source (older ones of the same source are superseded).
  * Between sources the higher confidence wins - unless it is STALE: a record is stale when a newer record from another
    source is more than ``STALE_DAYS`` newer than it; stale records only win when nothing fresh is left.
  * Superseded records are KEPT (``superseded`` = true, ``superseded_by`` = the winner's id) and can become current again
    when the winner is deleted.
  * 'hook' is a RESERVED source value.  Nothing in Wurm Companion creates it, and the importer rejects such records (counted).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

SCHEMA_VERSION = 2
FORMAT_NAME = "wurmcompanion-nodes"
SOURCES = ("public_cadence", "prospect_log", "manual_pin", "hook", "public_deeds")
RESERVED_SOURCES = ("hook",)                     # reserved value only: never created, never accepted on import
TILE_KINDS = ("surface", "cave")
SHAPES = ("tile", "area", "ring")
STALE_DAYS = 30.0
DEFAULT_CONFIDENCE = {"public_cadence": 0.5, "prospect_log": 0.5, "manual_pin": 1.0, "public_deeds": 0.6}
CSV_FIELDS = ["schema_version", "id", "x", "y", "tile_kind", "tile_id", "height", "source", "confidence", "observed_at", "ore",
              "quality", "shape", "w", "h", "distance", "direction", "server", "note", "superseded", "superseded_by", "text"]


def iso(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text) -> float:
    """ISO8601 -> epoch seconds (naive = local time).  Raises ValueError on garbage."""
    if isinstance(text, (int, float)):
        return float(text)
    t = str(text).strip()
    if not t:
        raise ValueError("empty time")
    t = t.replace("Z", "+00:00").replace("z", "+00:00")
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        d = datetime.strptime(t[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
    if d.tzinfo is None:
        return time.mktime(d.timetuple())
    return d.timestamp()


def confidence_for(shape: str, distance: int = 0, direction: str = "", has_quality: bool = False) -> float:
    """Confidence given to a reading from the user's own prospect / analyse lines (judgement values, documented):
    a cave-tile prospect names the exact tile (0.85); a surface prospect only says 'somewhere in 7x7' (0.35); an analyse
    trace is a ring at its trace distance, narrowed when it names a direction (0.15 .. 0.6)."""
    if shape == "tile":
        return round(min(0.95, 0.85 + (0.05 if has_quality else 0.0)), 2)
    if shape == "area":
        return 0.35
    base = 0.45 + (0.1 if direction else 0.0) - 0.05 * max(0, int(distance) - 1)
    return round(max(0.15, min(0.6, base)), 2)


def make_id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


@dataclass
class NodeRecord:
    x: int
    y: int
    source: str
    tile_kind: str = "surface"
    tile_id: str = ""
    height: Optional[float] = None
    confidence: float = -1.0                    # -1 = use the source default
    observed_at: str = ""                       # ISO8601
    ore: str = "unknown"
    quality: str = ""
    shape: str = "tile"
    w: int = 1
    h: int = 1
    distance: int = 0
    direction: str = ""
    server: str = ""                            # '' = every server
    note: str = ""
    text: str = ""                              # the log line (prospect_log only; never chat)
    id: str = ""
    superseded: bool = False
    superseded_by: str = ""

    def __post_init__(self):
        self.x, self.y = int(self.x), int(self.y)
        self.ore = (self.ore or "unknown").strip().lower()
        if self.confidence is None or self.confidence < 0:
            self.confidence = DEFAULT_CONFIDENCE.get(self.source, 0.5)
        self.confidence = max(0.0, min(1.0, float(self.confidence)))
        if not self.observed_at:
            self.observed_at = iso(time.time())
        if not self.id:
            self.id = make_id(self.source, self.server, self.tile_kind, self.x, self.y, self.ore, self.quality, self.shape,
                              self.observed_at)

    @property
    def ts(self) -> float:
        return parse_iso(self.observed_at)

    def key(self) -> Tuple:
        return (self.server.lower(), self.tile_kind, self.x, self.y, self.ore)

    def to_dict(self) -> dict:
        tile = {"x": self.x, "y": self.y, "kind": self.tile_kind}
        if self.tile_id != "":
            tile["id"] = self.tile_id
        if self.height is not None:
            tile["height"] = self.height
        d = {"id": self.id, "tile": tile, "source": self.source, "confidence": self.confidence, "observed_at": self.observed_at,
             "ore": self.ore, "quality": self.quality, "shape": self.shape, "w": self.w, "h": self.h, "distance": self.distance,
             "direction": self.direction, "server": self.server, "note": self.note, "text": self.text,
             "superseded": self.superseded, "superseded_by": self.superseded_by}
        return d


class RecordError(ValueError):
    pass


def record_from_dict(d: dict) -> NodeRecord:
    """Strict parse of a v2 record (flat CSV rows use the CSV names).  Raises RecordError with the reason."""
    if not isinstance(d, dict):
        raise RecordError("not an object")
    tile = d.get("tile") if isinstance(d.get("tile"), dict) else {}
    try:
        x = int(float(tile.get("x", d.get("x"))))
        y = int(float(tile.get("y", d.get("y"))))
    except (TypeError, ValueError):
        raise RecordError("tile x / y missing")
    kind = str(tile.get("kind", d.get("tile_kind", d.get("kind", "surface"))) or "surface").strip().lower()
    if kind not in TILE_KINDS:
        raise RecordError("tile.kind must be surface or cave, not %r" % kind)
    source = str(d.get("source") or "").strip().lower()
    if source not in SOURCES:
        raise RecordError("unknown source %r" % source)
    if source in RESERVED_SOURCES:
        raise RecordError("source %r is reserved and not accepted" % source)
    shape = str(d.get("shape") or "tile").strip().lower()
    if shape not in SHAPES:
        raise RecordError("unknown shape %r" % shape)
    try:
        conf = float(d["confidence"]) if d.get("confidence") not in (None, "") else -1.0
    except (TypeError, ValueError):
        raise RecordError("bad confidence")
    if conf > 1.0 or (conf < 0 and conf != -1.0):
        raise RecordError("confidence must be 0..1")
    obs = d.get("observed_at")
    try:
        obs = iso(parse_iso(obs)) if obs not in (None, "") else ""
    except ValueError:
        raise RecordError("bad observed_at %r" % (obs,))
    h = tile.get("height", d.get("height"))
    try:
        height = float(h) if h not in (None, "") else None
    except (TypeError, ValueError):
        height = None

    def num(k, default):
        try:
            return int(float(d[k])) if d.get(k) not in (None, "") else default
        except (TypeError, ValueError):
            return default
    sup = d.get("superseded")
    sup = sup if isinstance(sup, bool) else str(sup).strip().lower() in ("1", "true", "yes")
    return NodeRecord(x, y, source, kind, str(tile.get("id", d.get("tile_id", "")) or ""), height, conf, obs,
                      str(d.get("ore") or "unknown"), str(d.get("quality") or ""), shape, num("w", 1), num("h", 1),
                      num("distance", 0), str(d.get("direction") or ""), str(d.get("server") or ""), str(d.get("note") or ""),
                      str(d.get("text") or ""), str(d.get("id") or ""), sup, str(d.get("superseded_by") or ""))


# ------------------------------------------------------------------------------------------------ legacy (schema 1)
def _legacy_source(src: str) -> Tuple[str, str]:
    """(source, tile kind) for the free-text source of a version-1 node.  Unknown imports are 'public_cadence' (the only public
    source in the contract)."""
    s = (src or "").lower()
    if "cave prospect" in s or "analyse" in s:
        return "prospect_log", "cave"
    if "surface prospect" in s:
        return "prospect_log", "surface"
    return "public_cadence", "surface"


def migrate_legacy_node(d: dict) -> Optional[NodeRecord]:
    """A schema-1 node ({x, y, ore|type, quality, kind, w, h, distance, direction, source, text, ts, id, server}) -> record.
    'mined' counters belong to the vein-mining layer and are not migrated (None)."""
    try:
        x, y = int(float(d["x"])), int(float(d["y"]))
    except (KeyError, TypeError, ValueError):
        return None
    if str(d.get("kind") or "") == "mined":
        return None
    shape = str(d.get("kind") or "tile")
    shape = shape if shape in SHAPES else "tile"
    source, layer = _legacy_source(str(d.get("source") or ""))
    try:
        obs = iso(float(d["ts"])) if d.get("ts") else iso(time.time())
    except (TypeError, ValueError):
        obs = iso(time.time())

    def num(k, default):
        try:
            return int(float(d[k])) if d.get(k) not in (None, "") else default
        except (TypeError, ValueError):
            return default
    q = str(d.get("quality") or d.get("ql") or "").strip()
    conf = confidence_for(shape, num("distance", 0), str(d.get("direction") or ""), bool(q)) if source == "prospect_log" else -1.0
    note = "migrated from schema 1" + ((" (%s)" % d.get("source")) if d.get("source") else "")
    return NodeRecord(x, y, source, layer, "", None, conf, obs, str(d.get("ore") or d.get("type") or "unknown"), q, shape,
                      num("w", 1), num("h", 1), num("distance", 0), str(d.get("direction") or ""), str(d.get("server") or ""),
                      note, str(d.get("text") or ""), str(d.get("id") or ""))


# ------------------------------------------------------------------------------------------------ merge
def _winner(items: List[Tuple[int, NodeRecord]], stale_days: float) -> NodeRecord:
    order = lambda it: (it[1].ts, it[0])                        # newest, then the one added last
    manual = [it for it in items if it[1].source == "manual_pin"]
    if manual:
        return max(manual, key=order)[1]
    by_src: Dict[str, Tuple[int, NodeRecord]] = {}
    for it in items:
        cur = by_src.get(it[1].source)
        if cur is None or order(it) > order(cur):
            by_src[it[1].source] = it
    cands = list(by_src.values())
    newest = max(c[1].ts for c in cands)
    fresh = [c for c in cands if newest - c[1].ts <= stale_days * 86400.0] or cands
    return max(fresh, key=lambda it: (it[1].confidence, it[1].ts, it[0]))[1]


def resolve(records: List[NodeRecord], stale_days: float = STALE_DAYS) -> None:
    """Recompute ``superseded`` / ``superseded_by`` on every record (in place).  A record with server '' (an import without a
    server column) competes with the records of every named server; it is superseded only when it loses in all of them."""
    groups: Dict[Tuple, List[Tuple[int, NodeRecord]]] = {}
    for i, r in enumerate(records):
        r.superseded, r.superseded_by = False, ""
        groups.setdefault((r.tile_kind, r.x, r.y, r.ore), []).append((i, r))
    for items in groups.values():
        if len(items) == 1:
            continue
        servers = sorted({r.server.lower() for _, r in items if r.server})
        contexts = [[it for it in items if not it[1].server or it[1].server.lower() == s] for s in servers] or [items]
        lost: Dict[str, List[str]] = {}
        seen = {}
        for ctx in contexts:
            if len(ctx) < 2:
                for _, r in ctx:
                    seen[r.id] = seen.get(r.id, 0) + 1
                continue
            w = _winner(ctx, stale_days)
            for _, r in ctx:
                seen[r.id] = seen.get(r.id, 0) + 1
                if r is not w:
                    lost.setdefault(r.id, []).append(w.id)
        for _, r in items:
            if r.id in lost and len(lost[r.id]) == seen.get(r.id, 0):
                r.superseded, r.superseded_by = True, lost[r.id][0]


def age_text(observed_at: str, now: Optional[float] = None) -> str:
    try:
        s = max(0.0, (now if now is not None else time.time()) - parse_iso(observed_at))
    except ValueError:
        return "unknown age"
    if s < 90:
        return "just now"
    if s < 5400:
        return "%d min old" % round(s / 60)
    if s < 2 * 86400:
        return "%d h old" % round(s / 3600)
    return "%d days old" % round(s / 86400)


@dataclass
class ImportResult:
    read: int = 0
    added: int = 0
    updated: int = 0
    rejected: List[str] = field(default_factory=list)       # reasons, e.g. "row 4: source 'hook' is reserved ..."
    migrated: bool = False
    skipped_mined: int = 0

    def summary(self) -> str:
        s = "%d read, %d new, %d updated" % (self.read, self.added, self.updated)
        if self.rejected:
            s += ", %d rejected (%s)" % (len(self.rejected), self.rejected[0])
        return s


class UnsupportedSchema(ValueError):
    pass


# ------------------------------------------------------------------------------------------------ the database
class NodeDB:
    """All node records.  ``path`` = the versioned JSON file (None / '' = memory only)."""

    def __init__(self, path: str = "", clock: Callable[[], float] = time.time):
        self.path, self.clock = path, clock
        self.records: List[NodeRecord] = []
        self.stamp = 0.0
        self.read_only = ""                        # reason when the file on disk is a newer schema (never overwritten)
        self.load()

    # ---- file
    @staticmethod
    def parse_json(text: str) -> Tuple[List[NodeRecord], ImportResult]:
        res = ImportResult()
        data = json.loads(text)
        legacy = not (isinstance(data, dict) and "schema_version" in data)
        if isinstance(data, dict):
            ver = data.get("schema_version", data.get("version", 1))
            rows = data.get("nodes", [])
        else:
            ver, rows = 1, data
        if not isinstance(rows, list):
            raise ValueError("no 'nodes' list")
        try:
            ver = int(ver)
        except (TypeError, ValueError):
            ver = 1
        if ver > SCHEMA_VERSION:
            raise UnsupportedSchema("file is schema_version %s; this app understands up to %d" % (ver, SCHEMA_VERSION))
        out = []
        for i, row in enumerate(rows):
            res.read += 1
            try:
                if legacy or ver < 2:
                    r = migrate_legacy_node(row) if isinstance(row, dict) else None
                    if r is None:
                        if isinstance(row, dict) and row.get("kind") == "mined":
                            res.skipped_mined += 1
                        else:
                            res.rejected.append("row %d: not a node" % (i + 1))
                        continue
                    res.migrated = True
                else:
                    r = record_from_dict(row)
            except RecordError as e:
                res.rejected.append("row %d: %s" % (i + 1, e)); continue
            out.append(r)
        return out, res

    @staticmethod
    def parse_csv(text: str) -> Tuple[List[NodeRecord], ImportResult]:
        res = ImportResult()
        reader = csv.DictReader(io.StringIO(text))
        rows = [{(k or "").strip().lower(): v for k, v in r.items()} for r in reader]
        out = []
        for i, row in enumerate(rows):
            res.read += 1
            ver = str(row.get("schema_version") or "").strip()
            try:
                if ver and int(float(ver)) > SCHEMA_VERSION:
                    raise UnsupportedSchema("row %d: schema_version %s" % (i + 1, ver))
                if ver and int(float(ver)) >= 2 and row.get("source"):
                    r = record_from_dict(row)
                else:                                          # a plain x,y,type,quality sheet (schema 1)
                    r = migrate_legacy_node(row)
                    if r is None:
                        raise RecordError("not a node")
                    res.migrated = True
            except UnsupportedSchema:
                raise
            except (RecordError, ValueError) as e:
                res.rejected.append("row %d: %s" % (i + 1, e)); continue
            out.append(r)
        return out, res

    def load(self):
        if not self.path:
            return
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                text = f.read()
        except OSError:
            return
        try:
            recs, res = self.parse_json(text)
        except UnsupportedSchema as e:
            self.read_only = str(e)
            return
        except ValueError:
            return
        self.records = recs
        resolve(self.records)
        self.stamp = self.clock()
        if res.migrated:                                       # schema 1 -> 2: keep the old file once, then rewrite
            try:
                bak = self.path + ".v1.bak"
                if not os.path.exists(bak):
                    with open(bak, "w", encoding="utf-8") as f:
                        f.write(text)
            except OSError:
                pass
            self.save()

    def to_json(self, include_superseded: bool = True) -> str:
        recs = [r for r in self.records if include_superseded or not r.superseded]
        return json.dumps({"format": FORMAT_NAME, "schema_version": SCHEMA_VERSION, "exported_at": iso(self.clock()),
                           "nodes": [r.to_dict() for r in recs]}, indent=1)

    def save(self) -> bool:
        if not self.path or self.read_only:
            return False
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(self.to_json())
        os.replace(tmp, self.path)
        return True

    def to_csv(self, include_superseded: bool = True) -> str:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
        w.writeheader()
        for r in self.records:
            if not include_superseded and r.superseded:
                continue
            d = r.to_dict()
            row = {"schema_version": SCHEMA_VERSION, "id": r.id, "x": r.x, "y": r.y, "tile_kind": r.tile_kind, "tile_id": r.tile_id,
                   "height": "" if r.height is None else r.height, "source": r.source, "confidence": r.confidence,
                   "observed_at": r.observed_at, "ore": r.ore, "quality": r.quality, "shape": r.shape, "w": r.w, "h": r.h,
                   "distance": r.distance, "direction": r.direction, "server": r.server, "note": r.note,
                   "superseded": "true" if r.superseded else "false", "superseded_by": r.superseded_by, "text": r.text}
            w.writerow(row)
        return buf.getvalue()

    def export_file(self, path: str, include_superseded: bool = True):
        text = self.to_csv(include_superseded) if path.lower().endswith(".csv") else self.to_json(include_superseded)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    # ---- editing
    def _changed(self, save: bool = True):
        resolve(self.records)
        self.stamp = self.clock()
        if save:
            self.save()

    def add(self, rec: NodeRecord, save: bool = True) -> NodeRecord:
        if rec.source in RESERVED_SOURCES:
            raise RecordError("source %r is reserved" % rec.source)
        for i, r in enumerate(self.records):
            if r.id == rec.id:
                self.records[i] = rec; break
        else:
            self.records.append(rec)
        self._changed(save)
        return rec

    def remove(self, rec_id: str, save: bool = True) -> bool:
        n = len(self.records)
        self.records = [r for r in self.records if r.id != rec_id]
        if len(self.records) != n:
            self._changed(save); return True
        return False

    def get(self, rec_id: str) -> Optional[NodeRecord]:
        return next((r for r in self.records if r.id == rec_id), None)

    def clear(self, source: str = ""):
        self.records = [r for r in self.records if source and r.source != source]
        self._changed()

    def import_records(self, recs: List[NodeRecord], res: Optional[ImportResult] = None, replace: bool = False) -> ImportResult:
        res = res or ImportResult(read=len(recs))
        if replace:
            self.records = []
        by_id = {r.id: i for i, r in enumerate(self.records)}
        for r in recs:
            if r.id in by_id:
                self.records[by_id[r.id]] = r; res.updated += 1
            else:
                by_id[r.id] = len(self.records); self.records.append(r); res.added += 1
        self._changed()
        return res

    def import_file(self, path: str, replace: bool = False) -> ImportResult:
        with open(path, "r", encoding="utf-8-sig") as f:
            text = f.read()
        recs, res = self.parse_csv(text) if path.lower().endswith(".csv") else self.parse_json(text)
        for r in recs:                                                 # an imported flag is recomputed, never trusted
            r.superseded, r.superseded_by = False, ""
        for r in recs:
            if r.note.startswith("migrated from schema 1"):
                r.note += " - file " + os.path.basename(path)
        return self.import_records(recs, res, replace)

    # ---- pins (manual_pin source)
    def sync_pins(self, pins) -> int:
        """Mirror the user's 'Ore vein' pins as manual_pin records (id 'pin-<pin id>'); removes mirrors of deleted pins.
        pins.json itself is never modified by this.  Returns the number of mirror records."""
        want = {}
        for p in pins:
            if p.category != "Ore vein":
                continue
            ore = guess_ore(p.label) or guess_ore(p.note) or "unknown"
            cave = bool(re.search(r"\bcave\b|\bmine\b|\btunnel\b", "%s %s" % (p.label, p.note), re.I))
            want["pin-" + p.id] = NodeRecord(p.x, p.y, "manual_pin", "cave" if cave else "surface", "", None, 1.0, iso(p.created),
                                             ore, "", "tile", server=p.server or "", note=(p.label + (" - " + p.note if p.note else "")).strip(),
                                             id="pin-" + p.id)
        changed = False
        keep = []
        for r in self.records:
            if r.id.startswith("pin-"):
                new = want.pop(r.id, None)
                if new is None:
                    changed = True; continue
                if (new.x, new.y, new.ore, new.tile_kind, new.server, new.note) != (r.x, r.y, r.ore, r.tile_kind, r.server, r.note):
                    changed = True; r = new
            keep.append(r)
        for r in want.values():
            keep.append(r); changed = True
        if changed:
            self.records = keep
            self._changed()
        return sum(1 for r in self.records if r.id.startswith("pin-"))

    # ---- queries
    def current(self) -> List[NodeRecord]:
        return [r for r in self.records if not r.superseded]

    def superseded_for(self, rec: NodeRecord) -> List[NodeRecord]:
        return [r for r in self.records if r.superseded_by == rec.id]


def guess_ore(text: str) -> str:
    from .nodes import ORE_COLORS
    t = (text or "").lower()
    for ore in sorted(ORE_COLORS, key=len, reverse=True):
        if ore not in ("rock", "unknown") and re.search(r"\b%s\b" % re.escape(ore), t):
            return ore
    return ""
