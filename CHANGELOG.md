# Changelog

## 2.8.3

- Market: a Cluster drop-down on Trade & Prices and on the Cost Projector (one shared choice, remembered between
  starts): All clusters, NFI (Cadence, Harmony, Melody), SFI (Independence, Deliverance, Exodus, Celebration, Pristine,
  Release, Xanadu) or Epic. Trade chat is shared by a whole cluster, so a character that travels between the Northern
  and Southern Freedom Isles used to have both clusters' prices mixed together.
- Each Trade post is now tagged with the cluster the character was on at that time. Wurm names the server in the
  character's own Event log on every login, reconnect and portal trip ("... You are on <server> ..." and the
  "Welcome back" line), so every Trade post is matched by time against that same character's Event logs. With several
  characters watched, each character's Trade logs are only matched against its own Event logs.
- Trade & Prices has a Cluster column, and the line under the search shows how many posts are NFI, SFI and Unknown.
  Posts from a time with no server line in the Event logs (for example when old Event logs were deleted) are Unknown:
  they stay visible under All clusters and are left out of NFI and SFI.
- The Cost Projector uses the prices of the selected cluster only. The Cluster drop-downs ignore the mouse wheel.
- Watchlist: alerts still fire for Trade posts from every cluster, and the recent alerts list shows each post's cluster.

## 2.8.2

- Map: the Server drop-down moved from the "Map source" section near the bottom of the Map sidebar to the top, right
  under the map title, so you can switch servers without scrolling down. "Data from" stays in "Map source".
  The Server drop-down still ignores the mouse wheel, so scrolling the sidebar cannot change the server by accident.
- Map, My deed plan: Open in Yaga, Go to deed and the Nudge buttons used to be greyed out until the deed plan was lined up,
  but they look the same as active buttons, so clicking them seemed to do nothing. Once a deed plan export is loaded they
  can now be clicked, and if the plan is not lined up yet the panel says to press Line up... first.
- Linux: Open in Yaga (and the release page link in the update dialog) now starts the browser with the system library
  path. In the packaged Linux download the app's own bundled libraries were passed on to xdg-open and the browser, which
  could stop the link from opening without any message.

## 2.8.1

- New: a Linux download. Each release now also has `WurmCompanion-linux-x86_64.tar.gz` (64-bit x86 Linux, built on
  Ubuntu 22.04, so it needs glibc 2.35 or newer). Extract it and run `./WurmCompanion/WurmCompanion`. On other processors
  (for example ARM), run Wurm Companion from source.
- Linux: settings and cached data are kept in `~/.config/WurmCompanion/` (or `$XDG_CONFIG_HOME/WurmCompanion`).
- Linux: Auto-detect looks for the Wurm folder in `~/wurm` and `~/.wurm`, in Steam libraries (including Flatpak Steam and
  extra libraries listed by Steam), and in the Proton prefix Steam uses for the Windows client.
- Linux: alert sounds now play through the system sound player (pw-play, paplay or aplay), including a custom .wav file.
  If none of those players is installed, alerts stay silent instead of failing. Messages and paths use the Linux names
  and folders instead of the Windows ones.
- macOS build: the release workflow now asks for the macOS 15 runner image, because recent macOS builds waited in
  GitHub's queue and were cancelled before a runner picked them up.

## 2.8.0

- Market: the Market tab is rebuilt around Trade chat. It now has four pages: Trade & Prices, Cost Projector, Watchlist
  and Spending Ledger (the previous Market page, unchanged). Wurm Companion reads your own Trade.*.txt chat logs, live
  and every older month, and only reads them. When several characters are watched, a Trade post that more than one of
  them saw is counted once.
- Trade & Prices: search an item (for example mortar, stone bricks, clay or iron lump) and see the matching Trade posts,
  newest first, with filters for All / WTS / WTB and the last 7 days, 30 days or all dates. A summary shows low, median,
  average and high prices for WTS and WTB separately, and keeps per 1k, each, per 100 and per kg quotes apart. Long posts
  that the game wraps onto the next line are read as one post. "+ Add to Cost Projector" adds the searched item to the
  current project.
- Cost Projector: make named projects with a list of materials (item, quantity, unit, price source) and get a cost
  estimate from the Trade prices: low, projected and high, per line and for the whole project, with the number of
  quotes used. Price sources are WTS median, average, low or high, WTB median, or a manual price, and a manual override
  can replace the Trade price on any line. Projects are saved in market_projects.json in the Wurm Companion data folder.
  "Copy Summary" copies a plain-text cost breakdown to paste into chat.
- Watchlist: add keywords (for example mortar or 90ql) with Any / WTS / WTB and an optional maximum price. When a new
  Trade post matches, you get that character's alert sound and a popup; with several characters watched, the same post
  alerts only once. Recent hits are listed on the page.

## 2.7.0

- New: watch several characters at the same time in one Wurm Companion window. Each watched character has its own log
  reader, timers, alerts, skills, session, market, journal and Animal Husbandry, and they all keep updating while another
  character is shown. Use the character buttons in the header to switch with one click, or **Accounts...** to choose which
  characters are watched. While more than one character is watched, alert popups start with the character's name in
  brackets, e.g. [CharacterName].
- Multi-account: each watched character keeps its own timers, alerts, market, journal and Animal Husbandry data in its own
  folder under characters/ in the Wurm Companion data folder. On upgrade, your existing data is copied for the character
  you were using; the old files are kept as they are. The map, cave map, pins, deed overlay and server info stay shared.
- Multi-account: each character can have its own alert sound (Classic Chime, High Ping, Low Double, Triple Rise, Soft
  Bell, or your own .wav file) and its own colour (Teal, Amber, Violet, Coral, Sky, Sage), chosen in **Accounts...** with
  a Test button for the sound. New characters get a different sound and colour automatically. When two characters alert
  back-to-back, the second sound waits for the first instead of being skipped. The character buttons show each
  character's colour, and the Tools, Journal and Animal Husbandry tabs show a coloured "Viewing: <character>" strip.
- New: a built-in "Moment of inspiration" alert (Tools > Alerts), on by default with sound and popup, for the event log
  line "You have a moment of inspiration...". It is added once to existing alert lists without changing your own rules.
- Animal Husbandry: examining the same animal again no longer adds a duplicate row. An examine more than 2 minutes after
  the last smile is matched to the last named animal examined, or to the only known animal whose details agree; it is
  never matched when species, sex, colour, parents, trait points or traits disagree. Repeated unnamed examines of the
  same animal share one row when their details clearly match.
- Animal Husbandry: if you examine an animal and then smile at (or hug) it, that examine is now named from the smile.
- Animal Husbandry: unnamed examines now have stable ids based on the examine time and details, so removing old log
  files no longer moves your renames, notes, herds or merges to a different animal. Edits saved under the old numbering
  are carried over once.
- Animal Husbandry: a smile at a player right after an examine no longer names that animal. Each character's Animal
  Husbandry data is stored separately, so characters with animals of the same name never share notes or herds.

## 2.6.0

- New: Animal Husbandry tab. Herds and a breeding advisor built from your own event logs. Animals you examine are
  recorded with species, sex, age, colour, trait points, parents, brand and caretaker. Smile at (or hug) an animal
  before examining it to record its name for sure; a name taken from leading, tending or mounting it is marked
  "inferred". Parent names are stored without age words and branded parts, so family links match reliably.
- Animal Husbandry: breeding is followed from "get intimate" and the pregnancy estimate that follows it. The female is
  marked pregnant with the game's estimate and her mate, and the male gets the 45-minute breeding cooldown. Failed
  breedings, tending, births and deaths (tagged dead) are recorded too. Pregnancies & Births lists pregnant females
  with the estimate, estimated due time and time left, plus recorded births.
- Animal Husbandry: herds (create, rename, delete, choose where new animals go, move animals between herds), filters
  and search, and your own edits: add, edit, rename and merge animals, tags (dead, sold, fat, diseased, starving),
  notes, a manual trait checklist and a manual "not in mood" cooldown (clear, 45 min, 1 h, 24 h), and mate pairs.
- Animal Husbandry: the Breeding Advisor scores opposite-sex mates for the selected animal. Candidates are tinted red
  (low) to green (high). Inbreeding (parent and child, or siblings) is discarded by default or given a penalty. Filters
  skip animals that are not in mood, pregnant, gave birth in the last 24 h, foals or young, adolescents, dead or sold,
  in other herds, or already paired. The score adds the trait points of both animals and your own trait values
  (trait value presets start at 0, with Speed, Draft, War, Output and General starter templates). It works with trait
  points alone or with individual traits.
- Animal Husbandry: export a herd to CSV, and import a herd exported by Wurm Assistant's Granger (XML). Your herds and
  edits are kept in animal_husbandry.json in the Wurm Companion data folder. Like the rest of Wurm Companion, it only
  reads your own log files and never sends input to the game.

## 2.5.0

- New: My deed plan on the Map tab. Your newest deed plan export (deed.<name>.<date>.<time>.MAP, found in the Wurm folder
  and its sub folders) is drawn on top of the community map in its real place: the plan's ground, its walls when zoomed in,
  and the deed area as an outline with a light fill, so the map shows your deed as it is now. Line it up once with
  **Line up...**: click your deed token on the plan (it is picked for you when the export has the token), then paste a
  community map link (https://cadence.yaga.host/#x,y), type x, y, or press "Click it on the map" and click the token's tile.
  The line-up is saved; a newer export of the same deed is picked up on its own and placed by its token, so the overlay stays
  right when the deed grows. **File...** chooses another export, **Go to deed** zooms to it, **Open in Yaga** opens the
  community map at the token, and the Nudge buttons move the overlay one tile. Right-click a tile > "My deed token is on this
  tile" lines it up from the map. Layer key E. Nothing new is downloaded: the base map is the community map you already
  refresh with "Refresh map data".

## 2.4.2

- New: What's new page. A "What's new" button in the header shows what changed in each version, newest first.
  After the app updates itself to a new version, the page opens once on its own so you can see what changed. It does not
  open on a brand-new install. Untick "Show this page automatically after an update" at the bottom of the page to stop it
  opening by itself (the button still works).

## 2.4.1

- Skills: fixed levels that could show an old value from the skill log instead of the current level (for example
  Digging shown as 4.7500 when it is 99.716). When the skill log was read again from its start, older lines were
  dated with the current time and looked newer than your skill dump. Lines now keep their real date, and history
  saved with a wrong date is repaired when the logs are read.
- Skills: skill log lines and dumps that use a decimal comma (for example "increased by 0,002 to 83,618") are read.
- Skills: in a dump from a character without premium, a level capped at 20 in the first column uses the real level
  from the second column.
- Skills: the dumps folder is found whatever its capitalisation, the newest dump is chosen by the date in its file
  name, and a second dump saved in the same minute (skills.<date>.<time>_1.txt) is recognised as the newest.
- Skills: the old shared skill history is carried over only once, so another character's history is not copied in.

## 2.4.0

- New: My deeds on the Map tab. Mark your own deed tokens on top of the community map (Mark deed…, or right-click), per
  character and server. They are drawn above the map's own deeds, can be found by name, edited or removed, and stay put
  when the map data is refreshed. Each name can be used once per character and server. If the community map shows a
  deed of the same name on another tile, the marker says "Yaga shows it at x, y".
- Skills: reads the newest "dump skills" file of your character and shows your current levels at full precision; newer
  skill log lines update single levels. Skill losses ("decreased by") are understood, the log import handles sessions
  past midnight, and the skill history is kept per log folder (the old history carries over).
- Timers: the meditation cooldown uses the time the game states in your log (no more fixed 30 minutes); the prayer timer
  shows how many faith-eligible prayers the game says are left today; the sermon timer is labelled for the preacher.
- Animals: the fixed 72-hour birth timer is gone; the Animal notebook keeps the game's own pregnancy estimate wording.
- Upkeep: choose Freedom or Epic rules. Epic guards cost 1s, then 50c more for each extra guard (Wurmpedia).
- Info: the harvest calendar says which part comes from Wurmpedia and which is a WurmNode planning window.
- Cave Map: optional "Mark wall-break log lines at my position" (off by default). When on, "The wall will break soon."
  marks only the tile you set as your position as Wall nearly open, and "The wall breaks!" marks it as an open tunnel.
  New Wall nearly open type, and U marks it at your position.
- Builds: a failed self-test fails the build; beta tags are published as pre-releases.

## 2.3.1

- macOS: fixed server status, maps and update checks failing with a certificate error. Every network call now uses the
  certificates bundled with certifi as well as the system ones, so HTTPS works in the packaged Mac app (a VPN is fine).
  Certificate checks stay on. On Windows the Windows certificate store is still used too. A certificate problem is now
  reported as "secure connection failed (certificate)".

## 2.3.0

- New: Cave Map tab. Map tunnels and mines tile by tile on any server: a Mine view for mapping as you dig and an Overview with
  the surface map, the mine's outline, deeds, highways and a deed search. Keyboard shortcuts, undo and redo, notes, several
  mines per server, export and import to share maps, and your own map image lined up with two points. Cave mapping idea by Batty.
- Cave Map: a downloaded surface map is checked for a newer version every 3 days in the background (only while it is in use),
  and downloaded again only if it changed. The tab shows when the map was last checked or updated, and has a "Check map now"
  button. Turn the automatic check off with "Check for a newer map every 3 days".
- Cave Map: the Overview zooms in to single tiles (up to 64 px per tile) with faint grid lines, and zooming no longer switches
  views; use the button or V.
- Cave Map: new Brush size selector (1 x 1, 2 x 2, 3 x 3) for Paint, Erase and the marking keys, one undo step per square,
  hover highlight at the brush size, [ and ] to change it. Adamantine and glimmersteel are not cave vein types and are not
  offered.
- Cave Map: new "Set mine start" button: pick the mine's entrance on the Overview (the tile under the cursor is highlighted
  with its x, y), which sets the start and your position, with undo. A new mine asks you to pick its start.

## 2.2.0

- Deliveries: marking a delivery as arrived or not arrived is much faster, and the per-row buttons fit in the row.
- New: automatic update check. On launch (at most once a day) the app asks GitHub for the newest release and, if there is a
  newer one, offers it. It asks before installing and checks the download against the release checksum. It can be turned off
  in Settings. This works from 2.2.0 on; anyone on 2.1.0 or older downloads 2.2.0 by hand once.
- New: macOS beta, for Apple Silicon only. It is unsigned.

## 2.1.0

- Failed web fetches (server feeds and area events) are retried after the normal 5 minutes instead of after 1 minute.
- The "Log source" row moved from the top of the window into Settings, giving the tabs more room.
- Deliveries: each delivery now has its own "Arrived" and "Not arrived" buttons, so one click marks it.

Thanks to community feedback.

## 2.0.1

- New icon: an iron shield with a forged, glowing W, a hammer and a quill, on a transparent background. It is used for the
  exe, the window, the taskbar and the tray.
- Animals: examining the same named creature again now updates its existing row (last seen and any changed details)
  instead of adding a new line. Unnamed animals are still listed one row per examine. Named duplicates from earlier logs
  are merged when the logs are read.

## 2.0.0

- New look: a blackened-iron frame (title banner "WurmCompanion, by KingTren", header, tab bars and status bar) around
  aged-parchment pages with dark ink text and ember accents. Small icons on the tabs. The earlier looks stay available in
  Settings > Look.
- Skills tab redesigned.
- Area events fill in on their own from the shared server-message archive, with the official server feed as fallback.
- Affinities now show the food that gave the insight.
- Removed the Materials tab.
- Removed the Items tab and the Prices tab from the Journal until a more reliable way to gather that data is found.
  Their Trade logs are no longer read.
