"""'Log source' control (0.4.1): which Wurm folder and character the app reads its logs from.  Shown at the top of the window and
in Settings; both follow the Controller, so changing one updates the other."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QVBoxLayout)

from .. import discovery, logsource
from . import theme


class LogSourcePanel(QFrame):
    def __init__(self, ctl, parent=None, compact: bool = True):
        super().__init__(parent)
        self.ctl = ctl
        self.setObjectName("logsource")
        self.setStyleSheet("QFrame#logsource { background:%s; border-bottom:1px solid %s; }" % (theme.PANEL, theme.BORDER))
        v = QVBoxLayout(self); v.setContentsMargins(18, 8, 18, 8); v.setSpacing(4)
        r1 = QHBoxLayout(); r1.setSpacing(8)
        lab = QLabel("Log source"); lab.setObjectName("h2")
        self.folder = QLineEdit(); self.folder.setPlaceholderText("Wurm folder (the one that contains 'players')")
        self.folder.setToolTip("The folder that contains 'players', often C:\\Users\\<you>\\wurm")
        self.b_browse = QPushButton("Browse..."); self.b_browse.clicked.connect(self._browse)
        self.b_detect = QPushButton("Auto-detect"); self.b_detect.clicked.connect(self._detect)
        self.combo = QComboBox(); self.combo.setMinimumWidth(140); self.combo.setToolTip("Character (folders found in players/)")
        self.b_apply = QPushButton("Apply"); self.b_apply.clicked.connect(self.apply)
        self.b_remove = QPushButton("Remove"); self.b_remove.setToolTip("Forget this folder and character (stops reading logs)")
        self.b_remove.clicked.connect(self.remove)
        for w in (lab,):
            r1.addWidget(w)
        r1.addWidget(self.folder, 1); r1.addWidget(self.b_browse); r1.addWidget(self.b_detect)
        r1.addWidget(QLabel("Character")); r1.addWidget(self.combo); r1.addWidget(self.b_apply); r1.addWidget(self.b_remove)
        self.status = QLabel(""); self.status.setWordWrap(True); self.status.setTextFormat(Qt.RichText)
        v.addLayout(r1); v.addWidget(self.status)
        self.folder.textChanged.connect(self._folder_edited)
        self.combo.currentTextChanged.connect(lambda _t: self.update_check())
        self._loading = False
        self.load_from_settings()
        ctl.log_source_listeners.append(self._external_change)
        self.timer = QTimer(self); self.timer.timeout.connect(self.update_check); self.timer.start(5000)   # live "last written"

    # ---- state
    def load_from_settings(self):
        s = self.ctl.settings
        self._loading = True
        self.folder.setText(s.wurm_dir)
        self._fill_combo(s.wurm_dir, s.character)
        self._loading = False
        self.update_check()

    def _fill_combo(self, wurm_dir: str, want: str = ""):
        names = discovery.list_characters(wurm_dir) if wurm_dir else []
        self.combo.blockSignals(True)
        self.combo.clear()
        if not want and len(names) != 1:
            self.combo.addItem("")                       # no saved character: nothing is picked for the user
        self.combo.addItems(names)
        if want:
            i = self.combo.findText(want, Qt.MatchFixedString)
            if i >= 0:
                self.combo.setCurrentIndex(i)
            elif want:                                   # a saved character that is no longer there stays visible so it can be removed
                self.combo.insertItem(0, want); self.combo.setCurrentIndex(0)
        self.combo.blockSignals(False)

    def _folder_edited(self, _t: str):
        if self._loading:
            return
        cur = self.combo.currentText()
        self._fill_combo(self.folder.text().strip().strip('"'), cur)
        self.update_check()

    def _external_change(self):
        self.load_from_settings()

    # ---- check
    def current_check(self) -> "logsource.LogCheck":
        return logsource.check(self.folder.text(), self.combo.currentText())

    def update_check(self) -> "logsource.LogCheck":
        c = self.current_check()
        s = self.ctl.settings
        active = (s.wurm_dir, s.character) == (c.wurm_dir, c.character) and c.ok
        if c.ok:
            msg = "<span style='color:%s'>&#10003; %s</span> &nbsp; %s" % (theme.GOOD, c.character, c.live_text())
            if c.warnings and c.event_exists:
                msg += "<br><span style='color:%s'>%s</span>" % (theme.WARN, c.warnings[0])
            msg += ("" if active else "<br><span style='color:%s'>Not applied yet - press Apply to read this folder.</span>" % theme.WARN)
        else:
            msg = "<span style='color:%s'>%s</span>" % (theme.BAD, c.error)
        cur = self.ctl.log_dir
        if s.wurm_dir or s.character:
            import os
            if cur and not os.path.isdir(cur):
                msg += "<br><span style='color:%s'>The saved folder %s no longer exists - Remove it or choose another.</span>" % (theme.BAD, cur)
        self.status.setText(msg)
        self.b_apply.setEnabled(c.ok and not (active and self.ctl.tailer is not None))
        self.b_remove.setEnabled(bool(s.wurm_dir or s.character or self.folder.text().strip()))
        return c

    # ---- actions
    def _browse(self):
        start = self.folder.text().strip() or ""
        d = QFileDialog.getExistingDirectory(self, "Choose your Wurm folder (the one that contains 'players')", start)
        if d:
            self.set_folder(d)

    def set_folder(self, d: str):
        self.folder.setText(d.replace("/", "\\") if "\\" in d or d[1:3] == ":/" else d)

    def _detect(self):
        found = logsource.detect()
        if not found:
            self.status.setText("<span style='color:%s'>No Wurm folder was found in the usual places. Use Browse and pick the folder "
                                "that contains 'players'.</span>" % theme.BAD)
            return None
        if len(found) == 1:
            self.set_folder(found[0]); return found[0]
        m = QMenu(self)
        for f in found:
            m.addAction(f, lambda f=f: self.set_folder(f))
        m.exec(self.b_detect.mapToGlobal(self.b_detect.rect().bottomLeft()))
        return found[0]

    def apply(self) -> "logsource.LogCheck":
        c = self.ctl.switch_log_source(self.folder.text(), self.combo.currentText())
        self._loading = True
        if c.ok:
            self.folder.setText(c.wurm_dir)
        self._loading = False
        self.update_check()
        if not c.ok:
            self.status.setText("<span style='color:%s'>Not changed: %s</span>" % (theme.BAD, c.error))
        return c

    def remove(self):
        self.ctl.clear_log_source()
        self.load_from_settings()

    def closeEvent(self, e):
        try:
            self.ctl.log_source_listeners.remove(self._external_change)
        except ValueError:
            pass
        super().closeEvent(e)
