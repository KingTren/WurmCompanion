"""Several characters watched at the same time in one Wurm Companion window.  Invented names only."""
from __future__ import annotations

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import characters
from wurmcompanion.controller import CompanionController
from wurmcompanion.settings import CompanionSettings


def make_wurm(tmp_path, names):
    root = tmp_path / "wurm"
    for n in names:
        d = root / "players" / n / "logs"
        d.mkdir(parents=True)
        (d / ("_Event.%s.txt" % time.strftime("%Y-%m"))).write_text("Logging started %s\n" % time.strftime("%Y-%m-%d"),
                                                                    encoding="utf-8")
    return str(root)


def settings_for(tmp_path, wurm, character, watched=None):
    p = tmp_path / "settings.json"
    data = {"wurm_dir": wurm, "character": character}
    if watched is not None:
        data["watched_characters"] = watched
    p.write_text(json.dumps(data), encoding="utf-8")
    return CompanionSettings.load(str(p)), str(p)


def ctl_for(tmp_path, names=("Alice", "Bob"), character="Alice", watched=None):
    wurm = make_wurm(tmp_path, names)
    s, sp = settings_for(tmp_path, wurm, character, watched)
    return CompanionController(s, save=True, settings_path=sp), wurm, sp


# ------------------------------------------------------------------ settings
def test_old_settings_seed_watched_characters(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"character": "Alice", "wurm_dir": "x"}), encoding="utf-8")
    s = CompanionSettings.load(str(p))
    assert s.character == "Alice" and s.watched_characters == ["Alice"]


def test_watched_list_always_contains_the_shown_character(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"character": "Bob", "watched_characters": ["Alice", "alice", ""]}), encoding="utf-8")
    s = CompanionSettings.load(str(p))
    assert s.watched_characters == ["Bob", "Alice"]
    s.save(str(p))
    assert json.loads(p.read_text())["watched_characters"] == ["Bob", "Alice"]


# ------------------------------------------------------------------ storage / migration
def test_legacy_files_are_copied_for_the_original_character_only(tmp_path):
    root = tmp_path / "data"
    (root / "tools").mkdir(parents=True)
    (root / "tools" / "timers.json").write_text('{"timers": [1]}', encoding="utf-8")
    (root / "tools" / "journal.json").write_text('{"deliveries": {"a": 1}}', encoding="utf-8")
    (root / "animal_husbandry.json").write_text('{"herds": ["Default herd", "Mine"]}', encoding="utf-8")
    owner = characters.legacy_owner(str(root), "Alice")
    assert owner == "Alice"
    a = characters.prepare_character_dir("Alice", str(root))
    b = characters.prepare_character_dir("Bob", str(root))
    assert (open(os.path.join(a, "tools", "timers.json")).read()) == '{"timers": [1]}'
    assert os.path.isfile(os.path.join(a, "tools", "journal.json"))
    assert os.path.isfile(os.path.join(a, "animal_husbandry.json"))
    assert not os.path.exists(os.path.join(b, "tools", "timers.json"))
    assert not os.path.exists(os.path.join(b, "animal_husbandry.json"))
    assert os.path.isfile(root / "tools" / "timers.json")            # legacy files are kept
    assert characters.legacy_owner(str(root), "Bob") == "Alice"      # recorded once
    assert characters.safe_name("Alice") != characters.safe_name("Bob")
    assert "/" not in characters.safe_name("a/b") and "\\" not in characters.safe_name("a\\b")


def test_controller_keeps_existing_data_for_single_character_upgrade(tmp_path):
    data = tmp_path
    (data / "tools").mkdir()
    (data / "animal_husbandry.json").write_text(json.dumps({"herds": ["Default herd", "Breeding"]}), encoding="utf-8")
    ctl, wurm, sp = ctl_for(tmp_path, character="Alice")
    try:
        assert "Breeding" in ctl.animal_husbandry.herds
        assert ctl.watched_characters() == ["Alice"]
    finally:
        ctl.shutdown()


# ------------------------------------------------------------------ live bundles
def test_each_watched_character_has_its_own_live_bundle_and_switching_keeps_others_running(tmp_path):
    ctl, wurm, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    try:
        ctl.start_services()
        assert sorted(b.name for b in ctl.bundles.values()) == ["Alice", "Bob"]
        alice, bob = ctl.bundle("Alice"), ctl.bundle("Bob")
        assert alice.tools is not bob.tools and alice.journal is not bob.journal
        assert alice.animal_husbandry is not bob.animal_husbandry
        assert alice.tailer is not None and bob.tailer is not None
        assert ctl.tools is alice.tools or ctl.tools._target() is alice.tools
        bob_tailer = bob.tailer
        assert ctl.set_active_character("Bob")
        assert ctl.settings.character == "Bob"
        assert ctl.tools._target() is bob.tools and ctl.journal._target() is bob.journal and ctl.animal_husbandry._target() is bob.animal_husbandry
        assert bob.tailer is bob_tailer and alice.tailer is not None
        assert json.loads(open(sp, encoding="utf-8").read())["character"] == "Bob"
        assert not ctl.set_active_character("Tester")
    finally:
        ctl.shutdown()


def test_background_character_events_update_its_own_data(tmp_path):
    from wurmcompanion.core.events import parse_line
    ctl, wurm, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    try:
        bob = ctl.bundle("Bob")
        for line in ("[10:00:00] You smile at the aged fat Star.",
                     "[10:00:01] Horses like this one have many uses.",
                     "[10:00:02] He has a total of 95 trait points.",
                     "[10:00:03] His colour is grey.",
                     "[10:00:04] His mother is Daisy. His father is Bram."):
            ev = parse_line(line, "event")
            if ev is not None:
                ctl._on_event(bob, ev)
        bob.animal_husbandry.scanner.finish()
        assert [a["name"] for a in bob.animal_husbandry.animals()] == ["Star"]
        assert ctl.animal_husbandry.animals() == []                 # Alice (shown) is untouched
        assert bob.event_count == 5 and ctl.event_count == 0
    finally:
        ctl.shutdown()


def test_alerts_are_tagged_only_when_several_characters_are_watched(tmp_path):
    ctl, wurm, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    got = []
    ctl.alert_listeners.append(lambda t, x: got.append(t))
    try:
        ctl.bundle("Bob").tools._alert_fired("Timer: Forge fuel", "", False, True)
        ctl.bundle("Alice").tools._alert_fired("Timer: Forge fuel", "", False, True)
        assert got == ["[Bob] Timer: Forge fuel", "[Alice] Timer: Forge fuel"]
        ctl.set_watched_characters(["Alice"], "Alice")
        got.clear()
        ctl.bundle("Alice").tools._alert_fired("Timer: Forge fuel", "", False, True)
        assert got == ["Timer: Forge fuel"]
        assert ctl.bundle("Bob") is None
    finally:
        ctl.shutdown()


def test_manage_accounts_adds_and_removes_watched_characters(tmp_path):
    ctl, wurm, sp = ctl_for(tmp_path)
    try:
        ctl.start_services()
        assert ctl.watched_characters() == ["Alice"]
        ctl.set_watched_characters(["Alice", "Bob"], "Alice")
        assert ctl.watched_characters() == ["Alice", "Bob"] and ctl.bundle("Bob").tailer is not None
        saved = json.loads(open(sp, encoding="utf-8").read())
        assert saved["watched_characters"] == ["Alice", "Bob"]
        ctl.set_watched_characters(["Bob"], "Bob")
        assert ctl.watched_characters() == ["Bob"] and ctl.settings.character == "Bob"
        assert ctl.bundle("Alice") is None
    finally:
        ctl.shutdown()


def test_log_source_apply_replaces_single_character_but_adds_when_several_are_watched(tmp_path):
    ctl, wurm, sp = ctl_for(tmp_path, names=("Alice", "Bob", "Tester"))
    try:
        chk = ctl.switch_log_source(wurm, "Bob", save=False)
        assert chk.ok and ctl.watched_characters() == ["Bob"]
        ctl.set_watched_characters(["Bob", "Alice"], "Bob")
        chk = ctl.switch_log_source(wurm, "Tester", save=False)
        assert chk.ok and sorted(ctl.watched_characters()) == ["Alice", "Bob", "Tester"]
        assert ctl.settings.character == "Tester"
    finally:
        ctl.shutdown()


def test_per_character_animal_husbandry_files_do_not_mix(tmp_path):
    ctl, wurm, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    try:
        a, b = ctl.bundle("Alice").animal_husbandry, ctl.bundle("Bob").animal_husbandry
        assert a.path != b.path and a.path and b.path
        a.add_animal("Star")
        a.edit_animal(a.by_name("Star")["id"], notes="Alice's horse")
        assert b.by_name("Star") is None
        b.add_animal("Star")
        assert b.by_name("Star")["notes"] == ""
    finally:
        ctl.shutdown()


def test_header_switcher_and_manage_dialog(qapp, tmp_path):
    from wurmcompanion.window import CompanionWindow
    ctl, wurm, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    w = CompanionWindow(ctl)
    try:
        w.show(); qapp.processEvents()
        sw = w.accounts
        sw.refresh()
        assert [p.text() for p in sw.pills] == ["Alice", "Bob"]
        assert [p.isChecked() for p in sw.pills] == [True, False]
        sw.pills[1].click(); qapp.processEvents()
        assert ctl.settings.character == "Bob"
        from wurmcompanion.core.gui.accounts import ManageAccountsDialog
        dlg = ManageAccountsDialog(ctl, w)
        assert sorted(cb.text() for cb in dlg.boxes) == ["Alice", "Bob"]
        assert sorted(dlg.selected()) == ["Alice", "Bob"]
        dlg.close()
    finally:
        w.close()
        ctl.shutdown()


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
