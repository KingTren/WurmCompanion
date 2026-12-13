"""Deed upkeep calculator.

Rates from Wurmpedia "Settlement" (https://www.wurmpedia.com/index.php/Settlement), checked 2026-12-10:
- Upkeep cost per tile for settlement: 20 iron coins.
- Upkeep cost per tile for a perimeter: 5 iron coins.  "The first 5 tiles around a settlement deed are free perimeter."
- Guard monthly salary: Freedom = 1 silver each; Epic starts at 1 silver and adds 0.5 silver for each additional guard
  (1 guard 1s, 2 guards 2.5s, 3 guards 4.5s: Wurmpedia "Spirit templar" and the Settlement page's templar section, checked
  2026-12-13; the Settlement page's summary table still says "Epic = 3 silver", which the two detailed sections contradict).
- Minimum 1 silver per month.
- Citizens: "maximum being the number of deed tiles divided by 11"; with "Unlimited citizens", "while you are above the
  maximum amount of citizens upkeep is doubled".
- "Upkeep money is taken from the village funds every 8 real-life minutes."
- "For purposes of upkeep, a month is 30 days."  The page does not say whether those are Wurm or real days, so the
  calculator does not convert a fund into days left.

Units are irons (100 i = 1 copper, 10,000 i = 1 silver, 1,000,000 i = 1 gold).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

TILE_UPKEEP = 20
PERIMETER_UPKEEP = 5
FREE_PERIMETER = 5             # first 5 tiles of perimeter are free
GUARD_UPKEEP = 10_000          # 1 silver per guard per month (Freedom; first Epic guard)
MINIMUM_UPKEEP = 10_000        # 1 silver / month floor
CITIZENS_PER_TILES = 11        # citizen limit = deed tiles / 11
SOURCE = "Rates: Wurmpedia Settlement and Spirit templar pages (tile 20i, perimeter 5i beyond 5 free tiles, server-specific guard salary, minimum 1s)."


def citizen_limit(width: int, height: int) -> int:
    return deed_tiles(width, height) // CITIZENS_PER_TILES


@dataclass
class UpkeepEstimate:
    tiles: int
    perimeter_tiles: int         # paid perimeter tiles (beyond the free 5)
    guards: int
    citizens: int
    citizen_limit: int
    tile_cost: int
    perimeter_cost: int
    guard_cost: int
    subtotal: int
    doubled: bool
    monthly: int                 # after floor and doubling, irons / upkeep-month
    monthly_label: str
    real_days_left: Optional[float]
    wurm_days_left: Optional[float]
    notes: list
    estimate: bool = False


def deed_tiles(width: int, height: int) -> int:
    return max(0, int(width)) * max(0, int(height))


def perimeter_tiles(width: int, height: int, perimeter: int, free: int = FREE_PERIMETER) -> int:
    """Paid tiles in a perimeter of width ``perimeter`` around a W x H deed: the ring beyond the first ``free`` tiles."""
    w, h, p = max(0, int(width)), max(0, int(height)), max(0, int(perimeter))
    free = max(0, int(free))
    if p <= free or w <= 0 or h <= 0:
        return 0
    return (w + 2 * p) * (h + 2 * p) - (w + 2 * free) * (h + 2 * free)


def guard_cost(guards: int, server_type: str = "freedom", ladder: bool = False) -> tuple[int, str]:
    """Monthly guard salary in irons. Epic guards cost 1s, 1.5s, 2s, ...; Freedom costs 1s each."""
    n = max(0, int(guards))
    if n == 0:
        return 0, "no guards"
    if str(server_type).lower() == "epic":
        total = sum(GUARD_UPKEEP + (i * 5_000) for i in range(n))
        return total, "%d Epic guards (1s, then +50c each)" % n
    return n * GUARD_UPKEEP, "%d × 1s (%s)" % (n, "Freedom" if str(server_type).lower() == "freedom" else "custom / unverified")


def format_irons(n: int) -> str:
    n = max(0, int(n))
    g, n = divmod(n, 1_000_000)
    s, n = divmod(n, 10_000)
    c, i = divmod(n, 100)
    parts = []
    if g:
        parts.append("%dg" % g)
    if s:
        parts.append("%ds" % s)
    if c:
        parts.append("%dc" % c)
    if i or not parts:
        parts.append("%di" % i)
    return ", ".join(parts)


def estimate(width: int, height: int, perimeter: int = 0, guards: int = 0, citizens: int = 0,
             citizen_limit: Optional[int] = None, fund_irons: int = 0, free_perimeter: int = FREE_PERIMETER,
             ladder: bool = False, unlimited_citizens: bool = False, server_type: str = "freedom") -> UpkeepEstimate:
    tiles = deed_tiles(width, height)
    peri = perimeter_tiles(width, height, perimeter, free_perimeter)
    tcost = tiles * TILE_UPKEEP
    pcost = peri * PERIMETER_UPKEEP
    gcost, gnote = guard_cost(guards, server_type)
    sub = tcost + pcost + gcost
    limit = globals()["citizen_limit"](width, height) if citizen_limit is None else max(0, int(citizen_limit))
    notes = ["Rates: Wurmpedia Settlement. Tile 20i; perimeter 5i beyond 5 free tiles; 1s minimum.", gnote]
    doubled = False
    if unlimited_citizens and limit > 0 and citizens > limit:
        sub *= 2
        doubled = True
        notes.append("Upkeep doubled: %d citizens is above the limit of %d (deed tiles / 11)." % (citizens, limit))
    monthly = max(sub, MINIMUM_UPKEEP)
    if monthly == MINIMUM_UPKEEP and sub < MINIMUM_UPKEEP:
        notes.append("Monthly cost raised to the 1s minimum.")
    return UpkeepEstimate(tiles, peri, guards, citizens, limit, tcost, pcost, gcost, sub, doubled,
                          monthly, format_irons(monthly), None, None, notes, False)
