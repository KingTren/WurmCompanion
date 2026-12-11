"""Filesystem locations (works from source and from a PyInstaller bundle)."""
import os
import sys

from .. import APP_NAME, __version__


def resource_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def app_name() -> str:
    return APP_NAME


def app_dir_name() -> str:
    return APP_NAME


def user_agent(suffix: str = "") -> str:
    """HTTP User-Agent text: 'WurmCompanion/<version> <suffix>' (read-only downloads the user asked for)."""
    return ("%s/%s %s" % (APP_NAME, __version__, suffix)).strip()


def user_data_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def settings_path() -> str:
    return os.path.join(user_data_dir(), "settings.json")
