"""Animal Husbandry: examining / smiling at the same animal again never duplicates it and never blanks known data.
Synthetic log lines and invented names only."""
from __future__ import annotations

import json
import os
import time

import pytest

from wurmcompanion.core import animal_husbandry as ah

T0 = time.mktime((2026, 6, 1, 12, 0, 0, 0, 0, -1))

FULL = ["Horses like this one have many uses.",
        "He has been branded by and belongs to the settlement of Oakmill.",
        "He is being taken care of by Rowan.",
        "He is very strong and has a good reserve of fat.",
        "It will fight fiercely. It has a strong body.",
        "He has a total of 95 trait points.",
        "His colour is grey.",
        "His mother is the venerable fat Daisy. His father is the old fat Bram."]
PARTIAL = ["Horses like this one have many uses.", "He has a total of 95 trait points."]
MARE = ["Horses like this one have many uses.",
        "She is being taken care of by Rowan.",
        "She has a total of 80 trait points.",
        "You make an educated guess that she will give birth in 6 days, 9 hours.",
        "Her colour is black.",
        "Her mother is the old fat Hazel. Her father is the aged fat Comet."]
MARE_LATER = ["Horses like this one have many uses.", "She has a total of 80 trait points.", "Her colour is black."]


def ex(dt, lines):
    return [(dt + i * 0.5, s) for i, s in enumerate(lines)]


def build(lines, finish=True):
    hub = ah.AnimalHusbandry("")
    for dt, s in lines:
        hub.scanner.feed(T0 + dt, s)
    if finish:
        hub.scanner.finish()
    return hub


def rows(hub):
    return hub.animals()


def one(hub, name):
    got = [a for a in hub.animals() if a["name"].lower() == name.lower()]
    assert len(got) == 1, [(a["id"], a["name"]) for a in hub.animals()]
    return got[0]


def check_star(a, parents=True, traits=True):
    assert a["sex"] == "male" and a["species"] == "horse" and a["colour"] == "grey"
    assert a["brand"] == "Oakmill" and a["care"] == "Rowan" and a["trait_points"] == 95 and a["age"] == "aged"
    if parents:
        assert a["mother"] == "Daisy" and a["father"] == "Bram"
    if traits:
        assert a["traits"] == ["fight_fiercely", "strong_body"]


SMILE = "You smile at the aged fat Star."


def test_smile_examine_repeated_many_times_is_one_row():
    lines = []
    for k in range(4):
        lines += [(k * 3600, SMILE)] + ex(k * 3600 + 1, FULL)
    hub = build(lines)
    assert len(rows(hub)) == 1
    check_star(one(hub, "Star"))


@pytest.mark.parametrize("gap", [30, 121, 600, 86400 * 3])
def test_reexamine_without_a_fresh_smile_updates_the_named_animal(gap):
    hub = build([(0, SMILE)] + ex(1, FULL) + ex(gap, PARTIAL))
    assert len(rows(hub)) == 1
    check_star(one(hub, "Star"))


def test_partial_reexamine_never_blanks_parents_colour_brand_care_traits():
    hub = build([(0, SMILE)] + ex(1, FULL) + [(900, SMILE)] + ex(901, PARTIAL) + ex(2000, PARTIAL))
    assert len(rows(hub)) == 1
    check_star(one(hub, "Star"))


def test_smile_after_examining_names_that_examine():
    hub = build(ex(0, FULL) + [(6, SMILE)])
    assert len(rows(hub)) == 1
    a = one(hub, "Star")
    assert a["name_source"] == "confirmed" and a["mother"] == "Daisy" and a["colour"] == "grey"


def test_examine_then_smile_then_smile_and_examine_later_is_one_row():
    hub = build(ex(0, FULL) + [(6, SMILE)] + [(600, SMILE)] + ex(601, PARTIAL))
    assert len(rows(hub)) == 1
    a = one(hub, "Star")
    assert a["mother"] == "Daisy" and a["care"] == "Rowan"


def test_examine_smile_examine_order_with_smile_between_two_unnamed_examines():
    hub = build(ex(0, FULL) + [(6, SMILE)] + ex(20, PARTIAL))
    assert [a["name"] for a in rows(hub)] == ["Star"]


def test_live_smile_after_examine_is_linked_once_the_window_passes():
    hub = build(ex(0, FULL) + [(6, SMILE)], finish=False)
    hub.scanner._close_block()
    hub.scanner.settle_now(T0 + 10)
    assert [a["name_source"] for a in rows(hub)] == ["unnamed"]        # still waiting: the smile may belong to a next examine
    hub.scanner.settle_now(T0 + 200)
    assert [(a["name"], a["name_source"]) for a in rows(hub)] == [("Star", "confirmed")]


def test_smile_at_a_player_after_an_examine_does_not_name_the_animal():
    hub = build(ex(0, FULL) + [(6, "You smile at Bob.")])
    assert [a["name_source"] for a in rows(hub)] == ["unnamed"]


def test_repeated_unnamed_examines_of_the_same_animal_share_one_row():
    hub = build(ex(0, FULL) + ex(300, FULL) + ex(900, FULL))
    assert len(rows(hub)) == 1


def test_unnamed_examines_of_different_animals_stay_separate():
    other = [s.replace("95", "60").replace("grey", "brown").replace("Daisy", "Hazel") for s in FULL]
    hub = build(ex(0, FULL) + ex(300, other))
    assert len(rows(hub)) == 2


def test_reexamine_without_smile_does_not_merge_when_details_disagree():
    hub = build([(0, SMILE)] + ex(1, FULL) + ex(600, MARE))
    names = sorted(a["name"] for a in rows(hub))
    assert len(names) == 2 and "Star" in names
    check_star(one(hub, "Star"))


def test_case_differences_and_collar_do_not_create_duplicates():
    hub = build([(0, "You smile at the aged fat Star 'Blue'.")] + ex(1, FULL)
                + [(600, "You smile at the aged fat STAR.")] + ex(601, FULL)
                + [(1200, "You smile at the aged fat star 'Blue'.")] + ex(1201, PARTIAL))
    assert len(rows(hub)) == 1
    a = one(hub, "Star")
    assert a["brand_name"] == "Blue"
    check_star(a)


def test_pregnancy_is_kept_when_a_later_examine_has_no_pregnancy_line():
    hub = build([(0, "You smile at the aged fat Bessie.")] + ex(1, MARE)
                + [(86400, "You smile at the aged fat Bessie.")] + ex(86401, MARE_LATER)
                + ex(90000, MARE_LATER))
    assert len(rows(hub)) == 1
    a = one(hub, "Bessie")
    assert a["pregnant_estimate"] == "6 days, 9 hours" and a["mother"] == "Hazel" and a["care"] == "Rowan"


def _write_logs(d, blocks):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "_Event.2026-06.txt"), "w", encoding="utf-8") as f:
        f.write("Logging started 2026-06-01\n")
        for hms, lines in blocks:
            for s in lines:
                f.write("[%s] %s\n" % (hms, s))


def test_user_notes_herd_and_rename_survive_repeated_examines_and_restarts(tmp_path):
    logs = str(tmp_path / "logs")
    p = str(tmp_path / "ah.json")
    _write_logs(logs, [("10:00:00", [SMILE] + FULL)])
    hub = ah.AnimalHusbandry(p)
    hub.backfill(logs)
    hub.add_herd("Breeding")
    hub.move_to_herd(["log:star"], "Breeding")
    hub.edit_animal("log:star", notes="keep for breeding", name="Comet")
    _write_logs(logs, [("10:00:00", [SMILE] + FULL), ("12:00:00", FULL), ("13:00:00", [SMILE] + PARTIAL)])
    hub2 = ah.AnimalHusbandry(p)
    hub2.backfill(logs)
    rs = hub2.animals()
    assert len(rs) == 1
    a = rs[0]
    assert a["name"] == "Comet" and a["notes"] == "keep for breeding" and a["herd"] == "Breeding"
    assert a["mother"] == "Daisy" and a["traits"] == ["fight_fiercely", "strong_body"]


def test_unnamed_ids_are_stable_when_older_logs_disappear(tmp_path):
    logs = str(tmp_path / "logs")
    p = str(tmp_path / "ah.json")
    mare_short = ["Horses like this one have many uses.", "She has a total of 40 trait points.", "Her colour is brown."]
    os.makedirs(logs)
    with open(os.path.join(logs, "_Event.2026-05.txt"), "w", encoding="utf-8") as f:
        f.write("Logging started 2026-05-01\n" + "".join("[10:00:%02d] %s\n" % (i, s) for i, s in enumerate(mare_short)))
    _write_logs(logs, [("10:30:00", [SMILE] + FULL)])
    hub = ah.AnimalHusbandry(p)
    hub.backfill(logs)
    un = [a for a in hub.animals() if a["id"].startswith("unnamed:")]
    assert len(un) == 1
    stable = un[0]["id"]
    assert stable.count(":") == 2
    hub.edit_animal(stable, name="Bessie", notes="brown mare")
    os.remove(os.path.join(logs, "_Event.2026-05.txt"))
    hub2 = ah.AnimalHusbandry(p)
    hub2.backfill(logs)
    assert stable not in [a["id"] for a in hub2.animals()]
    assert not any(a["name"] == "Bessie" for a in hub2.animals())
    assert one(hub2, "Star")["notes"] == ""


def test_legacy_positional_unnamed_edits_are_mapped_once_and_kept(tmp_path):
    logs = str(tmp_path / "logs")
    p = str(tmp_path / "ah.json")
    mare_short = ["Horses like this one have many uses.", "She has a total of 40 trait points.", "Her colour is brown."]
    os.makedirs(logs)
    with open(os.path.join(logs, "_Event.2026-05.txt"), "w", encoding="utf-8") as f:
        f.write("Logging started 2026-05-01\n" + "".join("[10:00:%02d] %s\n" % (i, s) for i, s in enumerate(mare_short)))
    _write_logs(logs, [("10:30:00", [SMILE] + FULL)])
    with open(p, "w", encoding="utf-8") as f:                      # saved by an earlier version
        json.dump({"animals": {"unnamed:1": {"name": "Bessie", "notes": "brown mare"}}}, f)
    hub = ah.AnimalHusbandry(p)
    hub.backfill(logs)
    b = one(hub, "Bessie")
    assert b["notes"] == "brown mare" and b["colour"] == "brown"
    assert hub.user["legacy_unnamed"]["unnamed:1"] == b["id"]
    os.remove(os.path.join(logs, "_Event.2026-05.txt"))
    hub2 = ah.AnimalHusbandry(p)
    hub2.backfill(logs)
    assert not any(a["name"] == "Bessie" for a in hub2.animals())     # not moved onto another animal
    assert one(hub2, "Star")["notes"] == ""
