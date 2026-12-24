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


def is_mac() -> bool:
    return sys.platform == "darwin"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def uses_slash() -> bool:
    """macOS and Linux write paths with '/'; Windows with '\\'."""
    return is_mac() or is_linux()


def user_data_base() -> str:
    """Folder that holds the app's own data folder: %APPDATA% on Windows, ~/Library/Application Support on macOS,
    $XDG_CONFIG_HOME (or ~/.config) on Linux."""
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    if is_linux():
        xdg = os.environ.get("XDG_CONFIG_HOME", "")
        return xdg if xdg and os.path.isabs(xdg) else os.path.join(os.path.expanduser("~"), ".config")
    return os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")


def data_dir_text() -> str:
    """The app's data folder as written in messages, right for this operating system."""
    if sys.platform == "darwin":
        return "~/Library/Application Support/%s" % APP_NAME
    if is_linux():
        return "~/.config/%s" % APP_NAME
    return "%%APPDATA%%\\%s" % APP_NAME


def wurm_folder_example() -> str:
    """An example of where the Wurm folder (the one that contains 'players') usually is."""
    return "~/wurm" if uses_slash() else "C:\\Users\\<you>\\wurm"


def os_name() -> str:
    if sys.platform == "darwin":
        return "macOS"
    return "Linux" if is_linux() else "Windows"


def notification_name() -> str:
    return "system" if uses_slash() else "Windows"


def user_data_dir() -> str:
    d = os.path.join(user_data_base(), APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def settings_path() -> str:
    return os.path.join(user_data_dir(), "settings.json")
