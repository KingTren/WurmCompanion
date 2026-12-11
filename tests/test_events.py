import os
from wurmcompanion.core.events import Kind, parse_line

D = os.path.join(os.path.dirname(__file__), "data")


def p(text, src="event"):
    return parse_line("[12:00:00] " + text, src)


def test_line_format_and_time():
    e = parse_line("[14:35:03] You create a marble brick.")
    assert e.kind == Kind.CRAFT_OK and e.hms == (14, 35, 3) and e.data["item"] == "marble brick"
    assert parse_line("garbage") is None and parse_line("") is None


def test_crafting():
    assert p("You start to work with the stone chisel on the shards.").kind == Kind.CRAFT_START
    e = p("This could very well work next time, but the marble brick is useless.")
    assert e.kind == Kind.CRAFT_SOFT_FAIL and e.data["item"] == "marble brick"
    assert p("This could very well work next time, but the mortar receives some damage.").kind == Kind.CRAFT_SOFT_FAIL
    assert p("You almost made it, but the slate brick is damaged.").kind == Kind.CRAFT_SOFT_FAIL
    e = p("12.5kg of shards isn't enough weight to create a marble slab. Try to combine.")
    assert e.kind == Kind.CRAFT_NOT_ENOUGH and e.data["kg"] == "12.5"
    assert p("You need a slate brick.").kind == Kind.CRAFT_NEED


def test_improve_repair():
    e = p("You start improving the forge.")
    assert e.kind == Kind.IMPROVE_START and e.data["item"] == "forge"
    assert p("You start chipping the forge.").kind == Kind.IMPROVE_START
    assert p("You start polishing the branding iron.").kind == Kind.IMPROVE_START
    e = p("You improve the forge a bit.")
    assert e.kind == Kind.IMPROVE_OK and e.data["item"] == "forge"
    assert p("You improve the branding iron a bit.").data["item"] == "branding iron"
    assert p("You damage the forge a little.").kind == Kind.IMPROVE_FAIL
    assert p("You damage the door.").data["item"] == "door"
    assert p("You start repairing the pickaxe.").kind == Kind.REPAIR_START
    assert p("You start to repair the low stone wall.").kind == Kind.REPAIR_START
    e = p("You repair the low stone wall a bit.")
    assert e.kind == Kind.REPAIR_OK and e.data["item"] == "low stone wall"
    assert p("You repair the pickaxe.").data["item"] == "pickaxe"
    assert p("The large crate doesn't need repairing.").kind == Kind.NO_REPAIR_NEEDED
    # Verified live lines (2026-12-03), including the timestamped forms from _Event:
    for line, kind, item in (
        ("[20:10:44] You start repairing the pickaxe.", Kind.REPAIR_START, "pickaxe"),
        ("[20:10:45] You repair the pickaxe.", Kind.REPAIR_OK, "pickaxe"),
        ("[20:11:27] The pickaxe doesn't need repairing.", Kind.NO_REPAIR_NEEDED, "pickaxe"),
    ):
        ev = parse_line(line)
        assert ev is not None and ev.kind == kind and ev.data.get("item") == item, (line, ev)


def test_need_tool_hints():
    e = p("You need to polish the branding iron with a pelt.")
    assert e.kind == Kind.NEED_TOOL and e.data["tool"] == "pelt" and e.data["item"] == "branding iron"
    e = p("You need to temper the branding iron by dipping it in water while it's hot.")
    assert e.kind == Kind.NEED_TOOL and e.data["tool"] == "water"
    assert p("It could be improved with a log.").data["tool"] == "log"
    assert p("It could be improved with some stone shards.").data["tool"] == "stone shards"
    assert p("It could be improved with a lump.").data["tool"] == "lump"


def test_mining():
    assert p("You start to mine forwards.").data["dir"] == "forwards"
    assert p("You start to mine.").kind == Kind.MINE_START
    assert p("You start to mine the ceiling.").data["dir"] == "the ceiling"
    assert p("You start to tunnel.").kind == Kind.MINE_START
    assert p("You mine some stone shards.").kind == Kind.MINE_SHARDS
    assert p("You mine some shards.").kind == Kind.MINE_SHARDS
    assert p("You mine some ore.").kind == Kind.MINE_ORE
    assert p("You chip away at the rock.").kind == Kind.MINE_CHIP
    assert p("You hit rock.").kind == Kind.MINE_HIT_ROCK
    assert p("The wall will break soon.").kind == Kind.WALL_SOON
    assert p("You cannot reach the ceiling.").kind == Kind.NO_CEILING
    assert p("The rock sounds hollow, and you would breach a cave ceiling. You need to tunnel to proceed.").kind == Kind.TUNNEL_BLOCK
    assert p("After you finish mining you will start mining again.").kind == Kind.AUTO_REPEAT


def test_limits_and_misc():
    assert p("You're too busy.").kind == Kind.BUSY
    assert p("You cannot carry that much.").kind == Kind.CANNOT_CARRY
    assert p("The inventory contains too many items already.").kind == Kind.INVENTORY_FULL
    assert p("You are encumbered and move extremely slow.").kind == Kind.ENCUMBERED
    assert p("You must rest.").kind == Kind.MUST_REST
    assert p("You feel rested.").kind == Kind.RESTED
    assert p("The stone shards doesn't fit.").kind == Kind.NOT_FIT
    assert p("The ore will not fit in the smelter").kind == Kind.NOT_FIT
    assert p("You have a moment of inspiration...").kind == Kind.INSPIRATION
    assert p("You are too far away to do that.").kind == Kind.TOO_FAR
    assert p("You stop mining.").kind == Kind.STOP


def test_other_players_ignored():
    for t in ["Ottocraziac mines some stone shards.", "Ottocraziac improves a hanging lamp (lit) a bit.",
              "Ottocraziac starts repairing a hanging lamp (lit).", "Jennifer starts chipping the smelter."]:
        assert p(t).kind == Kind.UNKNOWN


def test_skills():
    e = parse_line("[16:16:59] Masonry increased by 0.1005 to 60.3185", "skills")
    assert e.kind == Kind.SKILL_GAIN and e.data == {"skill": "Masonry", "delta": 0.1005, "value": 60.3185}
    assert parse_line("[1:00:00] x", "skills") is None


def test_whole_sample_file():
    kinds = [parse_line(l, "event").kind for l in open(os.path.join(D, "_Event.sample.txt")) if l.strip()]
    assert kinds.count(Kind.UNKNOWN) == 2        # the 2 other-player lines
    assert Kind.IMPROVE_OK in kinds and Kind.REPAIR_OK in kinds and Kind.MINE_ORE in kinds


REAL = os.environ.get("WURM_REAL_LOG_DIR")


import pytest


@pytest.mark.skipif(not REAL or not os.path.isdir(REAL or ""), reason="set WURM_REAL_LOG_DIR to run against real logs")
def test_real_logs_parse_without_error_and_cover_most_self_lines():
    import collections
    import glob
    kinds = collections.Counter()
    for f in glob.glob(os.path.join(REAL, "_Event.*.txt")):
        for line in open(f, encoding="utf-8", errors="replace"):
            e = parse_line(line, "event")
            if e:
                kinds[e.kind] += 1
    print("real-log kind counts:", {k.value: v for k, v in kinds.most_common(12)})
    # these appear thousands of times in the owner's real logs and must be recognised
    for k in (Kind.BUSY, Kind.MINE_START, Kind.MINE_SHARDS, Kind.MINE_ORE, Kind.CRAFT_OK, Kind.CRAFT_START,
              Kind.REPAIR_OK, Kind.CANNOT_CARRY, Kind.TOO_FAR):
        assert kinds[k] > 50, k
