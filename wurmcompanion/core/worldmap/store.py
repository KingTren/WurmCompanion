"""Local cache of downloaded map data (map/ in the WurmCompanion data folder) and the user-pressed Refresh download."""
from __future__ import annotations

import json
import os
import time
import urllib.request
from typing import Callable, List, Optional, Tuple

from .coords import DEFAULT_SOURCES, ServerSpec, site_image_url, source_pages
from .sheet import MapData, extract_sheet_json, parse_sheet

USER_AGENT = "WurmCompanion map refresh (user-initiated)"


def map_dir(base: str = "") -> str:
    if not base:
        from .. import paths
        base = os.path.join(paths.user_data_dir(), "map")
    os.makedirs(base, exist_ok=True)
    return base


class MapCache:
    """Per server (<s> = slug): <s>-sheet.json (raw sheetData), <s>-site-terrain.png / <s>-site-topo.png (the map host's own
    images), <s>-heightmap.png + <s>-terrain.png / <s>-topo.png (fallback: wurmmaps heightmap rendered locally),
    custom-<s>.png (the user's own map image).  Shared: meta.json (per-server fetch info), view.json, sources.json
    (which hosts to use), pins.json, ore-log.json, imported-nodes.json."""

    def __init__(self, spec: ServerSpec, base: str = ""):
        self.spec = spec
        self.dir = map_dir(base)

    def path(self, what: str) -> str:
        s = self.spec.slug
        names = {"sheet": "%s-sheet.json" % s, "heightmap": "%s-heightmap.png" % s, "terrain": "%s-terrain.png" % s,
                 "topo": "%s-topo.png" % s, "site-terrain": "%s-site-terrain.png" % s, "site-topo": "%s-site-topo.png" % s,
                 "custom": "custom-%s.png" % s, "meta": "meta.json", "view": "view.json", "sources": "sources.json",
                 "pins": "pins.json", "ore": "ore-log.json", "nodes": "imported-nodes.json", "stamp": "stamp-queue.json", "deeds": "%s-deed-history.json" % s}
        return os.path.join(self.dir, names[what])

    # ---- json helpers
    def read_json(self, what: str, default=None):
        try:
            with open(self.path(what), "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def write_json(self, what: str, data):
        p = self.path(what)
        tmp = "%s.%d.tmp" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, p)

    def load_data(self) -> MapData:
        raw = self.read_json("sheet")
        return parse_sheet(raw) if raw else MapData()

    # ---- per-server meta (fetch times, which host answered)
    def meta(self) -> dict:
        m = self.read_json("meta", {}) or {}
        return dict(m.get(self.spec.slug) or {})

    def _save_meta(self, d: dict):
        m = self.read_json("meta", {}) or {}
        m = {k: v for k, v in m.items() if isinstance(v, dict)}          # (drops pre-0.3.0 flat keys - there were none)
        m[self.spec.slug] = d
        self.write_json("meta", m)

    # ---- configurable map hosts (sources.json; defaults = womaps.yaga.info, then cadence.yaga.host for Cadence)
    def sources(self) -> dict:
        st = self.read_json("sources", {}) or {}
        srcs = [x for x in (st.get("sources") or []) if isinstance(x, dict) and x.get("url")] or [dict(x) for x in DEFAULT_SOURCES]
        return {"prefer": str(st.get("prefer") or "auto"), "sources": srcs}

    def set_prefer(self, prefer: str):
        st = self.read_json("sources", {}) or {}
        st["prefer"] = prefer or "auto"
        st.setdefault("sources", [dict(x) for x in DEFAULT_SOURCES])
        self.write_json("sources", st)

    def pages(self) -> List[Tuple[str, str]]:
        st = self.sources()
        return source_pages(self.spec, st["sources"], st["prefer"])

    def site_image(self, kind: str) -> str:
        p = self.path("site-" + kind)
        return p if os.path.exists(p) else ""

    # ---- the Refresh button (network; only ever called on a user action)
    def refresh(self, fetch: Optional[Callable[[str], bytes]] = None, images: bool = True, heightmap: str = "fallback",
                log=lambda s: None) -> dict:
        """Download the community data (+ base images).  Hosts are tried in order (sources.json); the first one that has
        valid data wins.  Base images: the host's own terrain/topo PNGs; the wurmmaps heightmap is fetched only when
        those fail (heightmap='fallback'), always ('always') or never ('never')."""
        fetch = fetch or _http_get
        res = {"sheet": False, "images": False, "heightmap": False, "source": "", "errors": []}
        meta = self.meta()
        pages = self.pages()
        if not pages:
            res["errors"].append("no map host is configured for %s" % self.spec.name)
        for name, url in pages:
            try:
                log("Downloading %s map data from %s..." % (self.spec.name, name))
                html = fetch(url).decode("utf-8", "replace")
                raw = extract_sheet_json(html)
                if not raw:
                    raise ValueError("no window.sheetData found")
                md = parse_sheet(raw)
                if md.empty:
                    raise ValueError("the map data was empty")
                self.write_json("sheet", raw)
                meta.update(sheet_fetched=time.time(), source=name, source_url=url)
                res["sheet"] = True; res["source"] = name
                log("map data from %s: %s" % (name, md.counts()))
                break
            except Exception as e:
                res["errors"].append("map data (%s): %s" % (name, _why(e)))
        if images:
            order = sorted(pages, key=lambda p: p[0] != res["source"])        # the host that answered first
            got = 0
            for kind in ("terrain", "topo"):
                for name, url in order:
                    iu = site_image_url(url, self.spec, kind)
                    try:
                        log("Downloading the %s map image from %s (about 4 MB)..." % ("terrain" if kind == "terrain" else "topographic", name))
                        self._save_png(self.path("site-" + kind), fetch(iu))
                        meta["site_%s" % kind] = {"source": name, "url": iu, "fetched": time.time()}
                        got += 1
                        break
                    except Exception as e:
                        res["errors"].append("%s image (%s): %s" % (kind, name, _why(e)))
            res["images"] = got == 2
            if got == 2:                                                       # image errors from a failed first host don't matter
                res["errors"] = [e for e in res["errors"] if " image (" not in e]
        if heightmap == "always" or (heightmap == "fallback" and images and not res["images"]):
            try:
                log("Downloading the heightmap from wurmmaps.xyz...")
                self._save_png(self.path("heightmap"), fetch(self.spec.heightmap))
                for k in ("terrain", "topo"):                 # re-render from the new heightmap
                    try:
                        os.remove(self.path(k))
                    except OSError:
                        pass
                meta["heightmap_fetched"] = time.time()
                res["heightmap"] = True
            except Exception as e:
                res["errors"].append("heightmap: %s" % _why(e))
        self._save_meta(meta)
        return res

    @staticmethod
    def _save_png(p: str, data: bytes):
        if not data.startswith(b"\x89PNG"):
            raise ValueError("not a PNG")
        tmp = "%s.%d.tmp" % (p, os.getpid())
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)


def _why(e: Exception) -> str:
    import socket, ssl, urllib.error
    if isinstance(e, urllib.error.HTTPError):
        return "HTTP %s" % e.code
    if isinstance(e, urllib.error.URLError):
        r = e.reason
        return "secure connection failed (%s)" % r if isinstance(r, ssl.SSLError) else "could not connect (%s)" % r
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "timed out"
    return str(e) or e.__class__.__name__


def _http_get(url: str, timeout: float = 60.0) -> bytes:
    from .. import paths as _paths
    req = urllib.request.Request(url, headers={"User-Agent": _paths.user_agent("map refresh (user-initiated)")})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()
