# Third-party data and credits

Wurm Companion includes no third-party application code of its own. The credits below are for public data, methods or
research that informed our own implementations.

## WurmNode (https://www.wurmnode.com/)

The Info tab harvest calendar is computed locally from the Wurm calendar and the starfall/week harvest table published on
Wurmpedia ("Harvest calendar", "Wurm Universe"). The 28-Wurm-day window length follows WurmNode's harvest tool. Dates are
approximate (real harvests can shift by a few Wurm days). Method and table: https://www.wurmnode.com/tool/harvests

Clock and player counts prefer the official Wurm Online stats page
(`https://<server>.game.wurmonline.com/battles/stats.xml`, with the HTML page as a fallback). WurmNode's
`/api/v1/serverstatus` is used only if the official stats are unreachable.

## Wurm Assistant 3

Log message research was informed by Wurm Assistant 3 (GPL); no code is included.
Public source: https://github.com/madsolver/WurmAssistant3

Wurm Companion does not copy its source, regular expressions or data tables. In-game log wording is a fact about Wurm
Online; the patterns used here were written by us as a clean-room implementation, following the game's own wording.

## WurmMaps (https://wurmmaps.xyz)

The Map tab's optional "WurmMaps flags" supplement (off by default) can merge community disbanded-deed markers from the
public WurmMaps marker API. That data is community-maintained and may be incomplete or stale. No WurmMaps code is included.

## Public community maps (yaga / womaps)

Deed locations used for the disbanded-deed history come from the public Cadence sheet (`window.sheetData` on
womaps.yaga.info / cadence.yaga.host), attributed there as Substr & Yaga.

## Deed Planner (https://github.com/Warlander/DeedPlanner-3, https://github.com/Warlander/DeedPlanner-2)

The Deed tab's tile, object, wall, roof and border names, and the orientation of the top-down deed map (north up,
y grows northwards, x grows eastwards), follow the data files and documented behaviour of Deed Planner
(Deed Planner 3 is licensed Apache-2.0; Deed Planner 2 is MIT). Deed Planner was used read-only as a reference. No Deed
Planner code is included. Ground colours are single average-colour values sampled from the Deed Planner ground textures;
the texture files themselves are not bundled (Wurm Online textures are (c) Code Club AB).

## Wurmpedia (https://www.wurmpedia.com/)

Calendar facts (time runs 8x real time, 1 Wurm day = 3 real hours, a year = 336 Wurm days = 42 real days, starfall and
weekday names, season starts, the harvest table) and the deed upkeep rates (tile 20i, perimeter 5i beyond the 5 free
perimeter tiles, guard 1s per month on Freedom, minimum 1s, citizen limit = deed tiles / 11, doubled upkeep above that
limit with "Unlimited citizens") are taken from the Wurmpedia pages "Harvest calendar", "Wurm Universe" and "Settlement".
Wurmpedia's copyright page (https://www.wurmpedia.com/index.php/Wurmpedia:Copyrights) says contributions remain the
property of their authors and includes the GNU Free Documentation License; it does not state a Creative Commons licence.
Facts are cited with links to the pages used. No Wurmpedia text or images are bundled.

## Software packed into WurmCompanion.exe

Wurm Companion ships as a single PyInstaller one-file exe. Our Python code is inside it as compiled bytecode only; no
`.py` source, docs or tests are bundled. The exe contains:

- Python runtime: PSF License.
- PyInstaller bootloader: GPL-2.0 with the PyInstaller bootloader exception, which allows shipping the bootloader inside
  an app under any licence (https://github.com/pyinstaller/pyinstaller/blob/develop/COPYING.txt).
- Qt for Python (PySide6) and Qt: LGPL-3.0. The Qt libraries are packed unmodified. A one-file exe unpacks them to a temp
  folder at run time, and they can be listed and replaced with PyInstaller's `pyi-archive_viewer`
  (https://www.qt.io/licensing).
- OpenCV (opencv-python-headless, used only to read and write the cached map image): Apache-2.0.
- NumPy: BSD-3-Clause.
- certifi (the CA certificate bundle used for HTTPS, Mozilla's CA list): MPL-2.0.

## Cave Map surface images

The Cave Map tab's surface maps are downloaded only when the user presses "Download map", one PNG per server and map type,
and kept in the data folder (never bundled with the program). The first choice is the Yaga community map
(`https://womaps.yaga.info/<server>-terrain.png` / `-topo.png`, "(c) by Substr & Yaga"; Cadence also from cadence.yaga.host);
an image the Map tab already downloaded from the Yaga map is reused instead of fetched again. Chaos and Defiance are not on
the Yaga map, so they (and any server whose Yaga image cannot be reached) use the official Wurm Online map dumps
((c) Code Club AB) as served by WurmMaps (`https://wurmmaps.com/<Server>/terrain.png` / `topo.png`). Deeds, highways, bridges
and tunnels on the Overview come from the same public Yaga map data as the Map tab. The idea for the Cave Map came from Batty.
