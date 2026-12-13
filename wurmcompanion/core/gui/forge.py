"""The Forge look: a blackened-iron frame (window, header, tab bars, status bar) around aged-parchment pages.

PALETTE   - the colours (the parchment / ink / ember values the page widgets read through theme.PANEL, theme.TEXT, ...)
qss()     - the style sheet (textures are tiled PNGs from assets/tex; if they are missing, flat colours are used)
ForgeBanner / ForgeHeader / ForgeCentral - small custom-painted widgets: the forged title with its byline, the header strip
            with its rivets and ember line, and the iron window surround with rivets.

Everything here only paints; nothing reads the screen or talks to the game.
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QFrame, QSizePolicy, QStyle, QStyleOption, QWidget

SERIF = '"Palatino Linotype", "Book Antiqua", Palatino, Georgia, "Noto Serif", "DejaVu Serif", serif'
SERIF_FAMILIES = ["Palatino Linotype", "Book Antiqua", "Palatino", "Georgia", "Noto Serif", "DejaVu Serif", "serif"]

IRON = "#1c1a18"
IRON_DARK = "#0c0b0a"
EMBER = "#e8731c"
EMBER_HI = "#ffb45a"
ON_IRON = "#e6d8b8"            # light text on iron
ON_IRON_DIM = "#b3a487"

PALETTE = dict(
    BG=IRON, PANEL="#dcc79b", PANEL2="#cfb583", BORDER="#8b6b3d", TEXT="#2b1b0e", MUTED="#5f4829",
    ACCENT="#8f3208", ACCENT_DIM="#7d3a14", GOOD="#25562a", WARN="#774c00", BAD="#9a1f17", INFO="#234f78",
    FORGE=EMBER, INPUT="#efe3c3", FEED="#171412", HOVER="#d6bd8a", ALT="#d3bc8d", LIGHT=ON_IRON, LIGHT_DIM=ON_IRON_DIM,
)


def tex_dir() -> str:
    """Folder holding the tile images (bundled as wc_assets/tex in the exe)."""
    if getattr(sys, "frozen", False):
        base = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "wc_assets")
    else:
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets")
    return os.path.join(base, "tex")


def _url(name: str) -> str:
    p = os.path.join(tex_dir(), name)
    return 'url("%s")' % p.replace("\\", "/") if os.path.exists(p) else ""


def badge_style() -> str:
    return "background:#2c4528; color:#aee79a; border:1px solid #567f48;"


def logstrip_qss() -> str:
    parch = _url("parchment.png")
    return ("QFrame#logsource { background-color:%s; %s border-top:1px solid #0c0b0a; border-bottom:3px solid #0c0b0a; }"
            % (PALETTE["PANEL2"], ("background-image:%s;" % parch) if parch else ""))


def qss(p: dict) -> str:
    parch = _url("parchment.png")
    iron = _url("iron.png")
    pimg = ("background-image: %s;" % parch) if parch else ""
    iimg = ("background-image: %s;" % iron) if iron else ""
    up, down = _url("arrow_up.png"), _url("arrow_down.png")
    arrows = ""
    if up and down:
        arrows = f"""
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 22px; border: none; border-left: 1px solid #7a5d33; }}
QComboBox::down-arrow {{ image: {down}; width: 10px; height: 6px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 18px;
    border: none; border-left: 1px solid #7a5d33; border-bottom: 1px solid #7a5d33; background: #dcc79b; border-top-right-radius: 3px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 18px;
    border: none; border-left: 1px solid #7a5d33; background: #dcc79b; border-bottom-right-radius: 3px; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: #e8a45c; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: {up}; width: 8px; height: 5px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: {down}; width: 8px; height: 5px; }}
"""
    plate = "qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #46413b, stop:0.5 #2f2b27, stop:1 #211f1c)"
    plate_hot = "qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #5a4a3c, stop:0.5 #3d3027, stop:1 #2a211a)"
    hot = "qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffc474, stop:0.45 #ee7d22, stop:1 #b2430f)"
    return f"""
* {{ font-family: {SERIF}; font-size: 13px; color: {p['TEXT']}; }}
QMainWindow {{ background-color: {IRON}; {iimg} }}
QDialog, QWizard, QWizardPage {{ background-color: {p['PANEL']}; {pimg} }}
QWidget#central {{ background-color: {IRON}; {iimg} }}
QLabel {{ background: transparent; }}
QLabel#muted, QLabel[role="muted"] {{ color: {p['MUTED']}; font-size: 12px; }}
QLabel#h1 {{ font-size: 21px; font-weight: bold; }}
QLabel#h2 {{ font-size: 15px; font-weight: bold; }}
QLabel#section {{ font-size: 15px; font-weight: bold; color: {p['ACCENT']}; }}
QLabel#appname {{ font-size: 15px; font-weight: bold; }}
QLabel#statvalue, QLabel#cardValue {{ font-size: 21px; font-weight: bold; }}
QLabel#statlabel {{ color: {p['MUTED']}; font-size: 11px; font-weight: bold; }}
QLabel#action {{ font-size: 15px; font-weight: bold; }}
QLabel#pill {{ border-radius: 10px; padding: 2px 10px; }}
QLabel#badge {{ border-radius: 4px; padding: 2px 8px; }}
QLabel#currency {{ color: {p['ACCENT']}; padding: 2px 8px; font-weight: bold; }}

QFrame#header {{ background-color: {IRON}; {iimg} border-top: 1px solid #4a443d; border-bottom: 3px solid {IRON_DARK}; }}
QFrame#header QLabel {{ color: {ON_IRON}; }}
QFrame#header QLabel#muted {{ color: {ON_IRON_DIM}; }}
QFrame#header QLabel#currency {{ color: #ffb347; }}
QFrame#panel, QFrame#card, QFrame#statcard {{ background: rgba(255, 246, 220, 70); border: 1px solid {p['BORDER']}; border-radius: 5px; }}
QFrame#statcard {{ background: rgba(255, 246, 220, 90); border-left: 3px solid {EMBER}; }}
QFrame#panel QLabel, QFrame#card QLabel, QFrame#statcard QLabel {{ background: transparent; border: none; }}

QListWidget#tasks {{ background: transparent; border: none; outline: 0; }}
QListWidget#tasks::item {{ background: rgba(255,246,220,70); border: 1px solid {p['BORDER']}; border-radius: 5px; padding: 10px 12px; margin: 4px 0; }}
QListWidget#tasks::item:hover {{ background: rgba(255,246,220,110); }}
QListWidget#tasks::item:selected {{ background: rgba(232,115,28,70); border: 1px solid {p['ACCENT']}; color: {p['TEXT']}; }}

QPushButton {{ background: {plate}; color: {ON_IRON}; border: 1px solid {IRON_DARK}; border-top: 1px solid #5d564d; border-radius: 4px;
    padding: 5px 14px; min-height: 18px; font-weight: bold; }}
QPushButton:hover {{ background: {plate_hot}; border: 1px solid {EMBER}; color: #ffe6bf; }}
QPushButton:pressed {{ background: #1b1917; border: 1px solid {IRON_DARK}; color: {EMBER_HI}; }}
QPushButton:disabled {{ color: #85796a; background: #2a2724; border: 1px solid #1c1a18; }}
QPushButton#start {{ background: {hot}; color: #1e0d03; border: 1px solid #ffd08a; font-size: 14px; padding: 9px 24px; }}
QPushButton#start:hover {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffd89a, stop:1 #f0892c); color: #1e0d03; }}
QPushButton#start:disabled {{ background: #4a3a2c; color: #8f7e69; border: 1px solid #3a2e24; }}
QPushButton#stop {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #e0624a, stop:1 #8f1d12); color: #fff1e8; border: 1px solid #ff9a80; font-size: 14px; padding: 9px 20px; }}
QPushButton#stop:disabled {{ background: #4a2a26; color: #8a6a64; border: 1px solid #3a2420; }}
QPushButton#pause {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #e9c15c, stop:1 #a67a14); color: #1e1403; border: 1px solid #f5da8c; font-size: 14px; padding: 9px 20px; }}
QPushButton#pause:disabled {{ background: #4a4228; color: #8a8160; border: 1px solid #3a341f; }}
QPushButton#link {{ background: transparent; border: none; color: {p['ACCENT']}; padding: 4px 8px; }}
QPushButton#link:hover {{ background: transparent; border: none; color: {EMBER}; text-decoration: underline; }}
QWidget#deliverybuttons {{ background: transparent; }}
QPushButton#deliverybtn {{ padding: 2px 10px; min-height: 16px; font-size: 12px; background: {plate}; color: {ON_IRON};
    border: 1px solid {IRON_DARK}; border-top: 1px solid #5d564d; }}
QPushButton#deliverybtn:hover {{ background: {plate_hot}; border: 1px solid {EMBER}; color: #ffe6bf; }}
QPushButton#deliverybtn:checked {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffb45a, stop:1 #c2520f); color: #1e0d03;
    border: 1px solid #ffd08a; }}
QPushButton#iconbtn {{ padding: 4px 8px; min-width: 28px; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {p['INPUT']}; color: {p['TEXT']}; border: 1px solid #7a5d33; border-radius: 3px; padding: 4px 7px; min-height: 18px;
    selection-background-color: #c8631c; selection-color: #ffffff; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {EMBER}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {p['INPUT']}; color: {p['TEXT']}; border: 1px solid #7a5d33;
    selection-background-color: #c8631c; selection-color: #ffffff; outline: 0; }}
QPlainTextEdit#feed {{ font-family: "Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono", monospace; font-size: 12px;
    color: #e2d2ae; background: {p['FEED']}; border: 2px solid {IRON_DARK}; border-radius: 3px; }}
QPlainTextEdit {{ font-family: Consolas, Menlo, "DejaVu Sans Mono", monospace; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 3px; border: 1px solid #5a4326; background: {p['INPUT']}; }}
QCheckBox::indicator:checked {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffb45a, stop:1 #b2430f); border: 1px solid #5a2408; }}
QRadioButton {{ spacing: 8px; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid #5a4326; background: {p['INPUT']}; }}
QRadioButton::indicator:checked {{ background: {EMBER}; border: 4px solid {p['INPUT']}; outline: 1px solid #5a4326; }}

QTableWidget, QTableView {{ background: rgba(255, 248, 228, 60); alternate-background-color: rgba(110, 72, 28, 36);
    border: 1px solid {p['BORDER']}; border-radius: 3px; gridline-color: transparent; outline: 0; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {plate}; color: {ON_IRON}; border: none; border-right: 1px solid {IRON_DARK};
    border-bottom: 2px solid #6b2c0d; padding: 5px 8px; font-size: 11px; font-weight: bold; }}
QTableWidget::item, QTableView::item {{ padding: 4px 8px; border: none; }}
QTableWidget::item:selected, QTableView::item:selected {{ background: rgba(232, 115, 28, 120); color: {p['TEXT']}; }}
QTableCornerButton::section {{ background: {plate}; border: none; }}
QTableWidget QWidget {{ background: transparent; }}
QListWidget {{ background: rgba(255, 248, 228, 60); border: 1px solid {p['BORDER']}; border-radius: 3px; padding: 4px; outline: 0; }}
QListWidget::item {{ padding: 3px 6px; border-radius: 3px; }}
QListWidget::item:selected {{ background: rgba(232, 115, 28, 120); color: {p['TEXT']}; }}
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: rgba(60, 40, 15, 45); width: 13px; margin: 0; border-radius: 6px; }}
QScrollBar:horizontal {{ background: rgba(60, 40, 15, 45); height: 13px; margin: 0; border-radius: 6px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {plate}; border: 1px solid {IRON_DARK}; border-radius: 5px; min-height: 28px; min-width: 28px; }}
QScrollBar::handle:hover {{ border: 1px solid {EMBER}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QStatusBar {{ background-color: {IRON}; {iimg} color: {ON_IRON_DIM}; border-top: 3px solid {IRON_DARK}; font-size: 12px; }}
QStatusBar QLabel {{ color: {ON_IRON_DIM}; }}
QToolTip {{ background: #2a2623; color: {ON_IRON}; border: 1px solid {EMBER}; padding: 6px; }}
QGroupBox {{ background: rgba(255, 246, 220, 55); border: 1px solid {p['BORDER']}; border-radius: 5px; margin-top: 16px; padding: 14px 12px 8px 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; color: {p['ACCENT']}; font-weight: bold; }}
QSplitter::handle {{ background: transparent; }}

QProgressBar, QProgressBar#stamina, QProgressBar#popbar {{
    background: #3b2b1a; color: #fff1d6; border: 1px solid #170f08; border-radius: 4px; min-height: 12px; max-height: 14px; text-align: center; font-size: 10px; }}
QProgressBar::chunk, QProgressBar#stamina::chunk {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8f2f0a, stop:0.55 #e8731c, stop:1 #ffc15a); border-radius: 3px; }}
QProgressBar#popbar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #8a6a40, stop:1 #5a3f1f); border-radius: 3px; }}

QTabWidget::pane {{ border: 1px solid {p['BORDER']}; border-radius: 3px; background: transparent; top: -1px; }}
QTabWidget > QWidget {{ background: transparent; }}
QTabWidget#maintabs::pane {{ border: 3px solid {IRON_DARK}; border-top: 3px solid #8a3a10; border-radius: 0;
    background-color: {p['PANEL']}; {pimg} }}
QTabWidget#maintabs::tab-bar {{ left: 14px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: {plate}; color: {ON_IRON_DIM}; padding: 5px 13px; margin: 3px 3px 0 0; border: 1px solid {IRON_DARK};
    border-top: 1px solid #5d564d; border-bottom: none; border-top-left-radius: 4px; border-top-right-radius: 4px; font-weight: bold; font-size: 12px; }}
QTabBar::tab:hover:!selected {{ background: {plate_hot}; color: #ffe0b0; border: 1px solid {EMBER}; border-bottom: none; }}
QTabBar::tab:selected {{ background: {hot}; color: #1e0d03; border: 1px solid #ffd08a; border-bottom: none; }}
QTabWidget#maintabs > QTabBar::tab {{ padding: 8px 22px 7px 20px; margin: 6px 4px 0 0; font-size: 14px; border-top-left-radius: 5px; border-top-right-radius: 5px; }}
QTabWidget#maintabs > QTabBar::tab:selected {{ margin-top: 3px; padding-bottom: 10px; }}
{arrows}
"""


# ------------------------------------------------------------------------------------------------------ custom widgets
def _is_forge() -> bool:
    from wurmcompanion.core.gui import theme
    return theme.CURRENT == "forge"


def rivet(p: QPainter, cx: float, cy: float, r: float = 3.2):
    """A round iron rivet head with a small highlight."""
    g = QRadialGradient(QPointF(cx - r * 0.35, cy - r * 0.4), r * 1.6)
    g.setColorAt(0.0, QColor("#a39b8e")); g.setColorAt(0.45, QColor("#55504a")); g.setColorAt(1.0, QColor("#1a1816"))
    p.setPen(QPen(QColor(0, 0, 0, 190), 1)); p.setBrush(QBrush(g))
    p.drawEllipse(QPointF(cx, cy), r, r)


def _font(px: int, bold: bool = False, italic: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(SERIF_FAMILIES)
    f.setPixelSize(px)
    f.setBold(bold)
    f.setItalic(italic)
    return f


class ForgeBanner(QWidget):
    """The app name forged in iron (steel gradient, dark outline, ember glow) with the byline beneath it."""
    TITLE = "WurmCompanion"
    BYLINE = "by KingTren"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("forgebanner")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._tf, self._bf = _font(31, True), _font(13, False, True)
        tw = QFontMetricsF(self._tf).horizontalAdvance(self.TITLE)
        self._w = int(52 + tw + 14)
        self.setFixedSize(self._w, 62)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def paintEvent(self, ev):
        from wurmcompanion.core.gui.icons import _glyph
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        tfm = QFontMetricsF(self._tf)
        tw = tfm.horizontalAdvance(self.TITLE)
        x0, base = 52.0, 36.0
        # anvil emblem with ember glow and a few sparks
        a = 38.0
        ax, ay = 4.0, 12.0
        p.save(); p.translate(ax, ay)
        p.save(); p.translate(-2, -2); p.scale((a + 4) / a, (a + 4) / a)
        _glyph("anvil", p, a, QColor(232, 115, 28, 90)); p.restore()
        sg = QLinearGradient(0, 0, 0, a)
        sg.setColorAt(0.0, QColor("#e9e4d8")); sg.setColorAt(0.45, QColor("#a39e93")); sg.setColorAt(1.0, QColor("#4b4741"))
        _glyph("anvil", p, a, QBrush(sg)); p.restore()
        p.setPen(Qt.NoPen)
        for dx, dy, r, al in ((22, 9, 1.8, 230), (29, 5, 1.3, 190), (16, 5, 1.1, 170), (34, 12, 1.0, 150)):
            p.setBrush(QColor(255, 170, 70, al)); p.drawEllipse(QPointF(ax + dx, dy), r, r)
        # title
        path = QPainterPath()
        path.addText(x0, base, self._tf, self.TITLE)
        for wdt, al in ((10, 22), (7, 34), (4, 55)):
            p.strokePath(path, QPen(QColor(232, 115, 28, al), wdt, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.save(); p.translate(0, 2.0)
        p.strokePath(path, QPen(QColor(0, 0, 0, 200), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.restore()
        p.strokePath(path, QPen(QColor("#0a0908"), 3.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        g = QLinearGradient(0, base - tfm.ascent(), 0, base + tfm.descent())
        for pos, col in ((0.0, "#f3efe5"), (0.40, "#c4beb1"), (0.52, "#7f7a70"), (0.80, "#6d5f52"), (1.0, "#b5683a")):
            g.setColorAt(pos, QColor(col))
        p.fillPath(path, QBrush(g))
        p.strokePath(path, QPen(QColor(255, 255, 255, 40), 0.8))
        # byline between two ember rules
        p.setFont(self._bf)
        bfm = QFontMetricsF(self._bf)
        bw = bfm.horizontalAdvance(self.BYLINE)
        cx = x0 + tw / 2.0
        by = 56.0
        bx = cx - bw / 2.0
        p.setPen(QColor("#2a1204")); p.drawText(QPointF(bx + 1, by + 1), self.BYLINE)
        p.setPen(QColor("#f0b46a")); p.drawText(QPointF(bx, by), self.BYLINE)
        ly = by - bfm.ascent() * 0.38
        for x1, x2 in ((x0 + 6, bx - 12), (bx + bw + 12, x0 + tw - 6)):
            lg = QLinearGradient(x1, 0, x2, 0)
            left = x1 < bx
            lg.setColorAt(0.0, QColor(232, 115, 28, 0 if left else 210)); lg.setColorAt(1.0, QColor(232, 115, 28, 210 if left else 0))
            p.setPen(QPen(QBrush(lg), 1.4)); p.drawLine(QPointF(x1, ly), QPointF(x2, ly))
        p.setPen(Qt.NoPen); p.setBrush(QColor("#e8731c"))
        for dx in (bx - 8, bx + bw + 8):
            d = QPainterPath(QPointF(dx, ly - 3)); d.lineTo(dx + 3, ly); d.lineTo(dx, ly + 3); d.lineTo(dx - 3, ly); d.closeSubpath()
            p.drawPath(d)
        p.end()


class ForgeHeader(QFrame):
    """The iron header strip: rivets at both ends and a thin glowing ember line along its lower edge."""

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if not _is_forge():
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, 0)
        g.setColorAt(0.0, QColor(232, 115, 28, 0)); g.setColorAt(0.5, QColor(232, 115, 28, 190)); g.setColorAt(1.0, QColor(232, 115, 28, 0))
        p.setPen(QPen(QBrush(g), 1.6)); p.drawLine(QPointF(0, h - 4.5), QPointF(w, h - 4.5))
        for cx in (7, w - 7):
            for cy in (10, h - 12):
                rivet(p, cx, cy, 2.8)
        p.end()


class ForgeCentral(QWidget):
    """The window surround (iron texture from the style sheet) with rivets along the frame around the tab pages."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("central")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.wrap = None

    def paintEvent(self, ev):
        opt = QStyleOption(); opt.initFrom(self)
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, opt, p, self)
        w = self.wrap
        if w is not None and _is_forge() and w.isVisible():
            p.setRenderHints(QPainter.Antialiasing)
            g = w.geometry()
            if g.left() >= 8:
                top, last = g.top() + 36, g.bottom()
                y = top
                while y < last:
                    rivet(p, g.left() / 2.0, y, 2.9); rivet(p, g.right() + (self.width() - g.right()) / 2.0, y, 2.9)
                    y += 96
                x = g.left() + 30
                by = g.bottom() + (self.height() - g.bottom()) / 2.0
                while x < g.right() - 20:
                    rivet(p, x, by, 2.9)
                    x += 96
        p.end()
