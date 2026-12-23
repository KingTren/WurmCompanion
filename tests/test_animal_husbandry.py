"""Animal Husbandry: log parsing, herds, advisor, import/export and the tab (synthetic lines, invented names only)."""
from __future__ import annotations

import csv
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import animal_husbandry as ah

T0 = time.mktime((2026, 6, 1, 12, 0, 0, 0, 0, -1))


def scan(lines):
    sc = ah.LogScanner()
    for dt, s in lines:
        sc.feed(T0 + dt, s)
    return sc.finish()


def by_name(sc, name):
    for a in sc.animals.values():
        if a["name"].lower() == name.lower():
            return a
    return None


EXAMINE_CLOVER = [
    (5, "Horses like this one have many uses."),
    (5, "She has been branded by and belongs to the settlement of Oakmill."),
    (5, "She is being taken care of by Rowan."),
    (5, "She is very strong and has a good reserve of fat."),
    (5, "She could use some grooming."),
    (5, "She has a total of 65 trait points."),
    (5, "Her colour is ebony black."),
    (5, "Her mother is the venerable fat Daisy 'Red'. Her father was Bram."),
]


# ------------------------------------------------------------------ names
def test_normalize_parent_names_strip_age_condition_and_brand():
    assert ah.normalize_name("the venerable fat Daisy 'Red'") == "Daisy"
    assert ah.normalize_name("aged fat Honeycomb 'Blue's 5s Rare'") == "Honeycomb"
    assert ah.normalize_name("Bram") == "Bram"
    assert ah.normalize_name("young foal Thistle") == "Thistle"
    assert ah.prefixes_of("the adolescent fat Bramble") == ("adolescent", ["fat"])


def test_smile_gives_a_confirmed_name_and_leading_gives_an_inferred_one():
    sc = scan([(0, "You smile at the aged fat Clover.")] + EXAMINE_CLOVER)
    a = by_name(sc, "Clover")
    assert a is not None and a["name_source"] == "confirmed" and a["age"] == "aged" and "fat" in a["tags"]
    sc = scan([(0, "You start leading the aged fat Clover 'Blue'.")] + EXAMINE_CLOVER)
    a = by_name(sc, "Clover")
    assert a["name_source"] == "inferred" and a["brand_name"] == "Blue"


def test_name_hint_window_is_120_seconds_and_mount_lines_count():
    sc = scan([(0, "You mount on the mature fat Bramble as the driver.")] + [(d + 100, s) for d, s in EXAMINE_CLOVER])
    assert by_name(sc, "Bramble") is not None
    sc = scan([(0, "You mount on the mature fat Bramble as the driver.")] + [(d + 200, s) for d, s in EXAMINE_CLOVER])
    assert by_name(sc, "Bramble") is None
    assert any(a["name_source"] == "unnamed" for a in sc.animals.values())
    sc = scan([(0, "You leave the aged fat Thistle.")] + [(d + 10, s) for d, s in EXAMINE_CLOVER])
    assert by_name(sc, "Thistle") is not None


def test_examine_details_species_sex_colour_parents_brand_care_points():
    sc = scan([(0, "You smile at the aged fat Clover.")] + EXAMINE_CLOVER)
    a = by_name(sc, "Clover")
    assert a["species"] == "horse" and a["sex"] == "female" and a["trait_points"] == 65
    assert a["colour"] == "ebony black" and a["brand"] == "Oakmill" and a["care"] == "Rowan"
    assert a["mother"] == "Daisy" and a["father"] == "Bram"


def test_individual_trait_sentences_are_captured_when_the_log_has_them():
    sc = scan([(0, "You smile at the mature Sorrel."),
               (2, "Horses like this one have many uses."),
               (2, "It has a strong body. It can carry more than average. It looks unusually strong and healthy."),
               (2, "He has a total of 75 trait points.")])
    a = by_name(sc, "Sorrel")
    assert set(a["traits"]) == {"strong_body", "carry_more", "strong_and_healthy"} and a["traits_seen"]
    assert len(ah.TRAIT_CATALOG) >= 44
    assert ah.TRAITS["very_unmotivated"]["negative"] and not ah.TRAITS["lightning_movement"]["negative"]


def test_foal_examine_sets_foal_age_and_species():
    sc = scan([(0, "You hug the Thistle."), (1, "A small bright white unicorn foal with a budding horn."),
               (1, "He has a total of 35 trait points.")])
    a = by_name(sc, "Thistle")
    assert a["age"] == "young foal" and a["species"] == "unicorn" and a["name_source"] == "confirmed"


# ------------------------------------------------------------------ breeding, pregnancy, births, deaths
def test_breeding_links_pregnancy_estimate_marks_female_and_male_cooldown():
    lines = [(0, "You smile at the aged fat Clover.")] + EXAMINE_CLOVER + [
        (20, "You smile at the mature fat Bramble."), (25, "Horses like this one have many uses."),
        (25, "He has a total of 55 trait points."),
        (40, "You start leading the mature fat Bramble."),
        (45, "The mature fat Bramble and the aged fat Clover 'Blue' get intimate."),
        (75, "You guess that she might give birth in 8 days."),
    ]
    sc = scan(lines)
    f, m = by_name(sc, "Clover"), by_name(sc, "Bramble")
    assert f["pregnant_estimate"] == "8 days" and f["pregnant_until"] == pytest.approx(T0 + 75 + 8 * 86400)
    assert f["pregnant_mate"] == "Bramble"
    assert m["not_in_mood_until"] == pytest.approx(T0 + 45 + 45 * 60)
    assert sc.breedings[0]["female"] == "Clover" and sc.breedings[0]["male"] == "Bramble"


def test_pregnancy_estimate_in_examine_and_birth_clears_it():
    sc = scan([(0, "You smile at the aged fat Clover.")] + EXAMINE_CLOVER[:6] + [
        (5, "You predict she will give birth in 6 days, 9 hours."),
        (6, "Her colour is grey."),
        (5000, "The aged fat Clover gives birth to a foal!"),
    ])
    a = by_name(sc, "Clover")
    assert a["pregnant_until"] == 0 and a["last_birth"] == T0 + 5000
    assert a["not_in_mood_until"] == pytest.approx(T0 + 5000 + 86400)
    assert sc.births[0]["mother"] == "Clover"


def test_failed_breeding_death_and_tending():
    sc = scan([(0, "You smile at the mature fat Bramble."), (3, "He has a total of 55 trait points."),
               (10, "The mature fat Bramble and the aged fat Clover get intimate."),
               (12, "The mature fat Bramble shys away and interrupts the action."),
               (20, "You have now tended to mature fat Bramble and he seems pleased."),
               (30, "You smile at the aged fat Clover."), (33, "She has a total of 20 trait points."),
               (40, "The aged fat Clover is dead. R.I.P.")])
    assert by_name(sc, "Bramble")["not_in_mood_until"] == pytest.approx(T0 + 12 + 45 * 60)
    assert by_name(sc, "Bramble")["last_groomed"] == T0 + 20
    assert "dead" in by_name(sc, "Clover")["tags"]
    sc = scan([(0, "You smile at the aged fat Clover."), (3, "She has a total of 20 trait points."),
               (40, "You bury the corpse of aged fat Clover.")])
    assert "dead" in by_name(sc, "Clover")["tags"]


# ------------------------------------------------------------------ store: herds, edits, persistence
@pytest.fixture
def hub(tmp_path):
    return ah.AnimalHusbandry(str(tmp_path / ah.FILE_NAME), clock=lambda: T0 + 100)


def _demo(hub):
    sc = hub.scanner
    rows = [
        ("Clover", "female", "aged", 65, "Daisy", "Bram", ["strong_body"]),
        ("Bramble", "male", "mature", 55, "Daisy", "Sorrel", ["carry_more"]),
        ("Thistle", "male", "aged", 80, "Fern", "Moss", ["strong_body", "carry_more"]),
        ("Sorrel", "female", "mature", 40, "", "", []),
    ]
    for name, sex, age, pts, mo, fa, traits in rows:
        a = ah.new_animal("log:" + name.lower(), name)
        a.update(sex=sex, age=age, trait_points=pts, mother=mo, father=fa, traits=traits, species="horse",
                 name_source="confirmed")
        sc.animals[a["id"]] = a
    return {a["name"]: a["id"] for a in hub.animals()}


def test_herd_crud_move_and_persistence(hub, tmp_path):
    ids = _demo(hub)
    assert hub.herds == [ah.DEFAULT_HERD]
    assert hub.add_herd("Pasture") and not hub.add_herd("pasture")
    hub.move_to_herd([ids["Clover"]], "Pasture")
    assert hub.animal(ids["Clover"])["herd"] == "Pasture"
    assert hub.rename_herd("Pasture", "Meadow") and hub.animal(ids["Clover"])["herd"] == "Meadow"
    hub.set_active_herd("Meadow")
    assert not hub.delete_herd(ah.DEFAULT_HERD)
    assert hub.delete_herd("Meadow") and hub.animal(ids["Clover"])["herd"] == ah.DEFAULT_HERD
    again = ah.AnimalHusbandry(str(tmp_path / ah.FILE_NAME))
    assert again.herds == [ah.DEFAULT_HERD]


def test_active_herd_is_used_for_newly_discovered_animals(hub):
    hub.add_herd("North")
    hub.set_active_herd("North")
    _demo(hub)
    assert {a["herd"] for a in hub.animals()} == {"North"}
    mid = hub.add_animal("Bram")
    assert hub.animal(mid)["herd"] == "North"


def test_edit_tags_cooldown_mates_merge_and_reload(hub, tmp_path):
    ids = _demo(hub)
    hub.edit_animal(ids["Clover"], notes="keep", name="Clover II")
    hub.set_tag(ids["Sorrel"], "sold", True)
    hub.set_not_in_mood(ids["Thistle"], 3600)
    hub.set_mates(ids["Clover"], ids["Thistle"])
    assert hub.merge(ids["Bramble"], ids["Sorrel"])
    again = ah.AnimalHusbandry(str(tmp_path / ah.FILE_NAME), clock=lambda: T0 + 100)
    again.scanner = hub.scanner
    a = again.animal(ids["Clover"])
    assert a["notes"] == "keep" and a["name"] == "Clover II" and a["mate"] == ids["Thistle"]
    assert again.animal(ids["Thistle"])["not_in_mood_until"] == pytest.approx(T0 + 100 + 3600)
    names = [x["name"] for x in again.animals()]
    assert "Sorrel" not in names and "Bramble" in names
    again.set_not_in_mood(ids["Thistle"], 0)
    assert again.animal(ids["Thistle"])["not_in_mood_until"] == 0


# ------------------------------------------------------------------ advisor
def test_inbreeding_parent_child_and_siblings_not_cousins():
    a = {"name": "Clover", "mother": "Daisy", "father": "Bram"}
    assert ah.inbreeding_relation(a, {"name": "Daisy", "mother": "", "father": ""}) == "parent/child"
    assert ah.inbreeding_relation(a, {"name": "Bramble", "mother": "the aged Daisy 'Blue'", "father": "Moss"}) == "siblings"
    assert ah.inbreeding_relation(a, {"name": "Thistle", "mother": "Fern", "father": "Moss"}) == ""


def test_advisor_scores_filters_and_points_only(hub):
    ids = _demo(hub)
    res = hub.advise(ids["Clover"], now=T0)
    names = [r["animal"]["name"] for r in res]
    assert "Sorrel" not in names                          # same sex
    top = {r["animal"]["name"]: r for r in res}
    assert top["Bramble"]["inbreeding"] == "siblings" and top["Bramble"]["value"] == float("-inf")
    assert top["Thistle"]["status"] == "ok" and top["Thistle"]["value"] == 65 + 80   # all trait weights start at 0
    assert res[0]["animal"]["name"] == "Thistle"
    hub.set_options(discard_inbreeding=False)
    r = {x["animal"]["name"]: x for x in hub.advise(ids["Clover"], now=T0)}["Bramble"]
    assert r["status"] == "ok" and r["value"] == 65 + 55 - 5
    hub.set_not_in_mood(ids["Thistle"], 3600)
    r = {x["animal"]["name"]: x for x in hub.advise(ids["Clover"], now=T0 + 100)}["Thistle"]
    assert r["status"] == "skipped" and "not in mood" in r["reasons"]


def test_advisor_uses_trait_values_bad_weight_and_unique_bonus(hub):
    ids = _demo(hub)
    hub.edit_animal(ids["Thistle"], traits=["strong_body", "carry_more", "very_unmotivated"])
    p = hub.preset("Default")
    p["weights"].update(strong_body=4, carry_more=5, very_unmotivated=-3)
    p["prefer_unique"] = True
    p["unique_weight"] = 3
    hub.save_preset("Default", p)
    r = {x["animal"]["name"]: x for x in hub.advise(ids["Clover"], now=T0)}["Thistle"]
    # strong body twice (both parents) 8, unique carry_more 5 + bonus (5*3-5)=10, bad -3, points 145
    assert r["value"] == pytest.approx(8 + 5 + 10 - 3 + 145)
    assert "carry_more" in r["combined"]


def test_presets_templates(hub):
    hub.save_preset("Mine", ah.default_preset())
    hub.apply_template("Mine", "Speed")
    assert hub.preset("Mine")["weights"]["lightning_movement"] == 4
    assert hub.preset("Mine")["weights"]["very_unmotivated"] == -3
    assert not hub.delete_preset("Default") and hub.delete_preset("Mine")


# ------------------------------------------------------------------ import / export
GRANGER = """<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<Herd OriginalHerdName="Old herd">
  <Creature>
    <Name>aged fat Fern 'Gold'</Name>
    <Father>Moss</Father>
    <Mother>the venerable Daisy</Mother>
    <Traits><Trait TraitId="4">It has a strong body</Trait><Trait TraitId="12">It looks very unmotivated</Trait></Traits>
    <NotInMoodUntil></NotInMoodUntil>
    <PregnantUntil></PregnantUntil>
    <GroomedOn></GroomedOn>
    <Gender>female</Gender>
    <CaredBy></CaredBy>
    <InspectSkill>50</InspectSkill>
    <Age>Aged</Age>
    <CreatureColorId>d:EbonyBlack</CreatureColorId>
    <Comments>from the old tool</Comments>
    <Tags>fat</Tags>
    <BrandedFor></BrandedFor>
  </Creature>
</Herd>
"""


def test_granger_xml_import_and_csv_export(hub, tmp_path):
    p = tmp_path / "herd.xml"
    p.write_text(GRANGER, encoding="utf-8")
    herd, n = hub.import_granger_xml(str(p))
    assert herd == "Old herd" and n == 1
    a = hub.by_name("Fern")
    assert a["sex"] == "female" and a["age"] == "aged" and a["mother"] == "Daisy" and a["father"] == "Moss"
    assert set(a["traits"]) == {"strong_body", "very_unmotivated"} and a["colour"] == "ebony black"
    assert a["herd"] == "Old herd" and "fat" in a["tags"] and a["notes"] == "from the old tool"
    out = tmp_path / "herd.csv"
    assert hub.export_csv(str(out), "Old herd") == 1
    rows = list(csv.reader(open(out, encoding="utf-8")))
    assert rows[0][0] == "Name" and rows[1][0] == "Fern" and "Strong body" in rows[1][6]


def test_granger_import_rejects_other_xml(hub, tmp_path):
    p = tmp_path / "x.xml"
    p.write_text("<Other/>", encoding="utf-8")
    with pytest.raises(ValueError):
        hub.import_granger_xml(str(p))


def test_backfill_reads_event_logs(hub, tmp_path):
    d = tmp_path / "logs"
    d.mkdir()
    lines = ["Logging started 2026-06-01", "[12:00:00] You smile at the aged fat Clover."]
    lines += ["[12:00:05] " + s for _d, s in EXAMINE_CLOVER]
    (d / "_Event.2026-06.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    hub.backfill(str(d))
    assert hub.by_name("Clover")["trait_points"] == 65


# ------------------------------------------------------------------ UI
@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


class _Ctl:
    def __init__(self, hub):
        self.animal_husbandry = hub
        self.log_dir = ""


def test_tab_smoke_select_advise_and_dialogs(qapp, hub):
    from wurmcompanion.core.gui.animal_husbandry_tab import AnimalHusbandryTab, AnimalDialog, PresetsDialog, HerdsDialog
    ids = _demo(hub)
    tab = AnimalHusbandryTab(_Ctl(hub))
    tab.resize(1200, 700)
    assert tab.table.rowCount() == 4
    tab.selected_id = ids["Clover"]
    tab.refresh(True)
    assert tab.adv.rowCount() == 2
    assert AnimalDialog(hub, hub.animal(ids["Clover"])).values()["name"] == "Clover"
    PresetsDialog(hub).load()
    HerdsDialog(hub).reload()
    tab.side.setCurrentIndex(1)
    tab.side.setCurrentIndex(2)
    tab.close()


def test_new_animals_keep_the_herd_they_were_discovered_in(hub):
    hub.add_herd("North")
    hub.set_active_herd("North")
    ids = _demo(hub)
    hub.set_active_herd(ah.DEFAULT_HERD)
    assert hub.animal(ids["Clover"])["herd"] == "North"
    hub.scanner.animals["log:bram2"] = ah.new_animal("log:bram2", "Bramble II")
    assert hub.animal("log:bram2")["herd"] == ah.DEFAULT_HERD


def test_pregnancy_pages_list_pregnant_females(hub):
    ids = _demo(hub)
    a = hub.scanner.animals[ids["Sorrel"]]
    a["pregnant_until"] = T0 + 3 * 86400
    a["pregnant_estimate"] = "3 days"
    a["pregnant_mate"] = "Thistle"
    names = [x["name"] for x in hub.pregnancies(T0)]
    assert names == ["Sorrel"]
