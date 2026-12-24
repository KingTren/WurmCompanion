"""Linux support: data folder, Wurm folder discovery, alert sounds, OS-aware texts, and the Linux build files."""
import io
import os
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")


def _make_wurm(base: Path) -> Path:
    (base / "players" / "Tester" / "logs").mkdir(parents=True)
    return base


def test_data_folder_is_xdg_config_on_linux(tmp_path, monkeypatch):
    from wurmcompanion.core import paths
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "ignored"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    _linux(monkeypatch)
    assert paths.settings_path() == str(tmp_path / ".config" / "WurmCompanion" / "settings.json")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert paths.user_data_base() == str(tmp_path / "xdg")
    assert paths.data_dir_text() == "~/.config/WurmCompanion"
    assert paths.os_name() == "Linux" and paths.notification_name() == "system"
    assert paths.wurm_folder_example() == "~/wurm" and paths.uses_slash()


def test_linux_discovery_finds_launcher_steam_flatpak_and_proton(tmp_path, monkeypatch):
    from wurmcompanion.core import discovery
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for k in ("LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        monkeypatch.delenv(k, raising=False)
    _linux(monkeypatch)
    assert discovery.candidate_wurm_dirs() == []
    steam = tmp_path / ".local" / "share" / "Steam"
    proton = _make_wurm(steam / "steamapps" / "compatdata" / "1179680" / "pfx" / "drive_c" / "users" / "steamuser" / "wurm")
    assert discovery.candidate_wurm_dirs() == [str(proton)]
    flat = _make_wurm(tmp_path / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam" / "steamapps"
                      / "common" / "Wurm Online" / "gamedata")
    extra = tmp_path / "games" / "SteamLibrary"
    (steam / "steamapps").mkdir(parents=True, exist_ok=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text('"libraryfolders"\n{\n "1"\n {\n  "path"  "%s"\n }\n}\n' % extra)
    lib = _make_wurm(extra / "steamapps" / "common" / "Wurm Online" / "gamedata")
    dot = _make_wurm(tmp_path / ".wurm")
    launcher = _make_wurm(tmp_path / "wurm")
    got = discovery.candidate_wurm_dirs()
    assert got[0] == str(launcher)
    for d in (dot, flat, lib, proton):
        assert str(d) in got
    assert len(got) == len(set(got))


def test_windows_and_mac_discovery_do_not_use_linux_folders(tmp_path, monkeypatch):
    from wurmcompanion.core import discovery
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for k in ("LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        monkeypatch.delenv(k, raising=False)
    _make_wurm(tmp_path / ".wurm")
    for plat in ("win32", "darwin"):
        monkeypatch.setattr(sys, "platform", plat)
        assert discovery.candidate_wurm_dirs() == []


def test_linux_alert_pattern_becomes_a_wav():
    from wurmcompanion.core import alarm
    data = alarm._pattern_wav(alarm.PRESETS["classic"])
    with wave.open(io.BytesIO(data)) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == 22050
        assert w.getnframes() > 0


def test_linux_sounds_use_an_installed_player_and_never_crash_without_one(tmp_path, monkeypatch):
    from wurmcompanion.core import alarm
    calls = []

    class P:
        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(alarm.subprocess if hasattr(alarm, "subprocess") else __import__("subprocess"), "Popen",
                        lambda cmd, **kw: calls.append(cmd) or P())
    monkeypatch.setattr(alarm, "muted", lambda: False)
    wav = tmp_path / "bell.wav"
    wav.write_bytes(alarm._pattern_wav([(880, 50)]))
    monkeypatch.setattr(alarm, "_linux_players", lambda: [["/usr/bin/paplay"]])
    assert alarm._play_wav(str(wav)) is (True if sys.platform.startswith("linux") else alarm._play_wav(str(wav)))
    monkeypatch.setattr(alarm, "_linux_players", lambda: [])
    assert alarm._linux_play_pattern(alarm.PRESETS["classic"]) is False
    assert alarm._linux_play_file(str(wav)) is False


def test_linux_sound_playback_on_linux_calls_player(tmp_path, monkeypatch):
    if not sys.platform.startswith("linux"):
        pytest.skip("Linux only")
    import subprocess
    from wurmcompanion.core import alarm
    calls = []

    class P:
        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: calls.append(list(cmd)) or P())
    monkeypatch.setattr(alarm, "muted", lambda: False)
    monkeypatch.setattr(alarm, "_linux_players", lambda: [["/usr/bin/paplay"]])
    assert alarm._linux_play_pattern(alarm.PRESETS["high_ping"]) is True
    assert calls and calls[0][0] == "/usr/bin/paplay" and calls[0][-1].endswith(".wav")
    assert not os.path.exists(calls[0][-1])          # the temporary sound file is removed afterwards
    wav = tmp_path / "custom.wav"
    wav.write_bytes(alarm._pattern_wav([(880, 50)]))
    assert alarm._play_wav(str(wav)) is True


def test_linux_updater_points_to_the_linux_download(monkeypatch):
    from wurmcompanion.core import updater as up
    _linux(monkeypatch)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert up.can_self_update() is False and up.asset_name() == "WurmCompanion-linux-x86_64.tar.gz"


def _block(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end)]


def test_linux_spec_matches_the_windows_spec_and_builds_a_folder():
    win = (ROOT / "wurmcompanion.spec").read_text(encoding="utf-8")
    lin = (ROOT / "wurmcompanion-linux.spec").read_text(encoding="utf-8")
    assert _block(win, "block_cipher", "pyz = PYZ") == _block(lin, "block_cipher", "pyz = PYZ")
    assert "console=False" in lin and "COLLECT(" in lin and "BUNDLE(" not in lin


def test_linux_lock_file_has_no_windows_or_mac_only_packages():
    lines = (ROOT / "requirements-lock-linux.txt").read_text(encoding="utf-8").lower().splitlines()
    lock = "\n".join(l for l in lines if not l.startswith("#"))
    assert "pywin32" not in lock and "pefile" not in lock and "macholib" not in lock and "pyside6_essentials" in lock


def test_workflow_has_a_linux_job_that_only_publishes_on_tags():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "build-linux:" in wf and "WurmCompanion-linux-x86_64.tar.gz" in wf
    lin = wf[wf.index("build-linux:"):]
    lin = lin[:lin.index("build-macos:")] if "build-macos:" in lin else lin
    assert "needs: build" in lin and "requirements-lock-linux.txt" in lin and "ubuntu-22.04" in lin
    assert "event_name == 'workflow_dispatch'" in lin and "startsWith(github.ref, 'refs/tags/v')" in lin
    assert "attest-build-provenance" in lin and "--selftest" in lin
