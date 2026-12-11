"""Parse official server stats (XML preferred, HTML fallback) and the WurmNode JSON fallback.

Official (primary): https://cadence.game.wurmonline.com/battles/stats.xml  (same data as stats.html)
  Also available on jenn001 / harmony / xanadu / ...  Includes Jackal, Guidance, Haven, Epic cluster and a total.

WurmNode (fallback only): https://www.wurmnode.com/api/v1/serverstatus
  Clean JSON, but omits Jackal, Haven, Guidance and the Epic-cluster total (observed 2026-12-04).
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# Display groups.  Official stats list "Epic cluster" as one row; Defiance is Northern Freedom (PvP).
GROUPS = [
    ("Northern Freedom", ["Cadence", "Harmony", "Melody", "Defiance"]),
    ("Southern Freedom", ["Independence", "Deliverance", "Exodus", "Celebration", "Pristine", "Release", "Xanadu"]),
    ("PvP", ["Chaos", "Defiance"]),
    ("Epic", ["Epic cluster", "Affliction", "Desertion", "Elevation", "Serenity"]),
    ("Other", ["Jackal", "Guidance", "Haven", "Golden Valley", "Oracle"]),
]
# Defiance is shown in both Northern Freedom and PvP; it is still counted once in the total.


@dataclass
class ServerPop:
    name: str
    players: int
    cap: int = 0
    status: str = ""


@dataclass
class Population:
    servers: List[ServerPop] = field(default_factory=list)
    total: int = 0
    cap: int = 0
    wurm_time: str = ""
    weather: str = ""
    source: str = ""          # 'official' | 'wurmnode'
    fetched_at: float = 0.0
    host: str = ""

    def row(self, name: str) -> Optional[ServerPop]:
        n = name.lower()
        for s in self.servers:
            if s.name.lower() == n:
                return s
        return None

    def grouped(self) -> List[Tuple[str, List[ServerPop]]]:
        seen = set()
        out = []
        by = {s.name.lower(): s for s in self.servers}
        for title, names in GROUPS:
            rows = [by[n.lower()] for n in names if n.lower() in by]
            if rows:
                out.append((title, rows))
                seen.update(s.name.lower() for s in rows)
        leftover = [s for s in self.servers if s.name.lower() not in seen]
        if leftover:
            out.append(("Other", leftover))
        return out

    def to_dict(self) -> dict:
        return {"servers": [s.__dict__ for s in self.servers], "total": self.total, "cap": self.cap,
                "wurm_time": self.wurm_time, "weather": self.weather, "source": self.source,
                "fetched_at": self.fetched_at, "host": self.host}

    @staticmethod
    def from_dict(d) -> "Population":
        servers = [ServerPop(**{k: s[k] for k in ("name", "players", "cap", "status") if k in s})
                   for s in (d.get("servers") or []) if isinstance(s, dict) and "name" in s]
        p = Population(servers=servers, total=int(d.get("total") or 0), cap=int(d.get("cap") or 0),
                       wurm_time=str(d.get("wurm_time") or ""), weather=str(d.get("weather") or ""),
                       source=str(d.get("source") or ""), fetched_at=float(d.get("fetched_at") or 0),
                       host=str(d.get("host") or ""))
        if not p.total:
            p.total = sum(s.players for s in p.servers)
        return p


def _finalise(p: Population) -> Population:
    if not p.total:
        p.total = sum(s.players for s in p.servers)
    if not p.cap:
        p.cap = sum(s.cap for s in p.servers)
    return p


def parse_official_xml(text: str) -> Population:
    root = ET.fromstring(text)
    p = Population(source="official")
    p.wurm_time = (root.findtext("wurmtime") or "").strip()
    p.weather = (root.findtext("weather") or "").strip()
    for el in root.findall("./servers/server"):
        p.servers.append(ServerPop(name=el.get("name") or "",
                                   players=int(el.get("players") or 0),
                                   cap=int(el.get("maxplayers") or 0),
                                   status=(root.findtext("status") or "").strip()))
    tot = root.find("total")
    if tot is not None:
        p.total = int(tot.get("players") or tot.text or 0)
        p.cap = int(tot.get("maxplayers") or 0)
    return _finalise(p)


_HTML_ROW = re.compile(
    r'<TD class="statsDataTDName">(.*?)</TD>\s*<TD class="statsDataTDValue">(.*?)</TD>', re.I | re.S)


def parse_official_html(text: str) -> Population:
    rows = {re.sub("<[^>]+>", "", a).strip(): re.sub("<[^>]+>", "", b).strip() for a, b in _HTML_ROW.findall(text)}
    p = Population(source="official", wurm_time=rows.get("Wurm Time", ""), weather=rows.get("Weather", ""))
    for k, v in rows.items():
        m = re.match(r"(.+?) players$", k)
        if not m:
            continue
        mm = re.match(r"(\d+)\s*(?:/\s*(\d+))?", v)
        if not mm:
            continue
        players, cap = int(mm.group(1)), int(mm.group(2) or 0)
        name = m.group(1)
        if name.lower() == "total":
            p.total, p.cap = players, cap
        else:
            p.servers.append(ServerPop(name=name, players=players, cap=cap, status=rows.get("Status", "")))
    return _finalise(p)


def parse_wurmnode_json(text: str) -> Population:
    raw = json.loads(text)
    p = Population(source="wurmnode", weather=str(raw.get("weather") or ""))
    servers = raw.get("servers") or {}
    for key, info in servers.items():
        if not isinstance(info, dict):
            continue
        name = key.replace("-", " ").title()
        if name.lower() == "golden valley":
            name = "Golden Valley"
        p.servers.append(ServerPop(name=name, players=int(info.get("players") or 0),
                                   status=str(info.get("status") or "")))
    return _finalise(p)
