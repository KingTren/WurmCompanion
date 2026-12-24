"""'Update available' dialog and the background update check (see core/updater.py).  Nothing is ever installed without a click
on 'Update now'; the check itself only reads public GitHub release data."""
from __future__ import annotations

import os
import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget)

from .. import net, updater
from ... import TITLE, __version__


def open_release_page(url: str) -> None:
    if url.startswith("https://github.com/%s/" % updater.REPO):
        from ..openurl import open_url
        open_url(url)


class UpdateController(QObject):
    """Runs the once-a-day check in a background thread and opens the dialog on the GUI thread when a newer release exists."""
    found = Signal(object, bool)          # ReleaseInfo, manual
    status = Signal(str)                  # text for the Settings page after 'Check now'

    def __init__(self, ctl, parent_widget: Optional[QWidget] = None, get: Optional[Callable[..., bytes]] = None):
        super().__init__(parent_widget)
        self.ctl = ctl
        self.parent_widget = parent_widget
        self._get = get
        self._busy = False
        self.dialog: Optional["UpdateDialog"] = None
        self.found.connect(self._on_found)

    # -- checks
    def check_on_launch(self) -> bool:
        """Start the automatic check when it is switched on and none ran in the last 24 hours.  Never blocks."""
        if not updater.should_check(self.ctl.settings):
            return False
        return self._start(False)

    def check_now(self) -> bool:
        return self._start(True)

    def _start(self, manual: bool) -> bool:
        if self._busy:
            return False
        self._busy = True
        s = self.ctl.settings
        s.update_last_check = time.time()                   # an attempt counts, so a failing network is not retried every start
        try:
            self.ctl.save()
        except Exception:
            pass
        threading.Thread(target=self._work, args=(manual,), name="UpdateCheck", daemon=True).start()
        return True

    def _work(self, manual: bool):
        try:
            try:
                info = updater.fetch_latest(self._get)
            except Exception as e:                           # offline, rate limit, odd data: silent unless the user asked
                if manual:
                    if net.is_cert_error(e):
                        self.status.emit("Could not check for updates: " + net.cert_error_text(e))
                    else:
                        self.status.emit("Could not check for updates right now (no connection, or GitHub did not answer).")
                return
            if updater.should_offer(info, self.ctl.settings, manual):
                self.found.emit(info, manual)
                if manual:
                    self.status.emit("Version %s is available." % info.version)
            elif manual:
                if updater.is_newer(info.tag):
                    self.status.emit("Version %s is available (you skipped it)." % info.version)
                else:
                    self.status.emit("You have the latest version (%s)." % __version__)
        finally:
            self._busy = False

    # -- dialog
    def _on_found(self, info, manual):
        if self.dialog is not None and self.dialog.isVisible():
            return
        self.dialog = UpdateDialog(info, self.ctl, self.parent_widget)
        self.dialog.show()


class UpdateDialog(QDialog):
    progress = Signal(int, int)
    downloaded = Signal(str)
    failed = Signal(str)

    def __init__(self, info: "updater.ReleaseInfo", ctl, parent=None, current_exe: Optional[str] = None):
        super().__init__(parent)
        self.info, self.ctl = info, ctl
        self.exe = current_exe or updater.current_exe()
        self.self_update = updater.can_self_update() and updater.WIN_ASSET in info.assets and (updater.WIN_ASSET + ".sha256") in info.assets
        self._cancel = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self.setWindowTitle("%s - Update available" % TITLE)
        self.setModal(True)
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.setSpacing(8)
        head = QLabel("Update available"); head.setObjectName("h2")
        v.addWidget(head)
        v.addWidget(QLabel("%s %s is ready. You have version %s." % (TITLE, info.version, __version__)))
        self.notes = QPlainTextEdit(); self.notes.setReadOnly(True); self.notes.setFixedHeight(140); self.notes.setFont(self.font())
        self.notes.setPlainText(info.excerpt() or "No release notes.")
        v.addWidget(self.notes)
        link = QLabel('<a href="%s" style="color:#b2430f">Open the release page</a>' % info.page)
        link.setTextFormat(Qt.RichText); link.setOpenExternalLinks(False)
        link.linkActivated.connect(open_release_page)
        v.addWidget(link)
        if self.self_update:
            how = ("Update now downloads WurmCompanion.exe from GitHub, checks it against the release's SHA-256 checksum, replaces "
                   "this program and restarts it. Nothing is installed until you click it.")
        elif os.sys.platform == "darwin":
            how = "On a Mac the new version is installed by hand: open the release page and download WurmCompanion-mac.zip."
        elif os.sys.platform.startswith("linux"):
            how = ("On Linux the new version is installed by hand: open the release page and download "
                   "WurmCompanion-linux-x86_64.tar.gz.")
        elif not getattr(os.sys, "frozen", False):
            how = "This copy runs from source, so it never replaces itself. Get the new version from the release page."
        else:
            how = "Open the release page to download the new version."
        self.how = QLabel(how); self.how.setWordWrap(True); self.how.setObjectName("muted")
        v.addWidget(self.how)
        self.bar = QProgressBar(); self.bar.setVisible(False); self.bar.setRange(0, 100)
        v.addWidget(self.bar)
        self.status = QLabel(""); self.status.setWordWrap(True); self.status.setVisible(False)
        v.addWidget(self.status)
        row = QHBoxLayout()
        self.b_update = QPushButton("Update now" if self.self_update else "Open release page")
        self.b_later = QPushButton("Later")
        self.b_skip = QPushButton("Skip this version")
        for b in (self.b_update, self.b_later, self.b_skip):
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.b_update.clicked.connect(self.update_now)
        self.b_later.clicked.connect(self.later)
        self.b_skip.clicked.connect(self.skip)
        self.progress.connect(self._on_progress)
        self.downloaded.connect(self._on_downloaded)
        self.failed.connect(self._on_failed)

    # -- buttons
    def later(self):
        if self._worker is not None and self._worker.is_alive():
            self._cancel.set()
            return
        self.reject()

    def skip(self):
        self.ctl.settings.update_skipped_version = self.info.tag
        try:
            self.ctl.save()
        except Exception:
            pass
        self.reject()

    def update_now(self):
        if not self.self_update:
            open_release_page(self.info.page)
            self.accept()
            return
        if not updater.folder_writable(os.path.dirname(self.exe)):
            self._say("The folder %s is not writable, so the program cannot replace itself. Opening the release page instead; "
                      "download the new version from there." % os.path.dirname(self.exe), bad=True)
            open_release_page(self.info.page)
            return
        self._cancel.clear()
        self.b_update.setEnabled(False); self.b_skip.setEnabled(False); self.b_later.setText("Cancel")
        self.bar.setVisible(True); self.bar.setValue(0)
        self._say("Downloading %s..." % updater.WIN_ASSET)
        dest = self.exe + ".new"
        self._worker = threading.Thread(target=self._download, args=(dest,), name="UpdateDownload", daemon=True)
        self._worker.start()

    def _download(self, dest: str):
        try:
            path = updater.download_and_verify(self.info, dest, progress=lambda a, b: self.progress.emit(a, b),
                                               cancelled=self._cancel.is_set)
            self.downloaded.emit(path)
        except updater.UpdateError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit("update failed (%s)" % (net.cert_error_text(e) if net.is_cert_error(e) else e))

    # -- results (GUI thread)
    def _on_progress(self, got: int, total: int):
        if total > 0:
            self.bar.setRange(0, 100); self.bar.setValue(int(got * 100 / total))
            self._say("Downloading %s... %.1f of %.1f MB" % (updater.WIN_ASSET, got / 1e6, total / 1e6))
        else:
            self.bar.setRange(0, 0)

    def _on_failed(self, msg: str):
        self.bar.setVisible(False)
        self.b_update.setEnabled(True); self.b_skip.setEnabled(True); self.b_later.setText("Later")
        if msg == "cancelled":
            self._say("Cancelled. Nothing was changed.")
        else:
            self._say("Update not installed: %s. Nothing was changed; you can try again or use the release page." % msg, bad=True)

    def _on_downloaded(self, path: str):
        self._say("Checksum verified. Installing...")
        try:
            updater.swap_exe(self.exe, path)
        except updater.UpdateError as e:
            self._on_failed(str(e))
            updater._remove(path)
            return
        self._say("Updated. Restarting...")
        self.restart_hook()

    def restart_hook(self):
        """Start the new exe and quit this one (the settings are saved by the window's close)."""
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        srv = getattr(app, "_companion_single_server", None)
        if srv is not None:
            srv.close()                                   # so the new copy is not mistaken for a second instance
        try:
            import sys
            updater.relaunch(self.exe, tuple(a for a in sys.argv[1:] if a != "--after-update"))
        except Exception as e:
            self._say("Updated, but the program could not restart itself (%s). Please start it again." % e, bad=True)
            return
        self.accept()
        w = self.parent()
        QTimer.singleShot(200, lambda: (w.close() if w is not None else None, app.quit()))

    def _say(self, text: str, bad: bool = False):
        from . import theme
        self.status.setVisible(True)
        self.status.setText(text)
        self.status.setStyleSheet("color: %s" % (theme.BAD if bad else theme.TEXT))

    def closeEvent(self, ev):
        if self._worker is not None and self._worker.is_alive():
            self._cancel.set()
        super().closeEvent(ev)
