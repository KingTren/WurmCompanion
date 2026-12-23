"""Wurm Companion - a read-only helper for Wurm Online.

Passive tools only: the Wurm clock / seasons / population, the map with deeds, the deed plan viewer, the upkeep calculator, balances, and log-based skill / timer / alert / session / market tools.  It reads the game's own log files and
public web pages and NEVER sends a key press, a mouse movement or a click (it has no code that could: see tests/test_510_companion.py).
"""
__version__ = "2.7.0"
APP_NAME = "WurmCompanion"          # folder / exe / settings name
TITLE = "Wurm Companion"            # shown to people
