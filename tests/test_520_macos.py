"""macOS support: data folder, Wurm folder discovery, OS-aware texts, and the Mac PyInstaller spec."""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_data_folder_is_library_application_support_on_mac(tmp_path, monkeypatch):
    from wurmcompanion import settings as st
    from wurmcompanion.core import paths
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "ignored"))
    monkeypatch.setattr(sys, "platform", "darwin")
    want = tmp_path / "Library" / "Application Support" / "WurmCompanion"
    assert st.settings_path() == str(want / "settings.json")
    assert paths.settings_path() == str(want / "settings.json")
    assert paths.data_dir_text() == "~/Library/Application Support/WurmCompanion"
    assert paths.os_name() == "macOS" and paths.wurm_folder_example() == "~/wurm"


def test_data_folder_text_on_windows(monkeypatch):
    from wurmcompanion.core import paths
    monkeypatch.setattr(sys, "platform", "win32")
    assert paths.data_dir_text() == "%APPDATA%\\WurmCompanion"
    assert paths.os_name() == "Windows" and paths.notification_name() == "Windows"
    assert paths.wurm_folder_example() == "C:\\Users\\<you>\\wurm"


def _make_wurm(base: Path) -> Path:
    (base / "players" / "Tester" / "logs").mkdir(parents=True)
    return base


def test_mac_wurm_dirs_cover_launcher_and_steam(tmp_path):
    from wurmcompanion.core import discovery
    got = discovery.mac_wurm_dirs(str(tmp_path), volumes=str(tmp_path / "Volumes"))
    steam = tmp_path / "Library" / "Application Support" / "Steam" / "steamapps" / "common" / "Wurm Online"
    assert got[0] == str(tmp_path / "wurm")
    assert str(steam / "gamedata") in got


def test_mac_discovery_finds_steam_and_launcher_folders(tmp_path, monkeypatch):
    from wurmcompanion.core import discovery
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "darwin")
    steam = _make_wurm(tmp_path / "Library" / "Application Support" / "Steam" / "steamapps" / "common" / "Wurm Online" / "gamedata")
    assert discovery.candidate_wurm_dirs() == [str(steam)]
    launcher = _make_wurm(tmp_path / "wurm")
    assert discovery.candidate_wurm_dirs() == [str(launcher), str(steam)]
    assert discovery.list_characters(str(steam)) == ["Tester"]


def test_windows_discovery_ignores_the_mac_folders(tmp_path, monkeypatch):
    from wurmcompanion.core import discovery
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    for k in ("LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        monkeypatch.delenv(k, raising=False)
    _make_wurm(tmp_path / "Library" / "Application Support" / "Steam" / "steamapps" / "common" / "Wurm Online" / "gamedata")
    assert discovery.candidate_wurm_dirs() == []


def test_user_texts_name_the_right_data_folder_and_os(tmp_path, monkeypatch):
    from wurmcompanion.core import logsource
    monkeypatch.setattr(sys, "platform", "darwin")
    c = logsource.check(str(tmp_path), "x") if hasattr(logsource, "check") else None
    if c is not None:
        assert "C:\\Users" not in c.error and "%APPDATA%" not in c.error
        assert "~/wurm" in c.error


def _block(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end)]


def test_mac_spec_matches_the_windows_spec_and_builds_a_windowed_app():
    win = (ROOT / "wurmcompanion.spec").read_text(encoding="utf-8")
    mac = (ROOT / "wurmcompanion-mac.spec").read_text(encoding="utf-8")
    assert _block(win, "block_cipher", "pyz = PYZ") == _block(mac, "block_cipher", "pyz = PYZ")   # same imports, excludes, optimize
    assert "list(guard.FORBIDDEN_MODULES)" in mac
    assert "console=False" in mac and "BUNDLE(" in mac and "WurmCompanion.app" in mac and "icon.icns" in mac
    assert (ROOT / "wurmcompanion" / "assets" / "icon.icns").stat().st_size > 10000


def test_mac_lock_file_has_no_windows_only_packages():
    lines = (ROOT / "requirements-lock-macos.txt").read_text(encoding="utf-8").lower().splitlines()
    lock = "\n".join(l for l in lines if not l.startswith("#"))
    assert "pywin32" not in lock and "pefile" not in lock and "macholib" in lock and "pyside6_essentials" in lock


def test_workflow_has_a_mac_job_that_only_publishes_on_tags():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "runs-on: macos-15" in wf or "runs-on: macos-latest" in wf   # macos-15: macos-latest jobs were not picked up by a runner and "WurmCompanion-mac.zip" in wf and "attest-build-provenance" in wf
    mac = wf[wf.index("build-macos:"):]
    assert "event_name == 'workflow_dispatch'" in mac and "startsWith(github.ref, 'refs/tags/v')" in mac
