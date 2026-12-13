"""Central QSS theme and palette (0.4.5).

Two looks, same widget object names:

* ``fantasy`` (default) — dark-fantasy forge: near-black panels, warm amber / forge-orange accents, subtle glow
  on the Start button, stamina-style progress bars.
* ``classic`` — the previous 0.4.4 dark theme, kept as a Settings fallback.

``set_theme`` / ``apply`` mutate the module-level colour constants and ``QSS`` so existing ``theme.ACCENT`` lookups
pick up the active palette.
"""
from __future__ import annotations

from typing import Optional

# Default (fantasy) constants — overwritten by set_theme; imported by name at call time via `theme.ACCENT`.
BG = "#08090c"
PANEL = "#12141a"
PANEL2 = "#1a1d26"
BORDER = "#2c261c"
TEXT = "#f0eadc"
MUTED = "#9a907c"
ACCENT = "#f0a84b"       # warm forge amber
ACCENT_DIM = "#a86b28"
GOOD = "#5ed39a"
WARN = "#f0c14d"
BAD = "#e25555"
INFO = "#6bb0e8"
FORGE = "#e07a32"
LIGHT_DIM = "#9a907c"    # dim text on dark surfaces (equals MUTED except in the Forge look)
LIGHT = "#f0eadc"        # text colour for dark surfaces (equals TEXT except in the Forge look, where TEXT is ink on parchment)

STATE_COLORS = {"Running": GOOD, "Paused": WARN, "Stopped": MUTED, "Idle": MUTED, "Error": BAD, "Monitoring": INFO}
TASK_COLORS = {"digging": "#9a7b4f", "crafting": "#c98b5b", "smithing": "#e0674f", "mining": "#7a9cc6", "improving": "#e3a652"}

CURRENT = "modern"

_CLASSIC = dict(
    BG="#0e1014", PANEL="#161a21", PANEL2="#1c212b", BORDER="#262c38", TEXT="#e6e9ef", MUTED="#8a93a6",
    ACCENT="#e3a652", ACCENT_DIM="#8c6a35", GOOD="#58c48a", WARN="#e8c15a", BAD="#e5636b", INFO="#5aa9e6",
    FORGE="#e3a652", INPUT="#11141a", FEED="#0b0d11", HOVER="#222836",
)
_FANTASY = dict(
    BG="#08090c", PANEL="#12141a", PANEL2="#1a1d26", BORDER="#2c261c", TEXT="#f0eadc", MUTED="#9a907c",
    ACCENT="#f0a84b", ACCENT_DIM="#a86b28", GOOD="#5ed39a", WARN="#f0c14d", BAD="#e25555", INFO="#6bb0e8",
    FORGE="#e07a32", INPUT="#0c0d11", FEED="#07080b", HOVER="#241c12",
)

_MODERN = dict(
    BG="#0f1115", PANEL="#16191f", PANEL2="#1c2027", BORDER="#2a2f38", TEXT="#e6e8ec", MUTED="#8b93a1",
    ACCENT="#4f9cf0", ACCENT_DIM="#2f5f94", GOOD="#4cc38a", WARN="#e0b050", BAD="#e5646e", INFO="#4f9cf0",
    FORGE="#4f9cf0", INPUT="#12151a", FEED="#0c0e12", HOVER="#22272f", ALT="#191d23",
)


def _qss(p: dict, variant: str) -> str:
    start_extra = stop_extra = header_extra = tab_extra = ""
    if variant == "forge":
        from wurmcompanion.core.gui import forge
        return forge.qss(p)
    if variant == "modern":
        return _qss_modern(p)
    if variant == "fantasy":
        start_extra = f"""
QPushButton#start {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f3c56e, stop:0.45 #e3942a, stop:1 #c pen);
}}
""".replace("c pen", "c46e1c") + f"""
QPushButton#start {{
    color: #1a1004; border: 1px solid #ffd789; font-weight: 800; font-size: 15px; padding: 12px 28px;
}}
QPushButton#start:hover {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffe09a, stop:1 #f0a84b); }}
QPushButton#stop {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ef6b6b, stop:1 #b3261e);
    color: #fff5f5; border: 1px solid #ff8a80; font-weight: 800; font-size: 15px; padding: 12px 24px;
}}
QPushButton#stop:hover {{ background: #e53935; }}
QFrame#header {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1a1712, stop:1 #12110e);
    border-bottom: 1px solid {p['ACCENT_DIM']}; }}
"""
        header_extra = ""
        tab_extra = f"""
QTabWidget#maintabs > QTabBar::tab {{
    background: transparent; color: {p['MUTED']}; padding: 8px 20px; margin: 4px 2px 0 8px;
    border: none; border-bottom: 2px solid transparent; font-weight: 700; font-size: 13px;
}}
QTabWidget#maintabs > QTabBar::tab:selected {{
    color: {p['ACCENT']}; border-bottom: 2px solid {p['ACCENT']}; background: transparent;
}}
QTabWidget#maintabs > QTabBar::tab:hover {{ color: {p['TEXT']}; }}
"""
    else:
        start_extra = f"""
QPushButton#start {{ background: {p['GOOD']}; color: #07130d; border: none; font-weight: 700; font-size: 14px; padding: 11px 26px; }}
QPushButton#start:hover {{ background: #6fd9a0; }}
QPushButton#stop {{ background: {p['BAD']}; color: #1c0709; border: none; font-weight: 700; font-size: 14px; padding: 11px 22px; }}
QPushButton#stop:hover {{ background: #ef7a80; }}
QFrame#header {{ background: {p['PANEL']}; border-bottom: 1px solid {p['BORDER']}; }}
QTabWidget#maintabs > QTabBar::tab {{ padding: 6px 22px; margin-left: 18px; margin-top: 6px; font-weight: 600; }}
QTabWidget#maintabs > QTabBar::tab:selected {{ color: {p['ACCENT']}; }}
"""

    return f"""
* {{ font-family: "Segoe UI", "Helvetica Neue", "Inter", "Noto Sans", "DejaVu Sans", sans-serif; font-size: 13px; color: {p['TEXT']}; }}
QMainWindow, QDialog, QWizard, QWizardPage {{ background: {p['BG']}; }}
QWidget#central {{ background: {p['BG']}; }}
QLabel {{ background: transparent; }}
QLabel#muted, QLabel[role="muted"] {{ color: {p['MUTED']}; }}
QLabel#h1 {{ font-size: 22px; font-weight: 600; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
QLabel#appname {{ font-size: 16px; font-weight: 700; letter-spacing: 0.5px; }}
QFrame#panel, QFrame#card {{ background: {p['PANEL']}; border: 1px solid {p['BORDER']}; border-radius: 12px; }}
QFrame#statcard {{ background: {p['PANEL2']}; border: 1px solid {p['BORDER']}; border-radius: 10px; }}
QLabel#statvalue {{ font-size: 22px; font-weight: 700; }}
QLabel#statlabel {{ color: {p['MUTED']}; font-size: 11px; text-transform: uppercase; letter-spacing: 0.6px; }}
QLabel#action {{ font-size: 16px; font-weight: 600; }}
QLabel#pill {{ border-radius: 11px; padding: 4px 14px; }}
QLabel#badge {{ border-radius: 9px; padding: 2px 10px; }}
QLabel#currency {{ color: {p['ACCENT']}; padding: 2px 8px; }}

QListWidget#tasks {{ background: transparent; border: none; outline: 0; }}
QListWidget#tasks::item {{ background: {p['PANEL']}; border: 1px solid {p['BORDER']}; border-radius: 10px;
    padding: 12px 14px; margin: 3px 0; }}
QListWidget#tasks::item:hover {{ background: {p['PANEL2']}; }}
QListWidget#tasks::item:selected {{ background: {p['PANEL2']}; border: 1px solid {p['ACCENT']}; color: {p['TEXT']}; }}

QPushButton {{ background: {p['PANEL2']}; border: 1px solid {p['BORDER']}; border-radius: 8px; padding: 8px 16px; }}
QPushButton:hover {{ border-color: {p['ACCENT_DIM']}; background: {p['HOVER']}; }}
QPushButton:disabled {{ color: #5b6376; background: {p['PANEL']}; }}
QPushButton#start:disabled {{ background: #27402f; color: #5f7a68; border: 1px solid #27402f; }}
QPushButton#pause {{ background: {p['WARN']}; color: #1a1405; border: none; font-weight: 700; font-size: 14px; padding: 11px 22px; }}
QPushButton#pause:disabled {{ background: #3f3a22; color: #7b7552; }}
QPushButton#stop:disabled {{ background: #45252a; color: #86595e; border: 1px solid #45252a; }}
QPushButton#link {{ background: transparent; border: none; color: {p['ACCENT']}; padding: 4px 8px; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#iconbtn {{ padding: 6px 8px; min-width: 32px; }}
QWidget#deliverybuttons {{ background: transparent; }}
QPushButton#deliverybtn {{ padding: 2px 10px; min-height: 16px; }}
QPushButton#deliverybtn:checked {{ background: {p['ACCENT']}; color: {p['PANEL']}; border-color: {p['ACCENT']}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {p['INPUT']}; border: 1px solid {p['BORDER']}; border-radius: 7px; padding: 6px 8px;
    selection-background-color: {p['ACCENT_DIM']}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {p['ACCENT']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {p['PANEL2']}; border: 1px solid {p['BORDER']};
    selection-background-color: {p['ACCENT_DIM']}; color: {p['TEXT']}; }}
QPlainTextEdit#feed {{ font-family: "Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono", monospace; font-size: 12px;
    color: #c4cad8; background: {p['FEED']}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid {p['BORDER']}; background: {p['INPUT']}; }}
QCheckBox::indicator:checked {{ background: {p['ACCENT']}; border-color: {p['ACCENT']}; }}
QRadioButton {{ spacing: 8px; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 9px; border: 1px solid {p['BORDER']}; background: {p['INPUT']}; }}
QRadioButton::indicator:checked {{ background: {p['ACCENT']}; border: 4px solid {p['INPUT']}; outline: 1px solid {p['ACCENT']}; }}

QTableWidget {{ background: transparent; border: none; gridline-color: transparent; }}
QHeaderView::section {{ background: transparent; border: none; color: {p['MUTED']}; padding: 4px; font-size: 11px; text-transform: uppercase; }}
QTableWidget::item {{ padding: 4px; border-bottom: 1px solid {p['BORDER']}; }}
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{ border: none; background: transparent; }}
QHeaderView {{ background: transparent; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QTableWidget QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2b3242; border-radius: 4px; min-height: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QStatusBar {{ background: {p['PANEL']}; color: {p['MUTED']}; border-top: 1px solid {p['BORDER']}; }}
QToolTip {{ background: {p['PANEL2']}; color: {p['TEXT']}; border: 1px solid {p['BORDER']}; padding: 6px; }}
QGroupBox {{ background: {p['PANEL']}; border: 1px solid {p['BORDER']}; border-radius: 12px; margin-top: 16px;
    padding: 16px 12px 10px 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 6px; color: {p['ACCENT']}; font-weight: 700; }}

QProgressBar, QProgressBar#stamina, QProgressBar#popbar {{
    background: {p['INPUT']}; border: 1px solid {p['BORDER']}; border-radius: 5px; min-height: 10px; max-height: 12px;
    text-align: center;
}}
QProgressBar::chunk, QProgressBar#stamina::chunk {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1f6b44, stop:0.5 {p['GOOD']}, stop:1 #c6e86a);
    border-radius: 4px;
}}
QProgressBar#popbar::chunk {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {p['ACCENT_DIM']}, stop:1 {p['ACCENT']});
    border-radius: 4px;
}}

QTabWidget::pane {{ border: 1px solid {p['BORDER']}; border-radius: 10px; background: {p['PANEL']}; top: -1px; }}
QTabWidget > QWidget {{ background: transparent; }}
QTabWidget#maintabs::pane {{ border: 0; background: {p['BG']}; }}
QTabBar::tab {{ background: {p['PANEL2']}; color: {p['MUTED']}; padding: 8px 16px; border: 1px solid {p['BORDER']};
    border-bottom: none; border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 3px; }}
QTabBar::tab:selected {{ background: {p['PANEL']}; color: {p['TEXT']}; }}
QPlainTextEdit {{ background: {p['PANEL2']}; color: {p['TEXT']}; border: 1px solid {p['BORDER']}; border-radius: 8px;
    font-family: Consolas, Menlo, "DejaVu Sans Mono", monospace; }}
{start_extra}
{tab_extra}
{header_extra}
"""


def _qss_modern(p: dict) -> str:
    """Modern, restrained look: neutral dark surfaces, one accent, flat controls, 8 px spacing grid."""
    return f"""
* {{ font-family: "Segoe UI", "Helvetica Neue", "Inter", "Noto Sans", "DejaVu Sans", sans-serif; font-size: 13px; color: {p['TEXT']}; }}
QMainWindow, QDialog, QWizard, QWizardPage {{ background: {p['BG']}; }}
QWidget#central {{ background: {p['BG']}; }}
QLabel {{ background: transparent; }}
QLabel#muted, QLabel[role="muted"] {{ color: {p['MUTED']}; font-size: 12px; }}
QLabel#h1 {{ font-size: 20px; font-weight: 600; }}
QLabel#h2, QLabel#section {{ font-size: 14px; font-weight: 600; }}
QLabel#appname {{ font-size: 14px; font-weight: 600; letter-spacing: 0.8px; }}
QFrame#header {{ background: {p['BG']}; border-bottom: 1px solid {p['BORDER']}; }}
QFrame#panel, QFrame#card, QFrame#statcard {{ background: {p['PANEL']}; border: 1px solid {p['BORDER']}; border-radius: 8px; }}
QLabel#cardValue, QLabel#statvalue {{ font-size: 20px; font-weight: 600; }}
QLabel#statlabel {{ color: {p['MUTED']}; font-size: 11px; }}
QLabel#action {{ font-size: 15px; font-weight: 600; }}
QLabel#pill {{ border-radius: 10px; padding: 2px 10px; }}
QLabel#badge {{ border-radius: 8px; padding: 2px 8px; }}
QLabel#currency {{ color: {p['TEXT']}; padding: 2px 8px; }}

QListWidget#tasks {{ background: transparent; border: none; outline: 0; }}
QListWidget#tasks::item {{ background: {p['PANEL']}; border: 1px solid {p['BORDER']}; border-radius: 8px;
    padding: 10px 12px; margin: 4px 0; }}
QListWidget#tasks::item:hover {{ background: {p['PANEL2']}; }}
QListWidget#tasks::item:selected {{ background: {p['PANEL2']}; border: 1px solid {p['ACCENT']}; color: {p['TEXT']}; }}

QPushButton {{ background: {p['PANEL2']}; border: 1px solid {p['BORDER']}; border-radius: 6px; padding: 6px 12px; min-height: 18px; }}
QPushButton:hover {{ background: {p['HOVER']}; border-color: #3a414d; }}
QPushButton:pressed {{ background: {p['PANEL']}; }}
QPushButton:disabled {{ color: #5b6370; background: {p['PANEL']}; }}
QPushButton#start {{ background: {p['ACCENT']}; color: #ffffff; border: 1px solid {p['ACCENT']}; font-weight: 600; padding: 8px 20px; }}
QPushButton#start:hover {{ background: #6aabf3; }}
QPushButton#stop {{ background: {p['PANEL2']}; color: {p['BAD']}; border: 1px solid {p['BORDER']}; font-weight: 600; padding: 8px 16px; }}
QPushButton#pause {{ background: {p['PANEL2']}; color: {p['WARN']}; border: 1px solid {p['BORDER']}; font-weight: 600; padding: 8px 16px; }}
QPushButton#start:disabled, QPushButton#stop:disabled, QPushButton#pause:disabled {{ color: #5b6370; background: {p['PANEL']}; border-color: {p['BORDER']}; }}
QPushButton#link {{ background: transparent; border: none; color: {p['ACCENT']}; padding: 4px 8px; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#iconbtn {{ padding: 4px 8px; min-width: 28px; }}
QWidget#deliverybuttons {{ background: transparent; }}
QPushButton#deliverybtn {{ padding: 2px 10px; min-height: 16px; }}
QPushButton#deliverybtn:checked {{ background: {p['ACCENT']}; color: {p['PANEL']}; border-color: {p['ACCENT']}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {p['INPUT']}; border: 1px solid {p['BORDER']}; border-radius: 6px; padding: 5px 8px; min-height: 18px;
    selection-background-color: {p['ACCENT_DIM']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {p['ACCENT']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {p['PANEL2']}; border: 1px solid {p['BORDER']};
    selection-background-color: {p['ACCENT_DIM']}; color: {p['TEXT']}; outline: 0; }}
QPlainTextEdit#feed {{ font-family: "Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono", monospace; font-size: 12px;
    color: #c4cad4; background: {p['FEED']}; }}
QPlainTextEdit {{ background: {p['INPUT']}; color: {p['TEXT']}; border: 1px solid {p['BORDER']}; border-radius: 6px;
    font-family: Consolas, Menlo, "DejaVu Sans Mono", monospace; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #3a414d; background: {p['INPUT']}; }}
QCheckBox::indicator:checked {{ background: {p['ACCENT']}; border-color: {p['ACCENT']}; }}
QRadioButton {{ spacing: 8px; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid #3a414d; background: {p['INPUT']}; }}
QRadioButton::indicator:checked {{ background: {p['ACCENT']}; border: 4px solid {p['INPUT']}; outline: 1px solid {p['ACCENT']}; }}

QTableWidget, QTableView {{ background: {p['PANEL']}; alternate-background-color: {p['ALT']}; border: 1px solid {p['BORDER']};
    border-radius: 6px; gridline-color: transparent; outline: 0; }}
QHeaderView::section {{ background: {p['PANEL2']}; border: none; border-bottom: 1px solid {p['BORDER']}; color: {p['MUTED']};
    padding: 6px 8px; font-size: 11px; font-weight: 600; text-transform: uppercase; }}
QTableWidget::item, QTableView::item {{ padding: 4px 8px; border: none; }}
QTableWidget::item:selected, QTableView::item:selected {{ background: #23344a; color: {p['TEXT']}; }}
QListWidget {{ background: {p['PANEL']}; border: 1px solid {p['BORDER']}; border-radius: 6px; padding: 4px; outline: 0; }}
QListWidget::item {{ padding: 3px 6px; border-radius: 4px; }}
QListWidget::item:selected {{ background: #23344a; color: {p['TEXT']}; }}
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{ border: none; background: transparent; }}
QHeaderView {{ background: transparent; }}
QTableCornerButton::section {{ background: {p['PANEL2']}; border: none; }}
QTableWidget QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: #333a45; border-radius: 4px; min-height: 28px; min-width: 28px; }}
QScrollBar::handle:hover {{ background: #434b58; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QStatusBar {{ background: {p['BG']}; color: {p['MUTED']}; border-top: 1px solid {p['BORDER']}; font-size: 12px; }}
QToolTip {{ background: {p['PANEL2']}; color: {p['TEXT']}; border: 1px solid {p['BORDER']}; padding: 6px; }}
QGroupBox {{ background: {p['PANEL']}; border: 1px solid {p['BORDER']}; border-radius: 8px; margin-top: 16px;
    padding: 12px 12px 8px 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {p['MUTED']}; font-weight: 600; }}
QSplitter::handle {{ background: transparent; }}

QProgressBar, QProgressBar#stamina, QProgressBar#popbar {{
    background: {p['INPUT']}; border: none; border-radius: 4px; min-height: 8px; max-height: 8px; text-align: center;
}}
QProgressBar::chunk, QProgressBar#stamina::chunk, QProgressBar#popbar::chunk {{ background: {p['ACCENT']}; border-radius: 4px; }}

QTabWidget::pane {{ border: 1px solid {p['BORDER']}; border-radius: 8px; background: {p['PANEL']}; top: -1px; }}
QTabWidget > QWidget {{ background: transparent; }}
QTabWidget#maintabs::pane {{ border: 0; background: {p['BG']}; }}
QTabBar::tab {{ background: transparent; color: {p['MUTED']}; padding: 6px 12px; border: none; border-radius: 6px;
    margin: 4px 2px; }}
QTabBar::tab:selected {{ background: {p['PANEL2']}; color: {p['TEXT']}; }}
QTabBar::tab:hover:!selected {{ color: {p['TEXT']}; background: {p['PANEL']}; }}
QTabWidget#maintabs > QTabBar::tab {{
    background: transparent; color: {p['MUTED']}; padding: 8px 16px; margin: 0 2px 0 4px;
    border: none; border-bottom: 2px solid transparent; border-radius: 0; font-weight: 600; font-size: 13px;
}}
QTabWidget#maintabs > QTabBar::tab:selected {{ color: {p['TEXT']}; border-bottom: 2px solid {p['ACCENT']}; background: transparent; }}
QTabWidget#maintabs > QTabBar::tab:hover {{ color: {p['TEXT']}; }}
"""


QSS = _qss(_MODERN, "modern")


def _install(name: str, pal: dict):
    g = globals()
    g["CURRENT"] = name
    for k, v in pal.items():
        if k in ("INPUT", "FEED", "HOVER", "ALT"):
            continue
        g[k] = v
    g["LIGHT"] = pal.get("LIGHT", pal["TEXT"])
    g["LIGHT_DIM"] = pal.get("LIGHT_DIM", pal["MUTED"])
    g["STATE_COLORS"] = {"Running": pal["GOOD"], "Paused": pal["WARN"], "Stopped": pal["MUTED"],
                         "Idle": pal["MUTED"], "Error": pal["BAD"], "Monitoring": pal["INFO"]}
    g["QSS"] = _qss(pal, name)


def _forge_palette() -> dict:
    from wurmcompanion.core.gui import forge
    return forge.PALETTE


THEMES = ("forge", "modern", "fantasy", "classic")
_PALETTES = {"modern": _MODERN, "fantasy": _FANTASY, "classic": _CLASSIC}


def _pal(name: str) -> dict:
    return _forge_palette() if name == "forge" else _PALETTES[name]


def badge_style() -> str:
    """Inline style of the READ-ONLY badge in the header."""
    if CURRENT == "forge":
        from wurmcompanion.core.gui import forge
        return forge.badge_style()
    return "background:%s33; color:%s;" % (GOOD, GOOD)


def logstrip_qss() -> str:
    """Style of the log source strip under the header."""
    if CURRENT == "forge":
        from wurmcompanion.core.gui import forge
        return forge.logstrip_qss()
    return "QFrame#logsource { background:%s; border-bottom:1px solid %s; }" % (PANEL, BORDER)


def stylesheet(name: str = "") -> str:
    name = (name or CURRENT or "forge").lower()
    if name not in THEMES:
        name = "forge"
    return _qss(_pal(name), name)


def set_theme(name: str = "forge") -> str:
    name = (name or "forge").lower()
    if name not in THEMES:
        name = "forge"
    _install(name, _pal(name))
    return name


def apply(app, name: Optional[str] = None) -> str:
    """Apply a theme to a QApplication (or any widget that accepts setStyleSheet).  Returns the name used."""
    used = set_theme(name or CURRENT)
    if app is not None:
        app.setStyleSheet(QSS)
    return used


# initialise module-level constants to the default (Forge) palette
set_theme("forge")
