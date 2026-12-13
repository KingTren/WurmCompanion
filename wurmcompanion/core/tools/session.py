"""Session stats: what happened since the app started (or since Reset) - event counts by type, actions per hour, skill gain,
and 5-minute buckets for a chart.  Memory is bounded (fixed bucket ring)."""
from __future__ import annotations

import collections
import time
from typing import Callable, Deque, Dict, List, Optional, Tuple

from ..events import Event, Kind

BUCKET = 300.0
MAX_BUCKETS = 288                  # 24 h of 5-minute buckets
FINE = 60.0                        # 1-minute buckets, so short sessions can be charted in smaller steps
MAX_FINE = 1440                    # 24 h of 1-minute buckets
MIN_BINS = 6                       # the chart always shows at least this many time bins
MAX_BINS = 24
BIN_CHOICES = (60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400)

ACTION_KINDS = {Kind.MINE_SHARDS: "mined", Kind.MINE_ORE: "mined", Kind.MINE_OTHER: "mined", Kind.IMPROVE_OK: "improved",
                Kind.IMPROVE_FAIL: "damaged", Kind.REPAIR_OK: "repaired", Kind.CRAFT_OK: "crafted", Kind.CRAFT_FAIL: "craft failed",
                Kind.DIG_OK: "dug", Kind.LEVEL_DONE: "levelled", Kind.ITEM_GOT: "picked up"}


class SessionStats:
    def __init__(self, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.reset()

    def reset(self):
        self.started = self.clock()
        self.counts: Dict[str, int] = collections.Counter()
        self.actions: Dict[str, int] = collections.Counter()
        self.skill_gain = 0.0
        self.skill_lines = 0
        self.pms = 0
        self.buckets: Deque[Tuple[float, int, float]] = collections.deque(maxlen=MAX_BUCKETS)   # (start, actions, skill gain)
        self.fine: Deque[Tuple[float, int, float]] = collections.deque(maxlen=MAX_FINE)         # same, 1-minute buckets
        self.stamp = self.clock()

    def _bucket(self, now: float):
        start = now - (now % BUCKET)
        if not self.buckets or self.buckets[-1][0] != start:
            self.buckets.append((start, 0, 0.0))
        fstart = now - (now % FINE)
        if not self.fine or self.fine[-1][0] != fstart:
            self.fine.append((fstart, 0, 0.0))
        return start

    def feed(self, ev: Event):
        now = self.clock()
        if ev.source == "pm":
            self.pms += 1; return
        if ev.kind == Kind.CHAT:
            return
        self.counts[ev.kind.value] += 1
        start = self._bucket(now)
        b = self.buckets[-1]
        if ev.kind in ACTION_KINDS:
            self.actions[ACTION_KINDS[ev.kind]] += 1
            self.buckets[-1] = (start, b[1] + 1, b[2])
            fb = self.fine[-1]; self.fine[-1] = (fb[0], fb[1] + 1, fb[2])
        elif ev.kind == Kind.SKILL_GAIN:
            self.skill_gain += float(ev.data.get("delta", 0)); self.skill_lines += 1
            self.buckets[-1] = (start, b[1], b[2] + float(ev.data.get("delta", 0)))
            fb = self.fine[-1]; self.fine[-1] = (fb[0], fb[1], fb[2] + float(ev.data.get("delta", 0)))
        self.stamp = now

    def hours(self) -> float:
        return max(1e-6, (self.clock() - self.started) / 3600.0)

    def per_hour(self) -> Dict[str, float]:
        h = self.hours()
        return {k: v / h for k, v in self.actions.items()}

    def series(self) -> List[Tuple[float, int, float]]:
        return list(self.buckets)

    def summary(self) -> str:
        h = self.hours()
        acts = sum(self.actions.values())
        return ("%.1f h - %d actions (%.0f/h), %d skill gains (+%.4f), %d private messages" %
                (h, acts, acts / h, self.skill_lines, self.skill_gain, self.pms))


# ---------------------------------------------------------------------------------------------------------------- chart bins
def choose_bin(span: float) -> int:
    """Smallest bin size (seconds) that keeps the number of bins at or below MAX_BINS."""
    for b in BIN_CHOICES:
        if span / b <= MAX_BINS:
            return b
    return BIN_CHOICES[-1]


def chart_bins(started: float, now: float, fine: List[Tuple[float, int, float]],
               coarse: Optional[List[Tuple[float, int, float]]] = None) -> Tuple[int, List[Tuple[float, int, float]]]:
    """Even time bins from the session start to now for the Session chart.

    Returns (bin_seconds, [(bin_start, actions, skill_gain), ...]).  Bins are aligned to the local clock, cover the whole
    session including quiet stretches (zero bins), and there are always at least MIN_BINS of them: a young session is shown
    with empty bins after 'now' rather than one or two edge-hugging bars.  Sessions older than the 1-minute history use the
    5-minute buckets."""
    now = max(now, started)
    span = now - started
    b = choose_bin(max(span, 1.0))
    while span / b < MIN_BINS - 1 and b > BIN_CHOICES[0]:
        smaller = [c for c in BIN_CHOICES if c < b]
        b = smaller[-1]
    # align to local time (bins of an hour or less line up with the clock on screen)
    off = -time.altzone if time.localtime(started).tm_isdst > 0 else -time.timezone
    t0 = started - ((started + off) % b)
    src = list(fine)
    if fine and coarse and fine[0][0] > started + FINE and coarse[0][0] < fine[0][0]:
        src = [c for c in coarse if c[0] < fine[0][0]] + src      # 1-minute history was trimmed: use 5-minute buckets before it
        b = max(b, int(BUCKET))
        t0 = started - ((started + off) % b)
    n = int((now - t0) // b) + 1
    n = max(n, MIN_BINS)
    out = [[t0 + i * b, 0, 0.0] for i in range(n)]
    for ts, a, g in src:
        i = int((ts - t0) // b)
        if 0 <= i < n:
            out[i][1] += a
            out[i][2] += g
        elif i >= n and ts <= now + BUCKET:
            out[-1][1] += a
            out[-1][2] += g
    return b, [(x, a, g) for x, a, g in out]


def fmt_bin(seconds: int) -> str:
    if seconds < 3600:
        return "%d min" % (seconds // 60)
    h = seconds / 3600.0
    return ("%g h" % h)


# ---------------------------------------------------------------------------------------------------------------- labels
ACTION_LABELS = {"mined": "Mined", "improved": "Improved", "damaged": "Damaged an item", "repaired": "Repaired",
                 "crafted": "Crafted", "craft failed": "Crafting failed", "dug": "Dug", "levelled": "Levelled",
                 "picked up": "Picked up an item"}

EVENT_LABELS = {
    "busy": "Too busy", "too_far": "Too far away", "need_closer": "Need to be closer", "cannot_carry": "Cannot carry that",
    "inventory_full": "Inventory full", "encumbered": "Encumbered", "unencumbered": "No longer encumbered",
    "must_rest": "Must rest", "rested": "Rested", "full": "Too full to eat", "ate": "Ate", "drank": "Drank",
    "stop": "Stopped the action", "not_fit": "Doesn't fit", "inspiration": "Inspiration",
    "auto_repeat": "Action repeated", "improve_start": "Started improving", "improve_ok": "Improved",
    "improve_fail": "Damaged an item", "repair_start": "Started repairing", "repair_ok": "Repaired",
    "repair_fail": "Repair failed", "no_repair_needed": "No repair needed", "need_tool": "Needs a tool or material",
    "material_too_low": "Material quality too low", "not_needed": "Not needed", "prospect_nearby": "Prospected nearby",
    "prospect_none": "Prospected: only rock", "prospect_tile": "Prospected this tile", "tile_quality": "Tile quality",
    "flint_here": "Flint found here", "analyse_start": "Started analysing", "analyse_trace": "Analysed: trace found",
    "analyse_end": "Finished analysing", "needs_repair": "Needs repair first", "craft_start": "Started crafting",
    "craft_ok": "Crafted", "craft_soft_fail": "Crafting failed (no loss)", "craft_need": "Crafting needs something",
    "craft_not_enough": "Not enough material", "craft_fail": "Crafting failed", "needs_ground": "Must be on the ground",
    "no_move": "Must not move", "mine_start": "Started mining", "mine_shards": "Mined shards", "mine_ore": "Mined ore",
    "mine_chip": "Chipped rock", "mine_hit_rock": "Hit rock", "wall_soon": "Wall ahead", "no_ceiling": "No ceiling",
    "mine_other": "Mined something else", "wall_breaks": "Wall breaks", "mine_blocked": "Mining blocked",
    "tunnel_block": "Tunnel blocked", "dropshaft_warn": "Dropshaft warning", "mine_abandon": "Mining abandoned",
    "mine_buried": "Cave-in warning", "floor_unstable": "Floor unstable", "cannot_mine": "Cannot mine there",
    "dead": "Died", "tool_broken": "Tool broken", "not_bulk": "Not a bulk item", "bulk_move_start": "Started moving bulk",
    "not_hot": "Not hot enough", "forge_hot": "Forge at full heat", "forge_fading": "Forge fading",
    "not_holding": "Not holding the lump", "dig_start": "Started digging", "dig_ok": "Dug", "level_start": "Started levelling",
    "level_done": "Levelled", "flat": "Already flat", "raise": "Raised ground", "assemble": "Assembled",
    "cannot_level": "Cannot level", "dig_blocked": "Digging blocked", "pack_start": "Started packing", "pack_done": "Packed",
    "item_got": "Picked up an item", "selected": "Quantity selected", "range_pole": "Range pole reading",
    "skill_gain": "Skill gain", "skill_loss": "Skill loss", "pm": "Private message", "chat": "Chat message", "wurm_time": "Wurm time",
    "pray_start": "Started praying", "pray_ok": "Prayed", "pray_cooldown": "Prayer cooldown",
    "meditate_start": "Started meditating", "meditate_ok": "Meditated", "meditate_cooldown": "Meditation cooldown",
    "animal_tend": "Tended an animal",
    "creature_intimate": "Creature news", "birth_guess": "Birth guess", "sermon_end": "Sermon ended",
    "settlement_disbanded": "Settlement disbanded", "settlement_founded": "Settlement founded",
    "bank_balance": "Bank balance", "marks": "Marks", "rift_points": "Rift points", "bank_now": "Bank balance changed",
    "bank_empty": "Bank empty", "fish_cast": "Cast the line", "fish_nibble": "Fish nibbled", "fish_hook": "Hooked a fish",
    "fish_fight": "Fish fighting", "fish_catch": "Caught a fish", "fish_escape": "Fish escaped", "fish_nothing": "Caught nothing",
    "fish_line_snap": "Line snapped", "fish_stop": "Stopped fishing", "fish_missing": "Missing bait or hook",
    "fish_shallow": "Water too shallow", "fish_blocked": "Cannot fish", "farm_prepare_start": "Started cultivating",
    "farm_prepared": "Field cultivated", "farm_sow_start": "Started sowing", "farm_sow_ok": "Sowed",
    "farm_sow_already": "Already sown", "farm_tend_start": "Started tending a field", "farm_tend_ok": "Field tended",
    "farm_tend_already": "Field already tended", "farm_harvest_start": "Started harvesting", "farm_harvest_ok": "Harvested",
    "farm_harvest_early": "Harvested too early", "farm_not_ready": "Not ready to harvest", "farm_plant_start": "Started planting",
    "farm_plant_ok": "Planted", "farm_blocked": "Farming blocked", "unknown": "Other log line",
}


def prettify(raw: str) -> str:
    t = (raw or "").replace("_", " ").replace("-", " ").strip()
    return (t[:1].upper() + t[1:]) if t else "Other log line"


def event_label(raw: str) -> str:
    return EVENT_LABELS.get(raw) or prettify(raw)


def action_label(raw: str) -> str:
    return ACTION_LABELS.get(raw) or prettify(raw)


def fmt_hm(sec: float) -> str:
    sec = max(0, int(sec))
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    return ("%dd %d:%02d" % (d, h, m)) if d else ("%d:%02d" % (h, m))
