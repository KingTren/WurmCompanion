"""Animals tab: examining the same named creature again updates its row instead of adding a new one."""
from wurmcompanion.core import journal as j

T0 = 1_760_000_000.0
UNNAMED = "(unnamed - smile at it before examining)"


def examine(an, ts, lines):
    for s in lines:
        an.line(ts, s)


HORSE_A = ["Horses like this one have many uses.",
           "He has been branded by and belongs to the settlement of Elmrest.",
           "He is being taken care of by Corin.",
           "He is very strong and has a good reserve of fat.",
           "He could use some grooming.",
           "He has a total of 95 trait points.",
           "His colour is grey."]
HORSE_A2 = ["Horses like this one have many uses.",
            "He has been branded by and belongs to the settlement of Elmrest.",
            "He is being taken care of by Dorn.",
            "He is very strong and has a good reserve of fat.",
            "He could use some grooming.",
            "He has a total of 96 trait points.",
            "His colour is grey.",
            "His mother is the venerable fat Ashwind. His father is the old fat Stormhoof."]


def test_named_animal_examined_again_updates_the_row():
    an = j.Animals()
    an.line(T0, "You smile at the aged fat Easttari.")
    examine(an, T0 + 1, HORSE_A)
    assert len(an.records) == 1 and an.records[0]["name"] == "Easttari"
    an.line(T0 + 3600, "You smile at the aged fat Easttari.")
    examine(an, T0 + 3601, HORSE_A2)
    an.line(T0 + 3700, "You feel the presence of Vynora.")
    assert len(an.records) == 1
    r = an.records[0]
    assert r["name"] == "Easttari" and r["ts"] == T0 + 3601          # last seen refreshed
    assert r["traits"] == 96 and r["care"] == "Dorn"                  # changed details refreshed
    assert r["mother"] == "Ashwind" and r["father"] == "Stormhoof" and r["colour"] == "grey"


def test_reexamine_without_smiling_again_within_the_hint_window_is_still_one_row():
    an = j.Animals()
    an.line(T0, "You smile at the aged fat Warman.")
    examine(an, T0 + 1, HORSE_A)
    examine(an, T0 + 4, HORSE_A)                                     # examined again 3 s later, no new smile
    an.line(T0 + 60, "The water is refreshing and it cools you down.")
    assert [r["name"] for r in an.records] == ["Warman"]
    assert an.records[0]["ts"] == T0 + 4


def test_two_named_animals_stay_two_rows_and_case_does_not_matter():
    an = j.Animals()
    an.line(T0, "You smile at the aged fat Easttari.")
    examine(an, T0 + 1, HORSE_A)
    an.line(T0 + 20, "You smile at the aged fat Warman.")
    examine(an, T0 + 21, HORSE_A)
    an.line(T0 + 40, "You smile at the aged fat easttari.")
    examine(an, T0 + 41, HORSE_A2)
    an.line(T0 + 100, "You leave Elmrest.")
    assert sorted(r["name"].lower() for r in an.records) == ["easttari", "warman"]
    assert an.records[-1]["traits"] == 96


def test_unnamed_animals_keep_separate_rows():
    an = j.Animals()
    examine(an, T0, HORSE_A)
    examine(an, T0 + 300, HORSE_A)
    an.line(T0 + 400, "You leave Elmrest.")
    assert len(an.records) == 2 and all(r["name"] == UNNAMED for r in an.records)


def test_existing_duplicates_collapse_once_keeping_the_latest_details():
    an = j.Animals()
    base = {"sex": "male", "species": "horse", "brand": "", "care": "", "colour": "", "mother": "", "father": "", "due": ""}
    an.records = [dict(base, ts=1.0, name="Easttari", traits=90, colour="grey"),
                  dict(base, ts=2.0, name=UNNAMED, traits=50),
                  dict(base, ts=3.0, name="Warman", traits=70),
                  dict(base, ts=4.0, name="easttari", traits=95, care="Corin"),
                  dict(base, ts=5.0, name=UNNAMED, traits=50)]
    an.collapse_named()
    assert [(r["name"], r["ts"]) for r in an.records] == [(UNNAMED, 2.0), ("Warman", 3.0), ("easttari", 4.0), (UNNAMED, 5.0)]
    last = an.records[2]
    assert last["traits"] == 95 and last["care"] == "Corin" and last["colour"] == "grey"   # older detail kept when newer is empty
    again = list(an.records)
    an.collapse_named()
    assert an.records == again                                       # idempotent


def test_hub_backfill_collapses_named_duplicates(tmp_path):
    logs = tmp_path / "logs"; logs.mkdir()
    rows = ["Logging started 2026-12-12"]
    for hms in ("15:48:15", "16:48:15", "17:48:15"):
        rows.append("[%s] You smile at the aged fat Easttari." % hms)
        rows += ["[%s] %s" % (hms, s) for s in HORSE_A]
    (logs / "_Event.2026-12.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    hub = j.JournalHub(str(tmp_path / "journal.json"))
    hub.backfill(str(logs))
    assert len(hub.animals.records) == 1 and hub.animals.records[0]["name"] == "Easttari"
