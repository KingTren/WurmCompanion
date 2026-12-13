"""Update check and self-update: version comparison, skip, once-a-day throttle, checksum abort, the exe swap (temp files only).
All HTTP is mocked; no test touches the network or a real exe."""
import hashlib
import io
import json
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from wurmcompanion import __version__
from wurmcompanion.core import updater as up
from wurmcompanion.settings import CompanionSettings

TAG = "v9.9.9"
BASE = "https://github.com/KingTren/WurmCompanion/releases/download/%s/" % TAG


def _release_json(tag=TAG, body="## What's new in 9.9.9\n\n- **Thing:** it works.\n\n## Verify your download\n\nabc", **kw):
    d = {"tag_name": tag, "name": "WurmCompanion " + tag, "body": body, "draft": False, "prerelease": False,
         "html_url": "https://github.com/KingTren/WurmCompanion/releases/tag/" + tag,
         "assets": [{"name": "WurmCompanion.exe", "browser_download_url": BASE + "WurmCompanion.exe"},
                    {"name": "WurmCompanion.exe.sha256", "browser_download_url": BASE + "WurmCompanion.exe.sha256"}]}
    d.update(kw)
    return json.dumps(d).encode()


class _Resp(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


def test_version_comparison():
    assert up.is_newer("v2.1.1", "2.1.0") and up.is_newer("v2.10.0", "2.9.9") and up.is_newer("3.0", "2.99.99")
    assert not up.is_newer("v2.1.0", "2.1.0") and not up.is_newer("v2.0.9", "2.1.0")
    assert not up.is_newer("v2.1.0-beta1", "2.1.0") and up.is_newer("v2.1.0", "2.1.0-beta1")
    assert not up.is_newer("latest", "2.1.0") and not up.is_newer("", "2.1.0") and not up.is_newer("v2.1.0", "weird")
    assert up.parse_version("v2.1") == up.parse_version("2.1.0")


def test_parse_release_and_excerpt():
    info = up.parse_release(_release_json())
    assert info.tag == TAG and info.version == "9.9.9" and "WurmCompanion.exe.sha256" in info.assets
    assert info.page == "https://github.com/KingTren/WurmCompanion/releases/tag/" + TAG
    ex = info.excerpt()
    assert "Thing: it works." in ex and "Verify your download" not in ex and "**" not in ex
    assert len(up.notes_excerpt("word " * 400, 100)) <= 104
    # a page outside this repository is never offered as the link
    evil = up.parse_release(_release_json(html_url="https://evil.example/x"))
    assert evil.page.startswith("https://github.com/KingTren/WurmCompanion/")
    for bad in (b"not json", b"[]", json.dumps({"tag_name": "nightly"}).encode(),
                _release_json(draft=True), _release_json(prerelease=True)):
        with pytest.raises(up.UpdateError):
            up.parse_release(bad)


def test_skip_version_logic():
    s = CompanionSettings()
    info = up.parse_release(_release_json())
    assert up.should_offer(info, s)
    s.update_skipped_version = TAG
    assert not up.should_offer(info, s)                     # skipped: not offered on launch
    assert up.should_offer(info, s, manual=True)            # but 'Check now' still shows it
    newer = up.parse_release(_release_json(tag="v9.9.10"))
    assert up.should_offer(newer, s)                        # a later release is offered again
    assert not up.should_offer(up.parse_release(_release_json(tag="v0.0.1")), CompanionSettings())


def test_once_a_day_throttle_and_switch():
    s = CompanionSettings()
    assert s.update_check_on_launch is True and s.update_last_check == 0.0 and s.update_skipped_version == ""
    now = 1_800_000_000.0
    assert up.should_check(s, now)
    s.update_last_check = now - 3600
    assert not up.should_check(s, now)
    s.update_last_check = now - up.CHECK_INTERVAL - 1
    assert up.should_check(s, now)
    s.update_last_check = now + 5000                         # clock moved back
    assert up.should_check(s, now)
    s.update_last_check = 0.0; s.update_check_on_launch = False
    assert not up.should_check(s, now)


def _qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.core.gui import theme
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    return app


class _Ctl:
    def __init__(self):
        self.settings = CompanionSettings()
        self.saved = 0

    def save(self):
        self.saved += 1


def _wait(app, cond, sec=5.0):
    end = time.time() + sec
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.01)
    return cond()


def test_launch_check_runs_once_a_day_in_background_and_opens_dialog():
    app = _qapp()
    from wurmcompanion.core.gui.update_dialog import UpdateController
    calls = []

    def get(url, *a, **k):
        calls.append(url)
        return _release_json()
    ctl = _Ctl()
    uc = UpdateController(ctl, None, get=get)
    assert uc.check_on_launch() is True
    assert _wait(app, lambda: uc.dialog is not None)
    assert calls == [up.API_LATEST] and ctl.settings.update_last_check > 0
    uc.dialog.close(); uc.dialog = None
    assert _wait(app, lambda: not uc._busy)
    assert uc.check_on_launch() is False and len(calls) == 1      # within a day: no request at all
    ctl.settings.update_check_on_launch = False
    ctl.settings.update_last_check = 0.0
    assert uc.check_on_launch() is False and len(calls) == 1      # switched off


def test_launch_check_is_silent_on_errors_and_when_up_to_date():
    app = _qapp()
    from wurmcompanion.core.gui.update_dialog import UpdateController
    shown = []

    def boom(url, *a, **k):
        raise OSError("rate limited")
    for get in (boom, lambda *a, **k: _release_json(tag="v" + __version__)):
        ctl = _Ctl()
        uc = UpdateController(ctl, None, get=get)
        uc.found.connect(lambda *a: shown.append(1))
        assert uc.check_on_launch()
        assert _wait(app, lambda: not uc._busy)
        app.processEvents()
        assert shown == [] and uc.dialog is None
    msgs = []
    ctl = _Ctl()
    uc = UpdateController(ctl, None, get=boom)
    uc.status.connect(msgs.append)
    uc.check_now()                                           # a manual check does say what happened
    assert _wait(app, lambda: msgs) and "Could not check" in msgs[0]


def test_url_allow_list():
    assert up.allowed_asset_url(BASE + "WurmCompanion.exe", TAG)
    for bad in ("http://github.com/KingTren/WurmCompanion/releases/download/%s/WurmCompanion.exe" % TAG,
                "https://evil.example/KingTren/WurmCompanion/releases/download/%s/WurmCompanion.exe" % TAG,
                "https://github.com/Other/Repo/releases/download/%s/WurmCompanion.exe" % TAG,
                "https://github.com/KingTren/WurmCompanion/releases/download/v1.0.0/WurmCompanion.exe",
                "https://github.com.evil.example/KingTren/WurmCompanion/releases/download/%s/WurmCompanion.exe" % TAG,
                "https://github.com/KingTren/WurmCompanion/releases/download/%s/../../x.exe" % TAG,
                "https://user@github.com/KingTren/WurmCompanion/releases/download/%s/WurmCompanion.exe" % TAG):
        assert not up.allowed_asset_url(bad, TAG), bad
    assert up.allowed_redirect_url("https://objects.githubusercontent.com/github-production-release-asset/x")
    assert up.allowed_redirect_url("https://release-assets.githubusercontent.com/x")
    assert not up.allowed_redirect_url("https://evil.example/x") and not up.allowed_redirect_url("http://objects.githubusercontent.com/x")
    assert not up.allowed_redirect_url("https://objects.githubusercontent.com.evil.example/x")


def _info_for(payload_hash=None, payload=b"NEWEXE" * 1000, name_in_sum="WurmCompanion.exe"):
    h = payload_hash or hashlib.sha256(payload).hexdigest()
    info = up.parse_release(_release_json())
    sums = ("%s  %s\n" % (h, name_in_sum)).encode()
    return info, payload, sums


def test_sha256_mismatch_aborts_and_removes_the_download(tmp_path):
    payload = b"NEWEXE" * 5000
    info, _p, sums = _info_for(payload_hash="0" * 64, payload=payload)
    dest = str(tmp_path / "WurmCompanion.exe.new")
    with pytest.raises(up.UpdateError) as e:
        up.download_and_verify(info, dest, open_url=lambda u: _Resp(payload), get=lambda *a, **k: sums)
    assert "checksum" in str(e.value) and not os.path.exists(dest)


def test_sha256_match_installs_file_and_reports_progress(tmp_path):
    payload = b"NEWEXE" * 50000
    info, _p, sums = _info_for(payload=payload)
    dest = str(tmp_path / "WurmCompanion.exe.new")
    seen = []
    out = up.download_and_verify(info, dest, progress=lambda a, b: seen.append((a, b)),
                                 open_url=lambda u: _Resp(payload), get=lambda *a, **k: sums)
    assert out == dest and open(dest, "rb").read() == payload and seen and seen[-1] == (len(payload), len(payload))


def test_download_refuses_bad_urls_missing_checksum_and_cancel(tmp_path):
    payload = b"x" * 10
    info, _p, sums = _info_for(payload=payload)
    dest = str(tmp_path / "n.exe")
    bad = up.parse_release(_release_json())
    bad.assets["WurmCompanion.exe"] = "https://evil.example/WurmCompanion.exe"
    with pytest.raises(up.UpdateError):
        up.download_and_verify(bad, dest, open_url=lambda u: pytest.fail("must not download"), get=lambda *a, **k: sums)
    nosum = up.parse_release(_release_json())
    del nosum.assets["WurmCompanion.exe.sha256"]
    with pytest.raises(up.UpdateError):
        up.download_and_verify(nosum, dest, open_url=lambda u: pytest.fail("must not download"), get=lambda *a, **k: sums)
    with pytest.raises(up.UpdateError):                       # a checksum file without a hash
        up.download_and_verify(info, dest, open_url=lambda u: pytest.fail("must not download"), get=lambda *a, **k: b"oops\n")
    with pytest.raises(up.UpdateError):
        up.download_and_verify(info, dest, cancelled=lambda: True, open_url=lambda u: _Resp(payload), get=lambda *a, **k: sums)
    assert not os.path.exists(dest)


def test_parse_sha256_file():
    h = "ab" * 32
    assert up.parse_sha256("%s  WurmCompanion.exe\n" % h) == h
    assert up.parse_sha256("%s *WurmCompanion.exe" % h.upper()) == h
    assert up.parse_sha256("%s  other.zip\n%s  WurmCompanion.exe\n" % ("cd" * 32, h)) == h
    assert up.parse_sha256("") == "" and up.parse_sha256("not a hash") == ""


def test_swap_exe_and_cleanup_on_temp_files(tmp_path):
    cur = tmp_path / "WurmCompanion.exe"; cur.write_bytes(b"OLD")
    new = tmp_path / "WurmCompanion.exe.new"; new.write_bytes(b"NEW")
    old = up.swap_exe(str(cur), str(new))
    assert old == str(cur) + ".old"
    assert cur.read_bytes() == b"NEW" and (tmp_path / "WurmCompanion.exe.old").read_bytes() == b"OLD" and not new.exists()
    assert up.cleanup_old(str(cur)) is True and not (tmp_path / "WurmCompanion.exe.old").exists()
    assert up.cleanup_old(str(cur)) is True                  # nothing to delete is fine
    # a stale .old from an earlier update does not block the next one
    (tmp_path / "WurmCompanion.exe.old").write_bytes(b"STALE")
    new.write_bytes(b"NEWER")
    up.swap_exe(str(cur), str(new))
    assert cur.read_bytes() == b"NEWER" and (tmp_path / "WurmCompanion.exe.old").read_bytes() == b"NEW"


def test_swap_failure_puts_the_old_exe_back(tmp_path, monkeypatch):
    cur = tmp_path / "WurmCompanion.exe"; cur.write_bytes(b"OLD")
    new = tmp_path / "WurmCompanion.exe.new"; new.write_bytes(b"NEW")
    real = os.replace
    calls = []

    def flaky(a, b):
        calls.append((a, b))
        if len(calls) == 2:
            raise PermissionError("locked")
        return real(a, b)
    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(up.UpdateError):
        up.swap_exe(str(cur), str(new))
    monkeypatch.setattr(os, "replace", real)
    assert cur.read_bytes() == b"OLD" and new.exists()       # nothing half-done
    with pytest.raises(up.UpdateError):
        up.swap_exe(str(cur), str(tmp_path / "missing.new"))


def test_folder_writable(tmp_path):
    assert up.folder_writable(str(tmp_path))
    assert not up.folder_writable(str(tmp_path / "no" / "such" / "folder"))


def test_only_a_frozen_windows_exe_replaces_itself(monkeypatch):
    import sys
    assert up.can_self_update() is False                     # running from source (pytest): notify only
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert up.can_self_update() is False and up.asset_name() == "WurmCompanion-mac.zip"
    monkeypatch.setattr(sys, "platform", "win32")
    assert up.can_self_update() is True and up.asset_name() == "WurmCompanion.exe"


def _dialog(monkeypatch, self_update, exe):
    app = _qapp()
    from wurmcompanion.core.gui import update_dialog as ud
    monkeypatch.setattr(up, "can_self_update", lambda: self_update)
    opened = []
    monkeypatch.setattr(ud, "open_release_page", lambda url: opened.append(url))
    ctl = _Ctl()
    d = ud.UpdateDialog(up.parse_release(_release_json()), ctl, None, current_exe=str(exe))
    return app, d, ctl, opened


def test_dialog_from_source_only_notifies(monkeypatch, tmp_path):
    app, d, ctl, opened = _dialog(monkeypatch, False, tmp_path / "WurmCompanion.exe")
    assert d.b_update.text() == "Open release page" and not d.self_update
    d.update_now()
    assert opened == [d.info.page] and not list(tmp_path.iterdir())


def test_dialog_skip_and_later(monkeypatch, tmp_path):
    app, d, ctl, opened = _dialog(monkeypatch, True, tmp_path / "WurmCompanion.exe")
    assert [d.b_update.text(), d.b_later.text(), d.b_skip.text()] == ["Update now", "Later", "Skip this version"]
    assert "Thing: it works." in d.notes.toPlainText()
    d.later()
    assert ctl.settings.update_skipped_version == "" and ctl.saved == 0
    app, d, ctl, opened = _dialog(monkeypatch, True, tmp_path / "WurmCompanion.exe")
    d.skip()
    assert ctl.settings.update_skipped_version == TAG and ctl.saved == 1


def test_dialog_unwritable_folder_falls_back_to_release_page(monkeypatch, tmp_path):
    app, d, ctl, opened = _dialog(monkeypatch, True, tmp_path / "gone" / "WurmCompanion.exe")
    monkeypatch.setattr(up, "download_and_verify", lambda *a, **k: pytest.fail("must not download"))
    d.update_now()
    assert opened == [d.info.page] and "not writable" in d.status.text()


def test_dialog_update_now_with_bad_checksum_changes_nothing(monkeypatch, tmp_path):
    exe = tmp_path / "WurmCompanion.exe"; exe.write_bytes(b"OLD")
    app, d, ctl, opened = _dialog(monkeypatch, True, exe)
    payload = b"NEW" * 100
    real = up.download_and_verify
    monkeypatch.setattr(up, "download_and_verify", lambda info, dest, **k: real(
        info, dest, open_url=lambda u: _Resp(payload), get=lambda *a, **kk: ("%s  WurmCompanion.exe\n" % ("1" * 64)).encode(), **k))
    d.update_now()
    assert _wait(app, lambda: "not installed" in d.status.text())
    assert exe.read_bytes() == b"OLD" and sorted(p.name for p in tmp_path.iterdir()) == ["WurmCompanion.exe"]
    assert d.b_update.isEnabled()


def test_dialog_update_now_good_download_swaps_then_restarts(monkeypatch, tmp_path):
    exe = tmp_path / "WurmCompanion.exe"; exe.write_bytes(b"OLD")
    app, d, ctl, opened = _dialog(monkeypatch, True, exe)
    payload = b"NEW" * 100
    real = up.download_and_verify
    good = ("%s  WurmCompanion.exe\n" % hashlib.sha256(payload).hexdigest()).encode()
    monkeypatch.setattr(up, "download_and_verify", lambda info, dest, **k: real(
        info, dest, open_url=lambda u: _Resp(payload), get=lambda *a, **kk: good, **k))
    restarted = []
    d.restart_hook = lambda: restarted.append(1)
    d.update_now()
    assert _wait(app, lambda: restarted)
    assert exe.read_bytes() == payload and (tmp_path / "WurmCompanion.exe.old").read_bytes() == b"OLD"


def test_nothing_is_installed_without_a_click(monkeypatch, tmp_path):
    app = _qapp()
    from wurmcompanion.core.gui import update_dialog as ud
    monkeypatch.setattr(up, "download_and_verify", lambda *a, **k: pytest.fail("silent download"))
    monkeypatch.setattr(up, "swap_exe", lambda *a, **k: pytest.fail("silent swap"))
    uc = ud.UpdateController(_Ctl(), None, get=lambda *a, **k: _release_json())
    uc.check_now()
    assert _wait(app, lambda: uc.dialog is not None)
    time.sleep(0.2); app.processEvents()
    assert uc.dialog.isVisible()
    uc.dialog.close()


def test_settings_has_the_update_controls(tmp_path):
    app = _qapp()
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.window import CompanionWindow, SettingsDialog
    ctl = CompanionController(CompanionSettings(), save=False, settings_path=str(tmp_path / "s.json"))
    w = CompanionWindow(ctl)
    d = SettingsDialog(ctl, w)
    assert d.c_upd.isChecked() and d.b_check.text() == "Check now"
    d.c_upd.setChecked(False)
    d.accept()
    assert ctl.settings.update_check_on_launch is False
    w.close()


def test_updater_source_has_no_input_or_screen_code():
    from pathlib import Path
    from wurmcompanion import guard
    root = Path(__file__).resolve().parent.parent / "wurmcompanion"
    for f in ("core/updater.py", "core/gui/update_dialog.py"):
        assert not guard.SOURCE_PATTERN.search((root / f).read_text(encoding="utf-8")), f


def test_relaunch_keeps_the_original_arguments(monkeypatch, tmp_path):
    import subprocess
    got = {}
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: got.update(cmd=cmd, env=k.get("env")))
    up.relaunch(str(tmp_path / "WurmCompanion.exe"), ("--settings-file", "x.json"))
    assert got["cmd"][1:] == ["--settings-file", "x.json"]       # no new flag: a build that does not know it would refuse to start
    assert got["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert got["env"][up.AFTER_UPDATE_ENV] == "1"


def test_just_updated_hint_comes_from_the_environment(monkeypatch):
    from types import SimpleNamespace
    from wurmcompanion import app as appmod
    monkeypatch.delenv(up.AFTER_UPDATE_ENV, raising=False)
    assert appmod._just_updated(SimpleNamespace(after_update=False)) is False
    monkeypatch.setenv(up.AFTER_UPDATE_ENV, "1")
    assert appmod._just_updated(SimpleNamespace(after_update=False)) is True
    assert up.AFTER_UPDATE_ENV not in __import__("os").environ      # consumed, so a child of the app does not inherit it


def test_claim_instance_retries_after_an_update(monkeypatch):
    """A copy started by the updater retries the single-instance lock instead of exiting at once."""
    import time
    from wurmcompanion import app as appmod
    calls = []
    def fake_single(app, profile=""):
        calls.append(1)
        return len(calls) >= 3                                       # the old copy lets go on the third try
    monkeypatch.setattr(appmod, "_single_instance", fake_single)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assert appmod._claim_instance(None, "p", True) is True and len(calls) == 3
    calls.clear()
    assert appmod._claim_instance(None, "p", False) is False and len(calls) == 1       # a normal second launch gives up at once
    calls.clear()
    monkeypatch.setattr(appmod, "_single_instance", lambda app, profile="": False)
    assert appmod._claim_instance(None, "p", True, wait=0.0) is False                   # and an update never waits forever
