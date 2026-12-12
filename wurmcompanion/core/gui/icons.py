"""Simple geometric icons drawn by us (no copyrighted Wurm art)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


def _pix(size: int, paint) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    paint(p, size)
    p.end()
    return QIcon(pm)


def tab_icon(name: str, color: str = "#f0a84b", size: int = 18) -> QIcon:
    c = QColor(color)

    def map_i(p, s):
        p.setPen(QPen(c, 1.6)); p.setBrush(Qt.NoBrush)
        path = QPainterPath(QPointF(s * 0.20, s * 0.22))
        path.lineTo(s * 0.20, s * 0.80); path.lineTo(s * 0.50, s * 0.70); path.lineTo(s * 0.80, s * 0.82)
        path.lineTo(s * 0.80, s * 0.24); path.lineTo(s * 0.50, s * 0.32); path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.50, s * 0.32), QPointF(s * 0.50, s * 0.70))

    def tools(p, s):
        p.setPen(QPen(c, 2.0)); p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(s * 0.28, s * 0.72), QPointF(s * 0.72, s * 0.28))
        p.drawEllipse(QPointF(s * 0.30, s * 0.30), s * 0.14, s * 0.14)
        p.drawRect(QRectF(s * 0.62, s * 0.62, s * 0.16, s * 0.16))

    def info(p, s):
        p.setPen(QPen(c, 1.6)); p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.32, s * 0.32)
        p.setPen(QPen(c, 2.0))
        p.drawLine(QPointF(s * 0.50, s * 0.44), QPointF(s * 0.50, s * 0.68))
        p.drawPoint(QPointF(s * 0.50, s * 0.34))

    def deed(p, s):
        p.setPen(QPen(c, 1.6)); p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60))
        p.setPen(QPen(c, 1.2))
        p.drawLine(QPointF(s * 0.20, s * 0.50), QPointF(s * 0.80, s * 0.50))
        p.drawLine(QPointF(s * 0.50, s * 0.20), QPointF(s * 0.50, s * 0.80))
        p.setBrush(c); p.drawEllipse(QPointF(s * 0.35, s * 0.35), 1.6, 1.6)

    fn = {"map": map_i, "tools": tools, "info": info, "deed": deed}.get(name, info)
    return _pix(size, fn)


# ---------------------------------------------------------------------------------------------------------------------
# Forge look: small filled glyphs (anvil, cooking pot, banner, quill, ...) for the tab bars.  Drawn at 32 px and scaled.
def _glyph(name: str, p: QPainter, s: float, c: QColor):
    p.setPen(Qt.NoPen); p.setBrush(c)
    pen = QPen(c, s * 0.075, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    if name == "anvil":
        path = QPainterPath(QPointF(s * .08, s * .26))
        for x, y in ((.70, .26), (.92, .36), (.70, .46), (.62, .50), (.62, .60), (.78, .74), (.78, .84), (.22, .84),
                     (.22, .74), (.38, .60), (.38, .50), (.30, .46), (.08, .46)):
            path.lineTo(s * x, s * y)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "pot":
        path = QPainterPath(QPointF(s * .18, s * .36))
        path.lineTo(s * .82, s * .36); path.lineTo(s * .76, s * .66)
        path.quadTo(s * .74, s * .80, s * .60, s * .80); path.lineTo(s * .40, s * .80)
        path.quadTo(s * .26, s * .80, s * .24, s * .66); path.closeSubpath()
        p.drawPath(path)
        p.drawRoundedRect(QRectF(s * .12, s * .28, s * .76, s * .09), s * .04, s * .04)
        p.setBrush(Qt.NoBrush); p.setPen(pen)
        p.drawArc(QRectF(s * .02, s * .38, s * .22, s * .20), 90 * 16, 180 * 16)
        p.drawArc(QRectF(s * .76, s * .38, s * .22, s * .20), -90 * 16, 180 * 16)
        p.drawLine(QPointF(s * .30, s * .88), QPointF(s * .24, s * .94)); p.drawLine(QPointF(s * .70, s * .88), QPointF(s * .76, s * .94))
        p.drawLine(QPointF(s * .40, s * .12), QPointF(s * .40, s * .22)); p.drawLine(QPointF(s * .60, s * .08), QPointF(s * .60, s * .22))
    elif name == "banner":
        p.drawRect(QRectF(s * .18, s * .06, s * .64, s * .07))
        path = QPainterPath(QPointF(s * .24, s * .15))
        path.lineTo(s * .76, s * .15); path.lineTo(s * .76, s * .88); path.lineTo(s * .50, s * .70); path.lineTo(s * .24, s * .88)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "quill":
        path = QPainterPath(QPointF(s * .88, s * .08))
        path.cubicTo(s * .62, s * .10, s * .34, s * .30, s * .26, s * .62)
        path.lineTo(s * .36, s * .68); path.cubicTo(s * .62, s * .60, s * .84, s * .36, s * .88, s * .08)
        p.drawPath(path)
        p.setPen(pen)
        p.drawLine(QPointF(s * .30, s * .66), QPointF(s * .12, s * .92))
    elif name == "hammer":
        p.save(); p.translate(s * .5, s * .5); p.rotate(-45); p.translate(-s * .5, -s * .5)
        p.drawRoundedRect(QRectF(s * .14, s * .16, s * .72, s * .22), s * .04, s * .04)
        p.drawRect(QRectF(s * .44, s * .36, s * .12, s * .56))
        p.restore()
    elif name == "scroll":
        p.drawRoundedRect(QRectF(s * .22, s * .12, s * .56, s * .76), s * .06, s * .06)
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(0, 0, 0, 120), s * .06))
        for y in (.30, .46, .62):
            p.drawLine(QPointF(s * .34, s * y), QPointF(s * .66, s * y))
    elif name == "map":
        path = QPainterPath(QPointF(s * .10, s * .20))
        path.lineTo(s * .36, s * .12); path.lineTo(s * .64, s * .22); path.lineTo(s * .90, s * .14); path.lineTo(s * .90, s * .80)
        path.lineTo(s * .64, s * .88); path.lineTo(s * .36, s * .78); path.lineTo(s * .10, s * .86); path.closeSubpath()
        p.drawPath(path)
        p.setPen(QPen(QColor(0, 0, 0, 120), s * .05))
        p.drawLine(QPointF(s * .36, s * .12), QPointF(s * .36, s * .78)); p.drawLine(QPointF(s * .64, s * .22), QPointF(s * .64, s * .88))
    elif name == "deed":
        path = QPainterPath(QPointF(s * .50, s * .08))
        path.lineTo(s * .92, s * .46); path.lineTo(s * .80, s * .46); path.lineTo(s * .80, s * .88); path.lineTo(s * .20, s * .88)
        path.lineTo(s * .20, s * .46); path.lineTo(s * .08, s * .46); path.closeSubpath()
        p.drawPath(path)
        p.setBrush(QColor(0, 0, 0, 120)); p.drawRect(QRectF(s * .43, s * .58, s * .14, s * .30))
    elif name == "clock":
        p.setBrush(Qt.NoBrush); p.setPen(pen)
        p.drawEllipse(QPointF(s * .5, s * .5), s * .36, s * .36)
        p.drawLine(QPointF(s * .5, s * .5), QPointF(s * .5, s * .28)); p.drawLine(QPointF(s * .5, s * .5), QPointF(s * .66, s * .58))
    elif name == "bell":
        path = QPainterPath(QPointF(s * .50, s * .10))
        path.cubicTo(s * .22, s * .10, s * .24, s * .50, s * .16, s * .70); path.lineTo(s * .84, s * .70)
        path.cubicTo(s * .76, s * .50, s * .78, s * .10, s * .50, s * .10)
        p.drawPath(path); p.drawEllipse(QPointF(s * .5, s * .82), s * .09, s * .08)
    elif name == "coin":
        p.drawEllipse(QPointF(s * .5, s * .5), s * .38, s * .38)
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(0, 0, 0, 120), s * .06)); p.drawEllipse(QPointF(s * .5, s * .5), s * .24, s * .24)
    elif name == "gem":
        poly = QPolygonF([QPointF(s * .24, s * .16), QPointF(s * .76, s * .16), QPointF(s * .94, s * .38), QPointF(s * .5, s * .90),
                          QPointF(s * .06, s * .38)])
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(0, 0, 0, 120), s * .05)); p.drawLine(QPointF(s * .06, s * .38), QPointF(s * .94, s * .38))
    elif name == "paw":
        for x, y, w, h in ((.12, .34, .2, .26), (.30, .12, .2, .28), (.50, .12, .2, .28), (.68, .34, .2, .26)):
            p.drawEllipse(QRectF(s * x, s * y, s * w, s * h))
        p.drawEllipse(QRectF(s * .26, s * .50, s * .48, s * .38))
    elif name == "box":
        p.drawRoundedRect(QRectF(s * .10, s * .26, s * .80, s * .62), s * .05, s * .05)
        p.setPen(QPen(QColor(0, 0, 0, 120), s * .06)); p.drawLine(QPointF(s * .10, s * .44), QPointF(s * .90, s * .44))
    else:
        p.drawEllipse(QPointF(s * .5, s * .5), s * .32, s * .32)


def glyph_icon(name: str, normal: str, active: str = "", size: int = 32) -> QIcon:
    """A filled glyph icon: the normal colour on a plain tab, the active colour on the selected one (QIcon.On)."""
    ic = QIcon()
    for col, state in ((normal, QIcon.Off), (active or normal, QIcon.On)):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        _glyph(name, p, float(size), QColor(col))
        p.end()
        for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected):
            ic.addPixmap(pm, mode, state)
    return ic


TAB_GLYPHS = {
    "Info": "scroll", "Map": "map", "Deed": "deed", "Tools": "hammer", "Journal": "quill",
    "Skills": "anvil", "Timers": "clock", "Alerts": "bell", "Session": "banner", "Market": "coin",
    "Deliveries": "box", "Prices": "coin", "Affinities": "pot", "Rarity": "gem", "Animals": "paw", "Bank": "coin",
    "Items": "box", "Friends": "banner", "Area events": "banner", "Deeds": "deed",
}
