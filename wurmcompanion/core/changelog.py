"""What's new: finds and reads the bundled CHANGELOG.md and decides when the What's new page opens on its own.

Read-only: it only reads the changelog file that ships with the app and never touches the network."""
from __future__ import annotations

import os
import re
import sys
from typing import List, Optional, Tuple

from .. import __version__

FILE_NAME = "CHANGELOG.md"


def candidate_paths() -> List[str]:
    """Where CHANGELOG.md can be: the bundle root when frozen (one-file exe temp folder, or the Mac app's resources),
    then the project folder when running from source."""
    out: List[str] = []
    if getattr(sys, "frozen", False):
        mei = getattr(sys, "_MEIPASS", "")
        if mei:
            out.append(os.path.join(mei, FILE_NAME))
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        out.append(os.path.join(exe_dir, FILE_NAME))
        out.append(os.path.join(exe_dir, "..", "Resources", FILE_NAME))       # macOS .app bundle
        out.append(os.path.join(exe_dir, "..", "Frameworks", FILE_NAME))
    here = os.path.dirname(os.path.abspath(__file__))                          # wurmcompanion/core
    out.append(os.path.join(here, "..", "..", FILE_NAME))                      # project root (source)
    out.append(os.path.join(here, "..", FILE_NAME))
    return [os.path.normpath(p) for p in out]


def find_changelog() -> str:
    for p in candidate_paths():
        if os.path.isfile(p):
            return p
    return ""


def load_changelog() -> str:
    """The changelog text, or "" when it cannot be found or read."""
    p = find_changelog()
    if not p:
        return ""
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeError):
        return ""


def _version_key(v: str) -> Optional[Tuple[int, ...]]:
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", v or "")
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def split_versions(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    """(preamble, [(version, section markdown incl. its heading), ...]) in file order."""
    lines = (text or "").splitlines()
    pre: List[str] = []
    sections: List[Tuple[str, List[str]]] = []
    for line in lines:
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m and not line.startswith("###"):
            sections.append((m.group(1).strip(), [line]))
        elif sections:
            sections[-1][1].append(line)
        else:
            pre.append(line)
    return "\n".join(pre).strip(), [(v, "\n".join(body).strip()) for v, body in sections]


def ordered_markdown(text: str) -> str:
    """The changelog with the newest version first (sorted by version number; unparsable headings keep their place last)."""
    pre, sections = split_versions(text)
    keyed = [(i, _version_key(v), s) for i, (v, s) in enumerate(sections)]
    good = [k for k in keyed if k[1] is not None]
    bad = [k for k in keyed if k[1] is None]
    good.sort(key=lambda k: (k[1], -k[0]), reverse=True)
    parts = [pre] if pre else []
    parts += [s for _, _, s in good] + [s for _, _, s in bad]
    return "\n\n".join(parts).strip() + ("\n" if parts else "")


def versions(text: str) -> List[str]:
    return [v for v, _ in split_versions(text)[1]]


# ------------------------------------------------------------------ when to open it on its own
def startup_action(settings_existed: bool, seen_version: str, auto_show: bool, current: str = "") -> str:
    """What the start-up does about What's new:
    'show'   - the version changed since the page was last seen: open it once
    'record' - remember the current version without opening anything (fresh install, or automatic showing switched off)
    'none'   - already seen for this version."""
    current = current or __version__
    if not settings_existed and not seen_version:
        return "record"                      # brand-new install: nothing to compare with, and setup comes first
    if (seen_version or "") == current:
        return "none"
    return "show" if auto_show else "record"
