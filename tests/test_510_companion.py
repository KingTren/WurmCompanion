"""Wurm Companion 1.0.0: a read-only helper for Wurm Online.

The key guarantee is tested here: nothing the companion can import contains input-sending code (no keys, no mouse, no window
focus, no screen reading), checked statically (import closure + source words), dynamically (a fresh interpreter that opens every
tab) and against the PyInstaller spec's excludes.  The rest covers settings, the controller, the window and the tabs.
"""
from __future__ import annotations

import ast
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _personal_rx():
    """Personal names / account folders that must never be packaged.  Stored only as SHA-256 digests of the lower-cased
    words, so the public source itself carries none of them."""
    import hashlib
    digests = {"fa209de2ff067c4f", "628612b803c647a7", "1bb388fa0a6567b5", "d02a1e9a8dc1df1e",
               "78fe3bbb8e2a1df6", "7265a0b018fc6ac6", "567781541aa1d043"}

    class _Rx:
        def search(self, text):
            low = text.lower()
            subs = {low[i:i + L] for i in range(len(low)) for L in range(5, 12) if i + L <= len(low)}
            return [x for x in subs if hashlib.sha256(x.encode()).hexdigest()[:16] in digests] or None
    return _Rx()
# The shared server-message archive is published under the project's own GitHub account, which the app's public
# repository already shows, so exactly these two addresses are allowed; the name anywhere else still fails.
ALLOWED_ARCHIVE_URLS = ("https://raw.githubusercontent.com/KingTren/wurm-server-feeds/main/data",
                        "https://github.com/KingTren/wurm-server-feeds")


# The title banner's byline (the author credit under the app name) is the one other place the name may appear.
# The update check needs this repository's own name once (the releases it reads); that single line is the other exception.
ALLOWED_TEXT = ('BYLINE = "by ' + 'King' + 'Tren"', 'REPO = "' + 'King' + 'Tren/WurmCompanion"')


def _without_allowed_urls(text):
    for u in ALLOWED_ARCHIVE_URLS + ALLOWED_TEXT:
        text = text.replace(u, "")
    return text


DATA = Path(__file__).parent / "data" / "deedplan"


# ------------------------------------------------------------------ helpers
def _modfile(name):
    p = ROOT.joinpath(*name.split("."))
    if p.is_dir():
        return p / "__init__.py"
    q = p.with_suffix(".py")
    return q if q.exists() else None


def _imports(name):
    f = _modfile(name)
    tree = ast.parse(f.read_text(encoding="utf-8"))
    pkg = name if f.name == "__init__.py" else name.rpartition(".")[0]
    out = set()
    for n in ast.walk(tree):                                   # includes imports inside functions (lazy imports)
        if isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            if n.level:
                base = pkg.split(".")
                base = base[:len(base) - (n.level - 1)]
                m = ".".join(base + ([n.module] if n.module else []))
            else:
                m = n.module or ""
            out.add(m)
            out.update(m + "." + a.name for a in n.names)
    return out


def _closure():
    """Every first-party module the companion can import (static, including lazy imports), plus all names it imports."""
    start = ["wurmcompanion." + p.stem for p in (ROOT / "wurmcompanion").glob("*.py") if p.stem != "__main__"]
    start.append("wurmcompanion.__main__")
    seen, names, st = set(), set(), list(start)
    while st:
        m = st.pop()
        if m in seen:
            continue
        if m.split(".")[0] == "wurmcompanion" and _modfile(m):
            seen.add(m)
            parts = m.split(".")
            st.extend(".".join(parts[:i]) for i in range(1, len(parts)))
            imps = _imports(m)
            names |= imps
            st.extend(imps)
    return seen, names


@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.core.gui import theme
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    return app




def _wurm_dir(tmp_path, chars=("Tester",)):
    d = tmp_path / "wurm"
    for c in chars:
        (d / "players" / c / "logs").mkdir(parents=True)
    shutil.copy(DATA / "sample_old.MAP", d / "deed.Sample_Deed.20250907.1827.MAP")
    with gzip.open(DATA / "full_new.MAP.gz", "rb") as f:
        (d / "deed.Sample_Deed.20261206.1918.MAP").write_bytes(f.read())
    return d


def _ctl(tmp_path, with_deeds=True, **kw):
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    s = CompanionSettings()
    if with_deeds:
        s.wurm_dir = str(_wurm_dir(tmp_path))
    return CompanionController(s, save=False, **kw)


# ------------------------------------------------------------------ the no-input guarantee
def test_closure_has_no_forbidden_module():
    from wurmcompanion import guard
    seen, names = _closure()
    assert len(seen) > 40                                       # the walk really reached the shared tabs and tools
    assert {"wurmcompanion.core.gui.map_tab", "wurmcompanion.core.gui.deed_tab", "wurmcompanion.core.gui.info_tab",
            "wurmcompanion.core.gui.tools_tab", "wurmcompanion.core.info.upkeep", "wurmcompanion.core.worldmap.deeds"} <= seen
    bad_mods = sorted(m for m in seen if guard.is_forbidden(m))
    bad_names = sorted(n for n in names if n and guard.is_forbidden(n) and not n.startswith("wurmcompanion"))
    assert not bad_mods and not bad_names, (bad_mods, bad_names)


def test_no_input_apis_in_any_importable_source():
    from wurmcompanion import guard
    seen, _ = _closure()
    hits = []
    for m in sorted(seen):
        text = _modfile(m).read_text(encoding="utf-8")
        for mt in guard.SOURCE_PATTERN.finditer(text):
            hits.append((m, mt.group(0)))
    assert not hits, hits


def test_guard_covers_the_input_modules():
    from wurmcompanion import guard
    for n in ("pynput", "pyautogui", "pydirectinput", "pynput.keyboard", "keyboard", "mouse", "win32api", "mss",
              "pywinauto", "pyscreeze"):
        assert guard.is_forbidden(n), n
    for n in ("wurmcompanion.core.gui.map_tab", "wurmcompanion.core.events", "wurmcompanion.core.tools.hub", "PySide6.QtWidgets",
              "cv2", "numpy", "wurmcompanion.core.info.upkeep"):
        assert not guard.is_forbidden(n), n
    assert guard.audit_loaded(["os", "wurmcompanion.core.events", "pynput.mouse"]) == ["pynput.mouse"]


def test_fresh_interpreter_opens_every_tab_without_input_modules(tmp_path):
    code = (
        "import sys\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "from wurmcompanion import app as ca, guard\n"
        "from wurmcompanion.controller import CompanionController\n"
        "from wurmcompanion.settings import CompanionSettings\n"
        "from wurmcompanion.window import CompanionWindow\n"
        "w = CompanionWindow(CompanionController(CompanionSettings(), save=False))\n"
        "w.show_info(); w.show_map(); w.show_cavemap(); w.show_deed(); w.show_tools('skills'); w.show_tools('market'); w.show_journal('affinities'); w.show_journal('deeds')\n"
        "bad = guard.audit_loaded()\n"
        "print('BAD', bad)\n"
        "sys.exit(1 if bad else 0)\n")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", WC_MUTE="1", APPDATA=str(tmp_path), PYTHONPATH=str(ROOT))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=240)
    assert r.returncode == 0, (r.stdout[-800:], r.stderr[-1500:])
    assert "BAD []" in r.stdout


def test_spec_excludes_every_forbidden_module_and_hides_none():
    from wurmcompanion import guard
    spec = (ROOT / "wurmcompanion.spec").read_text(encoding="utf-8")
    assert "list(guard.FORBIDDEN_MODULES)" in spec               # the exclude list IS the guard list
    hidden = re.search(r"hidden = \[(.*?)\]\na = Analysis", spec, re.S).group(1)
    hidden_names = re.findall(r'"([\w.]+)"', hidden)
    assert hidden_names and not [h for h in hidden_names if guard.is_forbidden(h)]
    assert "wurmcompanion/__main__.py" in spec and 'name="WurmCompanion"' in spec
    for h in hidden_names:                                       # every hidden import really exists
        assert _modfile(h), h


def test_packaged_text_has_no_personal_tokens():
    rx = _personal_rx()
    bad = [str(p) for p in list((ROOT / "wurmcompanion").rglob("*.py")) + [ROOT / "wurmcompanion.spec"] if rx.search(_without_allowed_urls(p.read_text(encoding="utf-8")))]
    assert not bad, bad


def test_personal_token_exception_is_narrow():
    rx = _personal_rx()
    name = "King" + "Tren"                       # built here so this test file carries no literal either
    for u in ALLOWED_ARCHIVE_URLS:
        assert rx.search(_without_allowed_urls('BASE = "%s"' % u)) is None
        assert rx.search('BASE = "%s"' % u) is not None
    assert rx.search(_without_allowed_urls('X = "https://github.com/%s/other-repo"' % name)) is not None
    assert rx.search(_without_allowed_urls('X = "hello %s"' % name)) is not None
    assert rx.search(_without_allowed_urls('A = "%s/extra" + " %s"' % (ALLOWED_ARCHIVE_URLS[0], name.lower()))) is not None


# ------------------------------------------------------------------ settings and paths
def test_settings_path_is_wurmcompanion_appdata(tmp_path, monkeypatch):
    from wurmcompanion import settings as st
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path)); monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    p = st.settings_path()
    if sys.platform == "darwin":
        assert p == str(tmp_path / "Library" / "Application Support" / "WurmCompanion" / "settings.json")
    elif sys.platform.startswith("linux"):
        assert p == str(tmp_path / ".config" / "WurmCompanion" / "settings.json")
    else:
        assert p == str(tmp_path / "WurmCompanion" / "settings.json")
    s = st.CompanionSettings(); s.wurm_dir = "X"; s.save()
    assert json.loads(Path(p).read_text())["wurm_dir"] == "X"


def test_controller_feeds_tools_and_info(tmp_path):
    from wurmcompanion.core.events import parse_line
    ctl = _ctl(tmp_path)
    ev = parse_line("[12:00:01] Masonry increased by 0.0412 to 60.3597", "skills")
    assert ev is not None
    ctl._on_event(ev)
    assert ctl.event_count == 1
    assert any("Masonry" in str(r) for r in ctl.tools.skills.table())
    assert not hasattr(ctl, "engine") and not hasattr(ctl, "hotkeys") and not hasattr(ctl, "start")


def test_controller_log_source_switch_and_clear(tmp_path):
    ctl = _ctl(tmp_path)
    called = []
    ctl.log_source_listeners.append(lambda: called.append(1))
    chk = ctl.switch_log_source(str(tmp_path / "wurm"), "Tester", save=False)
    assert chk.ok and ctl.settings.character == "Tester" and ctl.tailer is not None
    assert ctl.log_dir.endswith(os.path.join("players", "Tester", "logs")) and called
    bad = ctl.switch_log_source(str(tmp_path / "wurm"), "Nobody", save=False)
    assert not bad.ok and ctl.settings.character == "Tester"
    ctl.clear_log_source(save=False)
    assert ctl.tailer is None and ctl.settings.character == "" and len(called) == 2
    ctl.shutdown()


def test_controller_deed_import(tmp_path):
    ctl = _ctl(tmp_path)
    plan = ctl.current_deed()
    assert plan is not None and plan.path.endswith("20261206.1918.MAP") and plan.deed.status == "closed"
    assert ctl.settings.deed_file == "" or ctl.settings.deed_file.endswith(".MAP")
    ctl.set_deed(plan)
    assert ctl.settings.deed_file == plan.path


# ------------------------------------------------------------------ window and tabs
def test_window_has_exactly_the_read_only_tabs(qapp, tmp_path):
    from wurmcompanion.window import CompanionWindow
    w = CompanionWindow(_ctl(tmp_path))
    names = [w.tabs.tabText(i) for i in range(w.tabs.count())]
    assert names == ["Info", "Map", "Cave Map", "Deed", "Tools", "Journal", "Animal Husbandry"]
    assert "Calibration" not in names
    labels = {b.text() for b in w.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)}
    assert not labels & {"Start", "Pause", "Stop", "Resume", "Mini panel", "Calibration", "Setup wizard"}
    assert "READ-ONLY" in w.ro_badge.text() and "Wurm Companion" in w.windowTitle()
    w.close()


def test_every_tab_builds_and_tools_has_all_pages(qapp, tmp_path):
    from wurmcompanion.window import CompanionWindow
    w = CompanionWindow(_ctl(tmp_path))
    w.resize(1260, 800); w.show(); qapp.processEvents()
    t = w.show_tools("market")
    assert [t.tabText(i) for i in range(t.count())] == ["Skills", "Timers", "Alerts", "Session", "Market"]
    t.show_page("unknown-page")                                # an unknown page request is ignored, no crash
    assert t.tabText(t.currentIndex()) == "Market"
    m = w.show_map()
    assert not hasattr(m, "b_planner")
    assert w.show_info() is not None and w.show_map() is not None
    d = w.show_deed()
    assert d.plan is not None or hasattr(d, "canvas")
    w.close()


def test_info_tab_keeps_its_natural_height_in_a_short_window(qapp, tmp_path):
    """The log-source row takes room: the upkeep rows must not be squeezed into each other."""
    from PySide6.QtWidgets import QScrollArea
    from wurmcompanion.window import CompanionWindow
    ctl = _ctl(tmp_path)
    w = CompanionWindow(ctl)
    w.resize(1260, 700); w.show(); w.show_info(); qapp.processEvents()
    assert isinstance(w.info_tab.parentWidget().parentWidget(), QScrollArea) or w.info_scroll.widget() is w.info_tab
    assert w.info_tab.height() >= w.info_tab.minimumSizeHint().height()
    rows = [c for c in (w.info_tab.up_w, w.info_tab.up_h) if c.isVisible()]
    assert len(rows) == 2 and not rows[0].geometry().intersects(rows[1].geometry())
    w.close()


def test_deed_prefills_upkeep_calculator(qapp, tmp_path):
    from wurmcompanion.window import CompanionWindow
    ctl = _ctl(tmp_path)
    w = CompanionWindow(ctl)
    w.show_info()
    d = w.show_deed()
    qapp.processEvents()
    plan = ctl.current_deed()
    assert plan is not None and plan.deed.status == "closed"
    sz = (plan.deed.x1 - plan.deed.x0, plan.deed.y1 - plan.deed.y0)
    assert sz == (52, 37)
    w.info_tab.apply_deed(plan)
    assert (w.info_tab.up_w.value(), w.info_tab.up_h.value()) == sz
    assert "52 × 37" in w.info_tab.deed_note_lbl.text() and "perimeter" in w.info_tab.deed_note_lbl.text().lower()
    w.close()


def test_header_text_fits_font_independent(qapp, tmp_path):
    from wurmcompanion.window import CompanionWindow
    ctl = _ctl(tmp_path)
    ctl.settings.character = "A Rather Long Character Name"
    w = CompanionWindow(ctl)
    lay = w.header_frame.layout()
    base = max(1100, lay.minimumSize().width())
    for width in (base, base + 300):
        w.resize(width, 760); w.show(); qapp.processEvents()
        w._tick(); qapp.processEvents()
        b = w.ro_badge
        assert b.minimumWidth() >= b.fontMetrics().horizontalAdvance(b.text()) + 20
        assert b.width() >= b.fontMetrics().horizontalAdvance(b.text()) + 16
        geoms = [x.geometry() for x in (w.app_name_lbl, w.version_lbl, b, w.char_label, w.currency_badge, w.b_settings) if x.isVisible()]
        for i in range(len(geoms)):
            for j in range(i + 1, len(geoms)):
                assert not geoms[i].intersects(geoms[j]), (width, i, j, geoms[i], geoms[j])
    w.close()


def test_currency_badge_shows_balances(qapp, tmp_path):
    from wurmcompanion.core.events import parse_line
    from wurmcompanion.window import CompanionWindow
    ctl = _ctl(tmp_path)
    w = CompanionWindow(ctl)
    w.resize(1260, 800); w.show(); qapp.processEvents()
    for line in ("[10:00:00] Your bank balance is 3 gold and 20 silver.",):
        ev = parse_line(line, "event")
        if ev is not None:
            ctl._on_event(ev)
    w._tick(); qapp.processEvents()
    assert w.currency_badge.text()
    w.close()


def test_settings_dialog_saves_and_mutes(qapp, tmp_path, monkeypatch):
    from wurmcompanion.core import alarm
    from wurmcompanion.window import SettingsDialog
    ctl = _ctl(tmp_path)
    dlg = SettingsDialog(ctl)
    dlg.c_mute.setChecked(True); dlg.c_ore.setChecked(False)
    dlg.accept()
    assert ctl.settings.mute_sounds and not ctl.settings.map_mined_ore
    alarm.set_muted(False)


def test_selftest_report_in_a_fresh_process(tmp_path):
    out = tmp_path / "self.txt"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", WC_MUTE="1", APPDATA=str(tmp_path), PYTHONPATH=str(ROOT))
    r = subprocess.run([sys.executable, "-m", "wurmcompanion", "--selftest", str(out)], capture_output=True, text=True, env=env,
                       cwd=str(ROOT), timeout=240)
    text = out.read_text() if out.exists() else ""
    assert r.returncode == 0 and "RESULT OK" in text, (r.stderr[-1500:], text)
    assert "forbidden modules loaded: none" in text and text.count(" built") == 6


def test_spec_is_one_file_so_no_program_folder_ships():
    spec = (ROOT / "wurmcompanion.spec").read_text(encoding="utf-8")
    assert "COLLECT(" not in spec and "exclude_binaries=True" not in spec
    assert re.search(r"EXE\(pyz, a\.scripts, a\.binaries, a\.datas", spec)
    assert "noarchive=False" in spec                                   # code goes into the archive as bytecode, never as .py
    datas = re.search(r"datas = \[(.*?)\]\n", spec).group(1)
    assert ".py" not in datas and "tests" not in datas and "docs" not in datas


def test_no_personal_data_in_any_bundled_package_or_default():
    rx = _personal_rx()
    files = list((ROOT / "wurmcompanion").rglob("*.py"))
    bad = [str(p) for p in files if rx.search(_without_allowed_urls(p.read_text(encoding="utf-8")))]
    assert not bad
    from wurmcompanion.settings import CompanionSettings
    s = CompanionSettings()
    assert s.wurm_dir == "" and s.character == "" and not s.first_run_done


def test_firstrun_mentions_deed_export_tip(qapp, tmp_path):
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.window import FirstRunDialog
    s = CompanionSettings(); s.wurm_dir = ""; s.character = ""
    ctl = CompanionController(s, save=False)
    dlg = FirstRunDialog(ctl)
    from PySide6.QtWidgets import QLabel
    texts = " ".join(w.text() for w in dlg.findChildren(QLabel))
    assert "Settlement Plan" in texts and "Export" in texts
    assert "deed.<Deed_Name>.YYYYMMDD.HHMM.MAP" in texts


def test_map_cache_temp_files_are_pid_unique(tmp_path):
    from wurmcompanion.core.worldmap.coords import SERVERS
    from wurmcompanion.core.worldmap.store import MapCache
    import os
    c = MapCache(SERVERS["Cadence"], str(tmp_path))
    # write_json uses pid in tmp name; after success only final file remains
    c.write_json("view", {"server": "Cadence"})
    assert (tmp_path / "view.json").exists()
    leftovers = list(tmp_path.glob("*.tmp"))
    assert leftovers == []
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
    c._save_png(str(tmp_path / "x.png"), png)
    assert (tmp_path / "x.png").exists()


def test_deed_tab_empty_state_mentions_export_steps(qapp, tmp_path):
    from PySide6.QtWidgets import QLabel
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.settings import CompanionSettings
    from wurmcompanion.core.gui.deed_tab import DeedTab
    s = CompanionSettings(); s.wurm_dir = str(tmp_path); s.character = "Tester"
    ctl = CompanionController(s, save=False)
    tab = DeedTab(ctl)
    assert hasattr(tab, "b_how") and "export" in tab.b_how.text().lower()
    tab._build_summary()
    texts = " ".join(w.text() for w in tab.body.findChildren(QLabel))
    assert "Settlement Plan" in texts and "Export" in texts
