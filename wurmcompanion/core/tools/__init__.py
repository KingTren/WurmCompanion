"""Stage A tools (0.4.0): skill tracker, timers + alarms, log alerts, session stats, market log.

All of them only read the user's own log events
and the user's own entries.  Nothing here sends input to the game.  Data lives in %APPDATA%\\WurmCompanion\\tools\\.
"""
from .hub import ToolsHub  # noqa: F401
