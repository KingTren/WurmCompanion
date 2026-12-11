"""Simple geometric icons drawn by us (no copyrighted Wurm art)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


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
