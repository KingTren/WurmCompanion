"""Open a web link in the user's browser.

On Linux a PyInstaller build puts its own bundled libraries (the _internal folder) first on LD_LIBRARY_PATH.  Programs the
app starts, such as xdg-open, gio and the browser itself, then load those bundled libraries instead of the system's and can
fail without any message, so the link never opens.  On Linux the link is therefore opened by a helper program started with
the library path (and Qt plugin paths) the app was started with, restored from PyInstaller's saved *_ORIG copies.
Windows and macOS keep using Qt's QDesktopServices.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Dict, List, Optional

# Variables PyInstaller changes for the bundled app and saves the original value of as <name>_ORIG.
_PYI_VARS = ("LD_LIBRARY_PATH", "LIBPATH", "DYLD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
             "QML2_IMPORT_PATH", "QML_IMPORT_PATH")


def clean_environment(environ: Optional[Dict[str, str]] = None, bundle_dir: str = "") -> Dict[str, str]:
    """A copy of the environment as it was before PyInstaller changed it (for starting outside programs)."""
    env = dict(os.environ if environ is None else environ)
    for var in _PYI_VARS:
        orig = env.pop(var + "_ORIG", None)
        if orig is not None:
            if orig:
                env[var] = orig
            else:
                env.pop(var, None)
        elif bundle_dir and env.get(var):
            # No saved copy: drop the entries that point into the app's own bundle folder.
            keep = [p for p in env[var].split(os.pathsep) if p and not _inside(p, bundle_dir)]
            if keep:
                env[var] = os.pathsep.join(keep)
            else:
                env.pop(var, None)
    for var in [k for k in env if k.startswith("_PYI_")]:
        env.pop(var, None)
    return env


def _inside(path: str, folder: str) -> bool:
    try:
        path = os.path.realpath(path)
        folder = os.path.realpath(folder)
        return os.path.commonpath([path, folder]) == folder
    except (OSError, ValueError):
        return False


def linux_open_commands(url: str) -> List[List[str]]:
    cmds = []
    for exe, args in (("xdg-open", []), ("gio", ["open"]), ("sensible-browser", []), ("x-www-browser", [])):
        path = shutil.which(exe)
        if path:
            cmds.append([path] + args + [url])
    return cmds


def _open_linux(url: str) -> bool:
    bundle = getattr(sys, "_MEIPASS", "") if getattr(sys, "frozen", False) else ""
    env = clean_environment(bundle_dir=bundle)
    for cmd in linux_open_commands(url):
        try:
            p = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        except OSError:
            continue
        try:
            rc = p.wait(timeout=8.0)
        except subprocess.TimeoutExpired:
            return True                     # still running (some browsers stay attached): assume it opened
        if rc == 0:
            return True
    return False


def open_url(url: str) -> bool:
    """Open url in the default browser.  True when the opener was started."""
    if not url:
        return False
    if sys.platform.startswith("linux") and _open_linux(url):
        return True
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    return bool(QDesktopServices.openUrl(QUrl(url)))
