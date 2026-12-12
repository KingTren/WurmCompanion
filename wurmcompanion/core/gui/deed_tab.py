"""Deed tab (0.4.12): import a deed plan export and look at it.

Read-only.  Opens the ``deed.<name>.<date>.MAP`` the game's deed-plan export wrote into the Wurm folder (found
automatically, newest per deed, or picked with Browse) and draws it top-down: ground colours, optional height
shading, trees / bushes / token as markers, walls / fences / hedges on tile edges, roofs, the deed line, zoom and
pan, a hover read-out and a summary panel.  Nothing here reads the game or sends it anything.
"""
from __future__ import annotations

import math
import os
import time
from collections import Counter
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QToolTip, QVBoxLayout, QWidget)

from .. import deedplan as dp
from . import theme
from .widgets import StatCard, _px

_VEG_SWATCH: Dict[str, QColor] = {}      # filled below once the marker colours are defined
HATCH = QColor(20, 20, 20, 210)          # diagonal stripes of an "unknown" tile / marker
UNKNOWN_WALL = "#ff3bd4"                 # magenta dotted edge = wall / fence id not in the Deed Planner catalogue
WALL_COLORS = {"unknown": UNKNOWN_WALL, "fence": "#c89b5e", "gate": "#f0e08a", "hedge": "#2f9d4a", "plan": "#8fb4ff", "arch": "#b58cd6",
               "wall": "#ece6d6"}
LEAF = QColor("#9be07a")
CONIFER = QColor("#0f5d52")
FRUIT = QColor("#ee7a5c")
BUSH = QColor("#d58be6")
TOKEN = QColor("#ffffff")
OTHER = QColor("#aab0b8")
for _b in dp.TREE_BASES:
    _VEG_SWATCH[_b] = CONIFER if _b in dp.CONIFERS else (FRUIT if _b in dp.FRUIT else LEAF)
for _b in dp.BUSH_BASES:
    _VEG_SWATCH[_b] = BUSH




def _wall_color(wid: str) -> QColor:
    if wid not in dp.catalog.WALLS:
        return QColor(UNKNOWN_WALL)
    return QColor(WALL_COLORS.get(dp.wall_category(wid), WALL_COLORS["wall"]))


def _wall_style(wid: str):
    return Qt.SolidLine if wid in dp.catalog.WALLS else Qt.DotLine


def _fmt_int(n) -> str:
    return "{:,}".format(int(n))


def _fmt_h(v: float) -> str:
    return ("%d" % v) if abs(v - round(v)) < 1e-9 else ("%.1f" % v)


class DeedCanvas(QWidget):
    """Top-down renderer with zoom / pan / hover, oriented like Deed Planner's top-down view: north is up,
    so the largest export y is at the TOP of the canvas and x grows to the right (no mirroring)."""

    hovered = Signal(str)

    MIN_SCALE = 2.0
    MAX_SCALE = 96.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.plan: Optional[dp.DeedPlan] = None
        self.show_height = True
        self.show_objects = True
        self.show_structs = True
        self.show_grid = False
        self.show_deed = True
        self.diff_tiles: set = set()
        self.scale = 10.0
        self.ox = 8.0
        self.oy = 8.0
        self._minx = self._miny = 0
        self._maxx = self._maxy = 0
        self._hmin = 0.0
        self._hmax = 1.0
        self._ground: Dict[str, QColor] = {}
        self._auto_fit = True
        self._drag: Optional[Tuple[float, float, float, float]] = None
        self._hover: Optional[Tuple[int, int]] = None
        self._moved = False

    # ---------------------------------------------------------------- data
    def set_plan(self, plan: Optional[dp.DeedPlan]):
        self.plan = plan
        self.diff_tiles = set()
        self._hover = None
        self._ground = {}
        if plan and plan.tiles:
            self._minx, self._miny, self._maxx, self._maxy = plan.bounds()
            hs = [t.height for t in plan.tiles.values()]
            self._hmin, self._hmax = min(hs), max(hs)
            for t in plan.tiles.values():
                if t.ground not in self._ground:
                    c = dp.ground_color(t.ground)
                    self._ground[t.ground] = QColor(c) if c else None
        self._auto_fit = True
        self.fit()
        self.update()

    def set_diff(self, tiles):
        self.diff_tiles = set(tiles or ())
        self.update()

    def cols(self) -> int:
        return self._maxx - self._minx + 1

    def rows(self) -> int:
        return self._maxy - self._miny + 1

    # ---------------------------------------------------------------- view
    def fit(self):
        if not self.plan or not self.plan.tiles:
            return
        m = 10.0
        w, h = max(40, self.width()), max(40, self.height())
        s = min((w - 2 * m) / float(self.cols()), (h - 2 * m) / float(self.rows()))
        self.scale = max(self.MIN_SCALE, min(self.MAX_SCALE, s))
        self.ox = (w - self.cols() * self.scale) / 2.0
        self.oy = (h - self.rows() * self.scale) / 2.0
        self._auto_fit = True
        self.update()

    def zoom_by(self, factor: float, cx: Optional[float] = None, cy: Optional[float] = None):
        if not self.plan:
            return
        if cx is None:
            cx, cy = self.width() / 2.0, self.height() / 2.0
        new = max(self.MIN_SCALE, min(self.MAX_SCALE, self.scale * factor))
        if abs(new - self.scale) < 1e-9:
            return
        tx = (cx - self.ox) / self.scale
        ty = (cy - self.oy) / self.scale
        self.scale = new
        self.ox = cx - tx * new
        self.oy = cy - ty * new
        self._auto_fit = False
        self.update()

    def tile_at(self, px: float, py: float) -> Optional[Tuple[int, int]]:
        if not self.plan:
            return None
        x = self._minx + int(math.floor((px - self.ox) / self.scale))
        row = int(math.floor((py - self.oy) / self.scale))
        y = self._maxy - row                                   # north up: row 0 on screen is the largest y
        if self._minx <= x <= self._maxx and self._miny <= y <= self._maxy:
            return (x, y)
        return None

    def tile_rect(self, x: int, y: int) -> QRect:
        sx = self.ox + (x - self._minx) * self.scale
        sy = self.oy + (self._maxy - y) * self.scale
        x0, y0 = int(round(sx)), int(round(sy))
        return QRect(x0, y0, int(round(sx + self.scale)) - x0, int(round(sy + self.scale)) - y0)

    # ---------------------------------------------------------------- colours
    def ground_is_known(self, gid: str) -> bool:
        return self._ground.get(gid) is not None

    def color_for(self, t: dp.Tile) -> QColor:
        base = self._ground.get(t.ground)
        c = QColor(base) if base is not None else QColor(dp.UNKNOWN_GROUND_BASE)
        if self.show_height and self._hmax > self._hmin:
            f = (t.height - self._hmin) / (self._hmax - self._hmin)
            k = 0.55 + 0.80 * f                           # low = dark, high = light
            h, s, v, a = c.getHsvF()
            c.setHsvF(max(0.0, h), s, max(0.0, min(1.0, v * k)), a)
        return c

    def _draw_compass(self, p: QPainter):
        """Small N arrow, top right, pointing up (Deed Planner top-down view: north up)."""
        cx = self.width() - 18
        top = 12
        p.setPen(QPen(QColor(theme.LIGHT), 1.6))
        p.drawLine(cx, top + 26, cx, top + 6)
        p.setBrush(QColor(theme.LIGHT))
        p.drawPolygon(QPolygonF([QPointF(cx, top), QPointF(cx - 5, top + 9), QPointF(cx + 5, top + 9)]))
        f = QFont(self.font()); f.setPixelSize(_px(self, 12, 11)); f.setBold(True); p.setFont(f)
        p.drawText(QRect(cx - 12, top + 26, 24, 16), Qt.AlignCenter, "N")

    @staticmethod
    def _hatch_unknown(p: QPainter, r: QRect, step: int = 5):
        """Diagonal stripes marking a tile whose ground id is not in the Deed Planner catalogue."""
        p.save()
        p.setClipRect(r)
        p.setPen(QPen(HATCH, 1))
        x = r.left() - r.height()
        while x < r.right():
            p.drawLine(x, r.bottom(), x + r.height(), r.top())
            x += step
        p.restore()

    # ---------------------------------------------------------------- painting
    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        if not self.plan or not self.plan.tiles:
            p.setPen(QColor(theme.LIGHT_DIM))
            f = QFont(self.font()); f.setPixelSize(_px(self, 14, 12)); p.setFont(f)
            from ..deed_export_help import EMPTY_CANVAS
            p.drawText(self.rect().adjusted(30, 30, -30, -30), Qt.AlignCenter | Qt.TextWordWrap, EMPTY_CANVAS)
            return
        sc = self.scale
        x0 = max(self._minx, self._minx + int(math.floor((0 - self.ox) / sc)))
        x1 = min(self._maxx, self._minx + int(math.floor((self.width() - self.ox) / sc)))
        # north up: the top of the canvas shows the largest y
        y1 = min(self._maxy, self._maxy - int(math.floor((0 - self.oy) / sc)) + 1)
        y0 = max(self._miny, self._maxy - int(math.floor((self.height() - self.oy) / sc)) - 1)
        tiles = self.plan.tiles
        # ground (+ height shading)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                t = tiles.get((x, y))
                if t is None:
                    continue
                r = self.tile_rect(x, y)
                p.fillRect(r, self.color_for(t))
                if not self.ground_is_known(t.ground):
                    self._hatch_unknown(p, r)
        # roofs / floors (upper levels) as a translucent wash
        if self.show_structs:
            roof = QColor(190, 80, 60, 105)
            floorc = QColor(200, 200, 120, 90)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    t = tiles.get((x, y))
                    if t is None:
                        continue
                    for lv in t.levels:
                        if lv.roofs:
                            p.fillRect(self.tile_rect(x, y), roof)
                        if lv.floors:
                            p.fillRect(self.tile_rect(x, y), floorc)
        if self.show_grid and sc >= 9:
            p.setPen(QPen(QColor(0, 0, 0, 70), 1))
            for x in range(x0, x1 + 2):
                sx = int(round(self.ox + (x - self._minx) * sc))
                p.drawLine(sx, 0, sx, self.height())
            for y in range(y0, y1 + 2):
                sy = int(round(self.oy + (self._maxy - y) * sc))
                p.drawLine(0, sy, self.width(), sy)
        p.setRenderHint(QPainter.Antialiasing, True)
        # walls / fences / hedges on tile edges
        if self.show_structs:
            lw = max(1.4, sc * 0.14)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 2):
                    t = tiles.get((x, y))
                    if t is None:
                        continue
                    r = self.tile_rect(x, y)
                    for lv in t.levels:
                        for e in lv.hwalls:
                            p.setPen(QPen(_wall_color(e.id), lw, _wall_style(e.id), Qt.RoundCap))
                            p.drawLine(r.left(), r.bottom() + 1, r.right() + 1, r.bottom() + 1)
                        for e in lv.vwalls:
                            p.setPen(QPen(_wall_color(e.id), lw, _wall_style(e.id), Qt.RoundCap))
                            p.drawLine(r.left(), r.top(), r.left(), r.bottom() + 1)
        # the deed line (bkdl border segments)
        if self.show_deed:
            pen = QPen(QColor(theme.ACCENT), max(1.6, sc * 0.12), Qt.DashLine)
            p.setPen(pen)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 2):
                    t = tiles.get((x, y))
                    if t is None:
                        continue
                    r = self.tile_rect(x, y)
                    for lv in t.levels:
                        if lv.hborders:
                            p.drawLine(r.left(), r.bottom() + 1, r.right() + 1, r.bottom() + 1)
                        if lv.vborders:
                            p.drawLine(r.left(), r.top(), r.left(), r.bottom() + 1)
        # trees, bushes, token
        if self.show_objects and sc >= 4:
            rad = max(1.8, sc * 0.2)
            outline = QPen(QColor(0, 0, 0, 190), 1)
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    t = tiles.get((x, y))
                    if t is None:
                        continue
                    r = self.tile_rect(x, y)
                    for lv in t.levels:
                        for o in lv.objects:
                            fx, fy = dp.object_fraction(o.attrs)
                            cx, cy = r.left() + fx * r.width(), r.top() + fy * r.height()
                            kind, base, var = dp.classify_object(o.id)
                            p.setPen(outline)
                            if kind == "tree":
                                p.setBrush(CONIFER if base in dp.CONIFERS else (FRUIT if base in dp.FRUIT else LEAF))
                                p.drawEllipse(QPointF(cx, cy), rad, rad)
                            elif kind == "bush":
                                p.setBrush(BUSH)
                                rr = rad * 0.72
                                p.drawRect(QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr))
                            elif kind == "marker":
                                p.setBrush(TOKEN)
                                rr = rad * 1.25
                                p.drawPolygon(QPolygonF([QPointF(cx, cy - rr), QPointF(cx + rr, cy),
                                                         QPointF(cx, cy + rr), QPointF(cx - rr, cy)]))
                            else:
                                rr = rad * 0.9
                                box = QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr)
                                p.setBrush(QColor(dp.UNKNOWN_GROUND_BASE))
                                p.drawRect(box)
                                self._hatch_unknown(p, box.toAlignedRect(), 3)
        # changed tiles (compare)
        if self.diff_tiles:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#ff4fd8"), 1.4))
            for (x, y) in self.diff_tiles:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    p.drawRect(self.tile_rect(x, y).adjusted(1, 1, -1, -1))
        # hover
        if self._hover:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawRect(self.tile_rect(*self._hover))
        # scale / compass overlay
        p.setRenderHint(QPainter.Antialiasing, False)
        f = QFont(self.font()); f.setPixelSize(_px(self, 12, 11)); p.setFont(f)
        p.setPen(QColor(theme.LIGHT))
        p.drawText(10, self.height() - 10, "%.0f px / tile" % self.scale)
        self._draw_compass(p)

    # ---------------------------------------------------------------- hover text
    def describe(self, x: int, y: int) -> str:
        t = self.plan.get(x, y) if self.plan else None
        if t is None:
            return ""
        gname = dp.ground_name(t.ground)
        parts = ["tile x %d, y %d" % (x, y),
                 "ground: %s [id %s]" % (gname, t.ground or "none"),
                 "height %s" % _fmt_h(t.height)]
        if t.cave:
            parts.append("cave: %s [id %s]" % (dp.catalog.cave_name(t.cave), t.cave))
        objs, structs = [], []
        for lv in t.levels:
            pre = ("L%d " % lv.value) if lv.value else ""
            for o in lv.objects:
                objs.append(pre + "%s [%s]" % (dp.object_label(o.id), o.id))
            for e in lv.hwalls:
                structs.append(pre + "%s on the south edge%s" % (dp.catalog.wall_name(e.id), " (reversed)" if e.attrs.get("reversed") else ""))
            for e in lv.vwalls:
                structs.append(pre + "%s on the west edge%s" % (dp.catalog.wall_name(e.id), " (reversed)" if e.attrs.get("reversed") else ""))
            for e in lv.hborders:
                structs.append(pre + "deed line (%s), south edge" % dp.catalog.border_name(e.id))
            for e in lv.vborders:
                structs.append(pre + "deed line (%s), west edge" % dp.catalog.border_name(e.id))
            for e in lv.roofs:
                structs.append(pre + "roof: %s [id %s]" % (dp.catalog.roof_name(e.id), e.id))
            for e in lv.floors + lv.other:
                structs.append(pre + "%s %s" % (e.tag, e.id))
        parts.append("objects: " + (", ".join(objs) if objs else "none"))
        if structs:
            parts.append("structures: " + "; ".join(structs))
        line = self.plan.deed
        if line is not None and line.status != "none":
            parts.append("Deed (inside the deed line)" if line.contains(x, y) else "Perimeter (outside the deed line)")
        return "\n".join(parts)

    # ---------------------------------------------------------------- input
    def mouseMoveEvent(self, ev):
        pos = ev.position()
        if self._drag is not None and (ev.buttons() & Qt.LeftButton):
            sx, sy, ox, oy = self._drag
            if abs(pos.x() - sx) + abs(pos.y() - sy) > 3:
                self._moved = True
            self.ox = ox + (pos.x() - sx)
            self.oy = oy + (pos.y() - sy)
            self._auto_fit = False
            self.update()
            return
        h = self.tile_at(pos.x(), pos.y())
        if h != self._hover:
            self._hover = h
            self.update()
        if h:
            txt = self.describe(*h)
            self.hovered.emit(txt.replace("\n", "  ·  "))
            QToolTip.showText(ev.globalPosition().toPoint(), txt, self)
        else:
            self.hovered.emit("")
            QToolTip.hideText()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            p = ev.position()
            self._drag = (p.x(), p.y(), self.ox, self.oy)
            self._moved = False
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, ev):
        self._drag = None
        self.setCursor(Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, ev):
        self.fit()

    def leaveEvent(self, ev):
        if self._hover is not None:
            self._hover = None
            self.update()
        self.hovered.emit("")

    def wheelEvent(self, ev):
        d = ev.angleDelta().y()
        if d:
            p = ev.position()
            self.zoom_by(1.18 ** (d / 120.0), p.x(), p.y())
        ev.accept()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self._auto_fit:
            self.fit()


class _CountTable(QTableWidget):
    """Compact read-only name / count table sized to its rows (no inner scrolling)."""

    def __init__(self, rows: List[Tuple[Optional[QColor], str, int, str]], parent=None):
        super().__init__(len(rows), 2, parent)
        self.setObjectName("deedtable")
        self.horizontalHeader().setVisible(False)
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        self.setShowGrid(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        rh = _px(self, 28, 24)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        for i, (col, name, n, tip) in enumerate(rows):
            self.setRowHeight(i, rh)
            it = QTableWidgetItem(name)
            it.setToolTip(tip or name)
            from PySide6.QtGui import QPixmap, QIcon
            pm = QPixmap(12, 12)
            if col is not None:
                pm.fill(col)
            elif "Unknown (id" in name:             # unknown id: hatched swatch, same as on the map
                pm.fill(QColor(dp.UNKNOWN_GROUND_BASE))
                ip = QPainter(pm); ip.setPen(QPen(HATCH, 1))
                for k in range(-12, 24, 4):
                    ip.drawLine(k, 12, k + 12, 0)
                ip.end()
            else:
                pm = None                           # rows without a map colour (e.g. cave data) get no swatch
            if pm is not None:
                it.setIcon(QIcon(pm))
            self.setItem(i, 0, it)
            ct = QTableWidgetItem(_fmt_int(n))
            ct.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.setItem(i, 1, ct)
        self.setFixedHeight(rh * len(rows) + 4)


class DeedTab(QWidget):
    deed_loaded = Signal(object)

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.plan: Optional[dp.DeedPlan] = None
        self.files: List[dp.DeedFile] = []
        self.scope = "all"
        self.diff: Optional[dp.DeedDiff] = None
        self.diff_old: Optional[dp.DeedPlan] = None
        self.error = ""
        root = QHBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)

        left = QVBoxLayout(); left.setSpacing(6)
        row1 = QHBoxLayout(); row1.setSpacing(6)
        self.combo = QComboBox(); self.combo.setMinimumContentsLength(28)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.combo.setToolTip("Deed plan exports found in your Wurm folder (newest export of each deed)")
        self.b_rescan = QPushButton("Rescan"); self.b_rescan.setToolTip("Look in the Wurm folder again for deed.*.MAP files")
        self.b_browse = QPushButton("Browse…"); self.b_browse.setToolTip("Pick a deed plan (.MAP) file yourself")
        self.b_how = QPushButton("How to export…"); self.b_how.setToolTip("Steps to export a deed plan from the game")
        row1.addWidget(self.combo, 1); row1.addWidget(self.b_rescan); row1.addWidget(self.b_browse); row1.addWidget(self.b_how)
        left.addLayout(row1)

        row2 = QHBoxLayout(); row2.setSpacing(10)
        self.c_height = QCheckBox("Height shading"); self.c_height.setChecked(True)
        self.c_obj = QCheckBox("Trees && bushes"); self.c_obj.setChecked(True)
        self.c_struct = QCheckBox("Structures"); self.c_struct.setChecked(True)
        self.c_deed = QCheckBox("Deed line"); self.c_deed.setChecked(True)
        self.c_grid = QCheckBox("Grid")
        for c in (self.c_height, self.c_obj, self.c_struct, self.c_deed, self.c_grid):
            row2.addWidget(c)
        row2.addStretch(1)
        self.b_zout = QPushButton("-"); self.b_zin = QPushButton("+"); self.b_fit = QPushButton("Fit")
        for b in (self.b_zout, self.b_zin):
            b.setMinimumWidth(_px(self, 46, 40))
        row2.addWidget(self.b_zout); row2.addWidget(self.b_zin); row2.addWidget(self.b_fit)
        left.addLayout(row2)

        self.canvas = DeedCanvas()
        left.addWidget(self.canvas, 1)
        self.legend = QLabel(); self.legend.setObjectName("muted"); self.legend.setTextFormat(Qt.RichText)
        self.legend.setWordWrap(True)
        self.legend.setText(
            "<span style='color:%s'>&#9679;</span> tree &nbsp; <span style='color:%s'>&#9679;</span> conifer &nbsp; "
            "<span style='color:%s'>&#9679;</span> fruit tree &nbsp; <span style='color:%s'>&#9632;</span> bush &nbsp; "
            "<span style='color:#ffffff'>&#9670;</span> token &nbsp; <span style='color:#c89b5e'>&#9473;</span> fence &nbsp; "
            "<span style='color:#ece6d6'>&#9473;</span> wall &nbsp; <span style='color:#2f9d4a'>&#9473;</span> hedge &nbsp; "
            "<span style='color:%s'>&#9548;</span> deed line &nbsp; red wash = roof"
            % (LEAF.name(), CONIFER.lighter(160).name(), FRUIT.name(), BUSH.name(), theme.ACCENT))
        left.addWidget(self.legend)
        self.hover_lbl = QLabel("Hover a tile for its coordinates, height, ground and objects. Wheel = zoom, drag = pan, double-click = fit.")
        self.hover_lbl.setObjectName("muted"); self.hover_lbl.setWordWrap(True)
        self.hover_lbl.setMinimumHeight(self.hover_lbl.fontMetrics().height() * 2 + 4)
        left.addWidget(self.hover_lbl)
        root.addLayout(left, 1)

        # summary panel
        self.panel = QScrollArea(); self.panel.setWidgetResizable(True); self.panel.setFrameShape(QFrame.NoFrame)
        self.panel.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.panel.setFixedWidth(_px(self, 372, 340))
        self.body = QWidget()
        self.body_l = QVBoxLayout(self.body)
        self.body_l.setContentsMargins(0, 0, 8, 0)
        self.body_l.setSpacing(8)
        self.panel.setWidget(self.body)
        root.addWidget(self.panel, 0)

        self.combo.activated.connect(self._combo_picked)
        self.b_rescan.clicked.connect(self.rescan)
        self.b_browse.clicked.connect(self.browse)
        self.b_how.clicked.connect(self._show_export_help)
        self.b_fit.clicked.connect(self.canvas.fit)
        self.b_zin.clicked.connect(lambda: self.canvas.zoom_by(1.4))
        self.b_zout.clicked.connect(lambda: self.canvas.zoom_by(1 / 1.4))
        self.c_height.toggled.connect(lambda v: self._opt("show_height", v))
        self.c_obj.toggled.connect(lambda v: self._opt("show_objects", v))
        self.c_struct.toggled.connect(lambda v: self._opt("show_structs", v))
        self.c_deed.toggled.connect(lambda v: self._opt("show_deed", v))
        self.c_grid.toggled.connect(lambda v: self._opt("show_grid", v))
        self.canvas.hovered.connect(self._hover_text)

        self.rescan(initial=True)

    # ---------------------------------------------------------------- loading
    def folder(self) -> str:
        f = getattr(self.ctl, "wurm_folder", None)
        return f() if callable(f) else ""

    def rescan(self, *_, initial: bool = False):
        self.files = dp.list_deed_files(self.folder())
        newest = dp.newest_per_deed(self.files)
        self.combo.blockSignals(True)
        self.combo.clear()
        for f in sorted(newest.values(), key=lambda f: (f.stamp, f.path), reverse=True):
            self.combo.addItem(f.display, f.path)
        self._extra_path = ""
        self.combo.blockSignals(False)
        if initial:
            cur = getattr(self.ctl, "current_deed", None)
            plan = cur() if callable(cur) else None
            if plan is not None:
                self._show_plan(plan)
                return
        if self.plan is None:
            pick = dp.pick_default(self.files, getattr(self.ctl.settings, "deed_file", ""))
            if pick:
                self.load_path(pick.path)
            else:
                self._render_summary()
        else:
            self._select_combo_for(self.plan.path)
            self._render_summary()

    def _select_combo_for(self, path: str):
        for i in range(self.combo.count()):
            if os.path.normcase(self.combo.itemData(i) or "") == os.path.normcase(path):
                self.combo.setCurrentIndex(i)
                return
        # a file from elsewhere (Browse) or an older export: show it as an extra entry
        name = os.path.basename(path)
        self.combo.blockSignals(True)
        self.combo.insertItem(0, "%s  (opened file)" % name, path)
        self.combo.setCurrentIndex(0)
        self.combo.blockSignals(False)

    def _combo_picked(self, idx: int):
        path = self.combo.itemData(idx)
        if path:
            self.load_path(path)

    def _show_export_help(self):
        from PySide6.QtWidgets import QMessageBox
        from ..deed_export_help import HOWTO
        QMessageBox.information(self, "How to export a deed plan", HOWTO)

    def browse(self):
        start = self.folder() or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Open deed plan export", start,
                                              "Deed plan (deed.*.MAP *.MAP *.map *.xml);;All files (*)")
        if path:
            self.load_path(path)

    def load_path(self, path: str) -> bool:
        try:
            plan = dp.load_file(path)
        except dp.DeedParseError as ex:
            self.error = "Could not open %s: %s" % (os.path.basename(path), ex)
            self._render_summary()
            return False
        self.error = ""
        setter = getattr(self.ctl, "set_deed", None)
        if callable(setter):
            setter(plan)
        self._show_plan(plan)
        return True

    def _show_plan(self, plan: dp.DeedPlan):
        self.plan = plan
        self.diff = None
        self.diff_old = None
        self.scope = "all"
        self.canvas.set_plan(plan)
        self._select_combo_for(plan.path)
        self._render_summary()
        self.deed_loaded.emit(plan)

    # ---------------------------------------------------------------- options
    def _opt(self, attr: str, v: bool):
        setattr(self.canvas, attr, bool(v))
        self.canvas.update()

    def _hover_text(self, txt: str):
        self.hover_lbl.setText(txt or "Hover a tile for its coordinates, height, ground and objects. Wheel = zoom, drag = pan, double-click = fit.")

    def set_scope(self, scope: str):
        self.scope = scope
        self._render_summary()

    def compare_with(self, path: str):
        if not path or not self.plan:
            self.diff = None
            self.diff_old = None
            self.canvas.set_diff(())
            self._render_summary()
            return
        try:
            old = dp.load_file(path)
        except dp.DeedParseError as ex:
            self.error = "Could not open %s: %s" % (os.path.basename(path), ex)
            self._render_summary()
            return
        self.error = ""
        self.diff_old = old
        self.diff = dp.diff_plans(old, self.plan)
        self.canvas.set_diff(self.diff.changed_tiles)
        self._render_summary()

    # ---------------------------------------------------------------- summary panel
    def _clear_body(self):
        while self.body_l.count():
            it = self.body_l.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _label(self, text: str, name: str = "muted", rich: bool = False) -> QLabel:
        l = QLabel(text)
        l.setObjectName(name)
        l.setWordWrap(True)
        if rich:
            l.setTextFormat(Qt.RichText)
        l.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        l.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        return l

    def _heading(self, text: str) -> QLabel:
        l = QLabel(text.upper())
        l.setObjectName("statlabel")
        f = QFont(l.font()); f.setPixelSize(_px(l, 11, 10)); f.setBold(True)
        l.setFont(f)
        return l

    def _grid_cards(self, items: List[Tuple[str, str]]) -> QWidget:
        host = QWidget()
        g = QGridLayout(host)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(8)
        for i, (label, value) in enumerate(items):
            c = StatCard(label)
            c.set(value)
            g.addWidget(c, i // 2, i % 2)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        return host

    def summary(self) -> Optional[dp.DeedSummary]:
        return dp.summarize(self.plan, self.scope) if self.plan else None

    def _render_summary(self):
        bar = self.panel.verticalScrollBar()
        keep = bar.value()                              # toggling scope / compare rebuilds the panel: stay where the user was
        self._build_summary()
        self.body_l.activate()
        w = self.panel.viewport().width()
        self.body.resize(w, max(self.body_l.totalHeightForWidth(w), self.body_l.minimumSize().height()))
        bar.setValue(min(keep, bar.maximum()))
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: bar.setValue(min(keep, bar.maximum())))

    def _build_summary(self):
        self._clear_body()
        L = self.body_l
        if self.error:
            el = self._label(self.error, "muted")
            el.setStyleSheet("color:%s;" % theme.BAD)
            L.addWidget(el)
        plan = self.plan
        if plan is None:
            from ..deed_export_help import EMPTY_PANEL
            L.addWidget(self._label(EMPTY_PANEL, "muted"))
            help_b = QPushButton("How to export a deed plan…")
            help_b.clicked.connect(self._show_export_help)
            L.addWidget(help_b)
            L.addStretch(1)
            return
        line = plan.deed
        s = dp.summarize(plan, self.scope)
        w, h = plan.size_tiles()
        title = self._label(plan.display_name, "appname")
        title.setWordWrap(True)
        L.addWidget(title)
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(plan.stamp)) if plan.stamp else "unknown time"
        src = self._label("Exported %s" % when, "muted")
        src.setToolTip(plan.path)
        L.addWidget(src)
        fname = QLabel()                                     # long file names are elided (a name cannot wrap), full path in the tooltip
        fname.setObjectName("muted")
        fname.setToolTip(plan.path)
        fname.setMinimumWidth(10)
        fname.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        fname.setText(fname.fontMetrics().elidedText(os.path.basename(plan.path), Qt.ElideMiddle, _px(self, 330, 300)))
        L.addWidget(fname)

        have_line = line is not None and line.status != "none"
        if have_line:
            if line.status == "closed":
                dtxt = "%d × %d" % (line.width, line.height)
            else:
                dtxt = "partial"
        else:
            dtxt = "not in file"
        L.addWidget(self._grid_cards([
            ("Export area", "%d × %d" % (w, h)),
            ("Deed line", dtxt),
            ("Tiles counted", _fmt_int(s.tile_count)),
            ("Structures", _fmt_int(s.structure_total)),
            ("Trees", _fmt_int(s.tree_total)),
            ("Bushes", _fmt_int(s.bush_total)),
        ]))

        # scope
        sc_row = QVBoxLayout(); sc_row.setSpacing(4)
        self.r_all = QRadioButton("Whole export"); self.r_deed = QRadioButton("Deed only"); self.r_deed.setToolTip("Count only tiles inside the deed line; the area outside it is the perimeter")
        self.r_all.setChecked(self.scope == "all"); self.r_deed.setChecked(self.scope == "deed")
        self.r_deed.setEnabled(have_line)
        self.r_all.toggled.connect(lambda on: on and self.set_scope("all"))
        self.r_deed.toggled.connect(lambda on: on and self.set_scope("deed"))
        sc_row.addWidget(self.r_all); sc_row.addWidget(self.r_deed)
        scw = QWidget(); scw.setLayout(sc_row); sc_row.setContentsMargins(0, 0, 0, 0)
        L.addWidget(self._heading("Counts below cover"))
        L.addWidget(scw)

        # deed line note
        L.addWidget(self._heading("Deed line"))
        L.addWidget(self._label(self.deed_note(plan)))

        # heights
        L.addWidget(self._heading("Height (export units)"))
        L.addWidget(self._label("min %s at (%d, %d)  ·  max %s at (%d, %d)  ·  average %.1f.  Units are exactly as exported, "
                                "not converted." % (_fmt_h(s.h_min), s.h_min_at[0], s.h_min_at[1],
                                                    _fmt_h(s.h_max), s.h_max_at[0], s.h_max_at[1], s.h_avg)))

        # legend: every tile / object type present in the file, with its count
        L.addWidget(self._heading("Legend: ground (%d types)" % len(s.ground)))
        rows = []
        unknown_ground = 0
        for gid, n in s.ground.most_common():
            known = dp.ground_known(gid)
            nm = dp.ground_name(gid)
            label = "%s  [%s]" % (nm, gid) if known else "%s, %d tiles" % (nm, n)
            col = QColor(dp.ground_color(gid)) if known else None
            if not known:
                unknown_ground += n
            rows.append((col, label, n, "%s: %d tiles%s" % (gid, n, "" if known else ". This id is not in the Deed Planner catalogue, so it is drawn hatched.")))
        L.addWidget(_CountTable(rows))
        if unknown_ground:
            L.addWidget(self._label("%d tiles have a ground id that is not in the Deed Planner catalogue; they are hatched." % unknown_ground))

        # trees / bushes
        def veg_rows(table):
            out = []
            for base, cnt in sorted(table.items(), key=lambda kv: -sum(kv[1].values())):
                tot = sum(cnt.values())
                parts = []
                for var in ("", "B", "S"):
                    if cnt.get(var):
                        parts.append("%d %s" % (cnt[var], dp.object_label(base + var)))
                for var in sorted(cnt):
                    if var not in ("", "B", "S"):
                        parts.append("%d %s" % (cnt[var], dp.object_label(base + var)))
                present = [v for v in ("", "B", "S") if cnt.get(v)] + [v for v in sorted(cnt) if v not in ("", "B", "S")]
                name = dp.object_label(base + present[0]) if len(present) == 1 else dp.object_label(base)
                label = name + ("  (%s)" % ", ".join(parts) if len(parts) > 1 else "")
                out.append((_VEG_SWATCH.get(base), label, tot, "%s: %s" % (base, ", ".join(parts))))
            return out
        L.addWidget(self._heading("Trees by species (%d)" % s.tree_total))
        L.addWidget(_CountTable(veg_rows(s.trees)) if s.trees else self._label("none"))
        L.addWidget(self._heading("Bushes (%d)" % s.bush_total))
        L.addWidget(_CountTable(veg_rows(s.bushes)) if s.bushes else self._label("none"))

        # structures
        L.addWidget(self._heading("Structures"))
        srows = []
        for wid, n in s.walls.most_common():
            nm = dp.catalog.wall_name(wid)
            known = wid in dp.catalog.WALLS
            srows.append((_wall_color(wid), "%s  [%s]" % (nm, wid) if known else nm, n,
                          "%s - wall / fence segments%s" % (wid, "" if known else " (not in the Deed Planner catalogue, drawn dotted magenta)")))
        for rid, n in s.roofs.most_common():
            base, lvl = rid.split("@")
            srows.append((QColor(190, 80, 60), "%s  [%s], level %s" % (dp.catalog.roof_name(base), base, lvl), n, "roof tiles"))
        for fid, n in s.floors.most_common():
            srows.append((QColor(200, 200, 120), fid, n, "floor-type element"))
        for bid, n in s.borders.most_common():
            srows.append((QColor(theme.ACCENT), "Deed line: %s  [%s]" % (dp.catalog.border_name(bid), bid), n, "border segments"))
        for mid, n in s.markers.most_common():
            srows.append((QColor("#ffffff"), "%s  [%s]" % (dp.object_label(mid), mid), n, "marker object"))
        for oid, n in s.other_objects.most_common():
            srows.append((None, "%s  (object)" % dp.object_label(oid), n, "object id not in the Deed Planner catalogue, drawn hatched"))
        caves = Counter(t.cave for t in plan.tiles.values() if t.cave)
        for cid, n in caves.most_common():
            srows.append((None, "Cave: %s  [%s]" % (dp.catalog.cave_name(cid), cid), n, "cave element (Deed Planner 3 save)"))
        L.addWidget(_CountTable(srows) if srows else self._label("none"))
        L.addWidget(self._label("Names from %s." % dp.catalog.CATALOG_SOURCE, "muted"))

        # unknown things in the file
        if plan.unknown or plan.unknown_attrs or plan.bad_tiles or plan.duplicate_tiles or plan.warnings:
            bits = ["%s ×%d" % (k, v) for k, v in plan.unknown.most_common(6)]
            bits += ["%s ×%d" % (k, v) for k, v in plan.unknown_attrs.most_common(6)]
            if plan.bad_tiles:
                bits.append("%d tile records skipped (no usable x / y)" % plan.bad_tiles)
            if plan.duplicate_tiles:
                bits.append("%d duplicate tile records (last one used)" % plan.duplicate_tiles)
            bits += plan.warnings[:3]
            L.addWidget(self._heading("Kept, not drawn"))
            L.addWidget(self._label("This version does not know: " + ", ".join(bits) + "."))
        else:
            L.addWidget(self._label("Every element and attribute in the file is recognised."))

        # compare
        L.addWidget(self._heading("Compare with an older export"))
        cb = QComboBox(); self.cmp_combo = cb
        cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cb.addItem("(no comparison)", "")
        cur = None
        for f in self.files:
            if os.path.normcase(f.path) == os.path.normcase(plan.path):
                cur = f
        olders = dp.older_exports(self.files, cur) if cur else []
        olders = [f for f in olders if f.stamp < plan.stamp]
        for f in olders:
            cb.addItem(time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stamp)) + "  (%d KB)" % max(1, f.size // 1024), f.path)
        if self.diff_old is not None:
            for i in range(cb.count()):
                if os.path.normcase(cb.itemData(i) or "") == os.path.normcase(self.diff_old.path):
                    cb.setCurrentIndex(i)
        cb.activated.connect(lambda i: self.compare_with(cb.itemData(i)))
        L.addWidget(cb)
        if self.diff is not None:
            L.addWidget(self._label("Pink outlines on the map = changed tiles. " + " ".join(self.diff.lines())))
        elif not olders:
            L.addWidget(self._label("No older export of this deed in the folder to compare with."))
        L.addStretch(1)

    def deed_note(self, plan: dp.DeedPlan) -> str:
        line = plan.deed
        w, h = plan.size_tiles()
        x0, y0, x1, y1 = plan.bounds()
        if line is None or line.status == "none":
            return ("No deed line in this file, so everything here describes the exported area (%d × %d tiles), not necessarily "
                    "the deed." % (w, h))
        if line.status == "partial":
            return ("A deed line was found but it is not a complete rectangle (%d%% of the expected border), so the deed size is "
                    "not trusted. Counts describe the exported area." % int(round(line.coverage * 100)))
        return ("A closed rectangle of %d '%s' border segments: x %d–%d, y %d–%d (export coordinates) = %d × %d = %s tiles. "
                "The export also includes the perimeter (the area outside the deed line): %d tiles west, %d south, %d east and "
                "%d north of it (export y grows northwards, as in Deed Planner). Check the deed window before relying on upkeep."
                % (line.segments, line.border_id, line.x0, line.x1 - 1, line.y0, line.y1 - 1, line.width, line.height,
                   _fmt_int(line.tiles), line.x0 - x0, line.y0 - y0, x1 - (line.x1 - 1), y1 - (line.y1 - 1)))
