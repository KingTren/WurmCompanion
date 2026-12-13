"""Cave Map tab (2.3.0): map tunnels and mines tile by tile, on the same grid as the surface.

Two views: the Mine view (zoomed in, the marked tiles on a clean grid, the surface hidden or faint) for mapping as you dig,
and the Overview (zoomed out, the server's surface map with the mine's footprint drawn on it; click a footprint to jump
back into the Mine view there).  Positions are entered by hand only (click the map or type a tile).  The user's own log
only suggests which ore was just mined.  Nothing here touches the game, the screen or the game's memory.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import threading
from collections import OrderedDict
from typing import Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
                               QGraphicsItem, QGraphicsPathItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QSlider, QToolButton, QVBoxLayout, QWidget)

from ..worldmap import cavemap as cm
from ..worldmap.coords import SERVERS, grid_label

CHUNK = 64                 # tiles per side of one cached tile-layer image
SURF_CHUNK = 512           # image pixels per side of one cached surface piece
OVERVIEW_PX = 2048
MIN_ZOOM, MAX_ZOOM = 0.05, 64.0        # 64 view pixels per tile: single tiles are easy to pick on the Overview
MINE_BG = QColor("#1b1d22")
OVER_BG = QColor("#3a4373")
FOOT = QColor(240, 168, 75)


# ====================================================================== surface image preparation (no Qt)
def prepare_surface(src: str, out_dir: str, chunk: int = SURF_CHUNK, overview: int = OVERVIEW_PX) -> dict:
    """Split a (possibly 8192 x 8192) map image into chunk x chunk PNG pieces plus a small overview, once, so the view only
    ever holds the pieces on screen.  Returns {"w", "h", "chunk", "ov"}; reuses an up-to-date earlier split."""
    import cv2
    meta_p = os.path.join(out_dir, "meta.json")
    try:
        with open(meta_p, "r", encoding="utf-8") as f:
            meta = json.load(f)
        if meta.get("src_mtime") == os.path.getmtime(src) and meta.get("chunk") == chunk:
            return meta
    except (OSError, ValueError):
        pass
    a = cv2.imread(src, cv2.IMREAD_COLOR)
    if a is None:
        raise ValueError("cannot read the image")
    os.makedirs(out_dir, exist_ok=True)
    h, w = a.shape[:2]
    params = [cv2.IMWRITE_PNG_COMPRESSION, 1]
    for cy in range(0, (h + chunk - 1) // chunk):
        for cx in range(0, (w + chunk - 1) // chunk):
            piece = a[cy * chunk:(cy + 1) * chunk, cx * chunk:(cx + 1) * chunk]
            cv2.imwrite(os.path.join(out_dir, "%d_%d.png" % (cx, cy)), piece, params)
    f = min(1.0, overview / float(max(w, h)))
    ov = cv2.resize(a, (max(1, int(w * f)), max(1, int(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else a
    cv2.imwrite(os.path.join(out_dir, "overview.png"), ov, params)
    meta = {"w": w, "h": h, "chunk": chunk, "ov": [int(ov.shape[1]), int(ov.shape[0])], "src_mtime": os.path.getmtime(src)}
    with open(meta_p, "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    return meta


# ====================================================================== graphics items
class SurfaceLayer(QGraphicsItem):
    """The server's surface map under the cave grid: an overview when zoomed out, full-resolution pieces when zoomed in."""

    def __init__(self, size: int):
        super().__init__()
        self.size = size
        self.dir = ""
        self.meta: dict = {}
        self.cal = cm.Calibration()
        self.overview: Optional[QPixmap] = None
        self.cache: "OrderedDict[Tuple[int, int], QPixmap]" = OrderedDict()
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption, True)
        self.setZValue(-10)

    def set_source(self, folder: str, meta: dict, cal: cm.Calibration):
        self.prepareGeometryChange()
        self.dir, self.meta, self.cal = folder, dict(meta or {}), cal
        self.cache.clear()
        self.overview = QPixmap(os.path.join(folder, "overview.png")) if folder else None
        if self.overview is not None and self.overview.isNull():
            self.overview = None
        self.update()

    def clear(self):
        self.set_source("", {}, cm.Calibration())

    @property
    def loaded(self) -> bool:
        return self.overview is not None

    def _rect(self) -> QRectF:
        if not self.meta:
            return QRectF()
        x0, y0 = self.cal.to_tile(0, 0)
        x1, y1 = self.cal.to_tile(self.meta["w"], self.meta["h"])
        return QRectF(x0, y0, x1 - x0, y1 - y0)

    def boundingRect(self) -> QRectF:
        return self._rect()

    def _piece(self, cx: int, cy: int) -> Optional[QPixmap]:
        k = (cx, cy)
        pm = self.cache.get(k)
        if pm is None:
            pm = QPixmap(os.path.join(self.dir, "%d_%d.png" % k))
            if pm.isNull():
                return None
            self.cache[k] = pm
            while len(self.cache) > 48:
                self.cache.popitem(last=False)
        else:
            self.cache.move_to_end(k)
        return pm

    def paint(self, p: QPainter, opt, widget=None):
        if not self.loaded:
            return
        zoom = p.worldTransform().m11() or 1.0
        p.setRenderHint(QPainter.SmoothPixmapTransform, zoom * self.cal.sx < 1.5)
        ov_w = self.meta["ov"][0]
        if zoom * self.cal.sx * self.meta["w"] <= ov_w * 1.25:
            p.drawPixmap(self._rect(), self.overview, QRectF(self.overview.rect()))
            return
        ex = opt.exposedRect if opt is not None else self._rect()
        px0, py0 = self.cal.to_pixel(ex.left(), ex.top())
        px1, py1 = self.cal.to_pixel(ex.right(), ex.bottom())
        c = self.meta["chunk"]
        nx, ny = (self.meta["w"] + c - 1) // c, (self.meta["h"] + c - 1) // c
        for cy in range(max(0, int(py0 // c)), min(ny, int(py1 // c) + 1)):
            for cx in range(max(0, int(px0 // c)), min(nx, int(px1 // c) + 1)):
                pm = self._piece(cx, cy)
                if pm is None:
                    continue
                tx, ty = self.cal.to_tile(cx * c, cy * c)
                p.drawPixmap(QRectF(tx, ty, pm.width() * self.cal.sx, pm.height() * self.cal.sy), pm, QRectF(pm.rect()))


class TileLayer(QGraphicsItem):
    """Every marked tile, drawn from cached 64 x 64 images (1 pixel = 1 tile) so thousands of tiles stay smooth, plus the
    tile grid and note markers when zoomed in."""

    def __init__(self, project: cm.CaveProject):
        super().__init__()
        self.project = project
        self.images: Dict[Tuple[int, int], QImage] = {}
        self.dirty: Set[Tuple[int, int]] = set()
        self.grid = True
        self.dark = True
        self.overview = False
        self.colors = {k: QColor(v).rgba() for k, v in cm.TYPE_COLOR.items()}
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption, True)
        self.reset(project)

    def reset(self, project: cm.CaveProject):
        self.prepareGeometryChange()
        self.project = project
        self.images.clear()
        self.dirty = {(x // CHUNK, y // CHUNK) for (x, y) in project.tiles}
        self.update()

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.project.size, self.project.size)

    def touch(self, cells):
        ch = {(x // CHUNK, y // CHUNK) for x, y in cells}
        self.dirty |= ch
        for cx, cy in ch:
            self.update(QRectF(cx * CHUNK, cy * CHUNK, CHUNK, CHUNK))

    def _rebuild(self):
        tiles = self.project.tiles
        for cx, cy in self.dirty:
            img = QImage(CHUNK, CHUNK, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            n = 0
            x0, y0 = cx * CHUNK, cy * CHUNK
            for dy in range(CHUNK):
                for dx in range(CHUNK):
                    t = tiles.get((x0 + dx, y0 + dy))
                    if t is not None:
                        img.setPixel(dx, dy, self.colors.get(t, 0xFFFF00FF)); n += 1
            if n:
                self.images[(cx, cy)] = img
            else:
                self.images.pop((cx, cy), None)
        self.dirty.clear()

    def paint(self, p: QPainter, opt, widget=None):
        if self.dirty:
            self._rebuild()
        ex = opt.exposedRect if opt is not None else self.boundingRect()
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        for (cx, cy), img in self.images.items():
            r = QRectF(cx * CHUNK, cy * CHUNK, CHUNK, CHUNK)
            if r.intersects(ex):
                p.drawImage(r, img)
        zoom = p.worldTransform().m11() or 1.0
        size = self.project.size
        x0, y0 = max(0, int(ex.left())), max(0, int(ex.top()))
        x1, y1 = min(size, int(ex.right()) + 1), min(size, int(ex.bottom()) + 1)
        if self.grid and zoom >= 2 and (x1 - x0) * (y1 - y0) < 4_000_000:
            fine = zoom >= 7
            if self.overview:                                   # faint lines over the surface map
                base, major = QColor(255, 255, 255, 60), QColor(255, 255, 255, 110)
            else:
                base = QColor(255, 255, 255, 34) if self.dark else QColor(0, 0, 0, 40)
                major = QColor(255, 255, 255, 80) if self.dark else QColor(0, 0, 0, 90)
            for step, col in (((1, base),) if fine else ()) + ((10, major),):
                pen = QPen(col, 1); pen.setCosmetic(True); p.setPen(pen)
                for x in range(x0 - x0 % step, x1 + 1, step):
                    p.drawLine(QPointF(x, y0), QPointF(x, y1))
                for y in range(y0 - y0 % step, y1 + 1, step):
                    p.drawLine(QPointF(x0, y), QPointF(x1, y))
        if self.project.notes and zoom >= 1.5:
            p.setPen(Qt.NoPen); p.setBrush(QColor("#ffd84a"))
            for (x, y) in self.project.notes:
                if x0 - 1 <= x <= x1 and y0 - 1 <= y <= y1:
                    path = QPainterPath(QPointF(x + 0.55, y)); path.lineTo(x + 1, y); path.lineTo(x + 1, y + 0.45)
                    path.closeSubpath()
                    p.drawPath(path)


class CursorItem(QGraphicsItem):
    """'You are here': the tile outline plus a ring that keeps its size on screen."""

    def __init__(self):
        super().__init__()
        self.zoom = 1.0
        self.setZValue(60)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)

    def set_zoom(self, z: float):
        self.prepareGeometryChange(); self.zoom = z

    def boundingRect(self) -> QRectF:
        r = max(16.0, self.zoom * 0.75) + 4
        return QRectF(-r, -r, 2 * r, 2 * r)

    def paint(self, p: QPainter, opt, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        s = self.zoom
        if s >= 4:
            p.setPen(QPen(QColor(0, 0, 0, 200), 4)); p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(-s / 2, -s / 2, s, s))
            p.setPen(QPen(QColor("#ff4d3d"), 2)); p.drawRect(QRectF(-s / 2, -s / 2, s, s))
        r = max(10.0, s * 0.7)
        p.setPen(QPen(QColor(255, 255, 255, 230), 3)); p.drawEllipse(QPointF(0, 0), r, r)
        p.setPen(QPen(QColor("#ff4d3d"), 2)); p.drawEllipse(QPointF(0, 0), r, r)
        if s < 4:
            p.setBrush(QColor("#ff4d3d")); p.setPen(Qt.NoPen); p.drawEllipse(QPointF(0, 0), 3, 3)


class StartMarker(QGraphicsItem):
    """The mine's start / entrance: a green diamond with a flag, the same size on screen at any zoom, with its tile."""

    def __init__(self):
        super().__init__()
        self.label = ""
        self.setZValue(55)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)

    def boundingRect(self) -> QRectF:
        return QRectF(-16, -34, 150, 52)

    def paint(self, p: QPainter, opt, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        d = QPainterPath(QPointF(0, -11)); d.lineTo(11, 0); d.lineTo(0, 11); d.lineTo(-11, 0); d.closeSubpath()
        p.setPen(QPen(QColor(0, 0, 0, 220), 4)); p.setBrush(Qt.NoBrush); p.drawPath(d)
        p.setPen(QPen(QColor("#ffffff"), 2)); p.setBrush(QColor("#2ecc71")); p.drawPath(d)
        p.setPen(QPen(QColor("#ffffff"), 2)); p.drawLine(QPointF(0, -11), QPointF(0, -30))
        flag = QPainterPath(QPointF(0, -30)); flag.lineTo(14, -25); flag.lineTo(0, -20); flag.closeSubpath()
        p.setBrush(QColor("#2ecc71")); p.setPen(QPen(QColor(0, 0, 0, 200), 1)); p.drawPath(flag)
        if self.label:
            f = QFont(); f.setPointSizeF(8.5); f.setBold(True); p.setFont(f)
            r = QRectF(16, -10, 130, 20)
            p.setPen(Qt.NoPen); p.setBrush(QColor(0, 0, 0, 170)); p.drawRoundedRect(r, 3, 3)
            p.setPen(QColor("#ffffff")); p.drawText(r, Qt.AlignCenter, self.label)


class HoverTile(QGraphicsItem):
    """Highlights the tile under the cursor while picking the mine start."""

    def __init__(self):
        super().__init__()
        self.zoom = 1.0
        self.setZValue(54)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.setVisible(False)

    x0 = 0          # top-left tile of the highlighted square
    y0 = 0
    n = 1           # side of the square in tiles

    def set_zoom(self, z: float):
        self.zoom = z

    def set_area(self, x0: int, y0: int, n: int):
        self.prepareGeometryChange()
        self.x0, self.y0, self.n = x0, y0, n
        self.setPos(x0 + n / 2.0, y0 + n / 2.0)
        self.update()

    def boundingRect(self) -> QRectF:
        r = max(6.0, self.zoom) * self.n / 2 + 3
        return QRectF(-r, -r, 2 * r, 2 * r)

    def paint(self, p: QPainter, opt, widget=None):
        s = max(6.0, self.zoom) * self.n
        p.setBrush(QColor(46, 204, 113, 70))
        p.setPen(QPen(QColor(0, 0, 0, 200), 4)); p.drawRect(QRectF(-s / 2, -s / 2, s, s))
        p.setPen(QPen(QColor("#2ecc71"), 2)); p.drawRect(QRectF(-s / 2, -s / 2, s, s))


class CaveView(QGraphicsView):
    clicked = Signal(float, float)
    stroke = Signal(str, float, float)      # begin / move / end
    hovered = Signal(float, float)
    zoomed = Signal(float)

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.key_handler = None
        self.painting = False               # left drag paints instead of panning
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setBackgroundBrush(MINE_BG)
        self.setFrameShape(QFrame.NoFrame)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setViewportUpdateMode(QGraphicsView.MinimalViewportUpdate)
        self.setOptimizationFlag(QGraphicsView.DontAdjustForAntialiasing, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._press = None
        self._pan = None
        self._stroking = False

    def zoom(self) -> float:
        return self.transform().m11()

    def set_zoom(self, z: float, anchor: Optional[QPointF] = None):
        z = max(MIN_ZOOM, min(MAX_ZOOM, z))
        cur = self.zoom() or 1.0
        if anchor is None:
            self.scale(z / cur, z / cur)
        else:
            old = self.transformationAnchor()
            self.setTransformationAnchor(QGraphicsView.NoAnchor)
            before = self.mapFromScene(anchor)
            self.scale(z / cur, z / cur)
            d = self.mapFromScene(anchor) - before
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + d.y())
            self.setTransformationAnchor(old)
        self.zoomed.emit(self.zoom())

    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.set_zoom(self.zoom() * (1.25 ** steps), self.mapToScene(e.position().toPoint()))
        e.accept()

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self._pan = e.position(); e.accept(); return
        if e.button() == Qt.LeftButton and self.painting:
            sp = self.mapToScene(e.position().toPoint())
            self._stroking = True
            self.stroke.emit("begin", sp.x(), sp.y()); e.accept(); return
        if e.button() == Qt.LeftButton:
            self._press = e.position()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        sp = self.mapToScene(e.position().toPoint())
        if self._pan is not None:
            d = e.position() - self._pan; self._pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        if self._stroking:
            self.stroke.emit("move", sp.x(), sp.y())
        else:
            super().mouseMoveEvent(e)
        self.hovered.emit(sp.x(), sp.y())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self._pan = None; return
        if self._stroking and e.button() == Qt.LeftButton:
            self._stroking = False
            sp = self.mapToScene(e.position().toPoint())
            self.stroke.emit("end", sp.x(), sp.y()); return
        super().mouseReleaseEvent(e)
        if e.button() == Qt.LeftButton and self._press is not None:
            if (e.position() - self._press).manhattanLength() < 5:
                sp = self.mapToScene(e.position().toPoint())
                self.clicked.emit(sp.x(), sp.y())
            self._press = None

    def keyPressEvent(self, e):
        if self.key_handler and self.key_handler(e):
            e.accept(); return
        super().keyPressEvent(e)


class _Bridge(QObject):
    done = Signal(object)


# ====================================================================== calibration dialog
class CalibrateDialog(QDialog):
    """Two clicks on the user's own map image + the tile of each point -> a Calibration."""

    def __init__(self, image_path: str, size: int, cal: Optional[cm.Calibration] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Line up your map image")
        self.size_ = size
        self.result_cal: Optional[cm.Calibration] = None
        img = QImage(image_path)
        self.img_w, self.img_h = img.width(), img.height()
        f = min(1.0, 4096.0 / max(1, self.img_w, self.img_h))
        self.f = f
        if f < 1:
            img = img.scaled(int(self.img_w * f), int(self.img_h * f), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.scene = QGraphicsScene(self)
        self.scene.addPixmap(QPixmap.fromImage(img))
        self.view = CaveView(self.scene, self)
        self.view.setBackgroundBrush(QColor("#222"))
        self.view.clicked.connect(self._clicked)
        self.points: List[Optional[Tuple[float, float]]] = [None, None]
        self.marks = [self.scene.addEllipse(-6, -6, 12, 12, QPen(QColor(c), 3)) for c in ("#ff4d3d", "#3dc1ff")]
        for m in self.marks:
            m.setFlag(QGraphicsItem.ItemIgnoresTransformations, True); m.setVisible(False); m.setZValue(5)
        self.which = 0
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Click a spot on your image whose tile you know (for example a deed token or a corner you have "
                           "stood on), type its tile, then do the same for a second spot far away from the first. The image "
                           "must have north up."))
        v.addWidget(self.view, 1)
        g = QGridLayout(); v.addLayout(g)
        self.btns, self.edits, self.pix_lbls = [], [], []
        for i, (name, col) in enumerate((("Point A", "#ff4d3d"), ("Point B", "#3dc1ff"))):
            b = QPushButton("Pick %s" % name); b.setCheckable(True); b.clicked.connect(lambda _=False, k=i: self._pick(k))
            e = QLineEdit(); e.setPlaceholderText("tile x, y")
            lbl = QLabel("not picked"); lbl.setStyleSheet("color:%s" % col)
            g.addWidget(b, i, 0); g.addWidget(lbl, i, 1); g.addWidget(QLabel("is tile"), i, 2); g.addWidget(e, i, 3)
            self.btns.append(b); self.edits.append(e); self.pix_lbls.append(lbl)
        self.btns[0].setChecked(True)
        self.err = QLabel(""); self.err.setStyleSheet("color:#e25555"); self.err.setWordWrap(True); v.addWidget(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        whole = bb.addButton("It covers the whole server", QDialogButtonBox.ActionRole)
        whole.clicked.connect(self._whole)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.resize(900, 720)
        QTimer.singleShot(0, lambda: self.view.fitInView(self.scene.itemsBoundingRect(), Qt.KeepAspectRatio))

    def _pick(self, k: int):
        self.which = k
        for i, b in enumerate(self.btns):
            b.setChecked(i == k)

    def _clicked(self, x: float, y: float):
        k = self.which
        px, py = x / self.f, y / self.f
        if not (0 <= px <= self.img_w and 0 <= py <= self.img_h):
            return
        self.set_point(k, px, py)
        self._pick(1 - k)

    def set_point(self, k: int, px: float, py: float):
        self.points[k] = (px, py)
        self.marks[k].setPos(px * self.f, py * self.f); self.marks[k].setVisible(True)
        self.pix_lbls[k].setText("image pixel %d, %d" % (px, py))

    def _whole(self):
        self.result_cal = cm.Calibration.whole_server(self.img_w, self.img_h, self.size_)
        self.accept()

    def compute(self) -> cm.Calibration:
        if None in self.points:
            raise ValueError("Pick both points on the image first.")
        tiles = [cm.parse_tile(e.text(), self.size_) for e in self.edits]
        if None in tiles:
            raise ValueError("Type the tile of each point as x, y (inside the server, 0 to %d)." % (self.size_ - 1))
        return cm.calibrate(self.points[0], tiles[0], self.points[1], tiles[1])

    def _ok(self):
        try:
            self.result_cal = self.compute()
        except ValueError as e:
            self.err.setText(str(e)); return
        self.accept()


# ====================================================================== the tab
SIDE_QSS = """
QWidget#caveside { background: transparent; }
QLabel#caveh { font-weight: 600; font-size: 13px; padding-top: 6px; }
QLabel#cavehint, QLabel#cavecredit { font-size: 11px; }
QToolButton#cavepal { text-align: left; padding: 2px 4px; border: 1px solid transparent; border-radius: 3px; }
QToolButton#cavepal:checked { border: 2px solid #f0a84b; }
QLabel#cavestatus { background: rgba(20,20,24,0.82); color: #f0eadc; padding: 3px 8px; border-radius: 4px; font-size: 12px; }
QPushButton#caveview { font-weight: 600; }
"""


class CaveMapTab(QWidget):
    """The Cave Map tab.  base_dir overrides the cavemap data folder (tests); ctl feeds log events (ore suggestions)."""

    def __init__(self, ctl=None, base_dir: str = "", parent=None, ask=None):
        super().__init__(parent)
        self.ctl = ctl
        self.ask = ask
        self.store = cm.ProjectStore(base_dir)
        try:
            self.brush = int(self.store.state().get("brush", 1))
        except (TypeError, ValueError):
            self.brush = 1
        if self.brush not in (1, 2, 3):
            self.brush = 1
        self._hover_scene: Optional[Tuple[float, float]] = None
        self.refresher = cm.SurfaceRefresh(self.store)
        self._checking = False
        self._surface_shown = ""
        st = self.store.state()
        self.server = st.get("server") if st.get("server") in cm.CAVE_SERVERS else "Cadence"
        self.project: cm.CaveProject = cm.CaveProject(server=self.server)
        self.history = cm.EditHistory()
        self.selected = "tunnel"
        self.suggested: Optional[str] = None
        self.tool = "here"                 # here | paint | erase | note
        self.mode = "mine"                 # mine | overview
        self._dirty = False
        self._busy = False
        self._events: "queue.Queue" = queue.Queue()
        self._bridge = _Bridge(); self._bridge.done.connect(self._bg_done)
        self._loading = False

        self.scene = QGraphicsScene(self)
        self.surface = SurfaceLayer(4096)
        self.tiles = TileLayer(self.project)
        self.cursor = CursorItem(); self.cursor.setVisible(False)
        self.start_marker = StartMarker(); self.start_marker.setVisible(False)
        self.hover_tile = HoverTile()
        self.footprint = QGraphicsPathItem(); self.footprint.setZValue(30)
        pen = QPen(FOOT, 2); pen.setCosmetic(True)
        self.footprint.setPen(pen); self.footprint.setBrush(QColor(FOOT.red(), FOOT.green(), FOOT.blue(), 90))
        self.foot_label = QGraphicsSimpleTextItem(); self.foot_label.setZValue(31)
        self.foot_label.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.foot_label.setBrush(QColor("#fff")); f = QFont(); f.setBold(True); self.foot_label.setFont(f)
        self.foot_dot = self.scene.addEllipse(-7, -7, 14, 14, QPen(QColor("#fff"), 2), QBrush(FOOT))
        self.foot_dot.setFlag(QGraphicsItem.ItemIgnoresTransformations, True); self.foot_dot.setZValue(31)
        self.layer_items: Dict[str, List[QGraphicsItem]] = {"deeds": [], "labels": [], "highways": [], "tunnels": []}
        self.deed_index: Dict[str, Tuple[int, int]] = {}
        self.deed_mark = self.scene.addEllipse(-14, -14, 28, 28, QPen(QColor("#ff4d3d"), 3))
        self.deed_mark.setFlag(QGraphicsItem.ItemIgnoresTransformations, True); self.deed_mark.setZValue(40)
        self.deed_mark.setVisible(False)
        for it in (self.surface, self.tiles, self.cursor, self.start_marker, self.hover_tile, self.footprint, self.foot_label):
            self.scene.addItem(it)

        self.view = CaveView(self.scene, self)
        self.view.key_handler = self.handle_key
        self.view.clicked.connect(self._on_click)
        self.view.stroke.connect(self._on_stroke)
        self.view.hovered.connect(self._on_hover)
        self.view.zoomed.connect(self._on_zoom)
        self.status = QLabel("", self.view); self.status.setObjectName("cavestatus")
        self.setStyleSheet(SIDE_QSS)
        self._build_ui()
        self.save_timer = QTimer(self); self.save_timer.setSingleShot(True); self.save_timer.timeout.connect(self.save_now)
        self.timer = QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(300)
        if ctl is not None and hasattr(ctl, "listeners"):
            ctl.listeners.append(self.enqueue_event)
        self.set_server(self.server, force=True)

    # ------------------------------------------------------------------ UI
    def _h(self, text: str) -> QLabel:
        l = QLabel(text); l.setObjectName("caveh"); return l

    def _hint(self, text: str) -> QLabel:
        l = QLabel(text); l.setObjectName("cavehint"); l.setWordWrap(True); return l

    def _build_ui(self):
        side = QWidget(); side.setObjectName("caveside")
        v = QVBoxLayout(side); v.setContentsMargins(10, 6, 10, 10); v.setSpacing(5)

        v.addWidget(self._h("Server and mine"))
        self.cb_server = QComboBox(); self.cb_server.addItems(list(cm.CAVE_SERVERS))
        self.cb_server.currentTextChanged.connect(lambda s: self.set_server(s))
        row = QHBoxLayout(); row.addWidget(QLabel("Server")); row.addWidget(self.cb_server, 1); v.addLayout(row)
        self.cb_project = QComboBox(); self.cb_project.currentIndexChanged.connect(self._project_chosen)
        row = QHBoxLayout(); row.addWidget(QLabel("Mine")); row.addWidget(self.cb_project, 1); v.addLayout(row)
        g = QGridLayout(); g.setSpacing(4)
        for i, (txt, fn) in enumerate((("New...", self._new_dialog), ("Rename...", self._rename_dialog),
                                       ("Delete", self._delete_dialog), ("Import...", self._import_dialog),
                                       ("Export...", self._export_dialog), ("Go to mine", self.go_mine))):
            b = QPushButton(txt); b.clicked.connect(fn); g.addWidget(b, i // 3, i % 3)
        v.addLayout(g)
        self.lbl_counts = self._hint(""); v.addWidget(self.lbl_counts)

        v.addWidget(self._h("View"))
        self.b_mode = QPushButton("Show overview"); self.b_mode.setObjectName("caveview")
        self.b_mode.clicked.connect(self.toggle_mode); v.addWidget(self.b_mode)
        self.b_start = QPushButton("Set mine start"); self.b_start.setCheckable(True)
        self.b_start.setToolTip("On the Overview, click the tile where this mine starts or has its entrance.")
        self.b_start.clicked.connect(lambda on: self.set_pick_start(on)); v.addWidget(self.b_start)
        self.picking_start = False
        self.start_hover: Optional[Tuple[int, int]] = None
        self._prompted_start = ""
        self.chk_grid = QCheckBox("Tile grid"); self.chk_grid.setChecked(True)
        self.chk_grid.toggled.connect(lambda on: (setattr(self.tiles, "grid", on), self.tiles.update())); v.addWidget(self.chk_grid)

        v.addWidget(self._h("Overview: deeds and highways"))
        self.ed_deed = QLineEdit(); self.ed_deed.returnPressed.connect(lambda: self.find_deed())
        row = QHBoxLayout(); row.addWidget(self.ed_deed, 1)
        b = QPushButton("Find"); b.clicked.connect(lambda: self.find_deed()); row.addWidget(b); v.addLayout(row)
        g2 = QGridLayout(); g2.setSpacing(2)
        self.chk_deeds = QCheckBox("Deeds"); self.chk_labels = QCheckBox("Deed names")
        self.chk_highways = QCheckBox("Highways, bridges"); self.chk_tunnels = QCheckBox("Tunnels, canals")
        for i, c in enumerate((self.chk_deeds, self.chk_labels, self.chk_highways, self.chk_tunnels)):
            c.setChecked(True); c.toggled.connect(lambda _on: self._apply_mode()); g2.addWidget(c, i // 2, i % 2)
        v.addLayout(g2)
        self.b_routes = QPushButton("Get deeds and highways"); self.b_routes.clicked.connect(self.fetch_routes)
        v.addWidget(self.b_routes)
        self.lbl_routes = self._hint("From the Yaga community map data (the same data as the Map tab). Shown in the Overview only.")
        v.addWidget(self.lbl_routes)

        v.addWidget(self._h("Surface map"))
        self.cb_surface = QComboBox()
        for key, label in (("none", "None"),) + cm.SURFACE_KINDS + (("custom", "My own image"),):
            self.cb_surface.addItem(label, key)
        self.cb_surface.currentIndexChanged.connect(lambda _i: self.set_surface_kind(self.cb_surface.currentData()))
        row = QHBoxLayout(); row.addWidget(QLabel("Map")); row.addWidget(self.cb_surface, 1); v.addLayout(row)
        row = QHBoxLayout()
        self.b_download = QPushButton("Download map"); self.b_download.clicked.connect(self.download_clicked)
        self.b_check = QPushButton("Check map now"); self.b_check.clicked.connect(self.check_map_now)
        self.b_check.setToolTip("Ask the map host whether this surface map has a newer version; it is downloaded only if it changed.")
        self.b_image = QPushButton("Load image..."); self.b_image.clicked.connect(self._load_image_dialog)
        self.b_cal = QPushButton("Line up..."); self.b_cal.clicked.connect(self._calibrate_dialog)
        for b in (self.b_download, self.b_check, self.b_image, self.b_cal):
            row.addWidget(b)
        v.addLayout(row)
        self.lbl_surface = self._hint(""); v.addWidget(self.lbl_surface)
        self.lbl_checked = self._hint(""); v.addWidget(self.lbl_checked)
        self.chk_refresh = QCheckBox("Check for a newer map every 3 days"); self.chk_refresh.setChecked(self.refresher.enabled())
        self.chk_refresh.toggled.connect(self._refresh_toggled); v.addWidget(self.chk_refresh)
        row = QHBoxLayout(); row.addWidget(QLabel("Mine view surface"))
        self.sl_opacity = QSlider(Qt.Horizontal); self.sl_opacity.setRange(0, 100)
        self.sl_opacity.setValue(int(self.store.state().get("mine_opacity", 0)))
        self.sl_opacity.valueChanged.connect(lambda _v: self._apply_mode()); row.addWidget(self.sl_opacity, 1)
        v.addLayout(row)

        v.addWidget(self._h("You are here"))
        row = QHBoxLayout()
        self.ed_here = QLineEdit(); self.ed_here.setPlaceholderText("tile x, y"); self.ed_here.returnPressed.connect(self._here_typed)
        b = QPushButton("Set"); b.clicked.connect(self._here_typed)
        row.addWidget(self.ed_here, 1); row.addWidget(b); v.addLayout(row)

        v.addWidget(self._h("Click on the map to"))
        self.tool_group = QButtonGroup(self)
        row = QHBoxLayout()
        self.tool_btns = {}
        for key, label in (("here", "Set position"), ("paint", "Paint"), ("erase", "Erase"), ("note", "Note")):
            b = QPushButton(label); b.setCheckable(True); b.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            self.tool_group.addButton(b); row.addWidget(b); self.tool_btns[key] = b
        self.tool_btns["here"].setChecked(True)
        v.addLayout(row)
        row = QHBoxLayout(); row.addWidget(QLabel("Brush size"))
        self.cb_brush = QComboBox()
        for n in (1, 2, 3):
            self.cb_brush.addItem("%d x %d" % (n, n), n)
        self.cb_brush.setCurrentIndex(self.brush - 1)
        self.cb_brush.setToolTip("Paint and Erase change a square of tiles. 2 x 2: the tile under the cursor is the top-left "
                                 "corner. 3 x 3: it is the centre. [ and ] change the size.")
        self.cb_brush.currentIndexChanged.connect(lambda _i: self.set_brush(self.cb_brush.currentData()))
        row.addWidget(self.cb_brush, 1); v.addLayout(row)

        v.addWidget(self._h("Tile types"))
        pal = QGridLayout(); pal.setSpacing(2)
        self.pal_group = QButtonGroup(self); self.pal_btns = {}
        for i, (key, label, color, hot) in enumerate(cm.TILE_TYPES):
            b = QToolButton(); b.setObjectName("cavepal"); b.setCheckable(True)
            pm = QPixmap(14, 14); pm.fill(QColor(color))
            from PySide6.QtGui import QIcon
            b.setIcon(QIcon(pm)); b.setText(("%s  %s" % (hot, label)) if hot else label)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon); b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, k=key: self.select_type(k))
            self.pal_group.addButton(b); pal.addWidget(b, i // 2, i % 2); self.pal_btns[key] = b
        self.pal_btns[self.selected].setChecked(True)
        v.addLayout(pal)
        row = QHBoxLayout()
        for txt, fn in (("Mark mined", self.mark_mined), ("Mark here", lambda: self.mark_here()), ("Undo", self.undo), ("Redo", self.redo)):
            b = QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        v.addLayout(row)
        self.lbl_suggest = self._hint("Ore from your log: nothing mined yet."); v.addWidget(self.lbl_suggest)
        self.chk_wall_cues = QCheckBox("Mark wall-break log lines at my position")
        self.chk_wall_cues.setChecked(bool(self.store.state().get("wall_cues", False)))
        self.chk_wall_cues.setToolTip("Off by default. When on, 'The wall will break soon.' marks the tile you set under "
                                      "You are here as Wall nearly open, and 'The wall breaks!' marks it as Open tunnel. "
                                      "Only that one tile changes. Your log has no coordinates, so keep your position on the "
                                      "wall you are mining.")
        self.chk_wall_cues.toggled.connect(lambda on: self.store.update_state(wall_cues=bool(on)))
        v.addWidget(self.chk_wall_cues)

        v.addWidget(self._h("Keys (click the map first)"))
        v.addWidget(self._hint(
            "Arrows or W A S D: move one tile\n"
            "Shift + arrow: step and mark the new tile\n"
            "Space: mark with the selected type\n"
            "Enter: mark with the ore from your log\n"
            "M: mark mined (open tunnel)   U: wall nearly open\n"
            "Del: erase\n"
            "[ and ]: smaller / bigger brush\n"
            "1 - 0: pick a type   N: note   C: centre\n"
            "V: switch view   Ctrl+Z / Ctrl+Y: undo / redo\n"
            "Middle mouse button drags the map in any mode."))
        v.addStretch(1)
        cred = QLabel(cm.IDEA_CREDIT + ".\n" + cm.SURFACE_CREDIT); cred.setObjectName("cavecredit"); cred.setWordWrap(True)
        v.addWidget(cred)
        self.lbl_credit = cred

        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame); sc.setWidget(side)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); sc.setFixedWidth(372)
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)
        lay.addWidget(sc); lay.addWidget(self.view, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_status()

    def _place_status(self):
        self.status.adjustSize()
        self.status.move(8, max(0, self.view.height() - self.status.height() - 8))

    # ------------------------------------------------------------------ servers and projects
    def set_server(self, name: str, force: bool = False, project_id: str = ""):
        if name not in cm.CAVE_SERVERS or (name == self.server and not force and not project_id):
            return
        self.save_now()
        self.server = name
        if self.cb_server.currentText() != name:
            self.cb_server.blockSignals(True); self.cb_server.setCurrentText(name); self.cb_server.blockSignals(False)
        size = cm.server_size(name)
        m = 64
        self.scene.setSceneRect(-m, -m, size + 2 * m, size + 2 * m)
        self.surface.size = size
        st = self.store.state()
        self.store.update_state(server=name)
        projects = self.store.list(name)
        if not projects:
            projects = [self.store.create("My first mine", name)]
        want = project_id or (st.get("last_project") or {}).get(name, "")
        self._fill_projects(projects, want)
        kind = (st.get("surface") or {}).get(name, "terrain")
        self._set_surface_combo(kind)
        self.load_surface(kind)
        self._load_deeds()

    def _fill_projects(self, projects: List[cm.CaveProject], want: str = ""):
        self._loading = True
        self.cb_project.clear()
        idx = 0
        for i, p in enumerate(projects):
            self.cb_project.addItem(p.name, p.id)
            if p.id == want:
                idx = i
        self._loading = False
        self.cb_project.setCurrentIndex(idx)
        self._project_chosen(idx)

    def _project_chosen(self, idx: int):
        if self._loading or idx < 0:
            return
        pid = self.cb_project.itemData(idx)
        if pid == self.project.id and self.project.server == self.server:
            return
        self.save_now()
        p = self.store.load(pid) or cm.CaveProject(server=self.server)
        self.open_project(p)

    def open_project(self, p: cm.CaveProject):
        self.project = p
        self.history.clear()
        self.tiles.reset(p)
        st = self.store.state()
        last = dict(st.get("last_project") or {}); last[p.server] = p.id
        self.store.update_state(last_project=last)
        self._update_footprint()
        self._update_cursor()
        vw = p.view or {}
        if p.here:
            self.ed_here.setText("%d, %d" % p.here)
        else:
            self.ed_here.clear()
        mode = vw.get("mode", "mine")
        if "x" in vw and "zoom" in vw:
            self.view.set_zoom(float(vw["zoom"])); self.view.centerOn(float(vw["x"]), float(vw["y"]))
        elif p.here or p.tiles:
            self.go_mine(); mode = "mine"
        else:
            self.view.set_zoom(0.2); self.view.centerOn(p.size / 2, p.size / 2); mode = "overview"
        self.set_mode(mode, move=False)
        self._update_start_marker()
        self._update_texts()
        if self.project.start is None and self.isVisible() and self._prompted_start != self.project.id:
            self._prompted_start = self.project.id
            QTimer.singleShot(0, self.prompt_start)

    def new_project(self, name: str) -> cm.CaveProject:
        self.save_now()
        p = self.store.create(name, self.server)
        self._fill_projects(self.store.list(self.server), p.id)
        if self.project.start is None:
            self._prompted_start = self.project.id
            self.prompt_start()
        return self.project

    def prompt_start(self):
        """A mine without a start: go to the Overview in 'Set mine start' mode."""
        if self.project.start is not None:
            return
        self.mode = "overview"
        z = max(MIN_ZOOM, min(self.view.viewport().width(), self.view.viewport().height()) / float(self.project.size))
        if self.project.here or self.project.tiles:
            self.view.set_zoom(max(z, 4.0))
            c = self._mine_center()
            if c:
                self.view.centerOn(*c)
        else:
            self.view.set_zoom(z); self.view.centerOn(self.project.size / 2, self.project.size / 2)
        self.set_pick_start(True)
        self._flash("Pick where the mine starts on the map: click the entrance tile (or type x, y under You are here).")


    def rename_project(self, name: str):
        name = (name or "").strip()[:80]
        if not name or name == self.project.name:
            return
        self.project.name = self.store.unique_name(name, self.server)
        self.save_now(force=True)
        self._fill_projects(self.store.list(self.server), self.project.id)

    def delete_project(self):
        self.store.delete(self.project.id)
        self.project = cm.CaveProject(id="-", server=self.server)      # never saved
        self.set_server(self.server, force=True)

    def import_project(self, path: str) -> cm.CaveProject:
        p = self.store.import_file(path)
        self.set_server(p.server, force=True, project_id=p.id)
        return self.project

    def export_project(self, path: str):
        self.save_now()
        self.store.export(self.project, path)

    def _ask_text(self, title: str, label: str, text: str = "") -> Optional[str]:
        if self.ask:
            return self.ask(title, label, text)
        s, ok = QInputDialog.getText(self, title, label, text=text)
        return s if ok else None

    def _new_dialog(self):
        s = self._ask_text("New mine", "Name of the new mine or tunnel on %s:" % self.server, "New mine")
        if s is not None:
            self.new_project(s)

    def _rename_dialog(self):
        s = self._ask_text("Rename mine", "New name:", self.project.name)
        if s is not None:
            self.rename_project(s)

    def _delete_dialog(self):
        if self.ask or QMessageBox.question(self, "Delete mine", "Delete the cave map '%s'? This cannot be undone." %
                                            self.project.name) == QMessageBox.Yes:
            self.delete_project()

    def _import_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import a cave map", "", "Cave maps (*.json);;All files (*)")
        if path:
            try:
                self.import_project(path)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Import", str(e))

    def _export_dialog(self):
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in self.project.name).strip() or "mine"
        path, _ = QFileDialog.getSaveFileName(self, "Export this cave map", "%s.cavemap.json" % safe, "Cave maps (*.json)")
        if path:
            try:
                self.export_project(path)
            except OSError as e:
                QMessageBox.warning(self, "Export", str(e))

    # ------------------------------------------------------------------ saving
    def mark_dirty(self):
        self._dirty = True
        self.save_timer.start(1500)

    def save_now(self, force: bool = False):
        if not (self._dirty or force) or self.project.id == "-":
            return
        self._dirty = False
        self.save_timer.stop()
        try:
            self.project.view = self._view_state()
            self.store.save(self.project)
        except OSError:
            self._dirty = True

    def _view_state(self) -> dict:
        c = self.view.mapToScene(self.view.viewport().rect().center())
        return {"x": round(c.x(), 1), "y": round(c.y(), 1), "zoom": round(self.view.zoom(), 3), "mode": self.mode}

    def showEvent(self, e):
        super().showEvent(e)
        if self.project.start is None and self._prompted_start != self.project.id:
            self._prompted_start = self.project.id
            QTimer.singleShot(0, self.prompt_start)

    def hideEvent(self, e):
        if self.project.id != "-":
            self._dirty = True
        self.save_now()
        self.store.update_state(mine_opacity=self.sl_opacity.value())
        super().hideEvent(e)

    # ------------------------------------------------------------------ editing
    def select_type(self, key: str):
        if key not in cm.TYPE_COLOR:
            return
        self.selected = key
        self.pal_btns[key].setChecked(True)
        if self.tool in ("erase", "note"):
            self.set_tool("paint")
        self._update_texts()

    def set_tool(self, tool: str):
        self.tool = tool
        if tool not in ("paint", "erase") and not self.picking_start:
            self.hover_tile.setVisible(False)
        self.tool_btns[tool].setChecked(True)
        self.view.painting = tool in ("paint", "erase")
        self.view.setDragMode(QGraphicsView.NoDrag if self.view.painting else QGraphicsView.ScrollHandDrag)

    def _apply(self, cells, value: Optional[str]) -> int:
        ch = cm.set_tiles(self.project, cells, value)
        if ch:
            self.history.record(ch)
            self.tiles.touch([(c[0], c[1]) for c in ch])
            self.mark_dirty()
            if self.history._open is None:
                self._update_footprint(); self._update_texts()
        return len(ch)

    def mark(self, x: int, y: int, value: Optional[str]) -> int:
        return self._apply([(x, y)], value)

    def mark_here(self, value: Optional[str] = None) -> int:
        if self.project.here is None:
            self._flash("Set your position first: click the map or type a tile under You are here.")
            return 0
        return self._mark_brush(value or self.selected)

    def _mark_brush(self, value: Optional[str]) -> int:
        hx, hy = self.project.here
        self.history.begin()
        n = self._apply(self.brush_cells(hx, hy), value)
        self.history.end()
        self._update_footprint(); self._update_texts()
        return n

    def mark_mined(self) -> int:
        return self.mark_here("tunnel")

    def mark_suggested(self) -> int:
        return self.mark_here(self.suggested or self.selected)

    def erase_here(self) -> int:
        return self._mark_brush(None) if self.project.here else 0

    @staticmethod
    def _is_start(entry) -> bool:
        return bool(entry) and isinstance(entry[0], tuple) and entry[0][0] == "start"

    def undo(self):
        if self.history.undo_stack and self._is_start(self.history.undo_stack[-1]):
            e = self.history.undo_stack.pop(); self.history.redo_stack.append(e)
            self._put_start(e[0][1], e[0][2]); return
        cells = cm.undo(self.project, self.history)
        if cells:
            self.tiles.touch(cells); self.mark_dirty(); self._update_footprint(); self._update_texts()

    def redo(self):
        if self.history.redo_stack and self._is_start(self.history.redo_stack[-1]):
            e = self.history.redo_stack.pop(); self.history.undo_stack.append(e)
            self._put_start(e[0][3], e[0][3]); return
        cells = cm.redo(self.project, self.history)
        if cells:
            self.tiles.touch(cells); self.mark_dirty(); self._update_footprint(); self._update_texts()

    def set_note(self, x: int, y: int, text: str):
        text = (text or "").strip()[:cm.MAX_NOTE]
        if text:
            self.project.notes[(x, y)] = text
        else:
            self.project.notes.pop((x, y), None)
        self.tiles.update(QRectF(x, y, 1, 1)); self.mark_dirty(); self._update_texts()

    def _note_dialog(self, x: int, y: int):
        s = self._ask_text("Note", "Note for tile %d, %d (leave empty to remove):" % (x, y), self.project.notes.get((x, y), ""))
        if s is not None:
            self.set_note(x, y, s)

    # ------------------------------------------------------------------ position
    def set_here(self, x: int, y: int, center: bool = False):
        if not self.project.inside(x, y):
            return
        self.project.here = (x, y)
        self.ed_here.setText("%d, %d" % (x, y))
        self._update_cursor()
        self.mark_dirty()
        if center or not self._visible(x, y):
            self.view.centerOn(x + 0.5, y + 0.5)
        self._update_texts()

    def move(self, direction: str, mark: bool = False):
        if self.project.here is None:
            self._flash("Set your position first: click the map or type a tile under You are here.")
            return
        self.set_here(*cm.step(self.project.here, direction, self.project.size))
        if mark:
            self.mark_here()

    def _visible(self, x: int, y: int) -> bool:
        r = self.view.mapToScene(self.view.viewport().rect().adjusted(40, 40, -40, -40)).boundingRect()
        return r.contains(QPointF(x + 0.5, y + 0.5))

    def _here_typed(self):
        t = cm.parse_tile(self.ed_here.text(), self.project.size)
        if t is None:
            self._flash("Type a tile as x, y (0 to %d)." % (self.project.size - 1)); return
        if self.project.start is None:
            self.set_start(*t); return
        self.set_here(*t, center=True)
        if self.mode != "mine":
            self.go_mine()

    def _update_cursor(self):
        h = self.project.here
        self.cursor.setVisible(h is not None)
        if h:
            self.cursor.setPos(h[0] + 0.5, h[1] + 0.5)

    def _update_start_marker(self):
        st = self.project.start
        self.start_marker.setVisible(st is not None)
        if st:
            self.start_marker.setPos(st[0] + 0.5, st[1] + 0.5)
            self.start_marker.label = "Start %d, %d" % st
            self.start_marker.update()
        if hasattr(self, "b_start"):
            self.b_start.setText("Set mine start" if st is None else "Move mine start")

    def set_pick_start(self, on: bool):
        self.picking_start = bool(on)
        if on and self.mode != "overview":
            self.mode = "overview"
            self._apply_mode()
        self.b_start.setChecked(self.picking_start)
        self.view.setCursor(Qt.CrossCursor if self.picking_start else Qt.ArrowCursor)
        if not self.picking_start:
            self.hover_tile.setVisible(False); self.start_hover = None
        else:
            self._flash("Pick where the mine starts on the map: click the entrance tile. Esc cancels.")

    def set_start(self, x: int, y: int, center_mine: bool = True):
        """Set the mine's start / entrance and the 'you are here' position (one undoable action)."""
        if not self.project.inside(x, y):
            return
        entry = ("start", self.project.start, self.project.here, (x, y))
        self.history.push_start(entry)
        self._put_start((x, y), (x, y))
        self.set_pick_start(False)
        if center_mine:
            self.go_mine(x + 0.5, y + 0.5)
        self._flash("Mine start set at %d, %d. Ctrl+Z undoes it." % (x, y))

    def _put_start(self, start, here):
        self.project.start = tuple(start) if start else None
        self.project.here = tuple(here) if here else None
        if self.project.here:
            self.ed_here.setText("%d, %d" % self.project.here)
        else:
            self.ed_here.clear()
        self._update_cursor(); self._update_start_marker()
        self.mark_dirty(); self._update_texts()

    # ------------------------------------------------------------------ views
    def set_mode(self, mode: str, move: bool = True):
        self.mode = mode
        if move:
            if mode == "mine":
                self.go_mine(); return
            self.view.set_zoom(max(MIN_ZOOM, min(self.view.viewport().width(), self.view.viewport().height()) / float(self.project.size)))
            c = self._mine_center()
            if c:
                self.view.centerOn(*c)
        self._apply_mode()

    def toggle_mode(self):
        self.set_mode("overview" if self.mode == "mine" else "mine")

    def _mine_center(self) -> Optional[Tuple[float, float]]:
        if self.project.start and not self.project.here:
            return self.project.start[0] + 0.5, self.project.start[1] + 0.5
        if self.project.here:
            return self.project.here[0] + 0.5, self.project.here[1] + 0.5
        b = self.project.bounds()
        return ((b[0] + b[2] + 1) / 2.0, (b[1] + b[3] + 1) / 2.0) if b else None

    def go_mine(self, x: Optional[float] = None, y: Optional[float] = None):
        self.mode = "mine"
        if self.view.zoom() < 8.0:
            self.view.set_zoom(16.0)
        c = (x, y) if x is not None else self._mine_center()
        if c:
            self.view.centerOn(*c)
        self._apply_mode()

    def _on_zoom(self, z: float):
        self.cursor.set_zoom(z)
        self.hover_tile.set_zoom(z)
        if self.mode == "overview" and self.layer_items["labels"]:
            want_labels = self.chk_labels.isChecked() and z >= 0.45
            if self.layer_items["labels"][0].isVisible() != want_labels:
                for it in self.layer_items["labels"]:
                    it.setVisible(want_labels)
        if self.mode == "overview" and self.surface.loaded and hasattr(self, "chk_grid"):
            self.surface.update()

    def _apply_mode(self):
        mine = self.mode == "mine"
        self.surface.setOpacity(self.sl_opacity.value() / 100.0 if mine else 1.0)
        self.surface.setVisible(self.surface.loaded and (not mine or self.sl_opacity.value() > 0))
        self.tiles.setOpacity(1.0 if mine else 0.55)
        self.tiles.overview = not mine
        self.tiles.dark = True
        self.view.setBackgroundBrush(MINE_BG if mine or not self.surface.loaded else OVER_BG)
        has = bool(self.project.tiles)
        self.footprint.setVisible(not mine and has)
        self.foot_label.setVisible(not mine and has)
        self.foot_dot.setVisible(not mine and has)
        zoom = self.view.zoom()
        show = {"deeds": self.chk_deeds.isChecked(), "labels": self.chk_labels.isChecked() and zoom >= 0.45,
                "highways": self.chk_highways.isChecked(), "tunnels": self.chk_tunnels.isChecked()}
        for key, items in self.layer_items.items():
            vis = show[key] and not mine
            for it in items:
                it.setVisible(vis)
        if mine:
            self.deed_mark.setVisible(False)
        self.b_mode.setText("Show overview" if mine else "Back to the mine view")
        self._update_texts()

    def _update_footprint(self):
        cells = cm.footprint_cells(self.project, 4)
        path = QPainterPath()
        if cells:
            reg = QRegion()
            for cx, cy in cells:
                reg = reg.united(QRegion(cx * 4, cy * 4, 4, 4))
            path.addRegion(reg)
            path = path.simplified()
            b = self.project.bounds()
            self.foot_dot.setPos((b[0] + b[2] + 1) / 2.0, (b[1] + b[3] + 1) / 2.0)
            self.foot_label.setText("  " + self.project.name)
            self.foot_label.setPos((b[0] + b[2] + 1) / 2.0, (b[1] + b[3] + 1) / 2.0)
        self.footprint.setPath(path)
        if self.mode != "mine":
            self._apply_mode()

    def _hits_footprint(self, x: float, y: float) -> bool:
        if not self.project.tiles:
            return False
        tol = 10.0 / max(self.view.zoom(), 1e-6)
        if self.footprint.path().intersects(QRectF(x - tol, y - tol, 2 * tol, 2 * tol)):
            return True
        d = self.foot_dot.pos()
        return abs(d.x() - x) <= tol and abs(d.y() - y) <= tol

    # ------------------------------------------------------------------ mouse
    def _on_click(self, x: float, y: float):
        tx, ty = cm.scene_to_tile(x, y)
        if self.picking_start:
            if self.project.inside(tx, ty):
                self.set_start(tx, ty)
            return
        if self.mode == "overview":
            if self._hits_footprint(x, y):
                self.go_mine(); return
            if self.tool != "here":
                return
        if not self.project.inside(tx, ty):
            return
        if self.tool == "here":
            self.set_here(tx, ty)
        elif self.tool == "note":
            self._note_dialog(tx, ty)

    def _on_stroke(self, phase: str, x: float, y: float):
        if self.mode == "overview":
            return
        tx, ty = cm.scene_to_tile(x, y)
        value = None if self.tool == "erase" else self.selected
        cells = self.brush_cells(tx, ty)
        if phase == "begin":
            self.history.begin(); self._apply(cells, value)
        elif phase == "move":
            self._apply(cells, value)
        else:
            self.history.end(); self._update_footprint(); self._update_texts()

    def brush_cells(self, tx: int, ty: int) -> List[Tuple[int, int]]:
        """Tiles a brush changes for the anchor tile (tx, ty): 1x1 itself, 2x2 with it as top-left, 3x3 centred.  Clipped."""
        n = self.brush
        off = 1 if n == 3 else 0
        return [(tx - off + dx, ty - off + dy) for dy in range(n) for dx in range(n)
                if self.project.inside(tx - off + dx, ty - off + dy)]

    def brush_origin(self, tx: int, ty: int) -> Tuple[int, int]:
        off = 1 if self.brush == 3 else 0
        return tx - off, ty - off

    def set_brush(self, n: int):
        n = int(n or 1)
        if n not in (1, 2, 3):
            return
        self.brush = n
        if self.cb_brush.currentData() != n:
            self.cb_brush.setCurrentIndex(n - 1)
        self.store.update_state(brush=n)
        if self._hover_scene is not None:
            self._on_hover(*self._hover_scene)

    def cycle_brush(self, step: int):
        self.set_brush(min(3, max(1, self.brush + step)))

    def _brush_active(self) -> bool:
        return self.mode == "mine" and self.tool in ("paint", "erase") and not self.picking_start

    def _on_hover(self, x: float, y: float):
        self._hover_scene = (x, y)
        tx, ty = cm.scene_to_tile(x, y)
        if not self.project.inside(tx, ty):
            self._set_status(""); self.hover_tile.setVisible(False); return
        if self._brush_active() and self.brush > 1:
            x0, y0 = self.brush_origin(tx, ty)
            self.hover_tile.set_zoom(self.view.zoom()); self.hover_tile.set_area(x0, y0, self.brush)
            self.hover_tile.setVisible(True)
        elif not self.picking_start:
            self.hover_tile.setVisible(False)
        parts = ["Tile %d, %d" % (tx, ty)]
        if self.server in SERVERS:
            g = grid_label(SERVERS[self.server], tx, ty)
            if g:
                parts.append(g)
        t = self.project.tiles.get((tx, ty))
        if t:
            parts.append(cm.TYPE_LABEL[t])
        n = self.project.notes.get((tx, ty))
        if n:
            parts.append("Note: " + n)
        if self.picking_start:
            self.start_hover = (tx, ty)
            self.hover_tile.set_zoom(self.view.zoom())
            self.hover_tile.set_area(tx, ty, 1); self.hover_tile.setVisible(True)
            parts = ["Start here: tile %d, %d" % (tx, ty)] + parts[1:] + ["click to set the mine start"]
        elif self.mode == "overview" and self._hits_footprint(x, y):
            parts.append("click to open the mine view")
        self._set_status("   |   ".join(parts))

    def _set_status(self, text: str):
        self.status.setText(text); self.status.setVisible(bool(text)); self._place_status()

    def _flash(self, text: str):
        self._set_status(text)

    # ------------------------------------------------------------------ keys
    def handle_key(self, e) -> bool:
        k, mods = e.key(), e.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)
        if ctrl and k == Qt.Key_Z:
            (self.redo if shift else self.undo)(); return True
        if ctrl and k == Qt.Key_Y:
            self.redo(); return True
        if ctrl:
            return False
        if k == Qt.Key_Escape and self.picking_start:
            self.set_pick_start(False); self._flash(""); return True
        dirs = {Qt.Key_Up: "n", Qt.Key_W: "n", Qt.Key_Down: "s", Qt.Key_S: "s", Qt.Key_Left: "w", Qt.Key_A: "w",
                Qt.Key_Right: "e", Qt.Key_D: "e"}
        if k in dirs:
            self.move(dirs[k], mark=shift); return True
        if k == Qt.Key_Space:
            self.mark_here(); return True
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.mark_suggested(); return True
        if k == Qt.Key_M:
            self.mark_mined(); return True
        if k == Qt.Key_U:
            self.mark_here("wall_soon"); return True
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.erase_here(); return True
        if k == Qt.Key_N and self.project.here:
            self._note_dialog(*self.project.here); return True
        if k == Qt.Key_C:
            c = self._mine_center()
            if c:
                self.view.centerOn(*c)
            return True
        if k == Qt.Key_BracketLeft or e.text() == "[":
            self.cycle_brush(-1); return True
        if k == Qt.Key_BracketRight or e.text() == "]":
            self.cycle_brush(1); return True
        if k == Qt.Key_V:
            self.toggle_mode(); return True
        if k in (Qt.Key_Plus, Qt.Key_Equal):
            self.view.set_zoom(self.view.zoom() * 1.25); return True
        if k == Qt.Key_Minus:
            self.view.set_zoom(self.view.zoom() / 1.25); return True
        txt = e.text()
        for key, _l, _c, hot in cm.TILE_TYPES:
            if hot and txt == hot:
                self.select_type(key); return True
        return False

    # ------------------------------------------------------------------ log suggestions
    def enqueue_event(self, ev):
        self._events.put(ev)

    def feed_line(self, text: str) -> Optional[str]:
        s = cm.suggest_from_line(text)
        if s:
            self.suggested = s
            self._update_texts()
        return s

    def feed_event(self, ev) -> Optional[str]:
        """Log lines: ore suggestions always; wall-break lines only when switched on, and then only for the one tile the
        user set as their position (the log has no coordinates)."""
        kind = getattr(getattr(ev, "kind", None), "value", getattr(ev, "kind", ""))
        if kind in ("wall_soon", "wall_breaks"):
            if not self.chk_wall_cues.isChecked() or self.project.here is None:
                return None
            value = "wall_soon" if kind == "wall_soon" else "tunnel"
            self.history.begin()
            self._apply([self.project.here], value)
            self.history.end()
            self._update_footprint(); self._update_texts()
            self._flash("From your log: tile %d, %d marked %s." % (self.project.here[0], self.project.here[1],
                                                                  cm.TYPE_LABEL[value].lower()))
            return value
        return self.feed_line(getattr(ev, "text", "") or "")

    def poll(self):
        for _ in range(200):
            try:
                ev = self._events.get_nowait()
            except queue.Empty:
                break
            self.feed_event(ev)

    # ------------------------------------------------------------------ surface
    def _set_surface_combo(self, kind: str):
        i = max(0, self.cb_surface.findData(kind))
        self.cb_surface.blockSignals(True); self.cb_surface.setCurrentIndex(i); self.cb_surface.blockSignals(False)

    def set_surface_kind(self, kind: str):
        st = self.store.state()
        s = dict(st.get("surface") or {}); s[self.server] = kind
        self.store.update_state(surface=s)
        self._set_surface_combo(kind)
        self.load_surface(kind)

    def _surface_src(self, kind: str) -> str:
        if kind == "custom":
            return self.store.custom_path(self.server)
        if kind in dict(cm.SURFACE_KINDS):
            own = self.store.surface_path(self.server, kind)
            if not os.path.exists(own) and self.server in SERVERS:
                try:                                      # the Map tab already downloaded the Yaga image: reuse it
                    from ..worldmap.store import MapCache
                    site = MapCache(SERVERS[self.server]).site_image(kind)
                    if site:
                        return site
                except Exception:
                    pass
            return own
        return ""

    def load_surface(self, kind: str, sync: bool = False):
        self.b_download.setVisible(kind in dict(cm.SURFACE_KINDS))
        self.b_check.setVisible(kind in dict(cm.SURFACE_KINDS))
        self._update_checked_label(kind)
        self.b_image.setVisible(kind == "custom"); self.b_cal.setVisible(kind == "custom")
        src = self._surface_src(kind)
        self.surface.clear()
        if not src or not os.path.exists(src):
            self.lbl_surface.setText({"none": "No surface map: the mine is drawn on a plain grid.",
                                      "custom": "Load your own map image, then line it up with two known points."}.get(
                kind, "Not downloaded yet. Press Download map to fetch the %s map of %s from the %s (about %d MB, once)." %
                (dict(cm.SURFACE_KINDS).get(kind, kind).lower(), self.server,
                 (cm.surface_urls(self.server, kind) or [("map host", "")])[0][0].split(" (")[0],
                 4 if cm.server_size(self.server) <= 4096 else 20)))
            self._apply_mode()
            return
        cal = self._calibration(kind, src)
        if cal is None:
            self.lbl_surface.setText("Line up your image first (Line up...).")
            self._apply_mode(); return
        out = self._pieces_dir(src)
        if sync:
            self._surface_ready(kind, src, prepare_surface(src, out), cal); return
        self.lbl_surface.setText("Preparing the map...")
        server = self.server

        def work():
            try:
                self._bridge.done.emit(("prep", server, kind, src, prepare_surface(src, out), cal, ""))
            except Exception as e:
                self._bridge.done.emit(("prep", server, kind, src, None, cal, str(e)))
        threading.Thread(target=work, name="CaveSurface", daemon=True).start()

    def _pieces_dir(self, src: str) -> str:
        return os.path.join(self.store.sdir, os.path.basename(src)[:-4] + "-pieces")

    def _calibration(self, kind: str, src: str) -> Optional[cm.Calibration]:
        if kind == "custom":
            return self.store.calibration(self.server)
        from PySide6.QtGui import QImageReader
        r = QImageReader(src)
        sz = r.size()
        if sz.width() <= 0:
            return None
        return cm.Calibration.whole_server(sz.width(), sz.height(), cm.server_size(self.server))

    def _surface_ready(self, kind: str, src: str, meta: dict, cal: cm.Calibration):
        self._surface_shown = src
        self.surface.set_source(self._pieces_dir(src), meta, cal)
        self._update_checked_label(kind)
        if self.refresher.enabled():
            QTimer.singleShot(1500, lambda k=kind, sv=self.server: self._maybe_refresh(sv, k))
        if kind == "custom":
            self.lbl_surface.setText("Your own map image, lined up with two points.")
        else:
            source = self.store.surface_source(self.server, kind) if src == self.store.surface_path(self.server, kind) \
                else "Yaga map (downloaded on the Map tab)"
            self.lbl_surface.setText("%s map of %s, from %s." % (dict(cm.SURFACE_KINDS)[kind], self.server,
                                                                 source or "the downloaded map"))
        self._apply_mode()

    def download_clicked(self):
        kind = self.cb_surface.currentData()
        if self._busy or kind not in dict(cm.SURFACE_KINDS):
            return
        self._busy = True
        self.b_download.setEnabled(False)
        server = self.server
        self.lbl_surface.setText("Downloading the %s map of %s..." % (dict(cm.SURFACE_KINDS)[kind].lower(), server))

        def work():
            try:
                self.store.download_surface(server, kind)
                self._bridge.done.emit(("dl", server, kind, ""))
            except Exception as e:
                self._bridge.done.emit(("dl", server, kind, str(e)))
        threading.Thread(target=work, name="CaveDownload", daemon=True).start()

    def _bg_done(self, msg):
        if msg[0] == "dl":
            _t, server, kind, err = msg
            self._busy = False; self.b_download.setEnabled(True)
            if server == self.server and self.cb_surface.currentData() == kind:
                if err:
                    self.lbl_surface.setText("Download failed: %s" % err)
                else:
                    self.load_surface(kind)
        elif msg[0] == "refresh":
            self._refresh_done(msg[1], msg[2], msg[3])
        elif msg[0] == "routes":
            _t, server, err = msg
            self._busy = False; self.b_routes.setEnabled(True)
            if server == self.server:
                self.lbl_routes.setText(("Could not get the deed list: %s" % err) if err else
                                        "Deeds and highways of %s from the Yaga map data (Substr & Yaga)." % server)
                if not err:
                    self._load_deeds()
        elif msg[0] == "prep":
            _t, server, kind, src, meta, cal, err = msg
            if server != self.server or self.cb_surface.currentData() != kind:
                return
            if err or not meta:
                self.lbl_surface.setText("Could not read the map image: %s" % err)
            else:
                self._surface_ready(kind, src, meta, cal)

    def load_custom_image(self, path: str) -> bool:
        if QImage(path).isNull():
            return False
        dst = self.store.custom_path(self.server)
        shutil.copyfile(path, dst)
        return True

    def _load_image_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Your map image", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if path and self.load_custom_image(path):
            self._calibrate_dialog()

    def set_custom_calibration(self, cal: cm.Calibration):
        self.store.set_calibration(self.server, cal)
        if self.cb_surface.currentData() == "custom":
            self.load_surface("custom")

    def _calibrate_dialog(self):
        src = self.store.custom_path(self.server)
        if not os.path.exists(src):
            self._load_image_dialog(); return
        d = CalibrateDialog(src, cm.server_size(self.server), self.store.calibration(self.server), self)
        if d.exec() == QDialog.Accepted and d.result_cal:
            self.set_custom_calibration(d.result_cal)

    # ------------------------------------------------------------------ keeping the surface map current
    def _refresh_toggled(self, on: bool):
        self.store.update_state(surface_auto_refresh=bool(on))

    def _update_checked_label(self, kind: str = ""):
        kind = kind or self.cb_surface.currentData()
        if kind not in dict(cm.SURFACE_KINDS):
            self.lbl_checked.setText(""); return
        self.lbl_checked.setText(self.refresher.status_text(self.server, kind))

    def _maybe_refresh(self, server: str, kind: str):
        if server != self.server or kind != self.cb_surface.currentData() or not self.refresher.enabled():
            return
        if self.refresher.due(server, kind):
            self._start_check(server, kind, force=False)

    def check_map_now(self):
        kind = self.cb_surface.currentData()
        if kind not in dict(cm.SURFACE_KINDS):
            return
        if not self._surface_src(kind) or not os.path.exists(self._surface_src(kind)):
            self.lbl_checked.setText("No downloaded map to check yet. Press Download map first."); return
        self._start_check(self.server, kind, force=True)

    def _start_check(self, server: str, kind: str, force: bool):
        if self._checking or self._busy:
            return
        self._checking = True
        self.b_check.setEnabled(False)
        shown = self._surface_src(kind)
        if force:
            self.lbl_checked.setText("Checking for a newer map...")

        def work():
            try:
                res = self.refresher.check(server, kind, shown=shown, force=force)
            except Exception as e:
                res = {"result": "failed", "error": str(e)}
            self._bridge.done.emit(("refresh", server, kind, res))
        threading.Thread(target=work, name="CaveSurfaceCheck", daemon=True).start()

    def _refresh_done(self, server: str, kind: str, res: dict):
        self._checking = False
        self.b_check.setEnabled(True)
        if server != self.server or kind != self.cb_surface.currentData():
            return
        if res.get("result") == "updated":
            own = self.store.surface_path(server, kind)
            cm.clear_pieces(self._pieces_dir(own))
            self.load_surface(kind)                      # splits the new image again and redraws
        self._update_checked_label(kind)

    # ------------------------------------------------------------------ deeds and highways (Yaga map data, overview only)
    def _load_deeds(self):
        for items in self.layer_items.values():
            for it in items:
                self.scene.removeItem(it)
        self.layer_items = {k: [] for k in self.layer_items}
        self.deed_index = {}
        data = None
        if self.server in SERVERS:
            try:
                from ..worldmap.store import MapCache
                data = MapCache(SERVERS[self.server]).load_data()
            except Exception:
                data = None
        has = bool(data and (data.deeds or data.highways))
        self.b_routes.setVisible(self.server in SERVERS)
        self.b_routes.setText("Update deeds and highways" if has else "Get deeds and highways")
        if data is None:
            self._fill_deed_search(); self._apply_mode(); return
        sf = SERVERS[self.server].scale_factor

        def cos(color, w):
            pen = QPen(QColor(color), w); pen.setCosmetic(True); pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin)
            return pen
        for hw in data.highways:
            if len(hw.points) < 2:
                continue
            path = QPainterPath(QPointF(*hw.points[0]))
            for pt in hw.points[1:]:
                path.lineTo(QPointF(*pt))
            it = QGraphicsPathItem(path); it.setPen(cos("#f79e2b", 3)); it.setZValue(18)
            if hw.name:
                it.setToolTip("Highway: %s" % hw.name)
            self.scene.addItem(it); self.layer_items["highways"].append(it)
        for b in data.bridges:
            path = QPainterPath(QPointF(b.x1, b.y1)); path.lineTo(b.x2, b.y2)
            it = QGraphicsPathItem(path); it.setPen(cos("#bf15ca", 3)); it.setZValue(19)
            it.setToolTip("Bridge" + ((": " + b.name) if b.name else ""))
            self.scene.addItem(it); self.layer_items["highways"].append(it)
        for t in data.tunnels:
            path = QPainterPath(QPointF(t.x1, t.y1)); path.lineTo(t.x2, t.y2)
            it = QGraphicsPathItem(path); it.setPen(cos("#1076DE" if t.canal else "#CC2222", 3)); it.setZValue(20)
            it.setToolTip(("Canal" if t.canal else "Tunnel") + ((": " + t.name) if t.name else ""))
            self.scene.addItem(it); self.layer_items["tunnels"].append(it)
        side = 13 * sf
        pen = QPen(QColor(0, 0, 0, 200), 1.5); pen.setCosmetic(True)
        font = QFont(); font.setPointSizeF(8.0)
        for d in data.deeds:
            if d.hidden or not d.name:
                continue
            r = self.scene.addRect(QRectF(d.x - side / 2, d.y - side / 2, side, side), pen, QBrush(QColor(255, 255, 0, 150)))
            r.setZValue(21); r.setToolTip("%s  (%d, %d)" % (d.name, d.x, d.y))
            self.layer_items["deeds"].append(r)
            lab = QGraphicsSimpleTextItem(d.name); lab.setFont(font); lab.setBrush(QColor("#fff"))
            lab.setFlag(QGraphicsItem.ItemIgnoresTransformations, True); lab.setZValue(22)
            lab.setPos(d.x + side / 2, d.y + side / 2)
            self.scene.addItem(lab); self.layer_items["labels"].append(lab)
            self.deed_index[d.name] = (d.x, d.y)
        self._fill_deed_search()
        self._apply_mode()

    def _fill_deed_search(self):
        from PySide6.QtWidgets import QCompleter
        names = sorted(getattr(self, "deed_index", {}) or {}, key=str.lower)
        comp = QCompleter(names, self.ed_deed)
        comp.setCaseSensitivity(Qt.CaseInsensitive); comp.setFilterMode(Qt.MatchContains)
        comp.activated.connect(self.find_deed)
        self.ed_deed.setCompleter(comp)
        self.ed_deed.setPlaceholderText("Find a deed by name" if names else "No deed list yet for %s" % self.server)

    def find_deed(self, text: str = "") -> Optional[Tuple[int, int]]:
        """Jump the Overview to a deed (exact name, else the first name that contains the text)."""
        q = (text or self.ed_deed.text()).strip().lower()
        if not q or not self.deed_index:
            return None
        names = sorted(self.deed_index, key=str.lower)
        hit = next((n for n in names if n.lower() == q), None) or next((n for n in names if q in n.lower()), None)
        if hit is None:
            self._flash("No deed named '%s' on %s." % (text or self.ed_deed.text(), self.server)); return None
        x, y = self.deed_index[hit]
        self.mode = "overview"
        self.view.set_zoom(1.2)
        self.view.centerOn(x, y)
        self.chk_deeds.setChecked(True)
        self.deed_mark.setPos(x, y); self.deed_mark.setVisible(True)
        self._apply_mode()
        self._flash("%s  (%d, %d)" % (hit, x, y))
        return x, y

    def fetch_routes(self):
        """User-pressed download of the Yaga map data (deeds, highways, bridges, tunnels) - the same call as the Map tab's
        Refresh, without the images."""
        if self._busy or self.server not in SERVERS:
            return
        self._busy = True; self.b_routes.setEnabled(False)
        server = self.server
        self.lbl_routes.setText("Downloading the deeds and highways of %s from the Yaga map..." % server)

        def work():
            try:
                from ..worldmap.store import MapCache
                res = MapCache(SERVERS[server]).refresh(images=False, heightmap="never")
                self._bridge.done.emit(("routes", server, "" if res.get("sheet") else "; ".join(res.get("errors") or ["no data"])))
            except Exception as e:
                self._bridge.done.emit(("routes", server, str(e)))
        threading.Thread(target=work, name="CaveRoutes", daemon=True).start()

    # ------------------------------------------------------------------ texts
    def _update_texts(self):
        c = self.project.counts()
        n = len(self.project.tiles)
        ores = sum(v for k, v in c.items() if k in cm.ORE_TYPES)
        self.lbl_counts.setText("%d tiles marked (%d tunnel, %d ore), %d notes.  Saved automatically." %
                                (n, c.get("tunnel", 0) + c.get("reinforced", 0), ores, len(self.project.notes)))
        if self.suggested:
            self.lbl_suggest.setText("Ore from your log: %s. Press Enter to mark it at your position." % cm.TYPE_LABEL[self.suggested])
        else:
            self.lbl_suggest.setText("Ore from your log: nothing mined yet. (Your log only says what you mined, never where.)")
