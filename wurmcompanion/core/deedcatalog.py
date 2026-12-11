"""Deed plan id catalogue: names taken from Deed Planner 3.1.1 ALPHA's own data file
(``DeedPlanner_Data/StreamingAssets/objects.xml``, read-only reference, see docs/THIRD_PARTY.md), and one
representative colour per ground id, sampled as the average colour of the Deed Planner ground texture that
``objects.xml`` assigns to that id.  Only the sampled hex values are stored here, no texture files.

An id that is not in this catalogue is *unknown*: it gets no guessed name and no guessed colour.  The renderer
draws it hatched and the legend lists it as ``Unknown (id ...)``.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

CATALOG_SOURCE = "Deed Planner 3.1.1 ALPHA data (StreamingAssets/objects.xml)"

# ground id -> (Deed Planner name, average texture colour)
GROUNDS: Dict[str, Tuple[str, str]] = {
    "gr": ("Grass", "#505630"),
    "di": ("Dirt", "#675e4b"),
    "pd": ("Packed dirt", "#6e6554"),
    "sa": ("Sand", "#8d7a61"),
    "wa": ("Water", "#2f6860"),
    "fo": ("Forest", "#53563f"),
    "ma": ("Marsh", "#635725"),
    "st": ("Steppe", "#5d5641"),
    "tu": ("Tundra", "#563826"),
    "fi": ("Field", "#40322d"),
    "bafi": ("Barley Field", "#352620"),
    "cafi": ("Cabbage Field", "#363923"),
    "carfi": ("Carrot Field", "#533620"),
    "cornfi": ("Corn Field", "#4a3f1c"),
    "cottfi": ("Cotton Field", "#625853"),
    "cufi": ("Cucumber Field", "#32311e"),
    "gafi": ("Garlic Field", "#463c34"),
    "lefi": ("Lettuce Field", "#494328"),
    "oafi": ("Oat Field", "#3c301f"),
    "onfi": ("Onion Field", "#352a20"),
    "pefi": ("Peapod Field", "#383221"),
    "pofi": ("Potato Field", "#463328"),
    "pufi": ("Pumpkin Field", "#63452e"),
    "refi": ("Reed Field", "#332c1d"),
    "rifi": ("Rice Field", "#382c27"),
    "ryfi": ("Rye Field", "#3a2d20"),
    "stfi": ("Strawberry Field", "#4c251e"),
    "sufi": ("Sugarbeet Field", "#423024"),
    "tofi": ("Tomato Field", "#48241e"),
    "wefi": ("Wemp Field", "#332c1d"),
    "whfi": ("Wheat Field", "#3e341c"),
    "gv": ("Gravel", "#706860"),
    "cs": ("Cobblestone", "#565351"),
    "rcs": ("Rough cobblestone", "#837c79"),
    "csr": ("Round cobblestone", "#867e75"),
    "sl": ("Stone slab", "#72716f"),
    "msl": ("Marble slab", "#8a847e"),
    "mb": ("Marble brick", "#9e9285"),
    "ssl2": ("Slate slab", "#35302d"),
    "ssl": ("Slate brick", "#3d3936"),
    "sas": ("Sandstone slab", "#8d7860"),
    "sab": ("Sandstone brick", "#846e57"),
    "pb": ("Pottery brick", "#5a321c"),
    "pl": ("Planks", "#695542"),
    "ef": ("Enchanted forest", "#3b5232"),
    "eg": ("Enchanted grass", "#324419"),
    "lw": ("Lawn", "#515729"),
    "fm": ("Forest mycelium", "#5e574b"),
    "my": ("Mycelium", "#3a2c26"),
    "wcaDoor": ("Wooden cave door", "#4e3528"),
    "mcaDoor": ("Metal cave door", "#493e3b"),
    "scaDoor": ("Silver cave door", "#7e7a75"),
    "gcaDoor": ("Golden cave door", "#c88f42"),
    "ro": ("Rock", "#474748"),
    "cl": ("Cliff", "#555455"),
    "la": ("Lava", "#80420e"),
    "cy": ("Clay", "#696a67"),
    "mo": ("Moss", "#4d4e09"),
    "pe": ("Peat", "#1e1e1d"),
    "ta": ("Tar", "#2b282f"),
}

# object id -> Deed Planner name (trees, bushes, markers)
OBJECTS: Dict[str, str] = {
    "token": "Settlement token",
    "cam": "Camellia bush", "grape": "Grape bush", "laven": "Lavender bush", "olea": "Oleander bush",
    "rose": "Rose bush", "thorn": "Thorn bush",
}
_TREES = {
    "app": "Apple tree", "birch": "Birch tree", "cedar": "Cedar tree", "cherry": "Cherry tree",
    "chestnut": "Chestnut tree", "fir": "Fir tree", "lemon": "Lemon tree", "linden": "Linden tree",
    "maple": "Maple tree", "oak": "Oak tree", "olive": "Olive tree", "orange": "Orange tree",
    "pine": "Pine tree", "walnut": "Walnut tree", "will": "Willow tree",
}
for _b, _n in _TREES.items():
    OBJECTS[_b] = _n
    OBJECTS[_b + "B"] = _n + " (big)"       # Deed Planner: trailing B = "(big)", S = "(small)"
    OBJECTS[_b + "S"] = _n + " (small)"

WALLS: Dict[str, str] = {
    "wFence": "Wooden fence", "wFenceG": "Wooden fence gate",
    "sstFence": "Slate fence", "stsFence": "Tall slate stone wall",
    "seiFence": "Slate iron fence", "seiFenceG": "Slate iron fence gate",
    "sehiFenceG": "Slate high iron fence gate",
    "dsBars": "Slate bars", "dsArch": "Slate arched wall",
    "dslArch": "Slate left arched wall", "dsrArch": "Slate right arched wall",
    "hHedge": "High hedge", "wPlan": "Wall plan",
}
ROOFS: Dict[str, str] = {
    "wRoof": "Wood shingle roof", "sRoof": "Slate shingle roof",
    "pRoof": "Pottery shingle roof", "tRoof": "Thatched roof",
}
FLOORS: Dict[str, str] = {
    "wFloor": "Wooden plank floor", "sbFloor": "Stone brick floor", "sFloor3": "Stone slab floor",
    "pbFloor": "Pottery brick floor", "mFloor": "Marble slab floor", "sFloor": "Slate slab floor",
    "sFloor2": "Sandstone slab floor", "uFloor": "Unfinished floor",
}
# <cave id=...> in Deed Planner 3 saves (cave walls / veins seen from below); "sw" is on every tile of "Deed plan.MAP"
CAVES: Dict[str, str] = {
    "sw": "Stone wall", "rsw": "Reinforced stone wall",
}
# border ids: two-letter colour + two-letter style, as Deed Planner builds them (bk = black, dl = dotted line)
_BORDER_COLORS = {"be": "Blue", "bk": "Black", "cn": "Cyan", "gn": "Green", "ma": "Magenta", "oe": "Orange", "pe": "Purple",
                  "pk": "Pink", "rd": "Red", "we": "White", "yw": "Yellow"}
_BORDER_STYLES = {"l": "line", "dl": "dotted line", "zl": "zigzag line"}


def unknown_label(ident: str) -> str:
    return "Unknown (id %s)" % (ident if ident else "none")


def ground_known(gid: str) -> bool:
    return gid in GROUNDS


def ground_name(gid: str) -> str:
    g = GROUNDS.get(gid)
    return g[0] if g else unknown_label(gid)


def ground_color(gid: str) -> Optional[str]:
    """Sampled texture colour, or None for an unknown id (the caller hatches it)."""
    g = GROUNDS.get(gid)
    return g[1] if g else None


def object_name(oid: str) -> str:
    return OBJECTS.get(oid, unknown_label(oid))


def wall_name(wid: str) -> str:
    return WALLS.get(wid, unknown_label(wid))


def roof_name(rid: str) -> str:
    return ROOFS.get(rid, unknown_label(rid))


def floor_name(fid: str) -> str:
    return FLOORS.get(fid, unknown_label(fid))


def cave_name(cid: str) -> str:
    return CAVES.get(cid, unknown_label(cid))


def border_name(bid: str) -> str:
    if len(bid) > 2 and bid[:2] in _BORDER_COLORS and bid[2:] in _BORDER_STYLES:
        return "%s %s" % (_BORDER_COLORS[bid[:2]], _BORDER_STYLES[bid[2:]])
    return unknown_label(bid)
