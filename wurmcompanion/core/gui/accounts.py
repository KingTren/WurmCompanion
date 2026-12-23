"""Watch several characters at once in this one window: a compact switcher in the header and a 'Manage accounts' picker.

Read-only like the rest of Wurm Companion: it only chooses which of your own character log folders are read."""
from __future__ import annotations

from typing import Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)

from .. import discovery
from .. import characters as chars
from .. import alarm
from . import theme

MAX_PILLS = 4          # more watched characters than this: a drop-down instead of pills


def color_icon(color: str, size: int = 12) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


class ManageAccountsDialog(QDialog):
    """Tick every character whose logs should be watched at the same time, and pick each one's alert sound and colour."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("Manage accounts")
        self.setMinimumWidth(640)
        v = QVBoxLayout(self)
        note = QLabel("Tick every character you play at the same time. All ticked characters are watched together in this "
                      "window: their timers, alerts, skills, journal and Animal Husbandry keep updating in the background. "
                      "Each character keeps its own timers, journal and herds, and can have its own alert sound and colour.")
        note.setWordWrap(True)
        v.addWidget(note)
        s = ctl.settings
        names = list(discovery.list_characters(s.wurm_dir)) if s.wurm_dir else []
        watched = ctl.watched_characters() if hasattr(ctl, "watched_characters") else ([s.character] if s.character else [])
        for w in watched:
            if w and w.lower() not in [n.lower() for n in names]:
                names.append(w)
        self.boxes: List[QCheckBox] = []
        self.rows: Dict[str, dict] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        for col, text in enumerate(("Watch", "Alert sound", "", "", "Colour")):
            lab = QLabel(text); lab.setObjectName("muted")
            grid.addWidget(lab, 0, col)
        if not names:
            v.addWidget(QLabel("No character folders found. Choose your Wurm folder under Settings > Log source first."))
        for i, n in enumerate(names, start=1):
            cb = QCheckBox(n)
            cb.setChecked(n.lower() in [w.lower() for w in watched])
            grid.addWidget(cb, i, 0)
            self.boxes.append(cb)
            sound = QComboBox()
            for key in alarm.PRESET_ORDER + ["custom"]:
                sound.addItem(alarm.PRESET_LABELS[key], key)
            preset, wav = chars.sound_for(s, n)
            k = sound.findData(preset)
            sound.setCurrentIndex(max(0, k))
            grid.addWidget(sound, i, 1)
            browse = QPushButton("Browse .wav...")
            browse.setToolTip(wav or "Choose a .wav file for this character")
            grid.addWidget(browse, i, 2)
            test = QPushButton("Test")
            test.setToolTip("Play this character's alert sound")
            grid.addWidget(test, i, 3)
            color = QComboBox()
            for key in chars.COLOR_ORDER:
                color.addItem(color_icon(chars.COLORS[key]), chars.COLOR_LABELS[key], key)
            ck = color.findData(chars.color_key_for(s, n))
            color.setCurrentIndex(max(0, ck))
            grid.addWidget(color, i, 4)
            self.rows[n] = {"sound": sound, "browse": browse, "test": test, "color": color, "wav": wav}
            sound.currentIndexChanged.connect(lambda _i, n=n: self._sound_changed(n))
            browse.clicked.connect(lambda _c=False, n=n: self._browse(n))
            test.clicked.connect(lambda _c=False, n=n: self._test(n))
            self._sound_changed(n)
        v.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(QLabel("Show"))
        self.active = QComboBox()
        row.addWidget(self.active, 1)
        v.addLayout(row)
        self.status = QLabel("")
        self.status.setStyleSheet("color:%s" % theme.BAD)
        v.addWidget(self.status)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        for cb in self.boxes:
            cb.toggled.connect(self._fill_active)
        self._fill_active()
        i = self.active.findText(s.character, Qt.MatchFixedString)
        if i >= 0:
            self.active.setCurrentIndex(i)

    def selected(self) -> List[str]:
        return [cb.text() for cb in self.boxes if cb.isChecked()]

    def _sound_changed(self, n: str):
        r = self.rows[n]
        r["browse"].setVisible(r["sound"].currentData() == "custom")

    def _browse(self, n: str):
        path, _f = QFileDialog.getOpenFileName(self, "Choose a .wav sound for %s" % n, "", "Sound files (*.wav)")
        if path:
            self.rows[n]["wav"] = path
            self.rows[n]["browse"].setToolTip(path)

    def _test(self, n: str):
        r = self.rows[n]
        if hasattr(self.ctl, "play_character_sound"):
            self.ctl.play_character_sound(n, r["sound"].currentData() or "classic", r["wav"])

    def _fill_active(self, *_a):
        cur = self.active.currentText()
        self.active.blockSignals(True)
        self.active.clear()
        self.active.addItems(self.selected())
        i = self.active.findText(cur, Qt.MatchFixedString)
        if i >= 0:
            self.active.setCurrentIndex(i)
        self.active.blockSignals(False)

    def _accept(self):
        names = self.selected()
        if not names:
            self.status.setText("Tick at least one character.")
            return
        s = self.ctl.settings
        for n, r in self.rows.items():
            chars._set(s.character_sounds, n, r["sound"].currentData() or "classic")
            if r["wav"]:
                chars._set(s.character_sound_files, n, r["wav"])
            chars._set(s.character_colors, n, r["color"].currentData() or "teal")
        self.ctl.set_watched_characters(names, self.active.currentText() or names[0])
        self.accept()


class CharacterSwitcher(QWidget):
    """Header: one pill per watched character (click to show it), or a drop-down when many are watched, plus 'Accounts...'."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._sig = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
        self.pills: List[QPushButton] = []
        self.pill_box = QWidget()
        self.pill_lay = QHBoxLayout(self.pill_box)
        self.pill_lay.setContentsMargins(0, 0, 0, 0); self.pill_lay.setSpacing(4)
        self.combo = QComboBox()
        self.combo.setToolTip("Character shown in this window")
        self.combo.activated.connect(lambda _i: self._choose(self.combo.currentText()))
        self.manage = QPushButton("Accounts...")
        self.manage.setToolTip("Watch several characters at the same time in this window")
        self.manage.clicked.connect(self.open_manage)
        h.addWidget(self.pill_box); h.addWidget(self.combo); h.addWidget(self.manage)
        if hasattr(ctl, "log_source_listeners"):
            ctl.log_source_listeners.append(self.refresh)
        self.refresh()

    def _choose(self, name: str):
        if name and hasattr(self.ctl, "set_active_character"):
            self.ctl.set_active_character(name)

    def open_manage(self):
        ManageAccountsDialog(self.ctl, self.window()).exec()
        self._sig = None
        self.refresh()
        win = self.window()
        if hasattr(win, "refresh_character_badges"):
            win.refresh_character_badges()

    def refresh(self):
        ctl = self.ctl
        watched = ctl.watched_characters() if hasattr(ctl, "watched_characters") else []
        active = ctl.settings.character
        colors = tuple(chars.color_for(ctl.settings, n) for n in watched)
        sig = (tuple(watched), active, colors)
        if sig == self._sig:
            return
        self._sig = sig
        while self.pill_lay.count():
            it = self.pill_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self.pills = []
        many = len(watched) > 1
        use_combo = len(watched) > MAX_PILLS
        if many and not use_combo:
            for n in watched:
                col = chars.color_for(ctl.settings, n)
                b = QPushButton(n)
                b.setIcon(color_icon(col))
                b.setCheckable(True)
                b.setChecked(n.lower() == (active or "").lower())
                b.setToolTip("Show %s (the other watched characters keep running)" % n)
                b.clicked.connect(lambda _c=False, n=n: self._choose(n))
                b.setStyleSheet("QPushButton { border-bottom: 3px solid %s; } QPushButton:checked { font-weight: bold; }" % col)
                self.pill_lay.addWidget(b)
                self.pills.append(b)
        if use_combo:
            self.combo.blockSignals(True)
            self.combo.clear()
            for n in watched:
                self.combo.addItem(color_icon(chars.color_for(ctl.settings, n)), n)
            i = self.combo.findText(active, Qt.MatchFixedString)
            if i >= 0:
                self.combo.setCurrentIndex(i)
            self.combo.blockSignals(False)
        self.pill_box.setVisible(many and not use_combo)
        self.combo.setVisible(use_combo)
        self.manage.setVisible(bool(ctl.settings.wurm_dir))
        self.setVisible(bool(ctl.settings.wurm_dir))
