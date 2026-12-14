"""Parse Wurm Online client log lines into typed events.

Every pattern below is either documented on Wurmpedia or observed verbatim in the
owner's real _Event/_Skills logs - see docs/game-notes.md.  Lines produced by *other*
players ("Ottocraziac mines some stone shards.") deliberately do not match: only
"You ..." / system lines are used as signals.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

LINE_RE = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]\s?(.*?)\s*$")


class Kind(str, Enum):
    # generic
    BUSY = "busy"                      # You're too busy.
    TOO_FAR = "too_far"
    NEED_CLOSER = "need_closer"
    CANNOT_CARRY = "cannot_carry"
    INVENTORY_FULL = "inventory_full"
    ENCUMBERED = "encumbered"
    UNENCUMBERED = "unencumbered"
    MUST_REST = "must_rest"
    RESTED = "rested"
    FULL = "full"                      # You are so full, you cannot possibly eat anything else.
    ATE = "ate"                        # The X tastes royal, noble, and utterly delicious!
    DRANK = "drank"                    # The water is refreshing and it cools you down.
    STOP = "stop"                      # You stop mining/digging...
    NOT_FIT = "not_fit"                # The X doesn't fit.
    INSPIRATION = "inspiration"
    AUTO_REPEAT = "auto_repeat"        # After you finish X you will start X again.
    # improving / repairing
    IMPROVE_START = "improve_start"
    IMPROVE_OK = "improve_ok"
    IMPROVE_FAIL = "improve_fail"      # "You damage the X."
    REPAIR_START = "repair_start"
    REPAIR_OK = "repair_ok"
    REPAIR_FAIL = "repair_fail"        # "You fail to repair the low stone wall."  (real log; only seen on a wall)
    NO_REPAIR_NEEDED = "no_repair_needed"
    NEED_TOOL = "need_tool"            # names the material/tool the NEXT improve needs (see _NEED_RULES)
    MATERIAL_TOO_LOW = "material_too_low"   # "The lump is too low quality to improve the branding iron."  (real log)
    LUMP_TOO_LOW = "material_too_low"       # alias: the lump is the case seen in the logs
    NOT_NEEDED = "not_needed"
    # ore finding (Map tab).  VERIFIED in the owner's logs: PROSPECT_NEARBY, PROSPECT_TILE, TILE_QUALITY, FLINT_HERE.
    # UNVERIFIED there (wording from Wurmpedia "Analyse" + public parser tests): PROSPECT_NONE, ANALYSE_*.
    PROSPECT_NEARBY = "prospect_nearby"     # There is iron (normal quality) and iron (good quality) nearby.
    PROSPECT_NONE = "prospect_none"         # There is only rock nearby. / You find only rock here.
    PROSPECT_TILE = "prospect_tile"         # You would mine iron ore here.
    TILE_QUALITY = "tile_quality"           # It is of acceptable quality.   (follows PROSPECT_TILE)
    FLINT_HERE = "flint_here"               # You will find flint here!
    ANALYSE_START = "analyse_start"         # You start to analyse the shard.
    ANALYSE_TRACE = "analyse_trace"         # You notice a slight trace of iron ore (south of west).
    ANALYSE_END = "analyse_end"             # You finish analysing the shard.          # "The X does not need the touch of some water."  -> that tool is wrong
    NEEDS_REPAIR = "needs_repair"      # "You'll need to repair the forge before you try to improve it."
    # crafting
    CRAFT_START = "craft_start"
    CRAFT_OK = "craft_ok"
    CRAFT_SOFT_FAIL = "craft_soft_fail"
    CRAFT_NEED = "craft_need"
    CRAFT_NOT_ENOUGH = "craft_not_enough"
    CRAFT_FAIL = "craft_fail"          # "You fail miserably with the slate brick."  (real log: material is lost)
    NEEDS_GROUND = "needs_ground"      # "The large anvil needs to be on the ground when used."  (real log)
    NO_MOVE = "no_move"                # "You must not move while doing that." / "You may not move right now."  (real log)
    # mining
    MINE_START = "mine_start"
    MINE_SHARDS = "mine_shards"
    MINE_ORE = "mine_ore"
    MINE_CHIP = "mine_chip"
    MINE_HIT_ROCK = "mine_hit_rock"
    WALL_SOON = "wall_soon"
    NO_CEILING = "no_ceiling"
    MINE_OTHER = "mine_other"          # "You mine some pink crystals."  (real log: any other yield)
    WALL_BREAKS = "wall_breaks"        # "The wall breaks!"  (real log)
    MINE_BLOCKED = "mine_blocked"      # "There is no space to mine here. Clear the area first."  (real log)
    TUNNEL_BLOCK = "tunnel_block"
    # vein mining.  W = wording from Wurmpedia 'Mining' (not seen in the owner's logs yet); V = verified in his logs.
    DROPSHAFT_WARN = "dropshaft_warn"  # W: "You hear falling rocks from the other side of the wall. A deep shaft will probably emerge."
    MINE_ABANDON = "mine_abandon"      # W: "The ground sounds strangely hollow and brittle. You have to abandon the mining operation."
    MINE_BURIED = "mine_buried"        # W: "The cave wall looks very unstable and dirt flows in. You would be buried alive"
    FLOOR_UNSTABLE = "floor_unstable"  # W: "Lowering the floor further would make the cavern unstable ..."
    # Mining stop lines.  DEAD / CANNOT_MINE use the game's stock wording.
    # TOOL_BROKEN: MethodsItems "falls apart with a crash" / "has been destroyed"; worn-out wording included.
    CANNOT_MINE = "cannot_mine"        # "You can't mine there." / "You cannot mine in a building." and similar
    DEAD = "dead"                      # "You are dead." / "You died but were instantly healed."
    TOOL_BROKEN = "tool_broken"        # "The pickaxe falls apart with a crash." / worn out / has been destroyed
    NOT_BULK = "not_bulk"              # V: "The source crystal is not a bulk item. The ... can only store non-food bulk items."
    BULK_MOVE_START = "bulk_move_start"  # V: "You start to move slate bricks from one bulk container to another."
    # smithing heat
    NOT_HOT = "not_hot"                # "metal needs to be glowing hot while smithing." (Wurm Unlimited wording)
    FORGE_HOT = "forge_hot"            # "The forge is now burning as hot as it can get."  (real log)
    FORGE_FADING = "forge_fading"      # "The fire within the forge (The Smoke and Hammer) is starting to fade."  (real log)
    NOT_HOLDING = "not_holding"        # "You must be holding the lump to do that."  (real log)
    # digging / levelling
    DIG_START = "dig_start"
    DIG_OK = "dig_ok"
    LEVEL_START = "level_start"
    LEVEL_DONE = "level_done"
    FLAT = "flat"
    RAISE = "raise"
    ASSEMBLE = "assemble"
    CANNOT_LEVEL = "cannot_level"
    DIG_BLOCKED = "dig_blocked"        # steep slope, crowded, can't modify ...
    PACK_START = "pack_start"
    PACK_DONE = "pack_done"
    ITEM_GOT = "item_got"              # "You get a branding iron." (item moved into the inventory)
    SELECTED = "selected"              # "You selected max." (quantity prompt answered)
    RANGE_POLE = "range_pole"          # V (2 lines): "The range pole is 4 tiles North and 2 tiles West of you. Also you appear to be 43 dirt higher ..."
    # skills / chat
    SKILL_GAIN = "skill_gain"
    SKILL_LOSS = "skill_loss"
    PM = "pm"                          # a line in a PM__<name> file (private chat)
    CHAT = "chat"                      # a line in another chat-channel file (_Local, CA_HELP, _Support, ...)
    WURM_TIME = "wurm_time"            # /time or login: "It is 10:55:40 on day of Tears in week 3 of the starfall of Silence in the year of 1148."
    # life / religion lines.  V = verified in the owner's _Event/_Skills logs (2024-09 .. 2026-12).
    # Patterns written from the game's own wording (not copied from other tools).
    PRAY_START = "pray_start"          # V: "You start to pray at the altar of Vynora."
    PRAY_OK = "pray_ok"                # V: "You feel sincere devotion to Vynora."
    PRAY_COOLDOWN = "pray_cooldown"    # V: "You can gain Faith from praying again in 20 minutes, and can do so 4 more times today."
    MEDITATE_START = "meditate_start"  # V: "You start meditating."
    MEDITATE_OK = "meditate_ok"        # V: "You finish your meditation."
    MEDITATE_COOLDOWN = "meditate_cooldown"  # game-reported next eligible meditation time
    ANIMAL_TEND = "animal_tend"        # V: "You have now tended to aged fat Kickerpure and he seems pleased."
    CREATURE_INTIMATE = "creature_intimate"  # wording quoted in Freedom chat, not yet in the owner's _Event
    BIRTH_GUESS = "birth_guess"        # wording quoted in GL-Freedom chat, not yet in the owner's _Event
    SERMON_END = "sermon_end"          # public wording; not yet in the owner's _Event
    # settlement lines (verified in the owner's _Event / Freedom logs).  No coordinates on the line.
    SETTLEMENT_DISBANDED = "settlement_disbanded"  # "The settlement of Port Khalifa has just been disbanded[ by Y]."
    SETTLEMENT_FOUNDED = "settlement_founded"      # "The settlement of X has just been founded by Y."
    # currency (verified in the owner's _Event).  Typed by the player via /balances; we only read the log.
    BANK_BALANCE = "bank_balance"                  # "Bank balance: 55s, 21i"
    MARKS = "marks"                                # "Marks: 36500"
    RIFT_POINTS = "rift_points"                    # "Rift Points: 258"
    BANK_NOW = "bank_now"                          # "New balance: 8 silver and 98 copper." / "Your available money in the bank is now ..."
    BANK_EMPTY = "bank_empty"                      # "You have no money in the bank."
    # fishing / farming.  Own patterns from WU server message wording (reference only).
    # V = verified in the owner's WO _Event logs; U = not yet seen there (flagged in game-notes).
    FISH_CAST = "fish_cast"                # U: "You throw out the line and start fishing." / "You cast the line and start fishing."
    FISH_NIBBLE = "fish_nibble"            # U: "You feel something nibble on the line."
    FISH_HOOK = "fish_hook"                # U: "You hooked a pike." (prefix "You hooked " + name)
    FISH_FIGHT = "fish_fight"              # U: "The fish pulls hard on the line, bending the rod." / splash / tired
    FISH_CATCH = "fish_catch"              # U: "You catch a …" / "You quickly reel in the …" / "You manage to easily reel in the …"
    FISH_ESCAPE = "fish_escape"            # U: "You almost catch something but it escapes." / "The fish breaks loose and swims away."
    FISH_NOTHING = "fish_nothing"          # U: "You did not catch anything!" / "You hooked nothing while reeling in your line."
    FISH_LINE_SNAP = "fish_line_snap"      # U: "The line snaps, and the fish escapes!" / "Your line snapped!!"
    FISH_STOP = "fish_stop"                # U: "You pull in the line and stop fishing." / "You have cancelled your fishing!"
    FISH_MISSING = "fish_missing"          # U: "You are missing a bait!" / "Your rod is missing a fishing hook!"
    FISH_SHALLOW = "fish_shallow"          # U: "The water is too shallow to fish."
    FISH_BLOCKED = "fish_blocked"          # U: "You can't swim and fish at the same time." / too heavily loaded
    FARM_PREPARE_START = "farm_prepare_start"    # V: "You start to cultivate the soil." / U: "You start preparing the field for sowing."
    FARM_PREPARED = "farm_prepared"              # V-ish: "The ground/soil is cultivated and ready to sow now." / U: "The field is now prepared for sowing."
    FARM_SOW_START = "farm_sow_start"            # U: "You start sowing the seeds."
    FARM_SOW_OK = "farm_sow_ok"                  # U: "You sow the wheat seeds." (prefix "You sow the ")
    FARM_SOW_ALREADY = "farm_sow_already"        # U: "You sow the seeds, but the field is already sown and it will have little effect."
    FARM_TEND_START = "farm_tend_start"          # U: "You start removing weeds and otherwise put the field in good order."
    FARM_TEND_OK = "farm_tend_ok"                # U: "The field is now tended." / groomed / looks better
    FARM_TEND_ALREADY = "farm_tend_already"      # U: "The crops are growing nicely and the field is in order already."
    FARM_HARVEST_START = "farm_harvest_start"    # V: "You start to harvest the olive/orange tree / blueberry bush." / U: field
    FARM_HARVEST_OK = "farm_harvest_ok"          # V: "You harvest an orange / some olives / some blueberries from the …" / U: field crop
    FARM_HARVEST_EARLY = "farm_harvest_early"    # U: "You realize you harvested too early. …"
    FARM_NOT_READY = "farm_not_ready"            # V: "The olive/orange tree / rose bush is not ready to be harvested."
    FARM_PLANT_START = "farm_plant_start"        # V: "You start to plant the sprout."
    FARM_PLANT_OK = "farm_plant_ok"              # V: "You plant the sprout." / "You plant the sprout as a hedge."
    FARM_BLOCKED = "farm_blocked"                # V: "The ground here cannot be cultivated." / U: not flat / too deep / harvest full
    UNKNOWN = "unknown"


@dataclass
class Event:
    kind: Kind
    text: str
    source: str = "event"              # event | skills | pm | other
    hms: tuple = (0, 0, 0)
    data: dict = field(default_factory=dict)

    def __str__(self) -> str:
        return "%s %s" % (self.kind.value, self.data or "")


_R = re.compile
# Ordered: first match wins.
_RULES: list[tuple[re.Pattern, Kind, tuple]] = [
    # settlement announcements (Event / Freedom).  Own patterns from the game wording.
    (_R(r"^The settlement of (.+?) has just been disbanded(?: by (.+))?\.$"), Kind.SETTLEMENT_DISBANDED, ("name", "by")),
    (_R(r"^The settlement of (.+?) has just been founded by (.+)\.$"), Kind.SETTLEMENT_FOUNDED, ("name", "by")),
    (_R(r"^Bank balance:\s*(.+)\s*$"), Kind.BANK_BALANCE, ("raw",)),
    (_R(r"^Marks:\s*(\d+)\s*$"), Kind.MARKS, ("count",)),
    (_R(r"^Rift Points:\s*(\d+)\s*$"), Kind.RIFT_POINTS, ("count",)),
    (_R(r"^You have no money in the bank\.$"), Kind.BANK_EMPTY, ()),
    (_R(r"^New balance:\s*(.+?)\.?\s*$"), Kind.BANK_NOW, ("raw",)),
    (_R(r"^Your available money in the bank is now\s+(.+?)\.?\s*$"), Kind.BANK_NOW, ("raw",)),
    # Harmless: an extra queue key while the action queue is already full. Do not count, do not retry-spam.
    (_R(r"^You're too busy\.$"), Kind.BUSY, ()),
    (_R(r"^You are too far away (?:to do that|from .+? now)\.$"), Kind.TOO_FAR, ()),
    (_R(r"^You need to (?:get closer|be closer)\b"), Kind.NEED_CLOSER, ()),
    (_R(r"^You cannot carry that much\.$"), Kind.CANNOT_CARRY, ()),
    (_R(r"^You can not even carry (?:one|any) of those\.$"), Kind.CANNOT_CARRY, ()),
    (_R(r"^You can not even fit (?:one|any) of those\.$"), Kind.NOT_FIT, ()),
    (_R(r"^You must not move while doing that\.$"), Kind.NO_MOVE, ()),
    (_R(r"^You may not move right now\.$"), Kind.NO_MOVE, ()),
    (_R(r"^The (.+?) needs to be on the ground when used\.$"), Kind.NEEDS_GROUND, ("item",)),   # anvil; the crate line has no "when used"
    (_R(r"^The inventory contains too many items already\.$"), Kind.INVENTORY_FULL, ()),
    (_R(r"^You are encumbered and move extremely slow\.$"), Kind.ENCUMBERED, ()),
    (_R(r"^You can now move again\.$"), Kind.UNENCUMBERED, ()),
    (_R(r"^You must rest\.$"), Kind.MUST_REST, ()),
    (_R(r"^You are too mentally exhausted to do that now\.$"), Kind.MUST_REST, ()),
    (_R(r"^You have no fatigue left\.$"), Kind.MUST_REST, ()),
    (_R(r"^You are too exhausted to [\w ]+ now\.$"), Kind.MUST_REST, ()),          # "You are too exhausted to climb now."
    (_R(r"^You feel rested\.$"), Kind.RESTED, ()),
    (_R(r"^You are so full, you cannot possibly eat anything else\.$"), Kind.FULL, ()),
    (_R(r"^The .+ tastes .+[.!](?: It also seems not at all nutritional\.)?$"), Kind.ATE, ()),
    (_R(r"^The water is refreshing and it cools you down\.$"), Kind.DRANK, ()),
    (_R(r"^You stop (\w+(?: \w+)?)\.$"), Kind.STOP, ("what",)),
    (_R(r"^You selected (max|\d+)\.$"), Kind.SELECTED, ("amount",)),
    # heat: wording seen on the Wurm engine ("metal needs to be glowing hot while smithing"); loose on purpose
    (_R(r"(?i)^.*?\b(?:needs? to be|must be|has to be|is not|isn't|aren't|are not)\b.*\b(?:glowing hot|hot enough|glowing)\b"), Kind.NOT_HOT, ()),
    (_R(r"(?i)^(?:the |your )?.*\b(?:is|are) too cold\b"), Kind.NOT_HOT, ()),
    (_R(r"^The (.+?) will not fit in (?:the |a |an )?(.+?)\.?$"), Kind.NOT_FIT, ("item", "container")),   # real log (bulk unit)
    (_R(r"^The (.+?) (?:doesn't|will not) fit\b"), Kind.NOT_FIT, ("item",)),
    (_R(r"^You have a moment of inspiration"), Kind.INSPIRATION, ()),
    # Queue confirmation (not a completed action): "After you finish mining you will start mining again."
    (_R(r"^After you finish (.*?) you will start (.*?)(?: again)?\.$"), Kind.AUTO_REPEAT, ("what", "again")),

    # ---- repairing (documented + observed)
    # Verified (the owner, 2026-12-03): "[20:10:44] You start repairing the pickaxe." then
    # "[20:10:45] You repair the pickaxe." (~1 s later). "[20:11:27] The pickaxe doesn't need repairing." is also success.
    (_R(r"^You start (?:to )?repair(?:ing)? (?:the )?(.+?)\.$"), Kind.REPAIR_START, ("item",)),
    (_R(r"^You repair (?:the )?(.+?)(?: a bit)?\.$"), Kind.REPAIR_OK, ("item",)),
    (_R(r"^You fail to repair (?:the )?(.+?)\.$"), Kind.REPAIR_FAIL, ("item",)),
    (_R(r"^The (.+?) doesn't need repairing\.$"), Kind.NO_REPAIR_NEEDED, ("item",)),

    # ---- improving (observed: improving / chipping / polishing verbs)
    (_R(r"^You start (?:to )?(?:improv(?:e|ing)|chipping|polishing|sharpening|hammering|tempering|"
        r"carving|filing|scraping|sanding|whittling|molding|mallet(?:ing)?) (?:the )?(.+?)\.$"),
     Kind.IMPROVE_START, ("item",)),
    (_R(r"^You improve (?:the )?(.+?)(?: (?:a bit|a little|some|a lot))?\.$"), Kind.IMPROVE_OK, ("item",)),
    (_R(r"^You damage (?:the )?(.+?)(?: (?:a little|a bit|a lot|badly))?\.$"), Kind.IMPROVE_FAIL, ("item",)),
    (_R(r"^(?:The|Your) (.+?) does not need the touch of (?:a |an |some |the )?(.+?)\.$"), Kind.NOT_NEEDED, ("item", "tool")),
    (_R(r"^You'll need to repair (?:the )?(.+?) before you try to improve it\.$"), Kind.NEEDS_REPAIR, ("item",)),
    # real wording is only known for the lump; the same sentence shape is assumed for other materials (UNVERIFIED)
    (_R(r"^The (.+?) is too low quality to improve (?:the )?(.+?)\.$"), Kind.MATERIAL_TOO_LOW, ("tool", "item")),

    # ---- crafting
    (_R(r"^You start to work with the (.+?) on the (.+?)\.$"), Kind.CRAFT_START, ("tool", "target")),
    (_R(r"^You create (?:a |an |some )(.+?)\.$"), Kind.CRAFT_OK, ("item",)),
    (_R(r"^This could very well work next time, but the (.+?) (?:is useless|receives some damage)\.$"),
     Kind.CRAFT_SOFT_FAIL, ("item",)),
    (_R(r"^You almost made it, but the (.+?) is (?:damaged|useless)\.$"), Kind.CRAFT_SOFT_FAIL, ("item",)),
    (_R(r"^You fail miserably with the (.+?)\.$"), Kind.CRAFT_FAIL, ("item",)),
    (_R(r"^(\d+(?:\.\d+)?)(k?g) of (.+?) isn't enough weight to create"), Kind.CRAFT_NOT_ENOUGH, ("kg", "unit", "item")),
    (_R(r"^You need (?!to )(?:a |an |some )?(.+?)\.$"), Kind.CRAFT_NEED, ("item",)),

    # ---- digging / levelling (observed in logs; wiki Digging / Level pages)
    (_R(r"^You start to dig\.$"), Kind.DIG_START, ()),
    (_R(r"^You dig a hole\.$"), Kind.DIG_OK, ()),
    (_R(r"^You start to level(?: the (?:ground|ceiling|floor))?\.$"), Kind.LEVEL_START, ()),
    (_R(r"^You finish leveling\.$"), Kind.LEVEL_DONE, ()),
    (_R(r"^The (?:dirt|ground|sand|\w+) is (?:already )?flat\.$"), Kind.FLAT, ()),
    (_R(r"^You (?:use|drop) (?:some dirt|a heap of sand|a pile of dirt|.+?) to raise the corner\.$"), Kind.RAISE, ()),
    (_R(r"^You raise the ground by dropping (?:some dirt|a pile of dirt|\w+ piles of dirt)\.$"), Kind.RAISE, ()),
    (_R(r"^You assemble (?:some dirt|a heap of sand|an? [\w ]+?|some [\w ]+?) from a corner\.$"), Kind.ASSEMBLE, ()),
    (_R(r"^You cannot level here:"), Kind.CANNOT_LEVEL, ()),
    (_R(r"^You (?:must|need to) be standing (?:on|under) (?:a )?flat \w+(?: to (?:be able to )?level.*)?\.$"), Kind.CANNOT_LEVEL, ()),
    (_R(r"^You need to destroy the .+? before modifying it\.$"), Kind.DIG_BLOCKED, ()),
    (_R(r"^You are not skilled enough to dig in such steep slopes\.$"), Kind.DIG_BLOCKED, ()),
    (_R(r"^Some corners can't be modified"), Kind.DIG_BLOCKED, ()),
    (_R(r"^The area is too crowded with"), Kind.DIG_BLOCKED, ()),
    (_R(r"^You can(?:'t| not|not) (?:level|flatten) at that depth\."), Kind.DIG_BLOCKED, ()),
    (_R(r"^You start to pack the ground\.$"), Kind.PACK_START, ()),
    (_R(r"^The dirt is packed and hard now\.$"), Kind.PACK_DONE, ()),

    # ---- mining (observed)
    (_R(r"^You start to (?:mine|tunnel)(?: (forwards|upwards|downwards|the floor|the ceiling))?\.$"),
     Kind.MINE_START, ("dir",)),
    (_R(r"^You mine some (?:stone |marble |slate |sandstone |rock salt )?shards\.$"), Kind.MINE_SHARDS, ()),
    (_R(r"^You mine some (.*?)ore\.$"), Kind.MINE_ORE, ("metal",)),
    (_R(r"^You mine (?:some |an? )?(.+?)\.$"), Kind.MINE_OTHER, ("what",)),
    (_R(r"^The wall breaks!$"), Kind.WALL_BREAKS, ()),
    (_R(r"^There is no space to mine here[.,] [Cc]lear the area first\.$"), Kind.MINE_BLOCKED, ()),
    (_R(r"^The surrounding area needs to be rock before you mine here\.$"), Kind.MINE_BLOCKED, ()),
    (_R(r"^You can(?:not|'t) mine there\.$"), Kind.CANNOT_MINE, ()),
    (_R(r"^You can(?:not|'t) mine here\.\..*"), Kind.CANNOT_MINE, ()),
    (_R(r"^You cannot mine (?:in a building|next to a building|next to a fence|a floor next to reinforced floors)\.$"), Kind.CANNOT_MINE, ()),
    (_R(r"^You are dead\.$"), Kind.DEAD, ()),
    (_R(r"^You died but were instantly healed\.$"), Kind.DEAD, ()),
    (_R(r"^(?:The|Your) .+ falls apart with a crash\.$"), Kind.TOOL_BROKEN, ()),
    (_R(r"^(?:The|Your) .+ has been destroyed\.$"), Kind.TOOL_BROKEN, ()),
    (_R(r"^(?:The|Your) .+ is worn out(?: and breaks)?\.$"), Kind.TOOL_BROKEN, ()),
    (_R(r"^(?:The|Your) \w[\w ]{0,40}pickaxe breaks\.$"), Kind.TOOL_BROKEN, ()),
    (_R(r"^The rock echoes strangely\."), Kind.TUNNEL_BLOCK, ()),
    (_R(r"^You chip away at the rock\.$"), Kind.MINE_CHIP, ()),
    (_R(r"^You (?:hit rock|see hard rock)\.$"), Kind.MINE_HIT_ROCK, ()),
    (_R(r"^The wall will break soon\.$"), Kind.WALL_SOON, ()),
    (_R(r"^You will soon create an entrance"), Kind.WALL_SOON, ()),
    (_R(r"^You cannot reach the ceiling\.$"), Kind.NO_CEILING, ()),
    (_R(r"^The rock sounds hollow, and you would breach a cave ceiling"), Kind.TUNNEL_BLOCK, ()),
    (_R(r"^The cave walls echo strangely"), Kind.TUNNEL_BLOCK, ()),
    (_R(r"^You can not dig in the solid rock\.$"), Kind.TUNNEL_BLOCK, ()),
    (_R(r"^You hear falling rocks from the other side of the wall\."), Kind.DROPSHAFT_WARN, ()),          # Wurmpedia
    (_R(r"^The ground sounds strangely hollow and brittle\."), Kind.MINE_ABANDON, ()),                    # Wurmpedia
    (_R(r"^The cave wall looks very unstable and dirt flows in\."), Kind.MINE_BURIED, ()),                # Wurmpedia
    (_R(r"^Lowering the floor further would make the cavern unstable"), Kind.FLOOR_UNSTABLE, ()),        # Wurmpedia
    (_R(r"^The (.+?) is not a bulk item\."), Kind.NOT_BULK, ("item",)),                                    # real log
    (_R(r"^You start to move (.+?) from one bulk container to another\.$"), Kind.BULK_MOVE_START, ("what",)),  # real log
    (_R(r"^You must be holding (?:the |a |an |some )?(.+?)(?: to do that)?\.$"), Kind.NOT_HOLDING, ("tool",)),
    (_R(r"^You are not holding (?:the |a |an |some )?(.+?)(?: to do that)?\.$"), Kind.NOT_HOLDING, ("tool",)),
    (_R(r"^The (forge|smelter|oven|kiln|fire|campfire) is now burning as hot as it can get\.$"), Kind.FORGE_HOT, ("what",)),
    (_R(r"^The fire within the (forge|smelter|oven|kiln|campfire)\b.*? is starting to fade\.$"), Kind.FORGE_FADING, ("what",)),
    (_R(r"^You get (.+?)\.$"), Kind.ITEM_GOT, ("what",)),
    # ---- ore finding (Map tab) ----
    (_R(r"^There (?:is|are) (.+?\(.+?quality\).*?) nearby\.$"), Kind.PROSPECT_NEARBY, ("veins",)),
    (_R(r"^(?:There is only rock nearby|You find only rocks? here)\.$"), Kind.PROSPECT_NONE, ()),
    (_R(r"^You would mine (.+?) here\.$"), Kind.PROSPECT_TILE, ("what",)),
    (_R(r"^It is of (poor|acceptable|normal|good|very good|utmost) quality\.?$"), Kind.TILE_QUALITY, ("quality",)),
    (_R(r"^You will find flint here!$"), Kind.FLINT_HERE, ()),
    (_R(r"^The range pole is (.+?) of you\.(?: Also you appear to be (\d+) dirt (higher|lower) than the range pole\.)?$"),
     Kind.RANGE_POLE, ("where", "dirt", "rel")),
    # ---- prayer / meditation / animals (wording from the owner's logs unless noted) ----
    (_R(r"^You start to pray at the altar of (.+)\.$"), Kind.PRAY_START, ("deity",)),
    (_R(r"^You feel sincere devotion to (.+)\.$"), Kind.PRAY_OK, ("deity",)),
    (_R(r"^You can gain Faith from praying again in (\d+) minutes, and can do so (\d+) more times today\.$"),
     Kind.PRAY_COOLDOWN, ("minutes", "left")),
    (_R(r"^You start meditating\.$"), Kind.MEDITATE_START, ()),
    (_R(r"^You finish your meditation\.$"), Kind.MEDITATE_OK, ()),
    (_R(r"^You feel that it will take you a while before you are ready to meditate again\. You can gain skill from meditating again in (.+?)\.$"),
     Kind.MEDITATE_COOLDOWN, ("duration",)),
    (_R(r"^You have now tended to (.+) and (he|she|it) seems pleased\.$"), Kind.ANIMAL_TEND, ("who", "they")),
    (_R(r"^The (.+) and the (.+) get intimate\.$"), Kind.CREATURE_INTIMATE, ("a", "b")),
    (_R(r"^You guess that (he|she|it) might give birth in (.+)\.$"), Kind.BIRTH_GUESS, ("they", "when")),
    (_R(r"^You finish this sermon\.$"), Kind.SERMON_END, ()),

    # ---- fishing (own patterns from WU wording; unverified in the owner's WO logs unless noted)
    (_R(r"^You (?:throw out|cast) the line and start fishing\.$"), Kind.FISH_CAST, ()),
    (_R(r"^You feel something nibble on the line\.$"), Kind.FISH_NIBBLE, ()),
    (_R(r"^You hooked nothing while reeling in your line\.$"), Kind.FISH_NOTHING, ()),
    (_R(r"^You hooked (.+?)\.?$"), Kind.FISH_HOOK, ("what",)),
    (_R(r"^The fish pulls (?:very )?hard on the line(?:, (?:bending the rod|making the rod creak))?\.$"), Kind.FISH_FIGHT, ()),
    (_R(r"^The fish seems tired and you pull in the line a bit\.$"), Kind.FISH_FIGHT, ()),
    (_R(r"^The water splashes as the fish fights in the water\.$"), Kind.FISH_FIGHT, ()),
    (_R(r"^You almost catch something but it escapes\.$"), Kind.FISH_ESCAPE, ()),
    (_R(r"^The fish breaks loose and swims away\.$"), Kind.FISH_ESCAPE, ()),
    (_R(r"^The line snaps, and the fish escapes!$"), Kind.FISH_LINE_SNAP, ()),
    (_R(r"^Your line snapped!!$"), Kind.FISH_LINE_SNAP, ()),
    (_R(r"^You did not catch anything!$"), Kind.FISH_NOTHING, ()),
    (_R(r"^You never cast your line, so caught nothing\.$"), Kind.FISH_NOTHING, ()),
    (_R(r"^You (?:manage to easily|quickly) reel in the (.+?)\.$"), Kind.FISH_CATCH, ("what",)),
    (_R(r"^You catch (.+?)\.$"), Kind.FISH_CATCH, ("what",)),
    (_R(r"^You pull in the line and stop fishing\.$"), Kind.FISH_STOP, ()),
    (_R(r"^You have cancelled your fishing!$"), Kind.FISH_STOP, ()),
    (_R(r"^You are missing (?:a |line, |reel, )(.+?)!$"), Kind.FISH_MISSING, ("what",)),
    (_R(r"^Your (?:rod|pole) is missing (?:a |an )?(.+?)!$"), Kind.FISH_MISSING, ("what",)),
    (_R(r"^The water is too shallow to fish\.$"), Kind.FISH_SHALLOW, ()),
    (_R(r"^You can't swim and fish at the same time\.$"), Kind.FISH_BLOCKED, ()),
    (_R(r"^You (?:are too heavily loaded|wouldn't be able to carry the fish)\. Drop something first\.$"), Kind.FISH_BLOCKED, ()),

    # ---- farming (own patterns from WU wording; V = seen in the owner's WO logs)
    (_R(r"^You start to cultivate the soil\.$"), Kind.FARM_PREPARE_START, ()),  # V (WO)
    (_R(r"^You start preparing the field for sowing\.$"), Kind.FARM_PREPARE_START, ()),  # U (WU wording)
    (_R(r"^The field is now prepared for sowing\.$"), Kind.FARM_PREPARED, ()),
    (_R(r"^The (?:ground|soil) is cultivated and ready to sow now\.$"), Kind.FARM_PREPARED, ()),  # V (soil); U (ground, WU wording)
    (_R(r"^You start sowing the seeds\.$"), Kind.FARM_SOW_START, ()),
    (_R(r"^You sow the seeds, but the field is already sown and it will have little effect\.$"), Kind.FARM_SOW_ALREADY, ()),
    (_R(r"^You sow the (.+?)\.$"), Kind.FARM_SOW_OK, ("what",)),
    (_R(r"^You start to plant the sprout\.$"), Kind.FARM_PLANT_START, ()),  # V
    (_R(r"^You plant the sprout(?: as a hedge)?\.$"), Kind.FARM_PLANT_OK, ()),  # V
    (_R(r"^You start removing weeds and otherwise put the field in good order\.$"), Kind.FARM_TEND_START, ()),
    (_R(r"^The field is now (?:tended|groomed|nicely groomed)\.$"), Kind.FARM_TEND_OK, ()),
    (_R(r"^The field looks better after your tending\.$"), Kind.FARM_TEND_OK, ()),
    (_R(r"^The field is tended\.$"), Kind.FARM_TEND_OK, ()),
    (_R(r"^The crops are growing nicely and the field is in order already\.$"), Kind.FARM_TEND_ALREADY, ()),
    (_R(r"^You start harvesting the field\.$"), Kind.FARM_HARVEST_START, ()),
    (_R(r"^You start to harvest the (.+?)\.$"), Kind.FARM_HARVEST_START, ("what",)),
    (_R(r"^You realize you harvested in perfect time\b(.*)$"), Kind.FARM_HARVEST_OK, ("what",)),
    (_R(r"^You realize you harvested (?:much too early|so early that nothing had a chance to grow here|too early)\b(.*)$"),
     Kind.FARM_HARVEST_EARLY, ("detail",)),
    (_R(r"^The (.+?) is not ready to be harvested\.$"), Kind.FARM_NOT_READY, ("what",)),  # V: olive tree
    (_R(r"^You harvest (.+?)\.$"), Kind.FARM_HARVEST_OK, ("what",)),
    (_R(r"^The ground here cannot be cultivated\.$"), Kind.FARM_BLOCKED, ()),  # V
    (_R(r"^The ground is not flat enough for crops to grow\.$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^The water is too deep\. You cannot sow that crop there\.$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^The water will eat away the field in no time\. You cannot farm there\.$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^The ground cannot be farmed any more\.$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^The ground must be dirt for any plants to grow\.$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^You can't carry the harvest\. It falls to the ground and is ruined!$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^You have no space left in your inventory to put what you harvest\.$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^Your inventory is full\. You would have no space to keep whatever you harvest\.$"), Kind.FARM_BLOCKED, ()),
    (_R(r"^You cannot harvest with that\.$"), Kind.FARM_BLOCKED, ()),

    (_R(r"^You start to analyse the (shard|ore|rock)\.?$"), Kind.ANALYSE_START, ("what",)),
    (_R(r"^You finish analysing the (shard|ore|rock)\.?$"), Kind.ANALYSE_END, ("what",)),
    (_R(r"^You (?:notice|see|spot) an? (?:(slight|faint|minuscule|vague|indistinct) )?trace of "
        r"(?:(poor|acceptable|normal|good|very good|utmost) quality )?(.+?)(?: \((north|south|east|west|northeast|northwest|southeast|southwest|"
        r"(?:north|south) of (?:east|west)|(?:east|west) of (?:north|south)|up|down)\))?\.$"),
     Kind.ANALYSE_TRACE, ("strength", "quality", "ore", "direction")),
]

# Lines that name the tool/material the next improve needs.  Wording is verbatim from real logs (docs/game-notes.md).
# Matched with .search so the same sentence is also recognised inside a long examine line
# ("A metal brand on a sturdy metal shaft. It could be improved with a lump.").
_ART = r"(?:a |an |some |the )?"
_SENT = r"(?:^|(?<=[.!] ))"
_NEED_RULES = [
    # (regex, info)   info=True: the game volunteers the next need (after an improve / on examine); False: reply to our action
    (_R(_SENT + r"(?:The (?P<item>[^.]+?)|It) could be improved with " + _ART + r"(?P<tool>[^.]+?)\."), True),
    (_R(_SENT + r"The (?P<item>[^.]+?) (?:needs? to be|must be) [a-z ]+? (?:with|by) " + _ART + r"(?P<tool>[^.]+?)\."), True),
    (_R(_SENT + r"You need to (?:polish|temper|sharpen|hammer|file|carve|scrape|sand|flatten|smooth) (?:the )?(?P<item>.+?) "
        r"(?:with|by dipping it in|by) " + _ART + r"(?P<tool>[a-z ]+?)(?: while[^.]*)?\."), False),
    (_R(_SENT + r"You will want to [a-z]+ (?:the )?(?P<item>.+?) with " + _ART + r"(?P<tool>[a-z ]+?) to improve it\."), False),
    (_R(_SENT + r"You must use " + _ART + r"(?P<tool>[a-z ]+?) (?:to|on) (?:[a-z ]+? )?(?:the )?(?P<item>[^.]+?) in order to improve it\."), False),
]
_ITEM_TAIL = re.compile(r"\s+(?:has|have) (?:some )?.*$|\s+that$")


_COUNT_WORDS = ("a|an|some|the|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
                "sixteen|seventeen|eighteen|nineteen|twenty|\\d+")
_GOT_SPLIT = re.compile(r",\s*(?:and\s+)?|\s+and\s+(?=(?:" + _COUNT_WORDS + r")\s)")
_GOT_LEAD = re.compile(r"^(?:(?:" + _COUNT_WORDS + r")\s+)+")


def singular(name: str) -> str:
    n = name.strip().lower()
    if n.endswith("ies") and len(n) > 4:
        return n[:-3] + "y"
    if n.endswith("s") and not n.endswith("ss") and len(n) > 3:
        return n[:-1]
    return n


def normalize_item(name: str) -> str:
    """'a small anvil' -> 'small anvil', '4 iron lumps' -> 'iron lump'."""
    return singular(_GOT_LEAD.sub("", name.strip().rstrip(".").lower()))


def parse_got_items(what: str) -> list:
    """Items named by a 'You get ...' line: 'a lump, a small anvil, some ore, and a branding iron' -> 4 normalized names."""
    return [normalize_item(p) for p in _GOT_SPLIT.split(what.strip().rstrip(".")) if p.strip()]


_NUM = {"a": 1, "an": 1, "some": 1, "the": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
        "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
        "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20}


def parse_got_stacks(what: str) -> list:
    """'2 iron lumps, a small anvil' -> [(2, 'iron lump'), (1, 'small anvil')]  (quantity, normalized name)."""
    out = []
    for part in _GOT_SPLIT.split(what.strip().rstrip(".")):
        part = part.strip().lower()
        if not part:
            continue
        first = part.split()[0]
        qty = int(first) if first.isdigit() else _NUM.get(first, 1)
        out.append((qty, normalize_item(part)))
    return out


def parse_need(text: str):
    """-> (item, tool, info) when ``text`` names the material the next improve needs, else None."""
    for rx, info in _NEED_RULES:
        m = rx.search(text)
        if m:
            d = m.groupdict()
            item = re.sub(r"^(?:out |the )+", "", _ITEM_TAIL.sub("", (d.get("item") or "")).strip())
            tool = re.sub(r"\s+to improve(?: it)?$", "", (d["tool"] or "").strip())
            return item, tool, info
    return None


# clients with a locale that uses a decimal comma write "increased by 0,002 to 83,618" (forum, Client Bugs, 2016)
SKILL_RE = re.compile(r"^(?P<skill>[\w' -]+?) (?P<change>increased|decreased) by (?P<delta>\d+(?:[.,]\d+)?) to (?P<value>-?\d+(?:[.,]\d+)?)$")


def skill_number(text: str) -> float:
    """A skill number from a log line or dump, with '.' or ',' as the decimal separator."""
    return float(str(text).strip().replace(",", "."))


CHAT_RE = re.compile(r"^<([^>]+)>\s?(.*)$")


def parse_chat(text: str) -> tuple:
    """('Sender', 'message') from a chat-channel line body '<Sender> message'; ('', text) for lines without a sender
    (e.g. 'Chat opened.' in PM files)."""
    m = CHAT_RE.match(text)
    return (m.group(1).strip(), m.group(2)) if m else ("", text)


def parse_line(raw: str, source: str = "event") -> Optional[Event]:
    """Parse one raw log line.  Returns None for blank / non-log lines."""
    m = LINE_RE.match(raw.rstrip("\r\n"))
    if not m:
        return None
    hms = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    text = m.group(4)
    if source == "skills":
        sm = SKILL_RE.match(text)
        if sm:
            gain = sm.group("change") == "increased"
            return Event(Kind.SKILL_GAIN if gain else Kind.SKILL_LOSS, text, source, hms,
                         {"skill": sm.group("skill"), "delta": skill_number(sm.group("delta")) * (1 if gain else -1),
                          "value": skill_number(sm.group("value"))})
        return Event(Kind.UNKNOWN, text, source, hms)
    if source == "pm":
        sender, msg = parse_chat(text)
        return Event(Kind.PM, text, source, hms, {"sender": sender, "message": msg})
    if source.startswith("chan:"):
        sender, msg = parse_chat(text)
        return Event(Kind.CHAT, text, source, hms, {"sender": sender, "message": msg, "channel": source[5:]})
    if text.startswith("It is ") and "year of" in text:
        from .info.calendar import parse_time_text
        wt = parse_time_text(text)
        if wt:
            return Event(Kind.WURM_TIME, text, source, hms,
                         {"year": wt.year, "starfall": wt.starfall, "week": wt.week + 1, "day": wt.day,
                          "seconds": wt.seconds})
    need = parse_need(text)
    if need and not text.startswith(("You start", "You improve", "You damage")):
        return Event(Kind.NEED_TOOL, text, source, hms,
                     {"item": need[0], "tool": need[1], "info": "1" if need[2] else ""})
    for rx, kind, names in _RULES:
        mm = rx.match(text)
        if mm:
            data = {n: (mm.group(i + 1) or "").strip() for i, n in enumerate(names)}
            if kind == Kind.MEDITATE_COOLDOWN:
                data["seconds"] = parse_duration_seconds(data.get("duration", ""))
            return Event(kind, text, source, hms, data)
    return Event(Kind.UNKNOWN, text, source, hms)


_DURATION_PART = re.compile(r"(\d+)\s*(days?|hours?|minutes?|seconds?)", re.I)


def parse_duration_seconds(text: str) -> int:
    """Convert a game-reported duration such as '2 hours, 30 minutes' to seconds."""
    total = 0
    for amount, unit in _DURATION_PART.findall(text or ""):
        unit = unit.lower()
        scale = 86400 if unit.startswith("day") else 3600 if unit.startswith("hour") else 60 if unit.startswith("minute") else 1
        total += int(amount) * scale
    return total


# ---------------------------------------------------------------- ore-finding helpers (Map tab)
_VEIN_RE = re.compile(r"([a-z][a-z ]*?) \((poor|acceptable|normal|good|very good|utmost|pretty bad) quality\)", re.I)
TRACE_DISTANCE = {"": 1, "slight": 2, "faint": 3, "minuscule": 4, "vague": 5, "indistinct": 6}
QUALITY_RANGE = {"pretty bad": (1, 19), "poor": (20, 29), "acceptable": (30, 39), "normal": (40, 59), "good": (60, 79),
                 "very good": (80, 94), "utmost": (95, 99)}


def prospect_veins(text: str) -> list:
    """'There is iron (normal quality) and silver (good quality) nearby.' -> [('iron','normal'), ('silver','good')]."""
    body = re.sub(r"^There (?:is|are) ", "", text.strip())
    out = []
    for m in _VEIN_RE.finditer(body):
        ore = re.sub(r"^(?:and|,)\s*", "", m.group(1).strip().lower()).strip()
        ore = re.sub(r"\s+ore$", "", ore)
        out.append((ore, m.group(2).lower()))
    return out


_POLE_PART = re.compile(r"(\d+) tiles? (?:straight )?(north|south|east|west)", re.I)


def range_pole_offset(where: str):
    """'4 tiles North and 2 tiles West' -> (dx, dy) = where the POLE is relative to you (x grows east, y grows south):
    (-2, -4).  '5 tiles straight South' -> (0, 5).  None when the text has no direction."""
    dx = dy = 0
    found = False
    for n, d in _POLE_PART.findall(where or ""):
        n, d = int(n), d.lower()
        found = True
        if d == "north":
            dy -= n
        elif d == "south":
            dy += n
        elif d == "east":
            dx += n
        else:
            dx -= n
    return (dx, dy) if found else None


def ore_name(what: str) -> str:
    """'iron ore' -> 'iron', 'stone shards' -> 'rock', 'something, but cannot quite make it out' -> 'unknown'."""
    w = (what or "").strip().lower()
    if w.startswith("something"):
        return "unknown"
    if w in ("stone shards", "rock shards", "rock", "stone"):
        return "rock"
    return re.sub(r"\s+(?:ore|vein|shards?)$", "", w)
