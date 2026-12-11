"""Reusable widgets: schema-driven config form, stat cards."""
from __future__ import annotations

from typing import Any, Dict, List

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
                               QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)


class _ClickLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, e):
        self.clicked.emit()
        super().mousePressEvent(e)


class WrapCheck(QWidget):
    """A check box whose text word-wraps (a plain QCheckBox keeps its text on one line and widens the whole dialog)."""
    toggled = Signal(bool)

    def __init__(self, text: str = "", checked: bool = False, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.box = QCheckBox()
        self.box.setChecked(checked)
        self.label = _ClickLabel(text)
        self.label.setWordWrap(True)
        self.label.clicked.connect(self.box.toggle)
        h.addWidget(self.box, 0, Qt.AlignTop)
        h.addWidget(self.label, 1)
        self.box.toggled.connect(self.toggled)

    def isChecked(self) -> bool:
        return self.box.isChecked()

    def setChecked(self, v: bool):
        self.box.setChecked(bool(v))

    def text(self) -> str:
        return self.label.text()


class WheelGuard(QObject):
    """Mouse wheel over a spin box / combo box only changes it when the widget was clicked into (has focus); otherwise
    the wheel scrolls the surrounding scroll area, so scrolling a long form never edits values by accident."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel and isinstance(obj, (QAbstractSpinBox, QComboBox)) and not obj.hasFocus():
            p = obj.parentWidget()
            while p is not None and not isinstance(p, QAbstractScrollArea):
                p = p.parentWidget()
            if p is not None:
                QApplication.sendEvent(p.viewport(), ev)
            else:
                ev.ignore()
            return True
        return False


_guard = WheelGuard()


def install_wheel_guard(root: QWidget):
    """Apply to every spin box / combo box under ``root`` (call again after adding widgets)."""
    for w in root.findChildren(QAbstractSpinBox) + root.findChildren(QComboBox):
        w.setFocusPolicy(Qt.StrongFocus)            # focus by click or Tab only, never by wheel
        if not w.property("wheelGuarded"):
            w.installEventFilter(_guard)
            w.setProperty("wheelGuarded", True)


class SchemaForm(QWidget):
    """Builds an input form from a module schema and reads/writes a config dict."""

    def __init__(self, schema: List[dict], parent=None):
        super().__init__(parent)
        self.schema = schema
        self.fields: Dict[str, QWidget] = {}
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)
        form.setLabelAlignment(Qt.AlignLeft)
        for f in schema:
            w = self._make(f)
            self.fields[f["key"]] = w
            lab = QLabel(f["label"])
            lab.setWordWrap(True)
            if f.get("help"):
                w.setToolTip(f["help"])
                lab.setToolTip(f["help"])
            form.addRow(lab, w)
            if f.get("help") and f["type"] in ("key", "choice"):
                h = QLabel(f["help"])
                h.setObjectName("muted")
                h.setWordWrap(True)
                form.addRow(h)

    def _make(self, f) -> QWidget:
        t = f["type"]
        if t == "bool":
            w = QCheckBox()
            w.setChecked(bool(f.get("default")))
        elif t == "int":
            w = QSpinBox()
            lo = int(f["min"]) if f.get("min") is not None else 0
            hi = int(f["max"]) if f.get("max") is not None else 1_000_000
            w.setRange(lo, hi)
            w.setValue(int(f.get("default") or 0))
            w.setMaximumWidth(140)
        elif t == "float":
            w = QDoubleSpinBox()
            w.setRange(0, 1_000_000)
            w.setValue(float(f.get("default") or 0))
            w.setMaximumWidth(140)
        elif t == "choice":
            w = QComboBox()
            for ch in f.get("choices", []):
                val, label = ch if isinstance(ch, (tuple, list)) else (ch, ch)
                w.addItem(label, val)
        else:                                   # str, key
            w = QLineEdit(str(f.get("default") or ""))
            if t == "key":
                w.setPlaceholderText("e.g. y  or  ctrl+2")
                w.setMaximumWidth(200)
        return w

    def values(self) -> Dict[str, Any]:
        out = {}
        for f in self.schema:
            w = self.fields[f["key"]]
            t = f["type"]
            if t == "bool":
                out[f["key"]] = w.isChecked()
            elif t in ("int", "float"):
                out[f["key"]] = w.value()
            elif t == "choice":
                out[f["key"]] = w.currentData()
            else:
                out[f["key"]] = w.text().strip()
        return out

    def set_values(self, cfg: Dict[str, Any]):
        for f in self.schema:
            if f["key"] not in cfg:
                continue
            w, v, t = self.fields[f["key"]], cfg[f["key"]], f["type"]
            if t == "bool":
                w.setChecked(bool(v))
            elif t in ("int", "float"):
                w.setValue(v or 0)
            elif t == "choice":
                i = w.findData(v)
                if i >= 0:
                    w.setCurrentIndex(i)
            else:
                w.setText(str(v or ""))


def _dpi_scale(widget) -> float:
    """Logical DPI relative to 96.  QSS font-size is ignored by sizeHint; we set QFonts in code instead."""
    d = widget.logicalDpiX() or 96
    return max(0.75, d / 96.0)


def _px(widget, px: int, floor: int = 10) -> int:
    return max(floor, int(round(px * _dpi_scale(widget))))


class StatCard(QFrame):
    """A value + caption card that cannot shrink below its text (QSS font-size is not in sizeHint)."""

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("statcard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        self.value = QLabel("0")
        self.value.setObjectName("statvalue")
        self.value.setWordWrap(True)
        self.value.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.value.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.label = QLabel(label.upper())
        self.label.setObjectName("statlabel")
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay.addWidget(self.value)
        lay.addWidget(self.label)
        self._apply_fonts()

    def _apply_fonts(self):
        vf = QFont(self.font())
        vf.setPixelSize(_px(self, 22, 16))
        vf.setBold(True)
        self.value.setFont(vf)
        lf = QFont(self.font())
        lf.setPixelSize(_px(self, 11, 10))
        lf.setLetterSpacing(QFont.AbsoluteSpacing, max(0.0, 0.4 * _dpi_scale(self)))
        self.label.setFont(lf)
        self._relayout_text()

    def _relayout_text(self):
        """Keep min size in sync with the painted font. Long values wrap; height grows, width stays grid-friendly."""
        vfm = self.value.fontMetrics()
        lfm = self.label.fontMetrics()
        text = self.value.text() or "0"
        # Two columns have to fit in a ~360 px grid (1276 px window, sidebar + config). Cap min width
        # and wrap phrases such as "waiting for focus" instead of overflowing the neighbour card.
        col_cap = _px(self, 160, 140)
        label_w = lfm.horizontalAdvance(self.label.text() or "BATCHES") + 28
        text_w = vfm.horizontalAdvance(text) + 28
        min_w = max(_px(self, 120, 110), min(col_cap, max(label_w, min(text_w, col_cap))))
        self.setMinimumWidth(min_w)
        # Height at the minimum column width (not a stale wider value.width()), so wrap is reserved.
        inner = max(1, min_w - 24)
        br = vfm.boundingRect(0, 0, inner, 2000, int(Qt.TextWordWrap), text)
        vh = max(vfm.height(), br.height())
        self.value.setMinimumHeight(vh)
        self.setMinimumHeight(vh + lfm.height() + _px(self, 28, 20))

    def sizeHint(self):
        # QGridLayout allocates sizeHint, not minimumSize; if hint is smaller the cards overflow and overlap.
        from PySide6.QtCore import QSize
        sh = super().sizeHint()
        mn = self.minimumSize()
        return QSize(max(sh.width(), mn.width()), max(sh.height(), mn.height()))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._relayout_text()

    def set(self, v):
        self.value.setText(str(v))
        self._relayout_text()
        self.updateGeometry()

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._apply_fonts()


class FatigueCard(QFrame):
    """Fatigue %, a thin bar, and a one-line note (calibration state / rest thresholds / resting)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QProgressBar
        self.setObjectName("statcard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.label = QLabel("FATIGUE"); self.label.setObjectName("statlabel")
        self.value = QLabel("-"); self.value.setObjectName("statvalue")
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.value.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Preferred)
        top.addWidget(self.label, 0, Qt.AlignVCenter); top.addStretch(1); top.addWidget(self.value, 0, Qt.AlignVCenter)
        lay.addLayout(top)
        self.bar = QProgressBar(); self.bar.setObjectName("stamina"); self.bar.setRange(0, 100); self.bar.setValue(0)
        self.bar.setTextVisible(False); self.bar.setFixedHeight(12)
        lay.addWidget(self.bar)
        self.note = QLabel(""); self.note.setObjectName("muted"); self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay.addWidget(self.note)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._apply_fonts()

    def _apply_fonts(self):
        vf = QFont(self.font())
        vf.setPixelSize(_px(self, 22, 16))
        vf.setBold(True)
        self.value.setFont(vf)
        lf = QFont(self.font())
        lf.setPixelSize(_px(self, 11, 10))
        self.label.setFont(lf)
        vfm = QFontMetrics(vf)
        self.value.setMinimumHeight(vfm.height())
        self.value.setMinimumWidth(vfm.horizontalAdvance("100%") + 4)
        self.setMinimumHeight(vfm.height() + 12 + QFontMetrics(self.note.font()).height() + _px(self, 32, 24))
        self.setMinimumWidth(vfm.horizontalAdvance("FATIGUE") + vfm.horizontalAdvance("100%") + _px(self, 48, 36))

    def set(self, pct, note: str = "", resting: bool = False, low: bool = False):
        from . import theme
        if pct is None:
            self.value.setText("-"); self.bar.setValue(0)
            col = theme.MUTED
        else:
            self.value.setText("%d%%" % round(pct)); self.bar.setValue(int(round(pct)))
            col = theme.WARN if resting else (theme.BAD if low else theme.GOOD)
        self.bar.setStyleSheet(
            "QProgressBar#stamina{background:%s;border:1px solid %s;border-radius:5px;}"
            "QProgressBar#stamina::chunk{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            " stop:0 %s, stop:1 %s);border-radius:4px;}" % (theme.PANEL, theme.BORDER, col, col))
        self.note.setText(note)
        self.note.setStyleSheet("color:%s;" % (theme.WARN if resting else theme.MUTED))
