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

### Linux

The Linux download is `WurmCompanion-linux-x86_64.tar.gz`, for 64-bit x86 Linux (built on Ubuntu 22.04, so it needs
glibc 2.35 or newer, for example Ubuntu 22.04 or later, Debian 12 or later, Fedora 36 or later).

1. Extract it: `tar -xzf WurmCompanion-linux-x86_64.tar.gz`. This creates a `WurmCompanion` folder.
2. Start it: `./WurmCompanion/WurmCompanion`. Keep the folder together; the program needs the `_internal` folder next to it.
3. If it does not start because a library is missing, install the usual Qt / X11 libraries of your distribution, for example
   `libgl1`, `libegl1`, `libxkbcommon-x11-0` and `libxcb-cursor0` on Debian or Ubuntu.
4. If it does not find your Wurm folder by itself, open **Settings > Log source**, press **Browse...** and choose the folder
   that contains `players` (often `~/wurm`). Auto-detect also checks `~/.wurm`, Steam libraries (including Flatpak Steam)
   and the Proton prefix Steam uses when it runs the Windows client.

Alert sounds play through `pw-play`, `paplay` or `aplay`, whichever is installed. The Linux version keeps its settings and
cached data in `~/.config/WurmCompanion/`.

On Linux with another processor (for example ARM), or if the download does not run on your distribution, run Wurm Companion
from source (see below).

## Is it safe?

- **It only reads files.** Wurm Companion reads Wurm's own log files and the deed plan text files the game exports. It also
  keeps its own settings and cached data in `%APPDATA%\WurmCompanion\` on Windows,
  `~/Library/Application Support/WurmCompanion/` on a Mac, or `~/.config/WurmCompanion/` on Linux.
- **It never touches the game.** It never sends a key press, mouse move or click to Wurm, never reads the screen, and never
  reads the game's memory. It installs nothing: the exe is a single file, and you can delete it to remove the program.
- **Network access is limited to public Wurm information and this project's GitHub releases.** It contacts only these public addresses, and sends nothing
  about you except the usual request details (such as the program name in the User-Agent):
  - Official server stats, for the Info tab: `https://cadence.game.wurmonline.com/battles/stats.xml`,
    `https://jenn001.game.wurmonline.com/battles/stats.xml` and `https://harmony.game.wurmonline.com/battles/stats.xml`
    (with the matching `stats.html` pages as a fallback), and `https://www.wurmnode.com/api/v1/serverstatus` if those fail.
  - Official server message feeds, for Area events: `https://<server>.game.wurmonline.com/battles/server_feed.xml`.
  - The shared copy of those server messages, checked first for Area events:
    `https://raw.githubusercontent.com/KingTren/wurm-server-feeds/main/data/` (set `area_archive_base` to `""` in
    settings to skip it).
  - The update check (see "Update check" below): `https://api.github.com/repos/KingTren/WurmCompanion/releases/latest` once a
    day, and, only after you click "Update now" on Windows, the release's `WurmCompanion.exe` and `WurmCompanion.exe.sha256`
    from `https://github.com/KingTren/WurmCompanion/releases/download/` (GitHub serves the files from
    `objects.githubusercontent.com` or `release-assets.githubusercontent.com`).
  - Community map data, only when you press "Refresh map data" on the Map tab: `https://womaps.yaga.info/`,
    `https://cadence.yaga.host/` (fallback), `https://wurmmaps.xyz/<server>/heightmap.png` (fallback), and
    `https://wurmmaps.xyz/APIs/marker-delegate.php` only if you turn on the optional WurmMaps disbanded-deeds layer.
  - Cave Map surface images, only when you press "Download map" on the Cave Map tab: `https://womaps.yaga.info/<server>-terrain.png`
    or `-topo.png` (the Yaga map), `https://cadence.yaga.host/` (fallback for Cadence), and, for servers the Yaga map does not
    cover (Chaos, Defiance) or when it cannot be reached, the official map dumps at `https://wurmmaps.com/<Server>/terrain.png`
    or `topo.png` (which currently redirects to `https://wurmmaps.xyz/`). "Get deeds and highways" on the same tab makes the same
    request as the Map tab's refresh, without the images.
- **Update check.** Once a day, at start, it asks GitHub whether a newer release exists, with one request to
  `https://api.github.com/repos/KingTren/WurmCompanion/releases/latest`. That request carries only the usual details (the
  program name and version in the User-Agent, and your IP address, as any web request does); it runs in the background,
  and if GitHub cannot be reached or refuses, it simply does nothing. If a newer version exists you get an "Update
  available" window with the release notes and three choices: **Update now**, **Later** or **Skip this version**. Nothing
  is downloaded or installed unless you click **Update now**. On Windows, Update now downloads `WurmCompanion.exe` from this
  repository's GitHub release (`https://github.com/KingTren/WurmCompanion/releases/download/...`, which GitHub serves from
  `objects.githubusercontent.com` / `release-assets.githubusercontent.com`), checks it against the SHA-256 file published with
  the same release, and only then replaces the running exe (the old one is kept as `WurmCompanion.exe.old` until the next
  start) and restarts. If the checksum does not match, nothing is replaced. On a Mac, or when running from source, it only
  shows the window and opens the release page; it never replaces itself there. The checksum file comes from the same
  release as the exe, so it protects against a damaged or incomplete download, not against a release that was
  tampered with on GitHub; you can still check a download's build provenance yourself with `gh attestation verify`
  (see below). To turn the update check off, untick **Settings > Check for updates on launch** (or set
  `update_check_on_launch` to `false` in `settings.json`); **Check now** in the same place checks on request.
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
  **My deeds** (2.4.0): mark your own deed tokens on top of the community map with **Mark deed…** (or right-click > Mark deed here…). Markers are kept per character and server, show above the map's own deeds, can be found by name in Find, and can be edited or removed with a right-click. Each name can be used once per character and server. They stay put when the map data is refreshed; if the community map shows a deed of the same name on another tile, the marker's tooltip and edit dialog say "Yaga shows it at x, y".
  **My deed plan** (2.5.0): your newest deed plan export drawn on the map in its real place. Press **Line up...**, click your deed token on the plan, then paste the token's community map link (`https://cadence.yaga.host/#x,y`), type x, y, or click the tile on the map. The line-up is saved and newer exports of the same deed are placed by their token on their own. **Go to deed**, **Open in Yaga**, **File...** (another export) and one-tile Nudge buttons are in the My deed plan box.
- **Deed**: your deed plan export (`deed.<Deed_Name>.YYYYMMDD.HHMM.MAP`) drawn top-down, with a summary and a comparison of
  two exports. A closed deed line prefills the upkeep calculator.
- **Tools**: Skills, Timers, Alerts, Session and Market, all counted from your own log files. Prayer and meditation cooldowns use durations reported in the log when available; the sermon timer is the Wurmpedia's 3-hour cooldown for the preacher.
- **Journal** (2.0): logbooks rebuilt from your own _Event and _Friends logs - Deliveries and mail (tick 'arrived' yourself, add a note, bank balance at acceptance), Affinity foods, Inspiration and rarity, Animal notebook (from your own examine lines), Bank ledger with the likely cause of each change, Friends online with optional login alerts, Area events (settlements founded or disbanded, uniques slain, rifts and disband warnings, from the official server message feed https://<server>.game.wurmonline.com/battles/server_feed.xml for your server or all servers, kept in a local history in area_history.json in the data folder, plus the same announcements in your event log) and Deed disband warnings.
- **Animal Husbandry** (2.6.0): herds, animal records and a breeding advisor built from your own event logs - names (confirmed by a smile or hug, otherwise inferred from leading or tending), parents, trait points and traits, breeding, pregnancies and births, mate scores with inbreeding checks, trait value presets, CSV export and Granger XML import. Saved in animal_husbandry.json in the data folder.
- **Multiple characters** (2.7.0): watch several characters at once in one window, each with its own log reader, timers, alerts, skills, journal and Animal Husbandry, switch with the header buttons or **Accounts...**, and give each character its own alert sound and colour. Alerts get a built-in **Moment of inspiration** rule.
- **Market** (2.8.0): Trade & Prices searches your own Trade chat logs (live and older months) for going rates, with WTS and WTB low, median, average and high kept apart by unit (per 1k, each, per 100, per kg). The Cost Projector turns those prices into low, projected and high cost estimates for saved projects, the Watchlist alerts you when a new Trade post matches a keyword, and the earlier purchase and upkeep ledger stays as Spending Ledger.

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
Then open the Deed tab and press Rescan, or use Browse. The Map tab's My deed plan box uses the same files.

## Run from source

Windows, Python 3.11 or newer:

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt
    .venv\Scripts\python -m wurmcompanion

macOS (Apple Silicon), Python 3.12:

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python -m wurmcompanion

Linux, Python 3.11 or newer (needs the Qt / X11 libraries named in the Linux section above):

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
`WurmCompanion.app`, Apple Silicon / arm64 only, ad-hoc signed but not notarized). The Linux download is built the same way with `wurmcompanion-linux.spec` (a folder, packed as a tarball). `scripts/make_icon.py` also writes the
`icon.icns` for it.

## Layout

    wurmcompanion/            the application (window, settings, first-run setup, self-test)
    wurmcompanion/core/       log parsing, info, map, deed and tools modules
    wurmcompanion/core/gui/   the tabs
    wurmcompanion/guard.py    the list of packages that must never be loaded or bundled (input / screen reading)
    tests/                    the test suite
    docs/                     THIRD_PARTY credits and the feature audit

## Cave Map

The Cave Map tab is a hand-kept map of your tunnels, boat mines and mines, on the same tile grid as the surface. Pick a server,
make a mine (one map per mine or tunnel project, saved automatically), set where you are by clicking the map or typing a tile,
and mark tiles as you dig: open tunnel, reinforced, rock, the ores, marble, slate, sandstone, rock salt, water, plus notes.
The **Mine view** shows only your tiles on a clean grid; the **Overview** shows the server's surface map with the mine's
outline, deeds and highways, and a deed search. Click a mine's outline to jump back into the Mine view. The Overview zooms in to single tiles (up to 64 px per tile), with faint grid lines at high zoom. Switching between the
two views is done only with the button (or V). **Set mine start** on the Overview lets you click the tile where the mine
starts; that tile becomes the start (shown with a green marker) and your position, and Ctrl+Z undoes it. A mine without a
start asks you to pick one; you can also type x, y. A **Brush size** selector (1 x 1 by default, 2 x 2, 3 x 3) makes Paint and Erase, and the marking keys (Space, Enter,
Shift + arrow, Del), change a whole square as one undo step; for 2 x 2 the tile under the cursor is the top-left corner,
for 3 x 3 it is the centre, and the hover highlight shows the square. [ and ] make the brush smaller or bigger. Setting your
position, notes and the mine start always use one tile. An optional, off-by-default checkbox, **Mark wall-break log lines at my position**, lets "The wall will break soon." mark the tile you set as your position as "Wall nearly open" and "The wall breaks!" mark it as an open tunnel. Only that one tile changes; the log has no coordinates, so keep your position on the wall you are mining. Keys: arrows or
W A S D move one tile, Shift + arrow steps and marks, Space marks with the selected type, Enter marks with the ore your log
just reported ("You mine some iron ore."), M marks the tile as mined, U marks a wall nearly open, Ctrl+Z / Ctrl+Y undo and redo. Your log is only used
to suggest the ore type; it says nothing about where you are, so the position is always yours to set. Export a mine as a small
`.cavemap.json` file to share it; Import adds a friend's file as a new mine. You can also load your own map image and line it
up with two points whose tiles you know.

A downloaded surface map is checked for a newer version in the background, at most once every 3 days while it is in use. The
check asks the map host whether the image changed (a conditional request, or a HEAD request if needed) and downloads it again
only if it did; if the check fails, the cached map stays. The tab shows "Map checked <date>" or "Updated from Yaga <date>".
**Check map now** checks straight away. Untick **Check for a newer map every 3 days** to turn the automatic check off. Maps are kept in the `cavemap` folder of the data folder.

## Credits

- Cave mapping idea by Batty.
- Surface maps, deeds and highways: the Yaga community maps (womaps.yaga.info, (c) Substr & Yaga). Servers the Yaga map does
  not cover use the official Wurm Online map dumps ((c) Code Club AB) served by WurmMaps (wurmmaps.com). See `docs/THIRD_PARTY.md`.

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
