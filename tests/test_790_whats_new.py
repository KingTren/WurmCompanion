"""What's new page: the bundled changelog loads from source and from a frozen bundle, and it opens once after an update."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _ctl(tmp_path):
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    s = CompanionSettings()
    ctl = CompanionController(s, save=True, settings_path=str(tmp_path / "settings.json"))
    return ctl


# ------------------------------------------------------------------ loading the changelog
def test_changelog_loads_from_source():
    from wurmcompanion.core import changelog
    p = changelog.find_changelog()
    assert os.path.samefile(p, os.path.join(ROOT, "CHANGELOG.md"))
    text = changelog.load_changelog()
    assert "## 2.4.0" in text


def test_changelog_loads_from_frozen_bundle(tmp_path, monkeypatch):
    from wurmcompanion.core import changelog
    bundle = tmp_path / "mei"
    bundle.mkdir()
    (bundle / "CHANGELOG.md").write_text("# Changelog\n\n## 9.9.9\n\n- frozen copy\n", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    assert os.path.samefile(changelog.find_changelog(), bundle / "CHANGELOG.md")
    assert "frozen copy" in changelog.load_changelog()


def test_changelog_mac_app_resources_fallback(tmp_path, monkeypatch):
    from wurmcompanion.core import changelog
    macos = tmp_path / "WurmCompanion.app" / "Contents" / "MacOS"
    res = tmp_path / "WurmCompanion.app" / "Contents" / "Resources"
    macos.mkdir(parents=True); res.mkdir(parents=True)
    (res / "CHANGELOG.md").write_text("# Changelog\n\n## 9.9.8\n\n- resources copy\n", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    monkeypatch.setattr(sys, "executable", str(macos / "WurmCompanion"))
    assert "resources copy" in changelog.load_changelog()


def test_specs_bundle_the_changelog():
    for spec in ("wurmcompanion.spec", "wurmcompanion-mac.spec"):
        s = open(os.path.join(ROOT, spec), encoding="utf-8").read()
        assert '("CHANGELOG.md", ".")' in s, spec


def test_newest_version_first_even_if_file_order_differs():
    from wurmcompanion.core import changelog
    text = "# Changelog\n\n## 2.3.0\n\n- old\n\n## 2.10.0\n\n- newest\n\n## 2.4.1\n\n- mid\n"
    assert changelog.versions(changelog.ordered_markdown(text)) == ["2.10.0", "2.4.1", "2.3.0"]
    real = changelog.ordered_markdown(changelog.load_changelog())
    vs = changelog.versions(real)
    assert vs == sorted(vs, key=lambda v: tuple(map(int, v.split("."))), reverse=True)


def test_dialog_renders_headings_and_bullets(qapp, tmp_path):
    from wurmcompanion.core.gui.whats_new import WhatsNewDialog
    dlg = WhatsNewDialog(_ctl(tmp_path))
    t = dlg.shown_text()
    assert "2.4.2" in t and "## " not in t and "- New:" not in t
    assert t.index("2.4.2") < t.index("2.4.1") < t.index("2.4.0") < t.index("2.3.1") < t.index("2.0.0")
    assert dlg.c_auto.isChecked()
    dlg.deleteLater()


def test_dialog_without_changelog_file(qapp, tmp_path):
    from wurmcompanion.core.gui.whats_new import WhatsNewDialog
    dlg = WhatsNewDialog(_ctl(tmp_path), text="")
    assert "could not be found" in dlg.shown_text()
    dlg.deleteLater()


# ------------------------------------------------------------------ opening once after an update
def _window(tmp_path, monkeypatch, opened):
    from wurmcompanion.window import CompanionWindow
    w = CompanionWindow(_ctl(tmp_path))
    monkeypatch.setattr(w, "open_whats_new", lambda after_update=False: opened.append(after_update))
    return w


def test_fresh_install_does_not_open(qapp, tmp_path, monkeypatch):
    opened = []
    w = _window(tmp_path, monkeypatch, opened)
    assert w.whats_new_on_start(settings_existed=False) == "record"
    assert opened == []
    from wurmcompanion import __version__
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["whats_new_seen_version"] == __version__
    # next start of the same version: still nothing
    assert w.whats_new_on_start(settings_existed=True) == "none"
    assert opened == []
    w.close()


def test_opens_once_after_version_bump_and_not_twice(qapp, tmp_path, monkeypatch):
    from wurmcompanion import __version__
    opened = []
    w = _window(tmp_path, monkeypatch, opened)
    w.ctl.settings.whats_new_seen_version = "0.0.1"
    assert w.whats_new_on_start(settings_existed=True) == "show"
    assert opened == [True]
    assert w.ctl.settings.whats_new_seen_version == __version__
    assert json.loads((tmp_path / "settings.json").read_text())["whats_new_seen_version"] == __version__
    assert w.whats_new_on_start(settings_existed=True) == "none"
    assert opened == [True]
    w.close()


def test_existing_install_from_before_the_feature_opens_once(qapp, tmp_path, monkeypatch):
    opened = []
    w = _window(tmp_path, monkeypatch, opened)
    assert w.ctl.settings.whats_new_seen_version == ""
    assert w.whats_new_on_start(settings_existed=True) == "show"
    assert w.whats_new_on_start(settings_existed=True) == "none"
    assert opened == [True]
    w.close()


def test_auto_show_can_be_switched_off(qapp, tmp_path, monkeypatch):
    opened = []
    w = _window(tmp_path, monkeypatch, opened)
    w.ctl.settings.whats_new_seen_version = "0.0.1"
    w.ctl.settings.whats_new_auto = False
    assert w.whats_new_on_start(settings_existed=True) == "record"
    assert opened == []
    w.close()


def test_older_settings_files_load_and_keep_their_values(tmp_path):
    from wurmcompanion.settings import CompanionSettings
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"first_run_done": True, "character": "Tester", "ui_theme": "modern", "look_version": 3,
                             "update_check_on_launch": False, "mute_sounds": True}))
    s = CompanionSettings.load(str(p))
    assert s.first_run_done and s.character == "Tester" and s.ui_theme == "modern"
    assert not s.update_check_on_launch and s.mute_sounds
    assert s.whats_new_seen_version == "" and s.whats_new_auto is True
    s.save(str(p))
    back = json.loads(p.read_text())
    assert back["character"] == "Tester" and back["whats_new_auto"] is True


def test_header_has_whats_new_button(qapp, tmp_path):
    from wurmcompanion.window import CompanionWindow
    w = CompanionWindow(_ctl(tmp_path))
    assert w.b_whats_new.text() == "What's new"
    w.close()
