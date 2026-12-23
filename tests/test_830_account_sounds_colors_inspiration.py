"""Per-account alert sounds and colours, and the built-in Moment of Inspiration alert.  Invented names only."""
from __future__ import annotations

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import alarm, characters
from wurmcompanion.core.events import parse_line
from wurmcompanion.core.tools.alerts import AlertRules
from wurmcompanion.controller import CompanionController
from wurmcompanion.settings import CompanionSettings

INSPIRATION = "You have a moment of inspiration..."


def make_wurm(tmp_path, names):
    root = tmp_path / "wurm"
    for n in names:
        d = root / "players" / n / "logs"
        d.mkdir(parents=True)
        (d / ("_Event.%s.txt" % time.strftime("%Y-%m"))).write_text("Logging started %s\n" % time.strftime("%Y-%m-%d"),
                                                                    encoding="utf-8")
    return str(root)


def ctl_for(tmp_path, names=("Alice", "Bob", "Tester"), watched=None, character="Alice"):
    wurm = make_wurm(tmp_path, names)
    sp = tmp_path / "settings.json"
    data = {"wurm_dir": wurm, "character": character}
    if watched is not None:
        data["watched_characters"] = watched
    sp.write_text(json.dumps(data), encoding="utf-8")
    return CompanionController(CompanionSettings.load(str(sp)), save=True, settings_path=str(sp)), str(sp)


# ------------------------------------------------------------------ sounds
def test_presets_exist_and_are_distinct():
    assert alarm.PRESET_ORDER == ["classic", "high_ping", "low_double", "triple_rise", "soft_bell"]
    pats = [tuple(alarm.PRESETS[k]) for k in alarm.PRESET_ORDER]
    assert len(set(pats)) == len(pats)
    assert alarm.PRESETS["classic"] == [(880, 160), (1320, 160)] * 2


def test_sounds_respect_mute(monkeypatch):
    monkeypatch.setattr(alarm, "_muted", True)
    played = []
    alarm.play_sound("high_ping", beep=None).join(1)
    assert alarm.muted()
    monkeypatch.setattr(alarm, "_muted", False)
    monkeypatch.setenv("WC_MUTE", "1")
    assert alarm.muted()


def test_custom_wav_missing_falls_back(tmp_path):
    assert alarm._play_wav(str(tmp_path / "missing.wav")) is False
    txt = tmp_path / "x.txt"; txt.write_text("no")
    assert alarm._play_wav(str(txt)) is False


def test_second_sound_waits_instead_of_being_dropped(monkeypatch):
    monkeypatch.setattr(alarm, "muted", lambda: False)
    started = []
    real = alarm._start_sound

    def fake(preset, wav, beep):
        started.append(preset)
        import threading
        t = threading.Thread(target=lambda: None); t.start(); t.join()
        return t
    monkeypatch.setattr(alarm, "_start_sound", fake)
    import threading
    gate = threading.Event()
    busy = threading.Thread(target=gate.wait, daemon=True); busy.start()
    monkeypatch.setattr(alarm, "_active", busy)
    alarm._pending.clear()
    alarm.play_sound("high_ping")
    alarm.play_sound("low_double")
    assert alarm._pending == [("high_ping", ""), ("low_double", "")]
    gate.set(); busy.join()
    alarm._pending.clear()
    alarm._active = None


def test_auto_assigned_distinct_sounds_and_colors_keep_user_choices(tmp_path):
    ctl, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    try:
        s = ctl.settings
        assert s.character_sounds["Alice"] == "classic" and s.character_sounds["Bob"] == "high_ping"
        assert s.character_colors["Alice"] != s.character_colors["Bob"]
        s.character_sounds["Bob"] = "soft_bell"
        ctl.set_watched_characters(["Alice", "Bob", "Tester"], "Alice")
        assert s.character_sounds["Bob"] == "soft_bell"
        assert len({s.character_sounds[n] for n in ("Alice", "Tester")}) == 2
        assert len({s.character_colors[n] for n in ("Alice", "Bob", "Tester")}) == 3
        saved = json.loads(open(sp, encoding="utf-8").read())
        assert saved["character_sounds"]["Bob"] == "soft_bell"
    finally:
        ctl.shutdown()


def test_old_settings_without_sound_fields_load(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"character": "Alice"}), encoding="utf-8")
    s = CompanionSettings.load(str(p))
    assert s.character_sounds == {} and s.character_colors == {} and s.character_sound_files == {}
    assert characters.sound_for(s, "Alice") == ("classic", "")


def test_each_character_alert_plays_its_own_sound(tmp_path, monkeypatch):
    ctl, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    played = []
    monkeypatch.setattr(alarm, "play_sound", lambda preset, wav="", beep=None: played.append((preset, wav)))
    try:
        ctl.bundle("Alice").tools.sound()
        ctl.bundle("Bob").tools.sound()
        assert played == [("classic", ""), ("high_ping", "")]
    finally:
        ctl.shutdown()


# ------------------------------------------------------------------ inspiration alert
def _fire(rules, text):
    got = []
    rules.notify = lambda title, body, sound, popup: got.append((title, body, sound, popup))
    ev = parse_line("[12:00:00] " + text, "event")
    rules.feed(ev)
    return got


def test_inspiration_rule_is_built_in_and_matches_exact_line():
    rules = AlertRules("")
    r = next(r for r in rules.rules if r.name == "Moment of inspiration")
    assert r.enabled and r.sound and r.popup and r.source == "event"
    got = _fire(rules, INSPIRATION)
    assert got and got[0][0] == "Moment of inspiration" and got[0][2] and got[0][3]
    rules2 = AlertRules("")
    assert _fire(rules2, "You have a moment of doubt.") == []


def test_existing_alerts_file_gets_inspiration_once_without_clobbering(tmp_path):
    p = tmp_path / "alerts.json"
    old = {"version": 1, "rules": [
        {"name": "Private message received", "pattern": "", "source": "pm", "enabled": False, "sound": True, "popup": True,
         "cooldown": 5, "verified": True, "id": "aaa"},
        {"name": "My custom", "pattern": "^Hello", "source": "event", "enabled": True, "sound": False, "popup": True,
         "cooldown": 30, "verified": False, "id": "bbb"}]}
    p.write_text(json.dumps(old), encoding="utf-8")
    rules = AlertRules(str(p))
    names = [r.name for r in rules.rules]
    assert names == ["Private message received", "My custom", "Moment of inspiration"]
    assert rules.rules[0].enabled is False and rules.rules[1].sound is False
    rules.rules = [r for r in rules.rules if r.name != "Moment of inspiration"]
    rules.save()
    again = AlertRules(str(p))
    assert "Moment of inspiration" not in [r.name for r in again.rules]      # removed by the user: stays removed


def test_inspiration_alert_uses_character_sound_and_tagged_popup(tmp_path, monkeypatch):
    ctl, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    played, popups = [], []
    monkeypatch.setattr(alarm, "play_sound", lambda preset, wav="", beep=None: played.append(preset))
    ctl.alert_listeners.append(lambda t, x: popups.append(t))
    try:
        bob = ctl.bundle("Bob")
        ev = parse_line("[12:00:00] " + INSPIRATION, "event")
        bob.tools.alerts.feed(ev)
        assert played == ["high_ping"]
        assert popups == ["[Bob] Moment of inspiration"]
    finally:
        ctl.shutdown()


# ------------------------------------------------------------------ colours UI
@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_switcher_colors_and_tab_badge(qapp, tmp_path):
    from wurmcompanion.window import CompanionWindow
    ctl, sp = ctl_for(tmp_path, watched=["Alice", "Bob"])
    w = CompanionWindow(ctl)
    try:
        w.show(); qapp.processEvents()
        w.accounts.refresh()
        assert len(w.accounts.pills) == 2
        assert all(not p.icon().isNull() for p in w.accounts.pills)
        w.ensure_tools_tab(); w.ensure_journal_tab(); w.ensure_animalhusbandry_tab()
        w.refresh_character_badges()
        badges = w._char_badges
        assert set(badges) == {"Tools", "Journal", "Animal Husbandry"}
        assert all(not b.isHidden() for b in badges.values())
        assert "Viewing: Alice" in badges["Tools"].text()
        ctl.set_active_character("Bob")
        w.refresh_character_badges()
        assert "Viewing: Bob" in badges["Tools"].text()
        from wurmcompanion.core.gui.accounts import ManageAccountsDialog
        dlg = ManageAccountsDialog(ctl, w)
        assert set(dlg.rows) == {"Alice", "Bob", "Tester"}
        assert dlg.rows["Bob"]["sound"].currentData() == "high_ping"
        dlg.close()
    finally:
        w.close(); ctl.shutdown()
