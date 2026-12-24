"""Locate the Wurm Online data folder, characters and display facts (read-only)."""
from __future__ import annotations

import glob
import os
import re
import sys
from typing import List


def mac_wurm_dirs(home: str, volumes: str = "/Volumes") -> List[str]:
    """Where the Wurm Online client keeps its per-user 'wurm' folder (the one with 'players/<name>/logs') on macOS.

    - Official launcher: ~/wurm ("by default, on Mac, that's Home/wurm", Wurm Online forum, Technical Issues, "Crashing on Mac upon start").
    - Steam: ~/Library/Application Support/Steam/steamapps/common/Wurm Online/gamedata (the client log names
      ".../Steam/steamapps/common/Wurm Online/gamedata/players/<name>/logs/_Event.<yyyy-mm>.txt", forum, Mac Issues, "Client freezes and crashes").
    A Steam library on another drive lives under /Volumes/<drive>/SteamLibrary/steamapps/common/Wurm Online/gamedata.
    Only the folders that really exist (and contain 'players') are used by candidate_wurm_dirs()."""
    steam_game = os.path.join(home, "Library", "Application Support", "Steam", "steamapps", "common", "Wurm Online")
    out = [os.path.join(home, "wurm"), os.path.join(steam_game, "gamedata"), steam_game]
    try:
        for vol in sorted(glob.glob(os.path.join(volumes, "*"))):
            for lib in ("SteamLibrary", "Steam", os.path.join("Library", "Application Support", "Steam")):
                game = os.path.join(vol, lib, "steamapps", "common", "Wurm Online")
                out += [os.path.join(game, "gamedata"), game]
    except OSError:
        pass
    return out


def linux_wurm_dirs(home: str) -> List[str]:
    """Where a Wurm Online client on Linux keeps its 'wurm' folder (the one with 'players/<name>/logs').

    - Official launcher on Linux: ~/wurm (also checked: ~/.wurm).
    - Steam (native or Proton): <library>/steamapps/common/Wurm Online, with the user data in its 'gamedata' folder.
      Libraries: ~/.local/share/Steam, ~/.steam/steam, ~/.steam/root, the Flatpak Steam
      (~/.var/app/com.valvesoftware.Steam/.local/share/Steam) and every extra library listed in
      steamapps/libraryfolders.vdf.
    - Under Proton the Windows client writes to its prefix:
      <library>/steamapps/compatdata/1179680/pfx/drive_c/users/steamuser/wurm (1179680 is the Steam id of Wurm Online).
    Only the folders that really exist (and contain 'players') are used by candidate_wurm_dirs()."""
    out = [os.path.join(home, "wurm"), os.path.join(home, ".wurm")]
    libs = [os.path.join(home, ".local", "share", "Steam"), os.path.join(home, ".steam", "steam"),
            os.path.join(home, ".steam", "root"),
            os.path.join(home, ".var", "app", "com.valvesoftware.Steam", ".local", "share", "Steam")]
    for lib in list(libs):
        vdf = os.path.join(lib, "steamapps", "libraryfolders.vdf")
        try:
            with open(vdf, encoding="utf-8", errors="replace") as f:
                for m in re.finditer(r'"path"\s+"([^"]+)"', f.read()):
                    libs.append(m.group(1))
        except OSError:
            pass
    for lib in libs:
        game = os.path.join(lib, "steamapps", "common", "Wurm Online")
        out += [os.path.join(game, "gamedata"), game]
        pfx = os.path.join(lib, "steamapps", "compatdata", "1179680", "pfx", "drive_c", "users", "steamuser")
        out += [os.path.join(pfx, "wurm"), os.path.join(pfx, "AppData", "Roaming", "wurm")]
    return out


def candidate_wurm_dirs() -> List[str]:
    home = os.path.expanduser("~")
    cands = []
    if sys.platform == "darwin":
        cands += mac_wurm_dirs(home)
    elif sys.platform.startswith("linux"):
        cands += linux_wurm_dirs(home)
    cands += [os.path.join(home, "wurm"), os.path.join(home, "Wurm"),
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
