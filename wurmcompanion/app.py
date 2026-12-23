"""Wurm Companion entry point.

wurmcompanion.exe                       normal start
wurmcompanion.exe --tab map|deed|tools|journal|info     open this tab first
wurmcompanion.exe --screenshot out.png [--tab T] [--wait S]    render the window to a PNG and exit (no sound, nothing saved)
wurmcompanion.exe --selftest report.txt   open every tab, then report what is loaded / bundled (must contain no input code)
"""
from __future__ import annotations

import argparse
import os
import sys

from . import APP_NAME, TITLE, __version__

APP_USER_MODEL_ID = "WurmCompanion.GUI"


def _set_app_id():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def selftest(report_path: str) -> int:
    """Open all four tabs on a throw-away controller (nothing saved, no sound), then report loaded and bundled forbidden modules."""
    lines = ["%s %s selftest" % (TITLE, __version__), "frozen=%s" % bool(getattr(sys, "frozen", False))]
    ok = False
    try:
        from wurmcompanion.core import alarm
        alarm.force_mute()
        from PySide6.QtWidgets import QApplication
        from wurmcompanion.core.gui import theme
        from . import guard
        from .controller import CompanionController
        from .settings import CompanionSettings
        from .window import CompanionWindow
        app = QApplication.instance() or QApplication(sys.argv[:1])
        theme.apply(app, "forge")
        ctl = CompanionController(CompanionSettings(), save=False)
        win = CompanionWindow(ctl)
        for name in ("Info", "Map", "Cave Map", "Deed", "Tools", "Journal"):
            getattr(win, "show_" + name.lower().replace(" ", ""))()
            lines.append("tab %s built" % name)
        t = win.show_tools("market")
        tool_pages = [t.tabText(i) for i in range(t.count())]
        one_page = all(n in tool_pages for n in ("Skills", "Timers", "Alerts", "Session", "Market")) and len(tool_pages) == 5
        loaded = guard.audit_loaded()
        lines.append("forbidden modules loaded: %s" % (", ".join(loaded) or "none"))
        bundled = [n for n, there in guard.audit_bundled().items() if there]
        lines.append("forbidden modules findable (bundled / installed): %s" % (", ".join(bundled) or "none"))
        lines.append("checked %d forbidden names, %d modules loaded" % (len(guard.FORBIDDEN_MODULES), len(sys.modules)))
        frozen = bool(getattr(sys, "frozen", False))
        ok = one_page and not loaded and (not bundled or not frozen)          # from source the dev environment may have e.g. mss installed
        ctl.shutdown(); win.deleteLater()
    except Exception as e:
        import traceback
        lines.append("ERROR %r" % e)
        lines.append(traceback.format_exc())
    lines.append("RESULT %s" % ("OK" if ok else "FAIL"))
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def _characters(wurm_dir: str):
    try:
        from wurmcompanion.core import discovery
        return list(discovery.list_characters(wurm_dir)) if wurm_dir else []
    except Exception:
        return []


def _autodetect(settings) -> None:
    """First start with no saved folder: take the first Wurm folder found, and the character when there is only one."""
    try:
        from wurmcompanion.core import discovery
        if not settings.wurm_dir:
            found = discovery.candidate_wurm_dirs()
            if found:
                settings.wurm_dir = found[0]
        if settings.wurm_dir and not settings.character:
            names = discovery.list_characters(settings.wurm_dir)
            if len(names) == 1:
                settings.character = names[0]
    except Exception:
        pass



def _install_crash_log() -> None:
    """Write Python fatals and faulthandler dumps under the Companion data dir (never under the onefile temp extract)."""
    try:
        import faulthandler
        from .settings import data_dir
        d = data_dir()
        path = os.path.join(d, "crash.log")
        import time as time_mod
        f = open(path, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=f, all_threads=True)
        def _hook(exctype, value, tb):
            import traceback
            try:
                f.write("==== uncaught %s ====\n" % time_mod.strftime("%Y-%m-%d %H:%M:%S"))
                traceback.print_exception(exctype, value, tb, file=f)
                f.flush()
            except Exception:
                pass
            sys.__excepthook__(exctype, value, tb)
        sys.excepthook = _hook
    except Exception:
        pass


def _preload_native_libs() -> None:
    """Import OpenCV on the GUI thread before any map worker thread. Avoids a first-import race in the onefile build."""
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except Exception:
        pass


def _just_updated(args) -> bool:
    """True when the updater started this process (an environment hint; the old --after-update flag is still accepted)."""
    from wurmcompanion.core.updater import AFTER_UPDATE_ENV
    hint = os.environ.pop(AFTER_UPDATE_ENV, "")
    return bool(hint) or bool(getattr(args, "after_update", False))


def _claim_instance(app, profile: str, just_updated: bool, wait: float = 12.0) -> bool:
    """Take the single-instance lock.  Right after an update the old copy may still be closing, so retry for a while."""
    import time
    ok = _single_instance(app, profile)
    end = time.time() + wait
    while not ok and just_updated and time.time() < end:
        time.sleep(0.4)
        ok = _single_instance(app, profile)
    return ok


def _single_instance(app, profile: str = "") -> bool:
    """True = we are the only interactive instance. A second interactive launch raises the first and exits.
    Screenshot / selftest launches skip this so the build scripts can run them while the app is open."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    key = "WurmCompanion-v1-single" + (("-" + profile) if profile else "")      # a separate --settings-file is a separate profile
    sock = QLocalSocket(app)
    sock.connectToServer(key)
    if sock.waitForConnected(200):
        sock.write(QByteArray(b"raise\n"))
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return False
    QLocalServer.removeServer(key)
    server = QLocalServer(app)
    if not server.listen(key):
        return True
    def _on_connect():
        client = server.nextPendingConnection()
        if client:
            client.waitForReadyRead(500)
            client.deleteLater()
        for w in app.topLevelWidgets():
            if w.isWindow() and w.isVisible():
                w.showNormal(); w.raise_(); w.activateWindow()
                break
    server.newConnection.connect(_on_connect)
    app._companion_single_server = server
    return True

def _start_update_housekeeping(win) -> None:
    """Delete the '.old' exe an earlier update left behind (retrying a while: it can still be locked right after the swap),
    and start the once-a-day update check a few seconds after the window is up (never blocks the start)."""
    import threading
    from PySide6.QtCore import QTimer
    from .core import updater
    if updater.can_self_update():
        def _cleanup():
            import time as _t
            exe = updater.current_exe()
            for _ in range(30):
                if updater.cleanup_old(exe):
                    return
                _t.sleep(2)
        threading.Thread(target=_cleanup, name="UpdateCleanup", daemon=True).start()
    QTimer.singleShot(4000, win.updates.check_on_launch)


def _whats_new_on_start(win, settings_existed: bool) -> None:
    try:
        win.whats_new_on_start(settings_existed)
    except Exception:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wurmcompanion")
    ap.add_argument("--tab", default="", choices=["", "info", "map", "cave", "deed", "tools", "journal", "husbandry"], help="open this tab at start")
    ap.add_argument("--page", default="skills", help="with --tab tools: skills|timers|alerts|session|market; with --tab journal: deliveries|affinities|rarity|animals|bank|friends|area events|deeds")
    ap.add_argument("--screenshot", metavar="PNG", help="render the window to PNG and exit (nothing is saved, no sound)")
    ap.add_argument("--selftest", metavar="TXT", help="open every tab and write a report of loaded / bundled forbidden modules, then exit")
    ap.add_argument("--settings-file", default="", help="use a different settings.json")
    ap.add_argument("--wait", type=float, default=4.0, help="seconds to run before the screenshot")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--after-update", action="store_true", help=argparse.SUPPRESS)      # set by the updater when it restarts the app
    args = ap.parse_args(argv)
    if args.version:
        print("%s %s" % (TITLE, __version__))
        return 0
    if args.screenshot or args.selftest:
        from wurmcompanion.core import alarm
        alarm.force_mute()
    if args.screenshot and "QT_QPA_PLATFORM" not in os.environ and not sys.platform.startswith("win"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    if args.selftest:
        return selftest(args.selftest)

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.core.gui import theme
    from .controller import CompanionController
    from .settings import CompanionSettings, settings_path
    from .window import CompanionWindow, assets_dir

    _set_app_id()
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    _install_crash_log()
    _preload_native_libs()
    if not args.screenshot and not args.selftest:
        profile = ""
        if args.settings_file:
            import hashlib
            profile = hashlib.sha1(os.path.abspath(args.settings_file).lower().encode("utf-8")).hexdigest()[:10]
        if not _claim_instance(app, profile, _just_updated(args)):
            return 0
    sf = args.settings_file or settings_path()
    settings_existed = os.path.isfile(sf)
    settings = CompanionSettings.load(sf)
    theme.apply(app, settings.ui_theme or "forge")
    if not args.screenshot and not (settings.wurm_dir and settings.character):
        _autodetect(settings)
    ico = os.path.join(assets_dir(), "icon.png")
    if os.path.exists(ico):
        app.setWindowIcon(QIcon(ico))
    ctl = CompanionController(settings, save=not args.screenshot, settings_path=sf)
    win = CompanionWindow(ctl)
    win.show()
    if args.tab:
        try:
            if args.tab == "tools":
                win.show_tools(args.page)
            elif args.tab == "journal":
                win.show_journal(args.page if args.page != "skills" else "deliveries")
            elif args.tab == "cave":
                win.show_cavemap()
            else:
                getattr(win, "show_" + args.tab)()
        except Exception:
            pass
    if not args.screenshot:
        if not settings.first_run_done:
            settings.first_run_done = True
            ctl.save()
            if not (settings.wurm_dir and settings.character) or len(_characters(settings.wurm_dir)) != 1:
                try:
                    from .window import FirstRunDialog
                    FirstRunDialog(ctl, win).exec()
                except Exception:
                    pass
    if not args.screenshot:
        QTimer.singleShot(800, lambda: _whats_new_on_start(win, settings_existed))
    ctl.start_services()
    if not args.screenshot:
        _start_update_housekeeping(win)
    if args.screenshot:
        def grab():
            win.grab().save(args.screenshot)
            ctl.shutdown()
            os._exit(0)
        QTimer.singleShot(int(args.wait * 1000), grab)
    return app.exec()
