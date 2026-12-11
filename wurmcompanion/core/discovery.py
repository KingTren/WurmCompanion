"""Locate the Wurm Online data folder, characters and display facts (read-only)."""
from __future__ import annotations

import os
import re
from typing import List


def candidate_wurm_dirs() -> List[str]:
    home = os.path.expanduser("~")
    cands = [os.path.join(home, "wurm"), os.path.join(home, "Wurm"),
             os.path.join(home, "Documents", "wurm")]
    for env in ("LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Wurm Online"))
            cands.append(os.path.join(base, "wurm"))
    # Steam libraries
    for drive in "CDEFG":
        for sub in (r"Program Files (x86)\Steam", r"Steam", r"SteamLibrary"):
            cands.append(r"%s:\%s\steamapps\common\Wurm Online" % (drive, sub))
    out, seen = [], set()
    for c in cands:
        if c.lower() in seen:
            continue
        seen.add(c.lower())
        if os.path.isdir(os.path.join(c, "players")):
            out.append(c)
    return out


def list_characters(wurm_dir: str) -> List[str]:
    p = os.path.join(wurm_dir, "players")
    if not os.path.isdir(p):
        return []
    names = [n for n in sorted(os.listdir(p))
             if os.path.isdir(os.path.join(p, n, "logs"))]
    # most recently active character first
    def mtime(n):
        d = os.path.join(p, n, "logs")
        try:
            return max((os.path.getmtime(os.path.join(d, f)) for f in os.listdir(d)), default=0)
        except OSError:
            return 0
    return sorted(names, key=mtime, reverse=True)


def window_layout_files(wurm_dir: str, character: str) -> List[str]:
    d = os.path.join(wurm_dir, "players", character)
    if not os.path.isdir(d):
        return []
    return sorted(f for f in os.listdir(d) if re.match(r"windows_\d+x\d+\.txt$", f))


def find_launcher() -> str:
    local = os.environ.get("LOCALAPPDATA", "")
    p = os.path.join(local, "Programs", "Wurm Online", "WurmLauncher64.exe")
    return p if os.path.exists(p) else ""
