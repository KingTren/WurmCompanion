"""Map tab: the dialog that lines up a deed plan export with the world map.

Step 1: click the deed token's tile on the plan (picked for you when the export has the token).
Step 2: say where that tile is on the map - paste a community map link (https://cadence.yaga.host/#x,y), type "x, y", or
close the dialog with "Click it on the map" and click the tile on the Map tab.
"""
from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from .. import deedplan as dp
from ..worldmap.deedoverlay import parse_location, token_tiles
from .deed_tab import DeedCanvas

PICK_ON_MAP = 2                     # dialog result: close and let the user click the token on the map


class TokenCanvas(DeedCanvas):
    """The deed plan viewer; a click (not a drag) marks the token tile."""

    picked = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.token: Optional[Tuple[int, int]] = None
        self.found = set()

    def set_token(self, tile: Optional[Tuple[int, int]]):
        self.token = tuple(tile) if tile else None
        if self.token:
            self.picked.emit(*self.token)
        self.update()

    def mouseReleaseEvent(self, ev):
        clicked = self._drag is not None and not self._moved and ev.button() == Qt.LeftButton
        super().mouseReleaseEvent(ev)
        if clicked:
            t = self.tile_at(ev.position().x(), ev.position().y())
            if t:
                self.set_token(t)

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if not self.plan:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setBrush(Qt.NoBrush)
        for t in self.found:
            if t != self.token:
                p.setPen(QPen(QColor(80, 225, 201, 200), 2, Qt.DashLine))
                p.drawRect(self.tile_rect(*t).adjusted(-2, -2, 2, 2))
        if self.token:
            r = self.tile_rect(*self.token)
            p.setPen(QPen(QColor(0, 0, 0, 220), 5)); p.drawRect(r.adjusted(-3, -3, 3, 3))
            p.setPen(QPen(QColor("#50e1c9"), 3)); p.drawRect(r.adjusted(-3, -3, 3, 3))
        p.end()


class DeedAlignDialog(QDialog):
    def __init__(self, plan: dp.DeedPlan, server: str = "Cadence", size: int = 4096,
                 token: Optional[Tuple[int, int]] = None, world: Optional[Tuple[int, int]] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Line up my deed plan with the map")
        self.plan, self.server, self.size = plan, server, size
        self.world: Optional[Tuple[int, int]] = None
        v = QVBoxLayout(self)
        intro = QLabel("1. Click the tile of your deed token on the plan below.\n"
                       "2. Say where that tile is on the %s map: paste a link from the community map "
                       "(click the token on cadence.yaga.host and copy the address, it ends in #x,y), type x, y, "
                       "or press \"Click it on the map\" and click the tile on the Map tab." % server)
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.canvas = TokenCanvas(self)
        self.canvas.setMinimumSize(460, 340)
        self.canvas.show_objects = True
        self.canvas.set_plan(plan)
        self.found = token_tiles(plan)
        self.canvas.found = set(self.found)
        v.addWidget(self.canvas, 1)
        self.token_lbl = QLabel("")
        self.token_lbl.setWordWrap(True)
        v.addWidget(self.token_lbl)
        row = QHBoxLayout()
        row.addWidget(QLabel("Token on the map:"))
        self.loc_edit = QLineEdit()
        self.loc_edit.setPlaceholderText("https://cadence.yaga.host/#x,y   or   x, y")
        row.addWidget(self.loc_edit, 1)
        v.addLayout(row)
        self.loc_lbl = QLabel("")
        self.loc_lbl.setWordWrap(True)
        v.addWidget(self.loc_lbl)
        btns = QHBoxLayout()
        self.pick_btn = QPushButton("Click it on the map")
        self.pick_btn.setToolTip("Close this window, then click the token's tile on the Map tab (Esc cancels)")
        self.save_btn = QPushButton("Save")
        self.save_btn.setDefault(True)
        cancel = QPushButton("Cancel")
        btns.addWidget(self.pick_btn); btns.addStretch(1); btns.addWidget(self.save_btn); btns.addWidget(cancel)
        v.addLayout(btns)
        self.pick_btn.clicked.connect(lambda: self.done(PICK_ON_MAP))
        self.save_btn.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        self.canvas.picked.connect(lambda *_: self._check())
        self.loc_edit.textChanged.connect(lambda *_: self._check())
        start = token if token and plan.get(*token) is not None else (self.found[0] if len(self.found) == 1 else None)
        if start:
            self.canvas.set_token(start)
        if world:
            self.loc_edit.setText("%d, %d" % tuple(world))
        self.resize(640, 620)
        self._check()

    @property
    def token(self) -> Optional[Tuple[int, int]]:
        return self.canvas.token

    def _check(self):
        t = self.token
        if t is None:
            self.token_lbl.setText("Click the token tile on the plan." if not self.found else
                                   "Click the token tile on the plan (dashed: token%s found in the export)."
                                   % ("s" if len(self.found) > 1 else ""))
        else:
            self.token_lbl.setText("Token tile on the plan: %d, %d%s" % (t[0], t[1],
                                   "  (the token in the export)" if t in self.found else ""))
        self.world = parse_location(self.loc_edit.text(), self.size)
        if self.world:
            self.loc_lbl.setText("Token on the map: %d, %d" % self.world)
        elif self.loc_edit.text().strip():
            self.loc_lbl.setText("Not a map location. Paste a link ending in #x,y or type x, y (0 to %d)." % (self.size - 1))
        else:
            self.loc_lbl.setText("")
        self.save_btn.setEnabled(t is not None and self.world is not None)
        self.pick_btn.setEnabled(t is not None)
