# Wurm Companion

Wurm Companion is a **read-only helper for Wurm Online**. It never sends input to the game: it has no code that could
press a key, move the mouse or click. It reads your own Wurm log files, the deed plan files the game exports, and public
web pages (the official server stats and community map data) that you ask it to refresh.

## Download

Get the newest version from the [latest release](https://github.com/KingTren/WurmCompanion/releases/latest): download
`WurmCompanion.exe` and run it. That link always points to the newest release.

### macOS (beta)

A Mac version is being tested. It is an **unsigned beta**: Apple Silicon Macs only (M1 or newer), and it is not signed or
notarized by Apple, so macOS will warn the first time you open it. The zip is called `WurmCompanion-mac.zip`; it is built
by GitHub Actions from this source, and has the same SHA-256 checksum and build attestation as the Windows exe.

1. Unzip `WurmCompanion-mac.zip` and drag `WurmCompanion.app` into your Applications folder (or anywhere you like).
2. Right-click (or Control-click) `WurmCompanion.app` and choose **Open**, then **Open** again in the warning. On recent macOS
   versions that button may be missing the first time: open **System Settings > Privacy & Security**, scroll down to the
   message about WurmCompanion and click **Open Anyway**. You only have to do this once.
3. If the app does not find your Wurm folder by itself, open **Settings > Log source**, press **Browse...** and choose the
   folder that contains `players`. With the official launcher that is `~/wurm`; with Steam it is
   `~/Library/Application Support/Steam/steamapps/common/Wurm Online/gamedata`. In the folder dialog, press
   Command-Shift-G to type a path that Finder hides.

The Mac version keeps its settings and cached data in `~/Library/Application Support/WurmCompanion/`. Please report
anything odd as a GitHub issue.

## Is it safe?

- **It only reads files.** Wurm Companion reads Wurm's own log files and the deed plan text files the game exports. It also
  keeps its own settings and cached data in `%APPDATA%\WurmCompanion\` on Windows or
  `~/Library/Application Support/WurmCompanion/` on a Mac.
- **It never touches the game.** It never sends a key press, mouse move or click to Wurm, never reads the screen, and never
  reads the game's memory. It installs nothing: the exe is a single file, and you can delete it to remove the program.
- **Network access is limited to public Wurm information.** It contacts only these public addresses, and sends nothing
  about you except the usual request details (such as the program name in the User-Agent):
  - Official server stats, for the Info tab: `https://cadence.game.wurmonline.com/battles/stats.xml`,
    `https://jenn001.game.wurmonline.com/battles/stats.xml` and `https://harmony.game.wurmonline.com/battles/stats.xml`
    (with the matching `stats.html` pages as a fallback), and `https://www.wurmnode.com/api/v1/serverstatus` if those fail.
  - Official server message feeds, for Area events: `https://<server>.game.wurmonline.com/battles/server_feed.xml`.
  - The shared copy of those server messages, checked first for Area events:
    `https://raw.githubusercontent.com/KingTren/wurm-server-feeds/main/data/` (set `area_archive_base` to `""` in
    settings to skip it).
  - Community map data, only when you press "Refresh map data" on the Map tab: `https://womaps.yaga.info/`,
    `https://cadence.yaga.host/` (fallback), `https://wurmmaps.xyz/<server>/heightmap.png` (fallback), and
    `https://wurmmaps.xyz/APIs/marker-delegate.php` only if you turn on the optional WurmMaps disbanded-deeds layer.
- **No data collection.** It collects no data, sends no telemetry, and has no accounts or sign-in.
- **Built from this source.** From the next release on, the exe is built by GitHub Actions from this public source,
  and each build gets a build-provenance attestation. To check that an exe really came from this repository, install the
  GitHub CLI and run:

      gh attestation verify WurmCompanion.exe --repo KingTren/WurmCompanion

  Releases up to and including v2.0.1 were built locally, so they have no attestation; check those with the checksum below.
  Each release lists a SHA-256 checksum and links a VirusTotal report.
- **Checksum.** Each release lists the SHA-256 checksum of its exe, and includes a `.sha256` file. To compute it yourself
  on Windows, open PowerShell in the folder with the exe and run:

      Get-FileHash WurmCompanion.exe -Algorithm SHA256

  The result should match the checksum on the release page.
- **VirusTotal.** Each release links a VirusTotal report for its exe. Because the exe is packed with PyInstaller, one or two
  antivirus engines sometimes flag it with a generic or heuristic detection even though it is clean.
- **SmartScreen.** Windows SmartScreen may warn when you start the exe because it is not code-signed. If you trust the
  download, choose **More info**, then **Run anyway**.

## What it shows

- **Info**: the Wurm clock and season, players online, the harvest calendar, your bank / marks / rift balances, and a deed
  upkeep calculator.
- **Map**: the world map with deeds, an optional disbanded-deeds layer, your pins, ore nodes from your log, and "I'm here".
- **Deed**: your deed plan export (`deed.<Deed_Name>.YYYYMMDD.HHMM.MAP`) drawn top-down, with a summary and a comparison of
  two exports. A closed deed line prefills the upkeep calculator.
- **Tools**: Skills, Timers, Alerts, Session and Market, all counted from your own log files.  Timers can also start prayer, meditation and sermon cooldown timers from your event log (prayer uses the minutes the game states; meditation and sermon use approximate Wurmpedia figures).
- **Journal** (2.0): logbooks rebuilt from your own _Event and _Friends logs - Deliveries and mail (tick 'arrived' yourself, add a note, bank balance at acceptance), Affinity foods, Inspiration and rarity, Animal notebook (from your own examine lines), Bank ledger with the likely cause of each change, Friends online with optional login alerts, Area events (settlements founded or disbanded, uniques slain, rifts and disband warnings, from the official server message feed https://<server>.game.wurmonline.com/battles/server_feed.xml for your server or all servers, kept in a local history in area_history.json in the data folder, plus the same announcements in your event log) and Deed disband warnings.

## Screenshots

All screenshots are from version 2.0.1 with demo data (character "Demo").

| | |
|---|---|
| **Info**: Wurm clock and season, players online, harvest calendar, currency, deed upkeep<br>![Info tab](docs/screenshots/info.png) | **Map**: the Cadence world map with deeds, highways and layers<br>![Map tab](docs/screenshots/map.png) |
| **Deed**: a deed plan export drawn top-down, with a summary<br>![Deed tab](docs/screenshots/deed.png) | **Tools > Skills**: skill levels, gains and a 30-day chart<br>![Skills page](docs/screenshots/skills.png) |
| **Tools > Timers**: forge fuel, crops, animal care and other timers<br>![Timers page](docs/screenshots/timers.png) | **Journal > Affinities**: affinity foods and the insights you got<br>![Affinities page](docs/screenshots/affinities.png) |
| **Journal > Animals**: the animal notebook from your own examine lines<br>![Animals page](docs/screenshots/animals.png) | **Journal > Area events**: settlements founded or disbanded and uniques slain<br>![Area events page](docs/screenshots/area_events.png) |
| **Journal > Rarity**: moments of inspiration and rare, supreme or fantastic items<br>![Rarity page](docs/screenshots/rarity.png) | **Journal > Deliveries**: deliveries and mail with bank balance at acceptance<br>![Deliveries page](docs/screenshots/deliveries.png) |

## First start

The setup dialog asks for your Wurm folder (the one that contains `players`) and your character. If the Wurm folder is
found on this computer it is filled in for you; you can change it later under Settings > Log source.
Settings and cached data are kept in `%APPDATA%\WurmCompanion\` on Windows and in
`~/Library/Application Support/WurmCompanion/` on a Mac.

### Getting your deed plan file

1. Go to your settlement token.
2. Open the Settlement tab.
3. Click Settlement Plan.
4. In the bottom right of that window, click Export.

Wurm saves it as `deed.<Deed_Name>.YYYYMMDD.HHMM.MAP` in your Wurm folder (for example `C:\Users\<you>\wurm\` on Windows or `~/wurm/` on a Mac).
Then open the Deed tab and press Rescan, or use Browse.

## Run from source

Windows, Python 3.11 or newer:

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt
    .venv\Scripts\python -m wurmcompanion

macOS (Apple Silicon), Python 3.12:

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python -m wurmcompanion

## Tests

    .venv\Scripts\pip install pytest
    .venv\Scripts\python -m pytest -q tests

## Build the exe

    build.bat        -> dist\WurmCompanion.exe   (one file)

The build is a single PyInstaller one-file exe with `optimize=2`, so the Python code ships only as compiled bytecode and
module docstrings are stripped. `WurmCompanion.exe --selftest report.txt` opens every tab and checks that none of the
forbidden input / screen-reading packages are loaded or bundled.

The macOS app is built by the GitHub Actions workflow with `wurmcompanion-mac.spec` (PyInstaller, a windowed
`WurmCompanion.app`, Apple Silicon / arm64 only, ad-hoc signed but not notarized). `scripts/make_icon.py` also writes the
`icon.icns` for it.

## Layout

    wurmcompanion/            the application (window, settings, first-run setup, self-test)
    wurmcompanion/core/       log parsing, info, map, deed and tools modules
    wurmcompanion/core/gui/   the tabs
    wurmcompanion/guard.py    the list of packages that must never be loaded or bundled (input / screen reading)
    tests/                    the test suite
    docs/                     THIRD_PARTY credits and the feature audit

## License

Copyright (c) 2026 TheArchitect. All rights reserved. The source is viewable, but copying, modifying or redistributing it needs written permission. See `LICENSE`.


## Area events sources (1.1)

Area events reads the shared server-message archive first: `<area_archive_base>/<server>.json`, with `data/index.json`
listing the servers. The archive is used only when `index.json` can be read and its top-level `updated` (the time of the
archive's last run) is at most 60 minutes old, and the server's entry is not marked `ok: false`. Otherwise, or when the
archive returns 404 or cannot be read, Companion reads the official server message feed directly. Each server is checked
at most once every 5 minutes, and the status line says which source was used. "My server" is the default scope.

Both addresses can be changed in `settings.json` in the data folder (`%APPDATA%\WurmCompanion\` on Windows,
`~/Library/Application Support/WurmCompanion/` on a Mac):

- `area_archive_base`: base URL of the shared archive. Set it to `""` to always use the official feeds.
- `area_feed_urls`: server name -> official feed URL, for example `{"cadence": "https://cadence.game.wurmonline.com/battles/server_feed.xml"}`.
  Entries here replace or add to the built-in defaults (from the Wurmpedia "Server Information Links").

Feed and archive times are Unix seconds in UTC and are shown in your local time.

## Look

The default look is `forge`: a blackened-iron frame (title banner, tab bars, status bar) around aged-parchment pages with dark ink text, ember-orange accents and small anvil / pot / banner / quill tab icons. The textures are generated tiles in `wurmcompanion/assets/tex` (`python scripts/make_textures.py` rebuilds them). The earlier `modern`, `fantasy` and `classic` looks are still available in Settings > Look.
