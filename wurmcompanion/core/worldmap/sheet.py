"""Community map data published by cadence.yaga.host (Substr & Yaga) as ``window.sheetData`` in the page source.

Downloaded only when the user presses Refresh, cached under map/ in the WurmCompanion data folder and never bundled with the app.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

ATTRIBUTION = "Map data: Substr & Yaga (womaps.yaga.info / cadence.yaga.host)"


def attribution(host: str = "") -> str:
    """Credit line shown on the map: 'Map data: Substr & Yaga (<host the data came from>)'."""
    return "Map data: Substr & Yaga (%s)" % host if host else ATTRIBUTION
_SHEET_RE = re.compile(r"window\.sheetData\s*=\s*(\{.*?\})\s*;?\s*</script>", re.S)


@dataclass
class Deed:
    name: str
    x: int
    y: int
    tags: str = ""

    @property
    def hidden(self): return "HID" in self.tags
    @property
    def market(self): return "MAR" in self.tags
    @property
    def starter(self): return "STA" in self.tags


@dataclass
class Highway:
    name: str
    points: List[Tuple[int, int]]


@dataclass
class Segment:                 # bridges and tunnels / canals
    name: str
    x1: int
    y1: int
    x2: int
    y2: int
    canal: bool = False
    tunnel: bool = False
    all_boats: bool = False


@dataclass
class Place:                   # resources (Clay, Tar, BodyOfWater, PlacesOfInterest) and specials (GuardTowerFreedom, MissionStructure)
    name: str
    x: int
    y: int
    type: str = ""
    extra: str = ""            # resources: label angle; specials: label position tags

    @property
    def kind(self) -> str:
        t = self.type.strip().lower()
        return {"bodyofwater": "water", "placesofinterest": "poi", "guardtowerfreedom": "tower", "missionstructure": "mission",
                "lodestone": "lodestone", "clay": "clay", "tar": "tar"}.get(t, t or "other")


@dataclass
class MapData:
    deeds: List[Deed] = field(default_factory=list)
    highways: List[Highway] = field(default_factory=list)
    bridges: List[Segment] = field(default_factory=list)
    tunnels: List[Segment] = field(default_factory=list)
    resources: List[Place] = field(default_factory=list)
    specials: List[Place] = field(default_factory=list)
    latest_update: str = ""
    skipped_rows: int = 0

    def counts(self) -> Dict[str, int]:
        return {"deeds": len(self.deeds), "highways": len(self.highways), "bridges": len(self.bridges),
                "tunnels": len(self.tunnels), "resources": len(self.resources), "specials": len(self.specials)}

    @property
    def empty(self) -> bool:
        return not any(self.counts().values())


def extract_sheet_json(html: str) -> Optional[dict]:
    m = _SHEET_RE.search(html or "")
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def _i(v) -> int:
    return int(round(float(str(v).strip())))


def _cell(row, i, default=""):
    return row[i] if len(row) > i and row[i] is not None else default


def parse_sheet(raw: dict) -> MapData:
    """Convert the Google-Sheets style ``{"valueRanges": [{"range": "Deeds!A2:E816", "values": [...]}, ...]}`` structure."""
    md = MapData()
    for vr in (raw or {}).get("valueRanges", []):
        name = str(vr.get("range", "")).split("!")[0].strip().lower()
        for row in vr.get("values", []) or []:
            try:
                if name == "deeds":
                    md.deeds.append(Deed(str(_cell(row, 0)).strip(), _i(row[1]), _i(row[2]),
                                         (" ".join(str(c) for c in row[3:])).strip().upper()))
                elif name == "highways":
                    pts = json.loads(row[1])
                    md.highways.append(Highway(str(_cell(row, 0)).strip(), [(_i(p[0]), _i(p[1])) for p in pts]))
                elif name == "bridges":
                    md.bridges.append(Segment(str(_cell(row, 0)).strip(), _i(row[1]), _i(row[2]), _i(row[3]), _i(row[4])))
                elif name == "tunnels":
                    t = lambda i: str(_cell(row, i)).strip().upper() == "TRUE"
                    md.tunnels.append(Segment(str(_cell(row, 0)).strip(), _i(row[1]), _i(row[2]), _i(row[3]), _i(row[4]),
                                              canal=t(5), tunnel=t(6), all_boats=t(7)))
                elif name == "resources":
                    md.resources.append(Place(str(_cell(row, 0)).strip(), _i(row[1]), _i(row[2]), str(_cell(row, 3)).strip(),
                                              str(_cell(row, 4)).strip()))
                elif name == "special":
                    md.specials.append(Place(str(_cell(row, 0)).strip(), _i(row[1]), _i(row[2]), str(_cell(row, 3)).strip(),
                                             str(_cell(row, 4)).strip().upper()))
                elif name == "system":
                    if row and not md.latest_update:
                        md.latest_update = str(row[0]).strip()
            except (ValueError, IndexError, TypeError):
                md.skipped_rows += 1
    md.specials.sort(key=lambda p: p.name.lower())
    md.deeds.sort(key=lambda d: d.name.lower())
    return md


def parse_html(html: str) -> MapData:
    raw = extract_sheet_json(html)
    return parse_sheet(raw) if raw else MapData()
