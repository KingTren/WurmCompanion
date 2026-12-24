"""Map tab: a pan/zoom world map in the style of the Cadence community map (cadence.yaga.host by Substr & Yaga),
plus the user's own pins and the ore readings from the user's own Event log.

Data: public community map data + a locally rendered base image, both downloaded ONLY when the user presses Refresh and
cached in the map folder of the WurmCompanion data folder.  Nothing here touches the game client, its memory or its network traffic.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import math
import os
import queue
import threading
import time
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFont, QFontMetricsF, QImage, QKeySequence, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF)
from PySide6.QtWidgets import (QProgressBar, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QGraphicsItem, QLayout, QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsRectItem,
                               QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QRadioButton, QScrollArea, QSpinBox, QVBoxLayout,
                               QWidget)

from .. import net
from .. import paths as _paths
from ..events import Event, Kind, range_pole_offset
from ..worldmap import basemap
from ..worldmap import deedoverlay as dov
from ..openurl import open_url
from ..worldmap.coords import source_pages, DEFAULT_SERVER, SERVERS, ServerSpec, clamp_zoom, format_xy, grid_label, parse_xy
from ..worldmap.nodes import FileNodeProvider, LogOreProvider, Node, NodeProvider, ore_color, registered_providers
from ..worldmap.stamp import Stamper
from ..worldmap.pins import CATEGORIES, CATEGORY_COLORS, Pin, PinStore
from ..worldmap.sheet import MapData, attribution
from ..worldmap.store import MapCache
from ..deedplan import ground_color as dp_ground_color, load_file as dp_load_file, parse_filename as dp_parse_name

BG = "#3a4373"
HIGHWAY = QColor(247, 158, 43)
BRIDGE = QColor(191, 21, 202)
CANAL = QColor("#1076DE")
TUNNEL = QColor("#CC2222")
DEED_FILL = QColor(255, 255, 0, 153)
DEED_STROKE = QColor(0, 0, 0, 204)
PLAN_STROKE = QColor("#50e1c9")
PLAN_FILL = QColor(80, 225, 201, 46)
PLAN_WALL = QColor(60, 40, 25, 230)
MARKET_STROKE = QColor(255, 0, 252)
GRID = QColor(255, 255, 255, 128)
TOWER_TEXT = QColor("#ffff00")
MISSION = QColor("#00fcff")
POI_TEXT = QColor("#DDD623")

# layer key -> (label, shortcut letter, default on)
LAYERS = [("deeds", "Deeds", "D", True), ("my_deeds", "My deeds", "M", True), ("deed_plan", "My deed plan", "E", True),
          ("highways", "Highways", "H", True), ("bridges", "Bridges", "B", True),
          ("tunnels", "Tunnels", "T", True), ("resources", "Resources", "R", False), ("specials", "Special places", "S", False),
          ("grid", "Grid", "G", False), ("pins", "My pins", "P", True), ("ore", "Ore (from my log)", "O", True),
          ("nodes", "Imported nodes", "N", True), ("disbanded", "Disbanded deeds", "L", True)]
LAYER_KEYS = {letter: key for key, _l, letter, _d in LAYERS}

SIDEBAR_QSS = """
QWidget#mapside, QScrollArea#mapscroll, QScrollArea#mapscroll > QWidget > QWidget { background: transparent; }
QLabel#maptitle { background: rgba(51,51,51,0.8); color: #fff; font-family: 'Open Sans','Segoe UI',Arial; font-size: 20px;
                  font-weight: 600; padding: 6px 10px; border-bottom-left-radius: 5px; border-bottom-right-radius: 5px; }
QWidget#maph2, QLabel#maph2 { background: rgba(51,51,51,0.8); color: #fff; font-family: 'Open Sans','Segoe UI',Arial; font-size: 12px;
               padding: 4px 12px; border-top-left-radius: 5px; border-top-right-radius: 5px; }
QFrame#mapsec { background: #eeeeee; border-bottom-left-radius: 4px; border-bottom-right-radius: 4px; border-top-right-radius: 4px; }
QFrame#mapsec QLabel, QFrame#mapsec QCheckBox, QFrame#mapsec QRadioButton { color: #333; background: transparent;
               font-family: 'Open Sans','Segoe UI',Arial; font-size: 12px; }
QFrame#mapsec QLineEdit { background: transparent; border: 0; color: #333; font-size: 12px; padding: 2px; }
QFrame#mapsec QComboBox { background: #fff; color: #333; border: 1px solid #aaa; padding: 3px 6px; font-size: 12px; }
QFrame#mapsec QComboBox QAbstractItemView { background: #fff; color: #333; selection-background-color: #3a4373; }
QFrame#mapsec QPushButton { background: #3a4373; color: #fff; border: 0; border-radius: 3px; padding: 4px 8px; font-size: 11px; }
QFrame#mapsec QPushButton:hover { background: #4b5590; }
QLabel#mapchip, QPushButton#mapchip { background: rgba(51,51,51,0.8); color: #fff; border: 0; border-radius: 4px;
               font-family: 'Open Sans','Segoe UI',Arial; font-size: 13px; padding: 4px 10px; }
QPushButton#mapchip:hover { background: rgba(80,80,80,0.9); }
QScrollArea#mapscroll QScrollBar:vertical { background: transparent; width: 6px; margin: 0; }
QScrollArea#mapscroll QScrollBar::handle:vertical { background: rgba(51,51,51,0.6); border-radius: 3px; min-height: 30px; }
QScrollArea#mapscroll QScrollBar::add-line, QScrollArea#mapscroll QScrollBar::sub-line { height: 0; }
QLabel#mapfoot { background: rgba(51,51,51,0.8); color: #ccc; font-size: 10px; font-style: italic; padding: 4px 6px; }
QFrame#mapempty { background: rgba(51,51,51,0.92); border-radius: 10px; }
QFrame#mapempty QLabel { color: #fff; background: transparent; font-size: 13px; }
QFrame#mapempty QLabel#mapemptytitle { font-size: 18px; font-weight: 600; }
QFrame#mapempty QLabel#mapemptyerr { color: #ffb4a8; }
QPushButton#mapbig { background: #f79e2b; color: #222; font-size: 16px; font-weight: 600; padding: 12px 24px; border-radius: 8px; border: 0; }
QPushButton#mapbig:hover { background: #ffb04d; }
QPushButton#mapbig:disabled { background: #8a6a3a; color: #333; }
QProgressBar#mapprog { background: rgba(255,255,255,0.15); border: 0; border-radius: 4px; height: 8px; }
QProgressBar#mapprog::chunk { background: #f79e2b; border-radius: 4px; }
"""


# ====================================================================== graphics items
class LabelItem(QGraphicsItem):
    """Screen-sized text label (ignores zoom) anchored to a map point.  anchor: below | above | left | right | center."""

    def __init__(self, text: str, color: QColor, bg: Optional[QColor] = None, size: float = 9.0, anchor: str = "below",
                 bold: bool = False, gap: float = 6.0):
        super().__init__()
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.lines = text.replace("@", "\n").split("\n")
        self.color, self.bg = color, bg
        self.font = QFont("Arial"); self.font.setPointSizeF(size); self.font.setBold(bold)
        fm = QFontMetricsF(self.font)
        w = max(fm.horizontalAdvance(l) for l in self.lines) + 4
        h = fm.height() * len(self.lines) + 2
        dx, dy = {"below": (-w / 2, gap), "above": (-w / 2, -gap - h), "left": (-gap - w, -h / 2),
                  "right": (gap, -h / 2), "center": (-w / 2, -h / 2)}.get(anchor, (-w / 2, gap))
        self._rect = QRectF(dx, dy, w, h)
        self._lh = fm.height(); self._asc = fm.ascent()
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self):
        return self._rect

    def paint(self, p: QPainter, opt, widget=None):
        if self.bg is not None:
            p.fillRect(self._rect, self.bg)
        p.setFont(self.font); p.setPen(self.color)
        fm = QFontMetricsF(self.font)
        for i, line in enumerate(self.lines):
            x = self._rect.left() + (self._rect.width() - fm.horizontalAdvance(line)) / 2
            p.drawText(QPointF(x, self._rect.top() + 1 + self._asc + i * self._lh), line)


class IconItem(QGraphicsItem):
    """Screen-sized vector icon: tower | mission | clay | tar | lodestone | pin | dot | here | target | disbanded."""

    def __init__(self, shape: str, color: QColor = QColor("#fff"), size: float = 12.0, tooltip: str = ""):
        super().__init__()
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.shape, self.color, self.size = shape, QColor(color), size
        if tooltip:
            self.setToolTip(tooltip)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self):
        s = self.size
        return QRectF(-s, -2 * s if self.shape == "pin" else -s, 2 * s, 3 * s if self.shape == "pin" else 2 * s)

    def paint(self, p: QPainter, opt, widget=None):
        s = self.size / 2
        p.setRenderHint(QPainter.Antialiasing, True)
        black = QPen(QColor(0, 0, 0, 220), 1.2)
        sh = self.shape
        if sh == "tower":
            p.setPen(black); p.setBrush(QColor("#9e9e9e"))
            path = QPainterPath()
            path.moveTo(-s * 0.6, s); path.lineTo(-s * 0.45, -s * 0.5); path.lineTo(-s * 0.8, -s * 0.5); path.lineTo(-s * 0.8, -s)
            for i, xx in enumerate((-0.8, -0.4, 0.0, 0.4, 0.8)):
                path.lineTo(s * xx, -s * (1.0 if i % 2 == 0 else 0.75))
            path.lineTo(s * 0.8, -s * 0.5); path.lineTo(s * 0.45, -s * 0.5); path.lineTo(s * 0.6, s); path.closeSubpath()
            p.drawPath(path)
        elif sh == "my_deed":
            p.setPen(black); p.setBrush(QColor("#50e1c9"))
            p.drawPolygon(QPolygonF([QPointF(-s, 0), QPointF(0, -s), QPointF(s, 0),
                                     QPointF(s * .72, 0), QPointF(s * .72, s),
                                     QPointF(-s * .72, s), QPointF(-s * .72, 0)]))
        elif sh == "mission":
            p.setPen(black); p.setBrush(MISSION)
            p.drawPolygon(QPolygonF([QPointF(0, -s), QPointF(s, 0), QPointF(0, s), QPointF(-s, 0)]))
        elif sh == "clay":
            p.setPen(black); p.setBrush(QColor("#a1663f")); p.drawEllipse(QPointF(0, 0), s * 0.8, s * 0.6)
        elif sh == "tar":
            p.setPen(QPen(QColor("#888"), 1)); p.setBrush(QColor("#151515")); p.drawRoundedRect(QRectF(-s * 0.6, -s * 0.8, s * 1.2, s * 1.6), 2, 2)
        elif sh == "lodestone":
            p.setPen(black); p.setBrush(QColor("#9c4dcc"))
            p.drawPolygon(QPolygonF([QPointF(s * math.cos(a), s * math.sin(a)) for a in [i * math.pi / 3 for i in range(6)]]))
        elif sh == "pin":
            p.setPen(QPen(QColor(0, 0, 0, 230), 1.4)); p.setBrush(self.color)
            path = QPainterPath(QPointF(0, 0))
            path.cubicTo(QPointF(-s * 1.4, -s * 1.6), QPointF(-s * 1.0, -s * 3.2), QPointF(0, -s * 3.2))
            path.cubicTo(QPointF(s * 1.0, -s * 3.2), QPointF(s * 1.4, -s * 1.6), QPointF(0, 0))
            p.drawPath(path)
            p.setBrush(QColor(255, 255, 255, 230)); p.setPen(Qt.NoPen); p.drawEllipse(QPointF(0, -s * 2.1), s * 0.45, s * 0.45)
        elif sh == "dot":
            p.setPen(QPen(QColor(0, 0, 0, 230), 1.2)); p.setBrush(self.color); p.drawEllipse(QPointF(0, 0), s * 0.7, s * 0.7)
        elif sh == "here":
            p.setPen(QPen(QColor("#ff2d2d"), 2.4)); p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), s, s)
            for a, b in (((0, -s * 1.7), (0, -s * 0.5)), ((0, s * 0.5), (0, s * 1.7)), ((-s * 1.7, 0), (-s * 0.5, 0)), ((s * 0.5, 0), (s * 1.7, 0))):
                p.drawLine(QPointF(*a), QPointF(*b))
            p.setBrush(QColor("#ff2d2d")); p.drawEllipse(QPointF(0, 0), 2, 2)
        elif sh == "disbanded":
            rust = QColor("#c45a3a")
            p.setPen(QPen(rust, 2)); p.setBrush(QColor(196, 90, 58, 50))
            p.drawRoundedRect(QRectF(-s, -s, 2 * s, 2 * s), 2, 2)
            p.setPen(QPen(QColor("#e8c4a8"), 1.6))
            p.drawLine(QPointF(-s * 0.55, -s * 0.55), QPointF(s * 0.55, s * 0.55))
            p.drawLine(QPointF(s * 0.55, -s * 0.55), QPointF(-s * 0.55, s * 0.55))
        elif sh == "target":
            p.setPen(QPen(QColor(255, 255, 255, 240), 2)); p.setBrush(Qt.NoBrush); p.drawEllipse(QPointF(0, 0), s, s)
            p.setPen(QPen(QColor(0, 0, 0, 200), 1)); p.drawEllipse(QPointF(0, 0), s + 1.5, s + 1.5)


# ====================================================================== view
class MapView(QGraphicsView):
    clicked = Signal(float, float)
    hovered = Signal(float, float)
    context = Signal(float, float, object)
    zoomed = Signal(float)

    def __init__(self, scene: QGraphicsScene, spec: ServerSpec, parent=None):
        super().__init__(scene, parent)
        self.spec = spec
        self.key_handler = None
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.setBackgroundBrush(QColor(BG))
        self.setFrameShape(QFrame.NoFrame)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setOptimizationFlag(QGraphicsView.DontAdjustForAntialiasing, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._press = None

    def zoom(self) -> float:
        return self.transform().m11()

    def set_zoom(self, z: float, anchor_scene: Optional[QPointF] = None):
        z = clamp_zoom(self.spec, z)
        cur = self.zoom() or 1.0
        if anchor_scene is None:
            self.scale(z / cur, z / cur)
        else:
            old = self.transformationAnchor()
            self.setTransformationAnchor(QGraphicsView.NoAnchor)
            before = self.mapFromScene(anchor_scene)
            self.scale(z / cur, z / cur)
            after = self.mapFromScene(anchor_scene)
            d = after - before
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + d.y())
            self.setTransformationAnchor(old)
        self.zoomed.emit(self.zoom())

    def zoom_by(self, factor: float):
        self.set_zoom(self.zoom() * factor)

    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.set_zoom(self.zoom() * (1.25 ** steps), self.mapToScene(e.position().toPoint()))
        e.accept()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.position()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() == Qt.LeftButton and self._press is not None:
            if (e.position() - self._press).manhattanLength() < 5:
                sp = self.mapToScene(e.position().toPoint())
                self.clicked.emit(sp.x(), sp.y())
            self._press = None

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        sp = self.mapToScene(e.position().toPoint())
        self.hovered.emit(sp.x(), sp.y())

    def contextMenuEvent(self, e):
        sp = self.mapToScene(e.pos())
        self.context.emit(sp.x(), sp.y(), e.globalPos())

    def keyPressEvent(self, e):
        if self.key_handler and self.key_handler(e):
            e.accept(); return
        step = 120
        if e.key() == Qt.Key_Left:
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - step)
        elif e.key() == Qt.Key_Right:
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + step)
        elif e.key() == Qt.Key_Up:
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - step)
        elif e.key() == Qt.Key_Down:
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + step)
        else:
            super().keyPressEvent(e)


# ====================================================================== legend
LEGEND = [("Settlement", "deed"), ("Public Marketplace", "market"), ("Starter deed", "starter"), ("Highway", "highway"),
          ("Bridge", "bridge"), ("Tunnel", "tunnel"), ("Canal", "canal"), ("Clay", "clay"), ("Tar", "tar"),
          ("Guard Tower", "tower"), ("Mission Structure", "mission"), ("Jackal Lodestone", "lodestone"),
          ("My deed", "my_deed"), ("My pin", "pin"), ("Ore: surface prospect (7x7 area)", "area"), ("Ore: cave prospect (tile)", "tile"),
          ("Ore: analyse candidates", "ring"), ("Disbanded deed", "disbanded"), ("I'm here", "here"), ("Selected location", "target")]


class LegendWidget(QFrame):
    ROW = 20

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("maplegend")
        self.setFixedSize(250, 34 + self.ROW * len(LEGEND))
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setBrush(QColor(238, 238, 238)); p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 5, 5)
        p.setBrush(QColor(51, 51, 51, 204)); p.drawRoundedRect(QRectF(0, 0, self.width(), 26), 5, 5)
        p.setPen(QColor("#fff")); f = QFont("Arial"); f.setPointSizeF(10); p.setFont(f)
        p.drawText(QRectF(12, 0, 200, 26), Qt.AlignVCenter, "Legend")
        f.setPointSizeF(9); p.setFont(f)
        for i, (name, kind) in enumerate(LEGEND):
            y = 34 + i * self.ROW + self.ROW / 2
            self._swatch(p, kind, QPointF(22, y))
            p.setPen(QColor("#333")); p.drawText(QRectF(46, y - 9, 200, 18), Qt.AlignVCenter, name)

    @staticmethod
    def _swatch(p: QPainter, kind: str, c: QPointF):
        p.save(); p.translate(c)
        if kind in ("deed", "market", "starter"):
            p.setBrush(DEED_FILL if kind != "starter" else Qt.NoBrush)
            p.setPen(QPen(MARKET_STROKE if kind == "market" else (QColor("red") if kind == "starter" else DEED_STROKE), 2))
            p.drawRect(QRectF(-6, -6, 12, 12))
        elif kind in ("highway", "bridge", "tunnel", "canal"):
            col = {"highway": HIGHWAY, "bridge": BRIDGE, "tunnel": TUNNEL, "canal": CANAL}[kind]
            p.setPen(QPen(col, 4, Qt.SolidLine, Qt.RoundCap)); p.drawLine(QPointF(-11, 0), QPointF(11, 0))
        elif kind == "area":
            p.setPen(QPen(QColor("#c0562b"), 1.5)); p.setBrush(QColor(192, 86, 43, 90)); p.drawRect(QRectF(-8, -8, 16, 16))
        elif kind == "tile":
            p.setPen(QPen(QColor("#000"), 1)); p.setBrush(QColor("#c0562b")); p.drawRect(QRectF(-4, -4, 8, 8))
        elif kind == "ring":
            p.setPen(QPen(QColor("#c0562b"), 1.2, Qt.DashLine)); p.setBrush(Qt.NoBrush); p.drawRect(QRectF(-8, -8, 16, 16))
            p.setPen(Qt.NoPen); p.setBrush(QColor(192, 86, 43, 200)); p.drawRect(QRectF(4, -8, 4, 4))
        elif kind == "disbanded":
            p.setPen(QPen(QColor("#c45a3a"), 2)); p.setBrush(QColor(196, 90, 58, 60))
            p.drawRoundedRect(QRectF(-6, -6, 12, 12), 2, 2)
            p.setPen(QPen(QColor("#e8c4a8"), 1.4))
            p.drawLine(QPointF(-4, -4), QPointF(4, 4)); p.drawLine(QPointF(4, -4), QPointF(-4, 4))
        else:
            it = IconItem(kind, QColor(CATEGORY_COLORS["Ore vein"]) if kind == "pin" else QColor("#fff"),
                          size=9 if kind == "pin" else 12)
            if kind == "pin":
                p.translate(0, 8)
            it.paint(p, None)
        p.restore()


# ====================================================================== pin dialog
class PinDialog(QDialog):
    def __init__(self, x: int, y: int, pin: Optional[Pin] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit pin" if pin else "Add pin")
        self.pin = pin
        self.x, self.y = x, y
        lay = QFormLayout(self)
        self.where = QLineEdit(format_xy(x, y)); lay.addRow("Location (x, y)", self.where)
        self.cat = QComboBox(); self.cat.addItems(CATEGORIES); lay.addRow("Category", self.cat)
        self.label = QLineEdit(); self.label.setPlaceholderText("e.g. Iron vein, good QL"); lay.addRow("Label", self.label)
        self.color = QPushButton(); self.color.clicked.connect(self._pick); lay.addRow("Colour", self.color)
        self.note = QLineEdit(); lay.addRow("Note", self.note)
        self._col = CATEGORY_COLORS["Ore vein"]
        self.cat.currentTextChanged.connect(lambda t: self._set_color(CATEGORY_COLORS.get(t, self._col)))
        if pin:
            self.cat.setCurrentText(pin.category); self.label.setText(pin.label); self.note.setText(pin.note)
            self._set_color(pin.color)
        else:
            self._set_color(CATEGORY_COLORS[self.cat.currentText()])
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def _set_color(self, c: str):
        self._col = c
        self.color.setText(c); self.color.setStyleSheet("background:%s; color:#000;" % c)

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._col), self, "Pin colour")
        if c.isValid():
            self._set_color(c.name())

    def result_pin(self) -> Optional[Pin]:
        xy = parse_xy(self.where.text()) or (self.x, self.y)
        if self.pin:
            p = self.pin
            p.x, p.y, p.category, p.label, p.color, p.note = xy[0], xy[1], self.cat.currentText(), self.label.text().strip(), self._col, self.note.text().strip()
            return p
        return Pin(xy[0], xy[1], self.cat.currentText(), self.label.text().strip(), self._col, self.note.text().strip())


def deed_name_key(name: str) -> str:
    return " ".join((name or "").split()).casefold()


class DeedMarkerDialog(QDialog):
    """Add or edit one of the character's own deed markers.  'taken' = name keys already used on this server (another
    marker of the same character), 'hint' = where the community map shows a deed of the same name, if elsewhere."""

    def __init__(self, marker: Pin, size: int, parent=None, taken=(), hint: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Deed marker · " + (marker.server or "Cadence"))
        form = QFormLayout(self)
        form.setSizeConstraint(QLayout.SetFixedSize)            # fits its contents; no odd stretching from a corner drag
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setContentsMargins(14, 12, 14, 12)
        self.taken = {deed_name_key(n) for n in taken}
        self.name = QLineEdit(marker.label)
        self.name.setMinimumWidth(260)
        form.addRow("Deed name", self.name)
        self.hint = QLabel(hint); self.hint.setObjectName("deedhint"); self.hint.setWordWrap(True)
        self.hint.setVisible(bool(hint))
        form.addRow("", self.hint)
        self.x_tile, self.y_tile = QSpinBox(), QSpinBox()
        for axis, field, value in (("Token X", self.x_tile, marker.x), ("Token Y", self.y_tile, marker.y)):
            field.setRange(0, size - 1)
            field.setValue(value)
            form.addRow(axis, field)
        self.note = QLineEdit(marker.note)
        form.addRow("Note", self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.save_btn = buttons.button(QDialogButtonBox.Save)
        self.warn = QLabel(""); self.warn.setObjectName("deedwarn"); self.warn.setWordWrap(True); self.warn.setVisible(False)
        form.addRow("", self.warn)
        self.name.textChanged.connect(self._check)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self._check(self.name.text())

    def name_ok(self, name: str) -> bool:
        key = deed_name_key(name)
        return bool(key) and key not in self.taken

    def _check(self, name: str):
        dup = bool(deed_name_key(name)) and deed_name_key(name) in self.taken
        self.warn.setText("You already have a deed marker with this name on this server." if dup else "")
        self.warn.setVisible(dup)
        self.save_btn.setEnabled(self.name_ok(name))


class _Bridge(QObject):
    done = Signal(object)


class NoWheelCombo(QComboBox):
    """A drop-down that ignores the mouse wheel.  The sidebar scrolls with the wheel, and a combo under the pointer used to
    change the server (Cadence -> Harmony) by accident while the user scrolled to the buttons below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.ClickFocus)

    def wheelEvent(self, e):
        e.ignore()


# ====================================================================== the tab
class MapTab(QWidget):
    """The Map tab.  ``cache_dir`` overrides the WurmCompanion data folder's map folder (tests); ``ctl`` (Controller) feeds log events."""

    AUTO_DOWNLOAD = True           # first time the tab is shown with nothing downloaded: start the download (tests switch it off)
    DP_RESCAN_S = 30.0                                      # look for a new deed plan export this often (Map tab shown)
    DP_WALL_ZOOM = 1.5
    LOD = {"deed_label": 0.42, "special_label": 1.1, "resource_label": 0.25, "segment_label": 1.6}

    def __init__(self, ctl=None, spec: Optional[ServerSpec] = None, cache_dir: str = "", load_base: bool = True,
                 parent=None, ask=None):
        super().__init__(parent)
        self.ctl = ctl
        self.cache = MapCache(spec or SERVERS[DEFAULT_SERVER], cache_dir)
        if spec is None:                                    # last server the user looked at
            last = str((self.cache.read_json("view", {}) or {}).get("server") or "")
            if last in SERVERS:
                self.cache.spec = SERVERS[last]
        self.spec = self.cache.spec
        self.ask = ask                                     # tests inject dialogs; None = real dialogs
        self.data: MapData = MapData()
        self.items: Dict[str, List[Tuple[QGraphicsItem, float]]] = {k: [] for k, *_ in LAYERS}
        self.selected: Optional[Tuple[int, int]] = None
        self.here: Optional[Tuple[int, int]] = None
        self.here_ts = 0.0
        self.map_type = "terrain"
        self._base_item: Optional[QGraphicsPixmapItem] = None
        self._base_source = ""
        self._events: "queue.Queue[Event]" = queue.Queue()
        self._refreshing = False
        self._auto_tried = False
        self._last_errors: List[str] = []
        self._node_stamp = -1.0
        self._stamp_seen = -1.0
        self._bridge = _Bridge(); self._bridge.done.connect(self._on_bg_done)

        self.pins = PinStore(self.cache.path("pins"))
        self.personal_deeds = None
        self.overlay = dov.AlignmentStore(os.path.join(self.cache.dir, "deed-overlay.json"))
        self.dp_plan = None                                             # the deed plan export laid over the map
        self.dp_placement: Optional[dov.Placement] = None
        self.dp_files: List = []
        self.dp_error = ""
        self._dp_pick: Optional[Tuple[int, int]] = None                # plan token tile waiting for a click on the map
        self._dp_seen: Optional[Tuple[str, float]] = None
        self._dp_scan_at = 0.0
        self.log_ore = LogOreProvider(self.cache.path("ore"), here=lambda: self.here, server=lambda: self.spec.name)
        self.log_ore.mined_enabled = lambda: bool(getattr(getattr(ctl, "settings", None), "map_mined_ore", True))
        self.imported = FileNodeProvider(self.cache.path("nodes"))      # backed by the node contract (worldmap.nodedb)
        self.nodedb = self.imported.db
        from ..worldmap.deeds import DeedTracker
        self.deed_tracker = DeedTracker(self.cache.path("deeds"), server=self.spec.name, nodedb=self.nodedb)
        self.stamper = Stamper(self.nodedb, self.cache.path("stamp"), server=lambda: self.spec.name)
        self.pole: Optional[Tuple[int, int]] = None                    # tile of the range pole (optional automatic "I'm here")
        self.pole_auto = False
        self.providers: List[NodeProvider] = [self.log_ore, self.imported]
        for pid, factory in registered_providers().items():
            try:
                self.providers.append(factory(self.cache.dir))
            except Exception:
                pass

        self.scene = QGraphicsScene(self)
        m = 64
        self.scene.setSceneRect(-m, -m, self.spec.size + 2 * m, self.spec.size + 2 * m)
        self.view = MapView(self.scene, self.spec, self)
        self.view.key_handler = self.handle_key
        self.view.clicked.connect(self._on_click)
        self.view.hovered.connect(self._on_hover)
        self.view.context.connect(self._on_context)
        self.view.zoomed.connect(self._on_zoom)
        self.setStyleSheet(SIDEBAR_QSS)

        self._build_overlays()
        self._load_personal_deeds()
        if hasattr(ctl, "log_source_listeners"):
            ctl.log_source_listeners.append(self._load_personal_deeds)
        self._restore_view_state()
        self.reload_data()
        self.dp_rescan()
        if load_base:
            self.load_base(self.map_type)
        self._sel_item = IconItem("target", size=16); self._sel_item.setZValue(50); self._sel_item.setVisible(False)
        self._here_item = IconItem("here", size=16); self._here_item.setZValue(51); self._here_item.setVisible(False)
        self.scene.addItem(self._sel_item); self.scene.addItem(self._here_item)
        if self.here:
            self.set_here(*self.here, ts=self.here_ts, place_pending=False)
        if self.selected:
            self.select_location(*self.selected)
        self.timer = QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(400)
        if ctl is not None and hasattr(ctl, "listeners"):
            ctl.listeners.append(self.enqueue_event)
        QTimer.singleShot(0, self._initial_view)

    # ------------------------------------------------------------------ overlay widgets
    def _section(self, title: str, body: QWidget, header: Optional[QWidget] = None) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        h = header or QLabel(title)
        h.setObjectName("maph2")
        h.setAttribute(Qt.WA_StyledBackground, True)
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0); row.addWidget(h); row.addStretch(1)
        v.addLayout(row)
        body.setObjectName("mapsec")
        v.addWidget(body)
        return w

    def _build_overlays(self):
        self.side = QWidget(self); self.side.setObjectName("mapside")
        sv = QVBoxLayout(self.side); sv.setContentsMargins(0, 0, 0, 0); sv.setSpacing(12)
        self.title = QLabel(self.spec.name); self.title.setObjectName("maptitle"); self.title.setAlignment(Qt.AlignCenter)
        sv.addWidget(self.title)

        svr = QFrame(); svrl = QVBoxLayout(svr); svrl.setContentsMargins(8, 6, 8, 6); svrl.setSpacing(3)
        self.server_box = NoWheelCombo(); self.server_box.addItems(list(SERVERS))
        self.server_box.setCurrentText(self.spec.name)
        self.server_box.setToolTip("Choose which server's map to show")
        self.server_box.textActivated.connect(self.set_server)          # only a real click/choice, never a wheel or programmatic change
        svrl.addWidget(self.server_box)
        self.server_section = self._section("Server", svr)
        sv.addWidget(self.server_section)

        self.b_refresh_top = QPushButton("Refresh map data"); self.b_refresh_top.setObjectName("mapchip2")
        self.b_refresh_top.setToolTip("Download the community map data and images again")
        self.b_refresh_top.clicked.connect(self.refresh_clicked)
        sv.addWidget(self.b_refresh_top)

        mt = QFrame(); ml = QVBoxLayout(mt); ml.setContentsMargins(8, 6, 8, 6); ml.setSpacing(2)
        self.rb_terrain = QRadioButton("Terrain"); self.rb_topo = QRadioButton("Topographic"); self.rb_custom = QRadioButton("My map image")
        self.map_group = QButtonGroup(self)
        for i, rb in enumerate((self.rb_terrain, self.rb_topo, self.rb_custom)):
            self.map_group.addButton(rb, i); ml.addWidget(rb)
        self.rb_terrain.setChecked(True)
        self.map_group.idClicked.connect(lambda i: self.set_map_type(("terrain", "topo", "custom")[i]))
        sv.addWidget(self._section("Map type", mt))

        lf = QFrame(); ll = QVBoxLayout(lf); ll.setContentsMargins(8, 6, 8, 6); ll.setSpacing(1)
        self.layer_checks: Dict[str, QCheckBox] = {}
        for key, label, letter, default in LAYERS:
            cb = QCheckBox("%s (%s)" % (label, letter)); cb.setChecked(default)
            cb.toggled.connect(lambda on, k=key: self._apply_layer(k))
            cb.setFocusPolicy(Qt.NoFocus)
            self.layer_checks[key] = cb; ll.addWidget(cb)
        age_row = QHBoxLayout(); age_row.setSpacing(4)
        al = QLabel("Age"); al.setStyleSheet("color:#ccc; background:transparent;")
        self.disbanded_age = NoWheelCombo()
        from ..worldmap.deeds import AGE_CHOICES, WURMMAPS_CREDIT
        for label, days in AGE_CHOICES:
            self.disbanded_age.addItem(label, days)
        self.disbanded_age.setCurrentIndex(3)  # All
        self.disbanded_age.currentIndexChanged.connect(lambda *_: self._redraw_disbanded())
        age_row.addWidget(al); age_row.addWidget(self.disbanded_age, 1); ll.addLayout(age_row)
        self.wurmmaps_cb = QCheckBox("WurmMaps flags (optional)")
        self.wurmmaps_cb.setToolTip(WURMMAPS_CREDIT + ". Off by default; community data, may be stale.")
        self.wurmmaps_cb.setChecked(bool(getattr(getattr(self.ctl, "settings", None), "map_wurmmaps_disbanded", False)))
        self.wurmmaps_cb.toggled.connect(self._wurmmaps_toggled)
        ll.addWidget(self.wurmmaps_cb)
        self.disbanded_list = QListWidget(); self.disbanded_list.setMaximumHeight(140)
        self.disbanded_list.itemClicked.connect(self._disbanded_clicked)
        ll.addWidget(self.disbanded_list)
        sv.addWidget(self._section("Layers", lf))
        sv.addWidget(self._section("My deed plan", self._build_deed_plan_panel()))

        lo = QFrame(); lol = QVBoxLayout(lo); lol.setContentsMargins(8, 6, 8, 6); lol.setSpacing(2)
        self.loc_edit = QLineEdit("Click to select"); self.loc_edit.setReadOnly(False)
        self.loc_edit.returnPressed.connect(self._loc_typed)
        self.loc_grid = QLabel(""); self.loc_grid.setStyleSheet("font-style: italic; color:#555;")
        lol.addWidget(self.loc_edit); lol.addWidget(self.loc_grid)
        sv.addWidget(self._section("Selected Location", lo))

        fh = QWidget(); fhl = QHBoxLayout(fh); fhl.setContentsMargins(12, 3, 8, 3); fhl.setSpacing(6)
        fl = QLabel("Find"); fl.setStyleSheet("color:#fff; background:transparent; font-size:12px;")
        self.rb_find_deed = QRadioButton("deed"); self.rb_find_special = QRadioButton("special")
        for rb in (self.rb_find_deed, self.rb_find_special):
            rb.setStyleSheet("color:#fff; background:transparent; font-size:11px;")
        self.rb_find_deed.setChecked(True)
        self.rb_find_deed.toggled.connect(lambda _on: self._fill_find())
        fhl.addWidget(fl); fhl.addWidget(self.rb_find_deed); fhl.addWidget(self.rb_find_special)
        fb = QFrame(); fbl = QVBoxLayout(fb); fbl.setContentsMargins(6, 6, 6, 6)
        self.find_box = QComboBox(); self.find_box.setMaxVisibleItems(25)
        self.find_box.activated.connect(self._find_chosen)
        fbl.addWidget(self.find_box)
        sv.addWidget(self._section("", fb, header=fh))

        po = QFrame(); pol = QVBoxLayout(po); pol.setContentsMargins(8, 6, 8, 6); pol.setSpacing(4)
        self.here_lbl = QLabel("Not set - click where you stand, then press I"); self.here_lbl.setWordWrap(True)
        self.b_here = QPushButton("I'm here (I)"); self.b_here.clicked.connect(self.here_at_selected)
        self.pending_lbl = QLabel(""); self.pending_lbl.setWordWrap(True); self.pending_lbl.setStyleSheet("color:#8a4b00;")
        pol.addWidget(self.here_lbl); pol.addWidget(self.b_here); pol.addWidget(self.pending_lbl)
        sv.addWidget(self._section("My position", po))
        sv.addWidget(self._section("Tile stamp (prospect / analyse)", self._build_stamp_panel()))

        so = QFrame(); sol = QVBoxLayout(so); sol.setContentsMargins(8, 6, 8, 6); sol.setSpacing(3)
        self.source_box = NoWheelCombo()
        self._fill_sources()
        self.source_box.activated.connect(lambda i: self.set_source(self.source_box.itemData(i)))
        lbl, w = "Data from", self.source_box
        r = QHBoxLayout(); r.setSpacing(4); l = QLabel(lbl); l.setFixedWidth(58); r.addWidget(l); r.addWidget(w, 1); sol.addLayout(r)
        sv.addWidget(self._section("Map source", so))

        to = QFrame(); tol = QVBoxLayout(to); tol.setContentsMargins(8, 6, 8, 6); tol.setSpacing(4)
        r1 = QHBoxLayout(); r1.setSpacing(4)
        self.b_pin = QPushButton("Add pin (A)"); self.b_pin.clicked.connect(lambda: self.add_pin_dialog(*(self.selected or self._center_tile())))
        self.b_pins = QPushButton("Pins..."); self.b_pins.clicked.connect(self._pins_menu)
        r1.addWidget(self.b_pin); r1.addWidget(self.b_pins); tol.addLayout(r1)
        self.b_mark_deed = QPushButton("Mark deed…")
        self.b_mark_deed.clicked.connect(lambda: self.deed_marker_dialog(*(self.selected or self._center_tile())))
        tol.addWidget(self.b_mark_deed)
        r2 = QHBoxLayout(); r2.setSpacing(4)
        self.b_nodes = QPushButton("Nodes..."); self.b_nodes.setToolTip("Import / export map nodes (JSON / CSV)"); self.b_nodes.clicked.connect(self._nodes_menu)
        self.b_image = QPushButton("Map image..."); self.b_image.clicked.connect(self._load_image_dialog)
        r2.addWidget(self.b_nodes); r2.addWidget(self.b_image); tol.addLayout(r2)
        self.b_refresh = QPushButton("Refresh map data"); self.b_refresh.clicked.connect(self.refresh_clicked)
        tol.addWidget(self.b_refresh)
        self.tool_status = QLabel(""); self.tool_status.setWordWrap(True); self.tool_status.setStyleSheet("color:#555; font-size:11px;")
        tol.addWidget(self.tool_status)
        sv.addWidget(self._section("Tools", to))
        sv.addStretch(1)

        self.side_scroll = QScrollArea(self); self.side_scroll.setObjectName("mapscroll")
        self.side_scroll.setWidget(self.side); self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QFrame.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.side_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.side_scroll.viewport().setAutoFillBackground(False)
        self.side.setFixedWidth(190)

        self.b_legend = QPushButton("Legend", self); self.b_legend.setObjectName("mapchip"); self.b_legend.setCheckable(True)
        self.b_legend.toggled.connect(lambda on: (self.legend.setVisible(on), self._layout_overlays()))
        self.b_zin = QPushButton("+", self); self.b_zout = QPushButton("-", self)
        for b in (self.b_zin, self.b_zout):
            b.setObjectName("mapchip"); b.setFixedSize(32, 30); b.setFocusPolicy(Qt.NoFocus)
        self.b_legend.setFocusPolicy(Qt.NoFocus)
        self.b_zin.clicked.connect(lambda: self.view.zoom_by(1.5)); self.b_zout.clicked.connect(lambda: self.view.zoom_by(1 / 1.5))
        self.coord_lbl = QLabel("", self); self.coord_lbl.setObjectName("mapchip")
        self.legend = LegendWidget(self); self.legend.setVisible(False)
        self.footer = QLabel("", self); self.footer.setObjectName("mapfoot"); self.footer.setAlignment(Qt.AlignCenter)
        self.empty_box = QFrame(self); self.empty_box.setObjectName("mapempty"); self.empty_box.setFixedWidth(460)
        ev = QVBoxLayout(self.empty_box); ev.setContentsMargins(24, 20, 24, 20); ev.setSpacing(10)
        self.empty_title = QLabel("No map downloaded yet"); self.empty_title.setObjectName("mapemptytitle"); self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_lbl = QLabel(""); self.empty_lbl.setWordWrap(True); self.empty_lbl.setAlignment(Qt.AlignCenter)
        self.empty_btn = QPushButton("Download map data"); self.empty_btn.setObjectName("mapbig"); self.empty_btn.setCursor(Qt.PointingHandCursor)
        self.empty_btn.clicked.connect(self.refresh_clicked)
        self.empty_prog = QProgressBar(); self.empty_prog.setObjectName("mapprog"); self.empty_prog.setRange(0, 0)
        self.empty_prog.setTextVisible(False); self.empty_prog.setFixedHeight(8); self.empty_prog.setVisible(False)
        self.empty_err = QLabel(""); self.empty_err.setObjectName("mapemptyerr"); self.empty_err.setWordWrap(True)
        self.empty_err.setAlignment(Qt.AlignCenter); self.empty_err.setVisible(False)
        self.empty_img = QPushButton("or use my own map image..."); self.empty_img.setFlat(True)
        self.empty_img.setStyleSheet("color:#9ec9ff; border:0; font-size:12px; background:transparent;"); self.empty_img.clicked.connect(self._load_image_dialog)
        for w in (self.empty_title, self.empty_lbl, self.empty_prog, self.empty_err):
            ev.addWidget(w)
        ev.addWidget(self.empty_btn, 0, Qt.AlignCenter); ev.addWidget(self.empty_img, 0, Qt.AlignCenter)

    def _fill_sources(self):
        st = self.cache.sources()
        names = [n for n, _u in source_pages(self.spec, st["sources"], "auto")]
        self.source_box.blockSignals(True)
        self.source_box.clear()
        order = " > ".join(names)
        self.source_box.addItem("Auto", "auto")
        self.source_box.setItemData(0, "Try %s" % (order or "-"), Qt.ToolTipRole)
        self.source_box.setToolTip("Where Refresh downloads the community map from. Auto tries: %s" % (order or "-"))
        for n in names:
            self.source_box.addItem(n, n)
        i = self.source_box.findData(st["prefer"])
        self.source_box.setCurrentIndex(max(0, i))
        self.source_box.blockSignals(False)

    def set_source(self, prefer: str):
        """'auto' = try the hosts in order (womaps.yaga.info first, cadence.yaga.host as fallback), or one host only."""
        self.cache.set_prefer(prefer or "auto")
        self._fill_sources()
        self._update_texts()

    def set_server(self, name: str):
        """Switch the whole tab to another server (its own cache files, view, pins and readings)."""
        if name not in SERVERS or name == self.spec.name:
            return
        self.save_view_state()
        self.spec = self.cache.spec = self.view.spec = SERVERS[name]
        if self.server_box.currentText() != name:
            self.server_box.blockSignals(True); self.server_box.setCurrentText(name); self.server_box.blockSignals(False)
        self.title.setText(name)
        m = 64
        self.scene.setSceneRect(-m, -m, self.spec.size + 2 * m, self.spec.size + 2 * m)
        self._fill_sources()
        self._restore_view_state()
        self._set_base("", "")
        from ..worldmap.deeds import DeedTracker
        self.deed_tracker = DeedTracker(self.cache.path("deeds"), server=self.spec.name, nodedb=self.nodedb)
        self.reload_data()
        self.load_base(self.map_type)
        self.dp_cancel_pick()
        self._dp_redraw()
        for item, pos, show in ((self._sel_item, self.selected, True), (self._here_item, self.here, True)):
            item.setVisible(bool(pos))
        if self.here:
            self.set_here(*self.here, ts=self.here_ts, place_pending=False)
        if self.selected:
            self.select_location(*self.selected)
        else:
            self.loc_edit.setText("Click to select"); self.loc_grid.setText("")
        self._initial_view()
        self.save_view_state()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.view.setGeometry(self.rect())
        self._layout_overlays()

    def _layout_overlays(self):
        W, H = self.width(), self.height()
        self.side_scroll.setGeometry(10, 0, 206, max(100, H - 10))
        self.b_legend.adjustSize()
        self.b_legend.move(W - self.b_legend.width() - 12, 10)
        self.b_zin.move(W - 12 - 32, 48); self.b_zout.move(W - 12 - 32, 82)
        self.coord_lbl.setVisible(bool(self.coord_lbl.text())); self.coord_lbl.adjustSize(); self.coord_lbl.move(W - 12 - 32 - 8 - self.coord_lbl.width(), 48)
        self.legend.move(W - self.legend.width() - 12, 120)
        self.footer.adjustSize(); self.footer.move(W - self.footer.width() - 10, H - self.footer.height() - 10)
        self.empty_box.layout().activate()
        self.empty_box.setFixedHeight(self.empty_box.layout().totalHeightForWidth(self.empty_box.width()))
        self.empty_box.move((W - self.empty_box.width()) // 2 + 100, (H - self.empty_box.height()) // 2)
        for w in (self.side_scroll, self.b_legend, self.b_zin, self.b_zout, self.coord_lbl, self.legend, self.footer, self.empty_box):
            w.raise_()

    # ------------------------------------------------------------------ persistence of the view
    def _view_store(self) -> dict:
        st = self.cache.read_json("view", {}) or {}
        if "views" not in st:                                   # flat (single-server) layout -> per-server
            flat = {k: v for k, v in st.items() if k != "server"}
            st = {"server": st.get("server") or DEFAULT_SERVER, "views": {DEFAULT_SERVER.lower(): flat} if flat else {}}
        return st

    def _restore_view_state(self):
        st = dict(self._view_store()["views"].get(self.spec.slug) or {})
        self._saved_view = st
        self.here = None; self.here_ts = 0.0; self.selected = None
        self.map_type = st.get("map_type", "terrain") if st.get("map_type") in ("terrain", "topo", "custom") else "terrain"
        {"terrain": self.rb_terrain, "topo": self.rb_topo, "custom": self.rb_custom}[self.map_type].setChecked(True)
        for k, on in (st.get("layers") or {}).items():
            if k in self.layer_checks:
                self.layer_checks[k].blockSignals(True); self.layer_checks[k].setChecked(bool(on)); self.layer_checks[k].blockSignals(False)
        if st.get("here"):
            self.here = tuple(st["here"]); self.here_ts = float(st.get("here_ts") or 0)
        if st.get("selected"):
            self.selected = tuple(st["selected"])
        self.pole = tuple(st["pole"]) if st.get("pole") else None
        self.pole_auto = bool(st.get("pole_auto", False))
        if hasattr(self, "pole_cb"):
            self._refresh_stamp_ui()

    def save_view_state(self):
        self.log_ore.flush()
        c = self.view.mapToScene(self.view.viewport().rect().center())
        st = {"map_type": self.map_type, "layers": {k: cb.isChecked() for k, cb in self.layer_checks.items()},
              "center": [round(c.x(), 1), round(c.y(), 1)], "zoom": round(self.view.zoom(), 4),
              "here": list(self.here) if self.here else None, "here_ts": self.here_ts,
              "selected": list(self.selected) if self.selected else None,
              "pole": list(self.pole) if self.pole else None, "pole_auto": self.pole_auto}
        store = self._view_store()
        store["views"][self.spec.slug] = st
        store["server"] = self.spec.name
        try:
            self.cache.write_json("view", store)
        except OSError:
            pass

    def _initial_view(self):
        st = getattr(self, "_saved_view", {}) or {}
        if st.get("center") and st.get("zoom"):
            self.zoom_to(st["center"][0], st["center"][1], st["zoom"])
        else:
            self.fit()

    def fit(self):
        vw, vh = max(200, self.view.viewport().width()), max(200, self.view.viewport().height())
        self.zoom_to(self.spec.size / 2, self.spec.size / 2, min(vw, vh) / self.spec.size * 0.95)

    def zoom_to(self, x: float, y: float, zoom: Optional[float] = None):
        if zoom is not None:
            self.view.set_zoom(zoom)
        self.view.centerOn(QPointF(x, y))
        self._on_zoom(self.view.zoom())

    def _center_tile(self) -> Tuple[int, int]:
        c = self.view.mapToScene(self.view.viewport().rect().center())
        return int(c.x()), int(c.y())

    # ------------------------------------------------------------------ base image
    def load_base(self, kind: str, sync: bool = False):
        """Show the 'terrain' / 'topo' rendering of the cached heightmap, or the user's 'custom' image."""
        if kind == "custom":
            p = self.cache.path("custom")
            self._set_base(p if os.path.exists(p) else "", "your map image")
            return
        site = self.cache.site_image(kind)
        if site:                                              # the map host's own terrain / topo image
            host = ((self.cache.meta().get("site_%s" % kind) or {}).get("source") or "the map host")
            self._set_base(site, "%s map image from %s" % ("terrain" if kind == "terrain" else "topographic", host))
            return
        out = self.cache.path(kind)
        if os.path.exists(out) and os.path.exists(self.cache.path("heightmap")) and \
                os.path.getmtime(out) >= os.path.getmtime(self.cache.path("heightmap")):
            self._set_base(out, "heightmap from wurmmaps.xyz, rendered locally")
            return
        if not os.path.exists(self.cache.path("heightmap")):
            self._set_base("", "")
            return
        if sync:
            self._set_base(basemap.ensure_rendered(self.cache, kind), "heightmap from wurmmaps.xyz, rendered locally")
            return
        self.tool_status.setText("Rendering the %s map..." % ("terrain" if kind == "terrain" else "topographic"))

        def work():
            try:
                path = basemap.ensure_rendered(self.cache, kind)
                self._bridge.done.emit(("base", kind, path, ""))
            except Exception as e:
                self._bridge.done.emit(("base", kind, "", str(e)))
        threading.Thread(target=work, name="MapRender", daemon=True).start()

    def _set_base(self, path: str, source: str):
        if self._base_item is not None:
            self.scene.removeItem(self._base_item); self._base_item = None
        self._base_source = ""
        if path and os.path.exists(path):
            pm = QPixmap()
            try:
                # Skip files that another instance may still be writing (shared AppData cache).
                with open(path, "rb") as f:
                    head = f.read(8)
                if head.startswith(b"\x89PNG"):
                    pm = QPixmap(path)
            except OSError:
                pm = QPixmap()
            if not pm.isNull():
                it = QGraphicsPixmapItem(pm)
                it.setTransformationMode(Qt.SmoothTransformation)
                it.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
                if pm.width() != self.spec.size:
                    it.setScale(self.spec.size / pm.width())
                it.setZValue(-10)
                self.scene.addItem(it)
                self._base_item = it
                self._base_source = source
        self._update_texts()

    def set_map_type(self, kind: str):
        if kind == "custom" and not os.path.exists(self.cache.path("custom")):
            self._load_image_dialog()
            if not os.path.exists(self.cache.path("custom")):
                {"terrain": self.rb_terrain, "topo": self.rb_topo}.get(self.map_type, self.rb_terrain).setChecked(True)
                return
        self.map_type = kind
        btn = {"terrain": self.rb_terrain, "topo": self.rb_topo, "custom": self.rb_custom}[kind]
        if not btn.isChecked():
            btn.setChecked(True)
        self.load_base(kind)
        self.save_view_state()

    def load_map_image(self, path: str) -> bool:
        """Use the user's own map image (e.g. an official map dump PNG, 1 px = 1 tile) as the base."""
        img = QImage(path)
        if img.isNull():
            return False
        if img.width() != img.height():
            self.tool_status.setText("Note: the image is not square (%dx%d) - it is stretched to %d tiles."
                                     % (img.width(), img.height(), self.spec.size))
        img.save(self.cache.path("custom"), "PNG")
        self.map_type = "custom"; self.rb_custom.setChecked(True)
        self.load_base("custom")
        self.save_view_state()
        return True

    def _load_image_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load map image (e.g. an official %s map dump)" % self.spec.name, "",
                                              "Images (*.png *.jpg *.jpeg)")
        if path and not self.load_map_image(path):
            QMessageBox.warning(self, "Map", "Could not read %s" % path)

    # ------------------------------------------------------------------ data + drawing
    def reload_data(self):
        self.data = self.cache.load_data()
        self._sync_deeds()
        self._redraw_community()
        self._redraw_disbanded()
        self._redraw_pins()
        self._redraw_personal_deeds()
        self._redraw_nodes(force=True)
        self._draw_grid()
        self._fill_find()
        self._update_texts()

    def _clear(self, key: str):
        for it, _z in self.items[key]:
            if it.scene() is self.scene:
                self.scene.removeItem(it)
        self.items[key] = []

    def _add(self, key: str, item: QGraphicsItem, min_zoom: float = 0.0, z: float = 0.0):
        item.setZValue(z)
        self.scene.addItem(item)
        self.items[key].append((item, min_zoom))
        item.setVisible(self._visible(key, min_zoom))
        return item

    def _visible(self, key: str, min_zoom: float) -> bool:
        return self.layer_checks[key].isChecked() and self.view.zoom() >= min_zoom

    def _apply_layer(self, key: str):
        for it, mz in self.items[key]:
            it.setVisible(self._visible(key, mz))
        self.save_view_state()

    def _on_zoom(self, z: float):
        for key in self.items:
            if self.layer_checks[key].isChecked():
                for it, mz in self.items[key]:
                    if mz:
                        it.setVisible(z >= mz)
        if self._base_item is not None:
            self._base_item.setTransformationMode(Qt.FastTransformation if z >= 2.0 else Qt.SmoothTransformation)
        self._update_texts()

    def _redraw_community(self):
        for k in ("deeds", "highways", "bridges", "tunnels", "resources", "specials"):
            self._clear(k)
        d = self.data
        sf = self.spec.scale_factor                                         # the site's SCALE_FACTOR (1.5 on 4096)
        for hw in d.highways:
            if len(hw.points) < 2:
                continue
            path = QPainterPath(QPointF(*hw.points[0]))
            for pt in hw.points[1:]:
                path.lineTo(QPointF(*pt))
            it = QGraphicsPathItem(path)
            it.setPen(QPen(HIGHWAY, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            if hw.name:
                it.setToolTip("Highway: %s" % hw.name)
            self._add("highways", it, z=2)
        for b in d.bridges:
            it = QGraphicsPathItem(_line(b.x1, b.y1, b.x2, b.y2)); it.setPen(QPen(BRIDGE, 5, Qt.SolidLine, Qt.RoundCap))
            self._add("bridges", it, z=3)
            if b.name:
                self._add("bridges", _at(LabelItem(b.name, QColor("#fff"), QColor(0, 0, 0, 128), 8, "center"), (b.x1 + b.x2) / 2, (b.y1 + b.y2) / 2),
                          self.LOD["segment_label"], z=20)
        for t in d.tunnels:
            col = CANAL if t.canal else (TUNNEL if t.tunnel else QColor("grey"))
            it = QGraphicsPathItem(_line(t.x1, t.y1, t.x2, t.y2)); it.setPen(QPen(col, 5, Qt.SolidLine, Qt.RoundCap))
            it.setToolTip(("Canal" if t.canal else "Tunnel") + ((": " + t.name) if t.name else ""))
            self._add("tunnels", it, z=3)
            if t.canal and t.tunnel:
                it2 = QGraphicsPathItem(_line(t.x1, t.y1, t.x2, t.y2))
                it2.setPen(QPen(TUNNEL, 5, Qt.DashLine, Qt.SquareCap)); self._add("tunnels", it2, z=3.1)
            if t.name:
                self._add("tunnels", _at(LabelItem(t.name, QColor("#fff"), QColor(0, 0, 0, 128), 8, "center"), (t.x1 + t.x2) / 2, (t.y1 + t.y2) / 2),
                          self.LOD["segment_label"], z=20)
        side = 13 * sf
        for dd in d.deeds:
            if dd.hidden:
                continue
            r = QGraphicsRectItem(QRectF(dd.x - side / 2, dd.y - side / 2, side, side))
            r.setBrush(DEED_FILL); r.setPen(QPen(MARKET_STROKE if dd.market else DEED_STROKE, 2 * sf))
            r.setToolTip("%s%s  (%s)" % (dd.name, "  - public marketplace" if dd.market else "", format_xy(dd.x, dd.y)))
            self._add("deeds", r, z=5)
            if dd.starter:
                r2 = QGraphicsRectItem(QRectF(dd.x - 15 * sf, dd.y - 15 * sf, 30 * sf, 30 * sf))
                r2.setPen(QPen(QColor("red"), 2 * sf)); r2.setBrush(Qt.NoBrush); self._add("deeds", r2, z=5)
            anchor = "above" if "TOP" in dd.tags else "left" if "LEF" in dd.tags else "right" if "RIG" in dd.tags else "below"
            self._add("deeds", _at(LabelItem(dd.name, QColor("#fff"), QColor(0, 0, 0, 128), 8.5, anchor, gap=7), dd.x, dd.y),
                      self.LOD["deed_label"], z=21)
        for r in d.resources:
            k = r.kind
            if k in ("clay", "tar"):
                self._add("resources", _at(IconItem(k, size=11, tooltip="%s: %s" % (k.title(), r.name or format_xy(r.x, r.y))), r.x, r.y), z=8)
                if r.name:
                    self._add("resources", _at(LabelItem(r.name, QColor("#fff"), QColor(0, 0, 0, 128), 8, "below"), r.x, r.y),
                              self.LOD["resource_label"], z=22)
            elif r.name:
                lab = LabelItem(r.name, POI_TEXT if k == "poi" else QColor("#bfe3ff"), None, 9 if k == "water" else 8.5, "center",
                                bold=(k == "water"))
                try:
                    ang = float(r.extra) if r.extra else 0.0
                except ValueError:
                    ang = 0.0
                if 0 < ang < 360:
                    lab.setRotation(ang)
                self._add("resources", _at(lab, r.x, r.y), self.LOD["resource_label"], z=22)
        for s in d.specials:
            k = s.kind
            shape = {"tower": "tower", "mission": "mission", "lodestone": "lodestone"}.get(k)
            if shape:
                self._add("specials", _at(IconItem(shape, size=12 if shape == "tower" else 11, tooltip="%s  (%s)" % (s.name, format_xy(s.x, s.y))), s.x, s.y), z=9)
            if s.name:
                anchor = "above" if "TOP" in s.extra else "left" if "LEF" in s.extra else "right" if "RIG" in s.extra else "below"
                col = TOWER_TEXT if k == "tower" else MISSION
                self._add("specials", _at(LabelItem(s.name, col, None, 7.5, anchor, gap=7), s.x, s.y), self.LOD["special_label"], z=23)

    def _draw_grid(self):
        self._clear("grid")
        sp, (ox, oy), n = self.spec.grid_spacing, self.spec.grid_offset, self.spec.grid_cells
        pen = QPen(GRID, 2)
        for i in range(1, n + 1):
            self._add("grid", QGraphicsPathItem(_line(0, i * sp + oy, self.spec.size, i * sp + oy)), z=30).setPen(pen)
            self._add("grid", QGraphicsPathItem(_line(i * sp + ox, 0, i * sp + ox, self.spec.size)), z=30).setPen(pen)
        from ..worldmap.coords import LETTERS
        f = QFont("Arial"); f.setPixelSize(int(sp * 0.2))
        for r in range(n):
            for c in range(n):
                t = QGraphicsSimpleTextItem("%s%d" % (LETTERS[r], c + self.spec.grid_first_number))
                t.setFont(f); t.setBrush(GRID)
                br = t.boundingRect()
                t.setPos(c * sp + sp / 2 + ox - br.width() / 2, r * sp + sp / 2 + oy - br.height() / 2)
                self._add("grid", t, z=30)

    def _redraw_pins(self):
        try:
            self.nodedb.sync_pins(self.pins.pins)              # 'Ore vein' pins are manual_pin node records
        except Exception:
            pass
        self._clear("pins")
        for p in self.pins.pins:
            if not p.on(self.spec.name):
                continue
            tip = "%s: %s\n%s%s" % (p.category, p.label or "(no label)", format_xy(p.x, p.y), ("\n" + p.note) if p.note else "")
            pin = _at(IconItem("pin", QColor(p.color), size=10, tooltip=tip), p.x + 0.5, p.y + 0.5)
            pin.setData(0, ("pin", p.id))
            self._add("pins", pin, z=40)
            if p.label:
                self._add("pins", _at(LabelItem(p.label, QColor("#fff"), QColor(0, 0, 0, 150), 8.5, "below", gap=4), p.x + 0.5, p.y + 0.5),
                          0.3, z=41)

    def _redraw_nodes(self, force: bool = False):
        stamp = max([getattr(pr, "stamp", 0.0) for pr in self.providers] + [0.0])
        if not force and stamp <= self._node_stamp:
            return
        self._node_stamp = stamp
        self._clear("ore"); self._clear("nodes")
        for pr in self.providers:
            key = "ore" if pr is self.log_ore else "nodes"
            try:
                nodes = pr.nodes()
            except Exception:
                continue
            for n in nodes:
                if getattr(n, "on", None) is None or n.on(self.spec.name):
                    self._draw_node(key, n)
        self._update_texts()

    def _draw_node(self, key: str, n: Node):
        before = len(self.items[key])
        self._draw_node_items(key, n)
        if n.superseded:                                       # kept but not current -> faded
            for it, _z in self.items[key][before:]:
                it.setOpacity(0.35)

    def _draw_node_items(self, key: str, n: Node):
        col = QColor(n.color)
        tip = n.describe() + ("\n" + n.text if n.text else "") + "\n" + time.strftime("%Y-%m-%d %H:%M", time.localtime(n.ts))
        if n.kind == "area":
            r = QGraphicsRectItem(QRectF(n.x, n.y, n.w, n.h))
            fill = QColor(col); fill.setAlpha(70)
            r.setBrush(fill); r.setPen(QPen(col, 0.25)); r.setToolTip(tip); r.setData(0, ("node", n.id))
            self._add(key, r, z=12)
            self._add(key, _at(IconItem("dot", col, size=8, tooltip=tip), n.x + n.w / 2, n.y + n.h / 2), z=13)
        elif n.kind == "ring":
            d = n.distance
            ring = QGraphicsRectItem(QRectF(n.x - d, n.y - d, 2 * d + 1, 2 * d + 1))
            pen = QPen(col, 0.2, Qt.DashLine); ring.setPen(pen); ring.setBrush(Qt.NoBrush); ring.setToolTip(tip)
            self._add(key, ring, z=12)
            fill = QColor(col); fill.setAlpha(170)
            for cx, cy in (n.candidates or []):
                t = QGraphicsRectItem(QRectF(cx, cy, 1, 1)); t.setBrush(fill); t.setPen(QPen(QColor(0, 0, 0, 160), 0.08))
                t.setToolTip(tip); t.setData(0, ("node", n.id)); self._add(key, t, z=13)
            self._add(key, _at(IconItem("dot", col, size=7, tooltip=tip), n.x + 0.5, n.y + 0.5), z=13)
        else:
            t = QGraphicsRectItem(QRectF(n.x, n.y, 1, 1)); t.setBrush(col); t.setPen(QPen(QColor(0, 0, 0), 0.08))
            t.setToolTip(tip); t.setData(0, ("node", n.id)); self._add(key, t, z=14)
            self._add(key, _at(IconItem("dot", col, size=9, tooltip=tip), n.x + 0.5, n.y + 0.5), z=14)
            if n.kind == "mined":
                self._add(key, _at(LabelItem("mined %d" % n.count, QColor("#fff"), QColor(0, 0, 0, 150), 7.5, "below", gap=6),
                                   n.x + 0.5, n.y + 0.5), 1.0, z=24)
            elif n.quality:
                self._add(key, _at(LabelItem("%s %s" % (n.ore, n.quality), QColor("#fff"), QColor(0, 0, 0, 150), 7.5, "below", gap=6),
                                   n.x + 0.5, n.y + 0.5), 1.0, z=24)

    def _fill_find(self):
        self.find_box.blockSignals(True)
        self.find_box.clear(); self.find_box.addItem("")
        if self.rb_find_deed.isChecked():
            for marker in self._my_deeds_on_map():
                self.find_box.addItem(marker.label + " (my deed)", ("my_deeds", marker.x, marker.y))
            for i, d in enumerate(x for x in self.data.deeds if not x.hidden):
                self.find_box.addItem(d.name, ("deed", d.x, d.y))
        else:
            for s in self.data.specials:
                self.find_box.addItem(s.name, ("special", s.x, s.y))
        self.find_box.blockSignals(False)

    def _find_chosen(self, idx: int):
        d = self.find_box.itemData(idx)
        if not d:
            return
        kind, x, y = d
        if kind == "my_deeds":
            self.layer_checks[kind].setChecked(True)
        if kind == "special" and not self.layer_checks["specials"].isChecked():
            self.layer_checks["specials"].setChecked(True)
        self.select_location(x, y)
        self.zoom_to(x, y, max(self.view.zoom(), 2.0))
        self.view.setFocus()

    def _update_texts(self):
        meta = self.cache.meta()
        bits = []
        if self.data.latest_update:
            bits.append("Latest update: %s" % self.data.latest_update)
        bits.append(attribution(meta.get("source", "")))
        if self._base_source:
            bits.append("Base: %s" % self._base_source)
        bits.insert(0, "Server: %s" % self.spec.name)
        self.footer.setText("\n".join(bits))
        if self.data.empty or self._base_item is None:
            need = []
            if self.data.empty:
                need.append("the community map data (deeds, highways, towers...)")
            if self._base_item is None:
                need.append("the map image")
            hosts = " or ".join(n for n, _u in self.cache.pages()) or "the map host"
            self.empty_title.setText("%s map: nothing downloaded yet" % self.spec.name)
            self.empty_lbl.setText("The map needs %s. They are not part of %s - one download (about 10 MB) from %s "
                                   "fetches them and keeps them on this %s (%s%smap). "
                                   "Nothing from the game is read or sent."
                                   % (" and ".join(need), _paths.app_name(), hosts, "Mac" if _paths.is_mac() else "PC",
                                      _paths.data_dir_text(), "/" if _paths.uses_slash() else "\\"))
            busy = self._refreshing
            self.empty_btn.setEnabled(not busy)
            self.empty_btn.setText("Downloading..." if busy else ("Try again" if self._last_errors else "Download map data"))
            self.empty_prog.setVisible(busy)
            self.empty_err.setVisible(bool(self._last_errors) and not busy)
            self.empty_err.setText("\n".join(self._last_errors))
            self.empty_box.setVisible(True)
        else:
            self.empty_box.setVisible(False)
        n_ore = len(self.log_ore.nodes())
        pend = len(self.log_ore.pending)
        msgs = []
        if self.log_ore.advance_prompt:
            msgs.append(self.log_ore.advance_prompt)
        if pend:
            msgs.append("%d ore reading(s) waiting for a position - set \"I'm here\"." % pend)
        if self.log_ore.mined_unplaced:
            msgs.append("%d mined ore not on the map - set \"I'm here\" to count them at your tile." % self.log_ore.mined_unplaced)
        self.pending_lbl.setText("\n".join(msgs))
        if self.here:
            age = int((time.time() - self.here_ts) / 60) if self.here_ts else 0
            self.here_lbl.setText("Here: %s  %s\nset %s - ore readings: %d" % (format_xy(*self.here), grid_label(self.spec, *self.here),
                                  ("%d min ago" % age) if age else "just now", n_ore))
        if not self._refreshing and not self.tool_status.text().startswith("Rendering"):
            when = meta.get("sheet_fetched")
            self.tool_status.setText(("Map data downloaded %s" % time.strftime("%Y-%m-%d %H:%M", time.localtime(when))) if when else
                                     "Map data not downloaded yet")
        self._layout_overlays()

    # ------------------------------------------------------------------ interaction
    def select_location(self, x: float, y: float):
        tx, ty = int(math.floor(x)), int(math.floor(y))
        self.selected = (tx, ty)
        self.loc_edit.setText(format_xy(tx, ty))
        g = grid_label(self.spec, tx, ty)
        self.loc_grid.setText(("grid %s" % g) if g else "outside the map grid")
        self._sel_item.setPos(tx + 0.5, ty + 0.5); self._sel_item.setVisible(True)

    def _loc_typed(self):
        xy = parse_xy(self.loc_edit.text())
        if xy:
            self.select_location(*xy)
            self.zoom_to(xy[0], xy[1], max(self.view.zoom(), 2.0))
        self.view.setFocus()

    def set_here(self, x: int, y: int, ts: Optional[float] = None, place_pending: bool = True) -> int:
        self.here = (int(x), int(y))
        self.here_ts = ts if ts is not None else time.time()
        self._here_item.setPos(self.here[0] + 0.5, self.here[1] + 0.5); self._here_item.setVisible(True)
        n = self.log_ore.place_pending(self.here) if place_pending else 0
        if place_pending:
            self.log_ore.clear_prompt()                  # the user stepped forward and set the new tile
        self._redraw_nodes()
        self.save_view_state()
        self._update_texts()
        return n

    def here_at_selected(self):
        if self.selected:
            self.set_here(*self.selected)
        else:
            self.tool_status.setText("Click the map where you stand first, then press I.")

    def _on_click(self, x: float, y: float):
        if self._dp_pick is not None:
            if 0 <= x < self.spec.size and 0 <= y < self.spec.size:
                tile = self._dp_pick
                self.dp_cancel_pick()
                self.set_deed_alignment(tile, (int(math.floor(x)), int(math.floor(y))))
            return
        if 0 <= x < self.spec.size and 0 <= y < self.spec.size:
            self.select_location(x, y)
            self.save_view_state()

    def _on_hover(self, x: float, y: float):
        if 0 <= x < self.spec.size and 0 <= y < self.spec.size:
            g = grid_label(self.spec, x, y)
            self.coord_lbl.setText("%s%s   zoom %.2f" % (format_xy(x, y), ("  " + g) if g else "", self.view.zoom()))
        else:
            self.coord_lbl.setText("zoom %.2f" % self.view.zoom())
        self.coord_lbl.setVisible(True); self.coord_lbl.raise_()
        self.coord_lbl.adjustSize()
        W = self.width(); self.coord_lbl.move(W - 12 - 32 - 8 - self.coord_lbl.width(), 48)

    def _item_ref_at(self, x: float, y: float):
        pt = self.view.mapFromScene(QPointF(x, y))
        for it in self.view.items(pt):
            ref = it.data(0)
            if ref:
                return ref
        return None

    def _on_context(self, x: float, y: float, gpos):
        if not (0 <= x < self.spec.size and 0 <= y < self.spec.size):
            return
        tx, ty = int(x), int(y)
        self.select_location(tx, ty)
        menu = QMenu(self)
        ref = self._item_ref_at(x, y)
        if ref and ref[0] == "my_deeds" and self.personal_deeds:
            marker = self.personal_deeds.get(ref[1])
            if marker:
                menu.addAction("Edit deed marker…", lambda: self.deed_marker_dialog(marker.x, marker.y, marker))
                menu.addAction("Remove my deed marker", lambda: self._change_personal_deed("remove", marker.id))
                menu.addSeparator()
        if ref and ref[0] == "pin":
            p = self.pins.get(ref[1])
            if p:
                menu.addAction("Edit pin '%s'..." % (p.label or p.category), lambda: self.edit_pin_dialog(p.id))
                menu.addAction("Delete pin", lambda: self.delete_pin(p.id))
                menu.addSeparator()
        if ref and ref[0] == "node":
            menu.addAction("Delete this ore reading", lambda: (self.log_ore.remove(ref[1]), self.nodedb.remove(ref[1]),
                                                               self._redraw_nodes(force=True)))
            menu.addSeparator()
        menu.addAction("Add pin here... (A)", lambda: self.add_pin_dialog(tx, ty))
        mark = menu.addAction("Mark deed here…", lambda: self.deed_marker_dialog(tx, ty))
        mark.setEnabled(self.b_mark_deed.isEnabled())
        menu.addAction("I'm here (I)", lambda: self.set_here(tx, ty))
        menu.addAction("Stamp this tile (X) - next prospect / analyse goes here", lambda: self.stamp_arm((tx, ty)))
        menu.addAction("Range pole is on this tile", lambda: self.set_pole(tx, ty))
        tok = self.dp_token_tile()
        if self.dp_plan is not None and tok is not None:
            menu.addAction("My deed token is on this tile (line up my deed plan)", lambda: self.set_deed_alignment(tok, (tx, ty)))
        menu.addAction("Copy coordinates", lambda: _copy("%d, %d" % (tx, ty)))
        menu.exec(gpos)

    def handle_key(self, e) -> bool:
        if e.modifiers() & Qt.ControlModifier and e.key() == Qt.Key_Z and not e.modifiers() & (Qt.AltModifier | Qt.MetaModifier):
            self.stamp_undo(); return True
        if e.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if e.key() == Qt.Key_Escape and self._dp_pick is not None:
            self.dp_cancel_pick(); return True
        t = e.text().upper()
        if t in LAYER_KEYS:
            cb = self.layer_checks[LAYER_KEYS[t]]; cb.setChecked(not cb.isChecked()); return True
        if t in ("+", "="):
            self.view.zoom_by(1.5); return True
        if t in ("-", "_"):
            self.view.zoom_by(1 / 1.5); return True
        if t == "0" or e.key() == Qt.Key_Home:
            self.fit(); return True
        if t == "I":
            self.here_at_selected(); return True
        if t == "X":
            self.stamp_arm(); return True
        if t == "A":
            self.add_pin_dialog(*(self.selected or self._center_tile())); return True
        if t == "L":
            self.b_legend.toggle(); return True
        return False

    def keyPressEvent(self, e):
        if not self.handle_key(e):
            super().keyPressEvent(e)

    # ------------------------------------------------------------------ my deed plan (deed plan export over the map)
    def _build_deed_plan_panel(self) -> QWidget:
        f = QFrame(); v = QVBoxLayout(f); v.setContentsMargins(8, 6, 8, 6); v.setSpacing(4)
        self.dp_status = QLabel("No deed plan export found"); self.dp_status.setWordWrap(True)
        v.addWidget(self.dp_status)
        r1 = QHBoxLayout(); r1.setSpacing(4)
        self.b_dp_align = QPushButton("Line up..."); self.b_dp_align.setToolTip("Pick the deed token on your plan and say where it is on the map")
        self.b_dp_align.clicked.connect(self.deed_plan_dialog)
        self.b_dp_file = QPushButton("File..."); self.b_dp_file.setToolTip("Choose which deed plan export to show")
        self.b_dp_file.clicked.connect(self._dp_file_menu)
        r1.addWidget(self.b_dp_align); r1.addWidget(self.b_dp_file); v.addLayout(r1)
        r2 = QHBoxLayout(); r2.setSpacing(4)
        self.b_dp_goto = QPushButton("Go to deed"); self.b_dp_goto.clicked.connect(self.dp_goto)
        self.b_dp_goto.setToolTip("Zoom to the deed"); self.b_dp_goto.setProperty("baseTip", "Zoom to the deed")
        self.b_dp_yaga = QPushButton("Open in Yaga"); self.b_dp_yaga.setToolTip("Open the community map in your browser at the token")
        self.b_dp_yaga.setProperty("baseTip", self.b_dp_yaga.toolTip())
        self.b_dp_yaga.clicked.connect(self.dp_open_yaga)
        r2.addWidget(self.b_dp_goto); r2.addWidget(self.b_dp_yaga); v.addLayout(r2)
        r3 = QHBoxLayout(); r3.setSpacing(2)
        nl = QLabel("Nudge"); r3.addWidget(nl); r3.addStretch(1)
        self.dp_nudge_btns = []
        for txt, dx, dy, tip in (("W", -1, 0, "west"), ("N", 0, -1, "north"), ("S", 0, 1, "south"), ("E", 1, 0, "east")):
            b = QPushButton(txt); b.setFixedWidth(26); b.setToolTip("Move the overlay one tile %s" % tip)
            b.setProperty("baseTip", b.toolTip())
            b.clicked.connect(lambda _c=False, a=dx, c=dy: self.dp_nudge(a, c))
            r3.addWidget(b); self.dp_nudge_btns.append(b)
        v.addLayout(r3)
        return f

    def _dp_folder(self) -> str:
        f = getattr(self.ctl, "wurm_folder", None)
        try:
            return f() if callable(f) else ""
        except Exception:
            return ""

    def _dp_choose(self) -> str:
        """The export to show: the newest export of the deed chosen by hand, else of a deed already lined up, else the newest."""
        files = self.dp_files
        chosen = self.overlay.file
        if chosen and os.path.isfile(chosen):
            name, _st = dp_parse_name(chosen)
            newer = dov.newest_for(files, name) if name else None
            try:
                chosen_stamp = dp_parse_name(chosen)[1] or os.path.getmtime(chosen)
            except OSError:
                chosen_stamp = 0.0
            return newer.path if newer is not None and newer.stamp > chosen_stamp else chosen
        lined = [f for f in files if self.overlay.get(f.name) is not None]
        pick = (lined or files or [None])[0]
        return pick.path if pick is not None else ""

    def dp_rescan(self, force: bool = False):
        """Look for deed plan exports (also in sub folders) and show the right one; cheap when nothing changed."""
        self._dp_scan_at = time.time()
        try:
            self.dp_files = dov.find_exports(self._dp_folder())
        except Exception:
            self.dp_files = []
        path = self._dp_choose()
        try:
            mt = os.path.getmtime(path) if path else 0.0
        except OSError:
            mt = 0.0
        if force or (path, mt) != self._dp_seen:
            self._dp_seen = (path, mt)
            self.dp_load(path)

    def dp_load(self, path: str) -> bool:
        self.dp_error = ""
        if not path:
            self.dp_plan = None
        else:
            try:
                self.dp_plan = dp_load_file(path)
            except Exception as ex:
                self.dp_plan = None
                self.dp_error = "Could not read %s: %s" % (os.path.basename(path), ex)
        self._dp_redraw()
        return self.dp_plan is not None

    def dp_alignment(self) -> Optional["dov.Alignment"]:
        if self.dp_plan is None:
            return None
        a = self.overlay.get(self.dp_plan.name or os.path.basename(self.dp_plan.path))
        return a if a is not None and a.server == self.spec.name else None

    def dp_token_tile(self) -> Optional[Tuple[int, int]]:
        """The plan tile of the token: the one in the current placement, else the single token found in the export."""
        if self.dp_placement is not None:
            a = self.dp_placement.alignment
            return (a.plan_x, a.plan_y)
        toks = dov.token_tiles(self.dp_plan) if self.dp_plan is not None else []
        return toks[0] if len(toks) == 1 else None

    def _dp_name(self) -> str:
        return (self.dp_plan.name or os.path.basename(self.dp_plan.path)) if self.dp_plan is not None else ""

    def _dp_redraw(self):
        self._clear("deed_plan")
        plan = self.dp_plan
        al = self.dp_alignment()
        self.dp_placement = dov.place(plan, al) if plan is not None and al is not None else None
        has = self.dp_placement is not None
        # Enabled as soon as an export is loaded: a click before the plan is lined up says what to do (Line up...) instead of
        # doing nothing, because these buttons look the same whether they are enabled or not.
        for b in (self.b_dp_goto, self.b_dp_yaga, *self.dp_nudge_btns):
            b.setEnabled(plan is not None)
            b.setToolTip(b.property("baseTip") if has else
                         ("Line up the deed plan first (Line up...)" if plan is not None else "Choose a deed plan export first (File...)"))
        self.b_dp_align.setEnabled(plan is not None)
        if plan is None:
            self.dp_status.setText(self.dp_error or "No deed plan export found. Export your deed plan in the game "
                                   "(it is saved as deed.<name>.<date>.MAP in the Wurm folder), or choose one with File...")
            return
        fname = os.path.basename(plan.path)
        if not has:
            other = self.overlay.get(self._dp_name())
            why = (" (lined up on %s; switch the server to see it)" % other.server) if other is not None else ""
            self.dp_status.setText("%s\nNot lined up yet%s. Press Line up... to place it on the map." % (fname, why))
            return
        pl = self.dp_placement
        a = pl.alignment
        try:
            self._dp_draw(plan, pl)
        except Exception as ex:                        # a drawing problem must never take the Map tab down
            self.dp_status.setText("%s\nCould not draw the plan: %s" % (fname, ex))
            return
        w, n, e, s = pl.deed_tiles(plan)
        txt = "%s\nToken at %s\nDeed x %d-%d, y %d-%d" % (fname, format_xy(a.world_x, a.world_y), w, e, n, s)
        if pl.note:
            txt += "\n" + pl.note
        self.dp_status.setText(txt)

    def _dp_draw(self, plan, pl: "dov.Placement"):
        a = pl.alignment
        x0, y0, x1, y1 = plan.bounds()
        w, h = x1 - x0 + 1, y1 - y0 + 1
        img = QImage(w, h, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        cols: Dict[str, Optional[QColor]] = {}
        for (x, y), t in plan.tiles.items():
            if t.ground not in cols:
                c = dp_ground_color(t.ground)
                cols[t.ground] = QColor(c) if c else None
            c = cols[t.ground]
            if c is not None:
                img.setPixelColor(x - x0, y1 - y, c)
        left, top, _w, _h = pl.export_rect(plan)
        ground = QGraphicsPixmapItem(QPixmap.fromImage(img))
        ground.setTransformationMode(Qt.FastTransformation)
        ground.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
        ground.setOffset(0, 0); ground.setPos(left, top); ground.setOpacity(0.8)
        ground.setToolTip("Your deed plan export (%s)" % os.path.basename(plan.path))
        self._add("deed_plan", ground, z=6)
        walls = QPainterPath()
        for (x, y), t in plan.tiles.items():
            for lv in t.levels:
                for _e in lv.hwalls:
                    walls.moveTo(QPointF(*a.corner_to_scene(x, y))); walls.lineTo(QPointF(*a.corner_to_scene(x + 1, y)))
                for _e in lv.vwalls:
                    walls.moveTo(QPointF(*a.corner_to_scene(x, y))); walls.lineTo(QPointF(*a.corner_to_scene(x, y + 1)))
        if not walls.isEmpty():
            wi = QGraphicsPathItem(walls); wi.setPen(QPen(PLAN_WALL, 0.22, Qt.SolidLine, Qt.FlatCap))
            self._add("deed_plan", wi, self.DP_WALL_ZOOM, z=7)
        l, t, rw, rh = pl.deed_rect(plan)
        rect = QGraphicsRectItem(QRectF(l, t, rw, rh))
        pen = QPen(PLAN_STROKE, 2.5); pen.setCosmetic(True)
        rect.setPen(pen); rect.setBrush(PLAN_FILL)
        tip = "%s (my deed plan)\nToken %s" % (plan.display_name, format_xy(a.world_x, a.world_y))
        rect.setToolTip(tip)
        self._add("deed_plan", rect, z=8)
        icon = IconItem("my_deed", size=16, tooltip=tip)
        self._add("deed_plan", _at(icon, a.world_x + .5, a.world_y + .5), z=44)
        label = LabelItem(plan.display_name, QColor("#fff"), QColor(0, 0, 0, 150), 8.5, "above", gap=8)
        label.setToolTip(tip)
        self._add("deed_plan", _at(label, a.world_x + .5, a.world_y + .5), .3, z=45)

    def deed_plan_dialog(self):
        if self.dp_plan is None:
            return
        from .deed_align import DeedAlignDialog, PICK_ON_MAP
        al = self.dp_alignment()
        start = self.dp_token_tile()
        world = (al.world_x, al.world_y) if al is not None else None
        dlg = DeedAlignDialog(self.dp_plan, self.spec.name, self.spec.size, token=start, world=world, parent=self)
        r = self.ask(dlg) if self.ask else dlg.exec()
        if r == PICK_ON_MAP and dlg.token is not None:
            self.start_map_pick(dlg.token)
        elif r == QDialog.Accepted and dlg.token is not None and dlg.world is not None:
            self.set_deed_alignment(dlg.token, dlg.world)

    def start_map_pick(self, plan_tile: Tuple[int, int]):
        self._dp_pick = (int(plan_tile[0]), int(plan_tile[1]))
        self.view.viewport().setCursor(Qt.CrossCursor)
        self.dp_status.setText("Click your deed token's tile on the map (Esc cancels).")
        self.view.setFocus()

    def dp_cancel_pick(self):
        if self._dp_pick is None:
            return
        self._dp_pick = None
        self.view.viewport().unsetCursor()
        self._dp_redraw()

    def set_deed_alignment(self, plan_tile: Tuple[int, int], world: Tuple[int, int]) -> bool:
        if self.dp_plan is None:
            return False
        a = dov.Alignment(server=self.spec.name, world_x=int(world[0]), world_y=int(world[1]),
                          plan_x=int(plan_tile[0]), plan_y=int(plan_tile[1]))
        try:
            self.overlay.set(self._dp_name(), a)
        except OSError as ex:
            self.overlay.load()
            self.dp_status.setText("Could not save the line-up: %s" % ex)
            return False
        self.layer_checks["deed_plan"].setChecked(True)
        self._dp_redraw()
        self.select_location(a.world_x, a.world_y)
        self.dp_goto()
        return True

    def _dp_needs_line_up(self) -> bool:
        """True (and says so in the panel) when the deed plan is not lined up on this server yet."""
        if self.dp_placement is not None:
            return False
        if self.dp_plan is None:
            self.dp_status.setText("No deed plan export chosen. Choose one with File...")
        else:
            self.dp_status.setText("%s\nNot lined up yet. Press Line up... to place it on the map, then use this button."
                                   % os.path.basename(self.dp_plan.path))
        return True

    def dp_nudge(self, dx: int, dy: int):
        if self._dp_needs_line_up():
            return
        al = self.dp_alignment()
        if al is None:
            return
        pl = self.dp_placement
        base = pl.alignment if pl is not None else al
        try:
            self.overlay.set(self._dp_name(), base.moved(dx, dy))
        except OSError as ex:
            self.overlay.load()
            self.dp_status.setText("Could not save the line-up: %s" % ex)
            return
        self._dp_redraw()

    def dp_goto(self):
        if self._dp_needs_line_up():
            return
        if self.dp_placement is None or self.dp_plan is None:
            return
        l, t, w, h = self.dp_placement.deed_rect(self.dp_plan)
        vw, vh = max(200, self.view.viewport().width()), max(200, self.view.viewport().height())
        z = min(vw / max(8.0, w * 2.5), vh / max(8.0, h * 2.5))
        self.zoom_to(l + w / 2, t + h / 2, z)

    def dp_yaga_url(self) -> str:
        if self.dp_placement is None:
            return ""
        a = self.dp_placement.alignment
        return dov.map_link(self.spec.name, a.world_x, a.world_y)

    def dp_open_yaga(self):
        if self._dp_needs_line_up():
            return
        url = self.dp_yaga_url()
        if url and not open_url(url):
            self.tool_status.setText("Could not open the browser. The link is %s" % url)

    def _dp_file_menu(self):
        menu = QMenu(self)
        newest = {}
        for f in self.dp_files:
            newest.setdefault(dov.deed_key(f.name), f)
        cur = os.path.normcase(self.dp_plan.path) if self.dp_plan is not None else ""
        for f in list(newest.values())[:20]:
            act = menu.addAction(f.display, lambda p=f.path: self.dp_use_file(p))
            act.setCheckable(True); act.setChecked(os.path.normcase(f.path) == cur)
        if not newest:
            menu.addAction("No exports found in the Wurm folder").setEnabled(False)
        menu.addSeparator()
        menu.addAction("Browse...", self._dp_browse)
        menu.addAction("Always use the newest export", lambda: self.dp_use_file(""))
        if self.dp_plan is not None and self.overlay.get(self._dp_name()) is not None:
            menu.addSeparator()
            menu.addAction("Forget the line-up of this deed", self._dp_forget)
        menu.exec(self.b_dp_file.mapToGlobal(self.b_dp_file.rect().bottomLeft()))

    def _dp_browse(self):
        start = self._dp_folder() or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Open deed plan export", start,
                                              "Deed plan (deed.*.MAP *.MAP *.map);;All files (*)")
        if path:
            self.dp_use_file(path)

    def dp_use_file(self, path: str):
        try:
            self.overlay.set_file(path)
        except OSError:
            pass
        self.dp_rescan(force=True)

    def _dp_forget(self):
        try:
            self.overlay.remove(self._dp_name())
        except OSError:
            self.overlay.load()
        self._dp_redraw()

    # ------------------------------------------------------------------ pins
    def _load_personal_deeds(self):
        settings = getattr(self.ctl, "settings", None)
        character = (getattr(settings, "character", "") or "").strip()
        self.personal_deeds = None
        if character:
            key = hashlib.sha256(character.casefold().encode("utf-8")).hexdigest()
            self.personal_deeds = PinStore(os.path.join(self.cache.dir, "personal-deeds", key + ".json"))
        self.b_mark_deed.setEnabled(bool(character))
        self.b_mark_deed.setToolTip(("Save a deed marker for " + character) if character else "Choose a character in Settings to mark deeds.")
        self._redraw_personal_deeds()
        self._fill_find()

    def _my_deeds_on_map(self):
        return [p for p in self.personal_deeds.pins if p.on(self.spec.name)] if self.personal_deeds else []

    def yaga_hint(self, marker) -> str:
        """'Yaga shows it at x, y' when the community map has a deed of this name on another tile, else ''."""
        key = deed_name_key(marker.label)
        for d in getattr(self.data, "deeds", None) or []:
            if deed_name_key(d.name) == key and (int(d.x), int(d.y)) != (marker.x, marker.y):
                return "Yaga shows it at %s" % format_xy(d.x, d.y)
        return ""

    def _taken_names(self, marker=None):
        """Names of this character's other markers on the marker's server (the current map's server for a new one)."""
        if not self.personal_deeds:
            return []
        server = (marker.server if marker is not None and marker.server else self.spec.name)
        return [p.label for p in self.personal_deeds.pins if p.on(server) and (marker is None or p.id != marker.id)]

    def _redraw_personal_deeds(self):
        self._clear("my_deeds")
        for marker in self._my_deeds_on_map():
            tip = "%s (my deed)\n%s" % (marker.label, format_xy(marker.x, marker.y))
            if marker.note:
                tip += "\n" + marker.note
            hint = self.yaga_hint(marker)
            if hint:
                tip += "\n" + hint
            icon = IconItem("my_deed", size=16, tooltip=tip)
            label = LabelItem(marker.label, QColor("#fff"), QColor(0, 0, 0, 150), 8.5, "above", gap=8)
            label.setToolTip(tip)
            for item, zoom, z in ((icon, 0, 42), (label, .3, 43)):
                item.setData(0, ("my_deeds", marker.id))
                self._add("my_deeds", _at(item, marker.x + .5, marker.y + .5), zoom, z=z)

    def deed_marker_dialog(self, x, y, marker=None):
        if not self.personal_deeds:
            return
        original = marker or Pin(x, y, category="Deed", server=self.spec.name)
        dlg = DeedMarkerDialog(original, self.spec.size, self, taken=self._taken_names(marker),
                               hint=self.yaga_hint(original) if marker else "")
        if (self.ask(dlg) if self.ask else dlg.exec()) == QDialog.Accepted and dlg.name_ok(dlg.name.text()):
            updated = replace(original, x=dlg.x_tile.value(), y=dlg.y_tile.value(),
                              label=dlg.name.text().strip(), note=dlg.note.text().strip())
            self._change_personal_deed("update" if marker else "add", updated)

    def _change_personal_deed(self, action, value):
        store = self.personal_deeds
        if not store or store.newer_schema:
            self.tool_status.setText("This deed marker file needs a newer version of Wurm Companion.")
            return
        if action != "remove" and deed_name_key(value.label) in {deed_name_key(n) for n in self._taken_names(value)}:
            self.tool_status.setText("You already have a deed marker called %s on this server." % value.label)
            return
        try:
            if action == "remove":
                store.remove(value)
            elif action == "update":
                store.update(value)
            else:
                store.add(value)
        except OSError as exc:
            store.load()
            self.tool_status.setText("Could not save the deed marker: %s" % exc)
        else:
            if action != "remove":
                self.layer_checks["my_deeds"].setChecked(True)
                self.select_location(value.x, value.y)
            self.tool_status.setText("Deed marker removed." if action == "remove" else "Deed marker saved.")
        self._redraw_personal_deeds()
        self._fill_find()

    def add_pin(self, pin: Pin) -> Pin:
        pin.server = pin.server or self.spec.name
        self.pins.add(pin); self._redraw_pins(); return pin

    def delete_pin(self, pin_id: str):
        self.pins.remove(pin_id); self._redraw_pins()

    def add_pin_dialog(self, x: int, y: int):
        dlg = PinDialog(x, y, parent=self)
        if (self.ask(dlg) if self.ask else dlg.exec()) == QDialog.Accepted:
            p = dlg.result_pin()
            if p:
                self.add_pin(p)

    def edit_pin_dialog(self, pin_id: str):
        p = self.pins.get(pin_id)
        if not p:
            return
        dlg = PinDialog(p.x, p.y, pin=p, parent=self)
        if (self.ask(dlg) if self.ask else dlg.exec()) == QDialog.Accepted:
            self.pins.update(dlg.result_pin()); self._redraw_pins()

    def _pins_menu(self):
        m = QMenu(self)
        m.addAction("Export pins as JSON...", lambda: self._export_pins("json"))
        m.addAction("Export pins as CSV...", lambda: self._export_pins("csv"))
        m.addAction("Import pins (JSON / CSV)...", self._import_pins)
        m.exec(self.b_pins.mapToGlobal(self.b_pins.rect().bottomLeft()))

    def _export_pins(self, fmt: str):
        path, _ = QFileDialog.getSaveFileName(self, "Export pins", "wurmcompanion-pins.%s" % fmt, "%s (*.%s)" % (fmt.upper(), fmt))
        if path:
            (self.pins.export_csv if fmt == "csv" else self.pins.export_json)(path)
            self.tool_status.setText("Exported %d pins to %s" % (len(self.pins.pins), os.path.basename(path)))

    def _import_pins(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import pins", "", "Pins (*.json *.csv)")
        if path:
            try:
                n = self.pins.import_file(path)
            except Exception as e:
                QMessageBox.warning(self, "Import pins", "Could not import: %s" % e); return
            self._redraw_pins(); self.tool_status.setText("Imported %d pins" % n)

    # ------------------------------------------------------------------ nodes
    def add_provider(self, provider: NodeProvider):
        """Plug in another ore / node source (anything with ``nodes()``); drawn on the 'Imported nodes' layer."""
        self.providers.append(provider)
        self._redraw_nodes(force=True)

    def _nodes_menu(self):
        m = QMenu(self)
        m.addAction("Import nodes (schema-2 JSON / CSV, or x, y, type, quality)...", self._import_nodes)
        m.addAction("Export nodes as JSON (schema 2)...", lambda: self._export_nodes("json"))
        m.addAction("Export nodes as CSV (schema 2)...", lambda: self._export_nodes("csv"))
        a = m.addAction("Show superseded records (faded)"); a.setCheckable(True); a.setChecked(self.imported.show_superseded)
        a.toggled.connect(lambda on: (setattr(self.imported, "show_superseded", bool(on)), self._redraw_nodes(force=True)))
        m.addAction("Clear imported nodes", lambda: (self.imported.clear(), self._redraw_nodes(force=True)))
        m.addSeparator()
        m.addAction("Clear ore readings from my log", lambda: (self.log_ore.clear(), self._redraw_nodes(force=True)))
        m.exec(self.b_nodes.mapToGlobal(self.b_nodes.rect().bottomLeft()))

    def _import_nodes(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import nodes", "", "Nodes (*.json *.csv)")
        if path:
            try:
                n = self.imported.import_file(path)
            except Exception as e:
                QMessageBox.warning(self, "Import nodes", "Could not import: %s" % e); return
            self._redraw_nodes(force=True)
            res = self.imported.last_result
            self.tool_status.setText("Imported nodes: %s" % (res.summary() if res else n))

    def _export_nodes(self, fmt: str):
        path, _ = QFileDialog.getSaveFileName(self, "Export nodes", "wurmcompanion-nodes.%s" % fmt, "%s (*.%s)" % (fmt.upper(), fmt))
        if path:
            self.imported.export_file(path)
            self.tool_status.setText("Exported %d node records to %s" % (len(self.nodedb.records), os.path.basename(path)))

    # ------------------------------------------------------------------ tile stamp
    def _build_stamp_panel(self) -> QWidget:
        f = QFrame(); v = QVBoxLayout(f); v.setContentsMargins(8, 6, 8, 6); v.setSpacing(4)
        self.stamp_lbl = QLabel(""); self.stamp_lbl.setWordWrap(True)
        row = QHBoxLayout()
        self.b_stamp = QPushButton("Stamp tile (X)"); self.b_stamp.clicked.connect(lambda: self.stamp_arm())
        self.b_stamp_undo = QPushButton("Undo (Ctrl+Z)"); self.b_stamp_undo.clicked.connect(self.stamp_undo)
        row.addWidget(self.b_stamp); row.addWidget(self.b_stamp_undo)
        row2 = QHBoxLayout()
        self.stamp_layer = NoWheelCombo(); self.stamp_layer.addItems(["analyse: cave", "analyse: surf."])
        self.stamp_layer.currentIndexChanged.connect(lambda i: (setattr(self.stamper, "layer", "cave" if i == 0 else "surface"), self.stamper.save()))
        self.stamp_window = QSpinBox(); self.stamp_window.setRange(5, 600); self.stamp_window.setSuffix(" s"); self.stamp_window.setValue(int(self.stamper.window))
        self.stamp_window.setToolTip("How long after pressing X the next prospect / analyse lines are attached to the tile")
        self.stamp_window.valueChanged.connect(lambda n: (setattr(self.stamper, "window", float(n)), self.stamper.save()))
        row2.addWidget(self.stamp_layer, 1); row2.addWidget(self.stamp_window)
        self.stamp_queue = QListWidget(); self.stamp_queue.setMaximumHeight(90); self.stamp_queue.setSelectionMode(QListWidget.ExtendedSelection)
        self.stamp_queue.setToolTip("Prospect / analyse lines that arrived while no tile was armed")
        row3 = QHBoxLayout()
        self.b_assign = QPushButton("Assign to tile"); self.b_assign.clicked.connect(self.stamp_assign)
        self.b_discard = QPushButton("Discard"); self.b_discard.clicked.connect(self.stamp_discard)
        row3.addWidget(self.b_assign); row3.addWidget(self.b_discard)
        self.pole_lbl = QLabel(""); self.pole_lbl.setWordWrap(True)
        self.b_pole = QPushButton("Pole = selected tile"); self.b_pole.setToolTip("The range pole stands on the selected tile: later range readings place \"I'm here\" relative to it"); self.b_pole.clicked.connect(lambda: self.set_pole())
        self.pole_cb = QCheckBox("I'm here from pole"); self.pole_cb.setToolTip("Set \"I'm here\" from the range pole readings in your log (needs the pole tile set)"); self.pole_cb.toggled.connect(self._pole_auto_toggled)
        for w in (self.stamp_lbl,):
            v.addWidget(w)
        v.addLayout(row); v.addLayout(row2); v.addWidget(self.stamp_queue); v.addLayout(row3)
        v.addWidget(self.pole_lbl); v.addWidget(self.b_pole); v.addWidget(self.pole_cb)
        QTimer.singleShot(0, self._refresh_stamp_ui)
        return f

    def _refresh_stamp_ui(self):
        if not hasattr(self, "stamp_lbl"):
            return
        st = self.stamper
        if st.is_armed():
            self.stamp_lbl.setText("ARMED on %s - %d s left. Now prospect / analyse in the game." % (format_xy(*st.armed), int(st.remaining() + 0.99)))
            self.stamp_lbl.setStyleSheet("color:#0a6b2f; font-weight:600;")
        else:
            self.stamp_lbl.setText("Not armed. Click the tile you face (or press I), then press X, then prospect / analyse.")
            self.stamp_lbl.setStyleSheet("")
        self.b_stamp_undo.setEnabled(bool(st.undo_stack))
        cur = [self.stamp_queue.item(i).data(Qt.UserRole) for i in range(self.stamp_queue.count())]
        ids = [r.id for r in st.queue]
        if cur != ids:
            self.stamp_queue.clear()
            for r in st.queue:
                it = QListWidgetItem(r.label()); it.setData(Qt.UserRole, r.id); self.stamp_queue.addItem(it)
        self.b_assign.setEnabled(bool(st.queue)); self.b_discard.setEnabled(bool(st.queue))
        self.pole_lbl.setText(("Range pole: %s" % format_xy(*self.pole)) if self.pole else "Range pole tile not set (optional)")
        if self.pole_cb.isChecked() != self.pole_auto:
            self.pole_cb.blockSignals(True); self.pole_cb.setChecked(self.pole_auto); self.pole_cb.blockSignals(False)

    def stamp_arm(self, tile: Optional[Tuple[int, int]] = None) -> bool:
        tile = tile or self.selected or self.here
        if not tile:
            self.tool_status.setText("Click the tile you are facing first (or set I'm here), then press X.")
            return False
        self.select_location(*tile)
        self.stamper.arm(tile)
        self.tool_status.setText("Stamp armed on %s for %d s" % (format_xy(*tile), self.stamper.window))
        self._refresh_stamp_ui()
        return True

    def stamp_undo(self) -> int:
        n = self.stamper.undo()
        self.tool_status.setText("Undid the last stamp (%d record(s) removed, readings back in the queue)" % n if n else "Nothing to undo")
        self._redraw_nodes(force=True); self._refresh_stamp_ui()
        return n

    def stamp_assign(self) -> int:
        if not self.selected:
            self.tool_status.setText("Click the tile on the map first, then assign."); return 0
        ids = [it.data(Qt.UserRole) for it in self.stamp_queue.selectedItems()] or [r.id for r in self.stamper.queue[-1:]]
        n = self.stamper.assign(ids, self.selected)
        self.tool_status.setText("Assigned %d reading(s) to %s" % (n, format_xy(*self.selected)))
        self._redraw_nodes(force=True); self._refresh_stamp_ui()
        return n

    def stamp_discard(self):
        ids = [it.data(Qt.UserRole) for it in self.stamp_queue.selectedItems()]
        self.stamper.discard(ids)
        self._refresh_stamp_ui()

    # ---- range pole ("optional automatic I'm here"; the line is V in his logs, 2 samples)
    def set_pole(self, x: Optional[int] = None, y: Optional[int] = None):
        if x is None:
            if not self.selected:
                self.tool_status.setText("Click the tile the range pole stands on first."); return
            x, y = self.selected
        self.pole = (int(x), int(y))
        self.save_view_state(); self._refresh_stamp_ui()

    def _pole_auto_toggled(self, on: bool):
        self.pole_auto = bool(on)
        self.save_view_state()

    def _range_pole(self, ev: Event) -> Optional[Tuple[int, int]]:
        off = range_pole_offset(ev.data.get("where", ""))
        if not self.pole_auto or off is None:
            return None
        if self.pole is None:
            self.tool_status.setText("Range pole reading ignored: set the pole's tile first."); return None
        pos = (self.pole[0] - off[0], self.pole[1] - off[1])
        self.set_here(*pos)
        self.tool_status.setText("I'm here set from the range pole: %s" % format_xy(*pos))
        return pos

    # ------------------------------------------------------------------ log events (from the Controller's tailer thread)
    def enqueue_event(self, ev: Event):
        self._events.put(ev)

    def feed_event(self, ev: Event) -> int:
        got = self.log_ore.feed(ev)
        try:
            got += self.stamper.feed(ev)
        except Exception:
            pass
        if ev.kind == Kind.RANGE_POLE:
            self._range_pole(ev)
        return got

    def poll(self):
        if self.isVisible() and time.time() - self._dp_scan_at > self.DP_RESCAN_S:
            self.dp_rescan()
        got = 0
        while True:
            try:
                ev = self._events.get_nowait()
            except queue.Empty:
                break
            try:
                got += self.feed_event(ev)
            except Exception:
                pass
        if got or self.log_ore.stamp > self._node_stamp or self.imported.stamp > self._node_stamp:
            self._redraw_nodes()
        if self.stamper.stamp != self._stamp_seen:
            self._stamp_seen = self.stamper.stamp
            self._refresh_stamp_ui()
        elif self.stamper.armed is not None:
            self._refresh_stamp_ui()

    # ------------------------------------------------------------------ refresh (network - user action only)

    def _sync_deeds(self):
        """Snapshot the current sheet into deed history and seed log events once (names with a known tile only)."""
        from ..worldmap.deeds import parse_log_dir
        import time as _time
        meta = self.cache.meta() or {}
        fetched = float(meta.get("sheet_fetched") or 0) or _time.time()
        source = str(meta.get("source") or "")
        if not getattr(self.data, "empty", True):
            self.deed_tracker.apply_sheet(self.data.deeds, fetched, source)
        if not self.deed_tracker.logs_seeded:
            log_dir = getattr(self.ctl, "log_dir", "") if self.ctl is not None else ""
            if log_dir:
                self.deed_tracker.apply_events(parse_log_dir(log_dir))
            self.deed_tracker.logs_seeded = True
            self.deed_tracker.save()

    def _disbanded_days(self) -> int:
        box = getattr(self, "disbanded_age", None)
        if box is None:
            return 0
        try:
            return int(box.currentData() or 0)
        except (TypeError, ValueError):
            return 0

    def _redraw_disbanded(self):
        if "disbanded" not in self.items:
            self.items["disbanded"] = []
        self._clear("disbanded")
        lst = getattr(self, "disbanded_list", None)
        if lst is not None:
            lst.clear()
        from ..worldmap.coords import format_xy
        import time as _time
        rows = self.deed_tracker.visible(days=self._disbanded_days())
        for d in rows:
            when = _time.strftime("%Y-%m-%d", _time.localtime(d.disappeared_at)) if d.disappeared_at else "?"
            tip = "%s\nLast seen %s\nFirst missing / disbanded %s\nSource: %s%s" % (
                d.name, format_xy(d.x, d.y), when, d.source,
                ((" by " + d.by) if d.by else "") + (("\n" + d.note) if d.note else ""))
            self._add("disbanded", _at(IconItem("disbanded", size=11, tooltip=tip), d.x, d.y), z=12)
            lab = LabelItem(d.name, QColor("#e8c4a8"), QColor(20, 10, 8, 160), 8, "below", gap=8)
            self._add("disbanded", _at(lab, d.x, d.y), self.LOD["deed_label"], z=21)
            if lst is not None:
                item = QListWidgetItem("%s  (%s)" % (d.name, when))
                item.setToolTip(tip)
                item.setData(Qt.UserRole, (d.x, d.y, d.name))
                lst.addItem(item)

    def _disbanded_clicked(self, item):
        data = item.data(Qt.UserRole) if item is not None else None
        if not data:
            return
        x, y, _name = data
        self.select_location(int(x), int(y))
        self.zoom_to(int(x), int(y), max(self.view.zoom(), 1.2))

    def _wurmmaps_toggled(self, on: bool):
        s = getattr(self.ctl, "settings", None) if self.ctl is not None else None
        if s is not None:
            s.map_wurmmaps_disbanded = bool(on)
            try:
                self.ctl.save()
            except Exception:
                pass
        if on:
            self._fetch_wurmmaps()
        else:
            self._redraw_disbanded()

    def _fetch_wurmmaps(self):
        """Optional supplement.  Runs in a thread; never talks to the game client."""
        import json, urllib.request
        from ..worldmap.deeds import WURMMAPS_MARKERS
        url = WURMMAPS_MARKERS.format(map=self.spec.slug if hasattr(self.spec, "slug") else self.spec.name.lower())
        def work():
            try:
                req = urllib.request.Request(url, headers={"User-Agent": _paths.user_agent("map refresh (user-initiated)"), "Accept": "application/json"})
                with net.urlopen(req, timeout=15) as r:
                    raw = r.read()
                data = json.loads(raw.decode("utf-8", "replace"))
                markers = data if isinstance(data, list) else (data.get("markers") or data.get("data") or [])
                self._bridge.done.emit(("wurmmaps", markers if isinstance(markers, list) else []))
            except Exception as e:
                self._bridge.done.emit(("wurmmaps_err", net.cert_error_text(e) if net.is_cert_error(e) else str(e)))
        threading.Thread(target=work, name="WurmMapsDisbanded", daemon=True).start()

    def refresh_clicked(self):

        if self._refreshing:
            return
        self._refreshing = True
        self._last_errors = []
        self.b_refresh.setEnabled(False); self.b_refresh_top.setEnabled(False)
        hosts = " then ".join(n for n, _u in self.cache.pages()) or "?"
        self.tool_status.setText("Downloading %s map data and images from %s..." % (self.spec.name, hosts))
        self._update_texts()
        self._set_progress("Contacting %s..." % hosts)

        def work():
            try:
                res = self.cache.refresh(log=lambda m: self._bridge.done.emit(("progress", m)))
            except Exception as e:
                res = {"sheet": False, "images": False, "heightmap": False, "errors": [explain_error(e)]}
            self._bridge.done.emit(("refresh", res))
        threading.Thread(target=work, name="MapRefresh", daemon=True).start()

    def _set_progress(self, text: str):
        self.tool_status.setText(text)
        if self._refreshing and self.empty_box.isVisible():
            self.empty_lbl.setText(text)

    def _on_bg_done(self, msg):
        if msg[0] == "progress":
            if self._refreshing:
                self._set_progress(str(msg[1]))
        elif msg[0] == "refresh":
            res = msg[1]
            self._refreshing = False
            self.b_refresh.setEnabled(True); self.b_refresh_top.setEnabled(True)
            errs = list(res.get("errors") or [])
            self._last_errors = []
            if not (res.get("sheet") or res.get("images") or res.get("heightmap")):
                first = (errs[0] if errs else "no answer").split(": ", 1)[-1]
                self._last_errors = ["Could not download the map: %s" % first[:160],
                                     "Check your internet connection / firewall, then press Try again."]
                self.tool_status.setToolTip("; ".join(errs))
            self.reload_data()
            if res.get("sheet") and self.wurmmaps_cb.isChecked():
                self._fetch_wurmmaps()
            if (res.get("images") or res.get("heightmap")) and self.map_type != "custom":
                self.load_base(self.map_type)
            ok = ("Map data from %s" % res["source"]) if res.get("source") else ""
            self.tool_status.setText("; ".join([x for x in [ok] if x] + (["problems: " + "; ".join(errs)] if errs else [])) or "Map data refreshed")
            self._update_texts()
        elif msg[0] == "wurmmaps":
            try:
                self.deed_tracker.apply_wurmmaps(msg[1] or [])
            except Exception:
                pass
            self._redraw_disbanded()
            self.tool_status.setText((self.tool_status.text() + "  ·  " if self.tool_status.text() else "") + "WurmMaps disbanded flags merged")
        elif msg[0] == "wurmmaps_err":
            self.tool_status.setText("WurmMaps flags unavailable: %s" % (str(msg[1])[:120]))
        elif msg[0] == "base":
            _k, kind, path, err = msg
            if kind == self.map_type:
                self._set_base(path, "heightmap from wurmmaps.xyz, rendered locally" if path else "")
            self.tool_status.setText(("Could not render the base map: %s" % err) if err else "")
            self._update_texts()

    def showEvent(self, e):
        super().showEvent(e)
        self.dp_rescan()
        if self.AUTO_DOWNLOAD and not self._auto_tried and not self._refreshing and (self.data.empty or (
                self._base_item is None and not os.path.exists(self.cache.path("custom")) and self.map_type != "custom")):
            self._auto_tried = True                      # once per session; a failure shows the error + a 'Try again' button
            QTimer.singleShot(0, self.refresh_clicked)

    def hideEvent(self, e):
        self.save_view_state()
        super().hideEvent(e)


def _line(x1, y1, x2, y2) -> QPainterPath:
    p = QPainterPath(QPointF(x1, y1)); p.lineTo(QPointF(x2, y2)); return p


def _at(item: QGraphicsItem, x: float, y: float) -> QGraphicsItem:
    item.setPos(x, y); return item


def _copy(text: str):
    from PySide6.QtWidgets import QApplication
    QApplication.clipboard().setText(text)


def explain_error(e: Exception) -> str:
    import socket, ssl, urllib.error
    if isinstance(e, urllib.error.HTTPError):
        return "the server answered HTTP %s" % e.code
    if isinstance(e, (urllib.error.URLError, socket.gaierror, ConnectionError)):
        r = getattr(e, "reason", e)
        if isinstance(r, ssl.SSLError):
            return net.cert_error_text(e)
        return "could not connect (%s)" % r
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "timed out"
    return str(e) or e.__class__.__name__
