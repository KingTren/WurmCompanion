"""The user's own map pins (map/pins.json in the WurmCompanion data folder) with JSON / CSV import and export."""
from __future__ import annotations

import csv
import io
import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import List, Optional

CATEGORIES = ["Ore vein", "Cave entrance", "Unique/dragon sighting", "Treasure", "Deed", "Note"]
CATEGORY_COLORS = {"Ore vein": "#c0562b", "Cave entrance": "#8d6e63", "Unique/dragon sighting": "#e53935",
                   "Treasure": "#ffd54f", "Deed": "#ffeb3b", "Note": "#4fc3f7"}
SCHEMA_VERSION = 2                 # 0.4.1: files carry a schema_version (2 = same pin fields as before + the version key)
CSV_FIELDS = ["x", "y", "category", "label", "color", "note", "created", "id", "server"]


@dataclass
class Pin:
    x: int
    y: int
    category: str = "Note"
    label: str = ""
    color: str = ""
    note: str = ""
    created: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    server: str = ""               # '' = the default server (Cadence)

    def on(self, server: str) -> bool:
        return (self.server or "Cadence").lower() == (server or "Cadence").lower()

    def __post_init__(self):
        self.x, self.y = int(self.x), int(self.y)
        if self.category not in CATEGORIES:
            self.category = "Note"
        if not self.color:
            self.color = CATEGORY_COLORS[self.category]


def _pin_from(d: dict) -> Optional[Pin]:
    try:
        return Pin(x=int(float(d["x"])), y=int(float(d["y"])), category=str(d.get("category") or "Note"),
                   label=str(d.get("label") or ""), color=str(d.get("color") or ""), note=str(d.get("note") or ""),
                   created=float(d.get("created") or time.time()), id=str(d.get("id") or uuid.uuid4().hex[:12]), server=str(d.get("server") or ""))
    except (KeyError, ValueError, TypeError):
        return None


class PinStore:
    def __init__(self, path: str):
        self.path = path
        self.pins: List[Pin] = []
        self.load()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = []
        items = data.get("pins", []) if isinstance(data, dict) else data
        self.pins = [p for p in (_pin_from(d) for d in items if isinstance(d, dict)) if p]
        self.newer_schema = isinstance(data, dict) and int(data.get("schema_version", 1) or 1) > SCHEMA_VERSION
        # 0.4.1 migration: a version-1 file (no schema_version) is kept once as pins.json.v1.bak and rewritten as schema 2
        if (isinstance(data, dict) and "schema_version" not in data and bool(items)) or (isinstance(data, list) and bool(data)):
            try:
                bak = self.path + ".v1.bak"
                if not os.path.exists(bak) and os.path.exists(self.path):
                    import shutil
                    shutil.copy2(self.path, bak)
                self.save()
            except OSError:
                pass

    def save(self):
        if getattr(self, "newer_schema", False):
            return                                    # written by a newer app: never overwrite it
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "schema_version": SCHEMA_VERSION, "pins": [asdict(p) for p in self.pins]}, f, indent=1)
        os.replace(tmp, self.path)

    def add(self, pin: Pin) -> Pin:
        self.pins.append(pin); self.save(); return pin

    def remove(self, pin_id: str) -> bool:
        n = len(self.pins)
        self.pins = [p for p in self.pins if p.id != pin_id]
        if len(self.pins) != n:
            self.save(); return True
        return False

    def update(self, pin: Pin):
        for i, p in enumerate(self.pins):
            if p.id == pin.id:
                self.pins[i] = pin
        self.save()

    def get(self, pin_id: str) -> Optional[Pin]:
        return next((p for p in self.pins if p.id == pin_id), None)

    # ---- import / export
    def export_json(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "schema_version": SCHEMA_VERSION, "pins": [asdict(p) for p in self.pins]}, f, indent=1)

    def export_csv(self, path: str):
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            w.writeheader()
            for p in self.pins:
                w.writerow({k: getattr(p, k) for k in CSV_FIELDS})

    def import_file(self, path: str) -> int:
        """Merge pins from a .json or .csv file.  Pins whose id already exists are replaced.  Returns how many were read."""
        with open(path, "r", encoding="utf-8-sig") as f:
            text = f.read()
        if path.lower().endswith(".csv"):
            rows = list(csv.DictReader(io.StringIO(text)))
        else:
            data = json.loads(text)
            rows = data.get("pins", []) if isinstance(data, dict) else data
        new = [p for p in (_pin_from(r) for r in rows if isinstance(r, dict)) if p]
        ids = {p.id for p in new}
        self.pins = [p for p in self.pins if p.id not in ids] + new
        self.save()
        return len(new)
