# Wurm Companion

Wurm Companion is a **read-only helper for Wurm Online**. It never sends input to the game: it has no code that could
press a key, move the mouse or click. It reads your own Wurm log files, the deed plan files the game exports, and public
web pages (the official server stats and community map data) that you ask it to refresh.

## What it shows

- **Info**: the Wurm clock and season, players online, the harvest calendar, your bank / marks / rift balances, and a deed
  upkeep calculator.
- **Map**: the world map with deeds, an optional disbanded-deeds layer, your pins, ore nodes from your log, and "I'm here".
- **Deed**: your deed plan export (`deed.<Deed_Name>.YYYYMMDD.HHMM.MAP`) drawn top-down, with a summary and a comparison of
  two exports. A closed deed line prefills the upkeep calculator.
- **Tools**: Skills, Timers, Alerts, Session and Market, all counted from your own log files.

## First start

The setup dialog asks for your Wurm folder (the one that contains `players`) and your character. If the Wurm folder is
found on this computer it is filled in for you; you can change it later in the "Log source" row at the top of the window.
Settings and cached data are kept in `%APPDATA%\WurmCompanion\`.

### Getting your deed plan file

1. Go to your settlement token.
2. Open the Settlement tab.
3. Click Settlement Plan.
4. In the bottom right of that window, click Export.

Wurm saves it as `deed.<Deed_Name>.YYYYMMDD.HHMM.MAP` in your Wurm folder (for example `C:\Users\<you>\wurm\`).
Then open the Deed tab and press Rescan, or use Browse.

## Run from source

Windows, Python 3.11 or newer:

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt
    .venv\Scripts\python -m wurmcompanion

## Tests

    .venv\Scripts\pip install pytest
    .venv\Scripts\python -m pytest -q tests

## Build the exe

    build.bat        -> dist\WurmCompanion.exe   (one file)

The build is a single PyInstaller one-file exe with `optimize=2`, so the Python code ships only as compiled bytecode and
module docstrings are stripped. `WurmCompanion.exe --selftest report.txt` opens every tab and checks that none of the
forbidden input / screen-reading packages are loaded or bundled.

## Layout

    wurmcompanion/            the application (window, settings, first-run setup, self-test)
    wurmcompanion/core/       log parsing, info, map, deed and tools modules
    wurmcompanion/core/gui/   the tabs
    wurmcompanion/guard.py    the list of packages that must never be loaded or bundled (input / screen reading)
    tests/                    the test suite
    docs/                     THIRD_PARTY credits and the feature audit

## License

Copyright (c) 2026 TheArchitect. All rights reserved. The source is viewable, but copying, modifying or redistributing it needs written permission. See `LICENSE`.
