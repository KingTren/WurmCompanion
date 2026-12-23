"""Wurm Companion main window: header and the five read-only tabs (Info, Map, Deed, Tools, Journal).

The tabs are built on first open; this window only reads and never sends input to the game."""
from __future__ import annotations

import os
import sys
import time

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtWidgets import (QTableView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QPushButton, QScrollArea, QSizePolicy, QTabWidget, QVBoxLayout, QWidget)

from wurmcompanion.core import paths
from wurmcompanion.core.gui import theme
from wurmcompanion.core.gui.forge import ForgeBanner, ForgeCentral, ForgeHeader
from wurmcompanion.core.gui.widgets import _px

from . import TITLE, __version__

TAB_NAMES = ("Info", "Map", "Cave Map", "Deed", "Tools", "Journal", "Animal Husbandry")


def assets_dir() -> str:
    """The companion's own icon folder (bundled as 'wc_assets' in the exe)."""
    base = paths.resource_dir()
    for cand in (os.path.join(base, "wc_assets"), os.path.join(base, "wurmcompanion", "assets")):
        if os.path.isdir(cand):
            return cand
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


class SettingsDialog(QDialog):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("%s - Settings" % TITLE)
        s = ctl.settings
        v = QVBoxLayout(self)
        note = QLabel("Wurm Companion only reads your game logs and public web pages.")
        note.setWordWrap(True); note.setObjectName("muted")
        v.addWidget(note)
        from wurmcompanion.core.gui.log_source import LogSourcePanel
        self.log_source = LogSourcePanel(ctl, compact=False)
        v.addWidget(self.log_source)
        self.log_source.folder.setMinimumWidth(330)
        form = QFormLayout()
        self.c_mute = QCheckBox("Mute all sounds (timers and alerts)"); self.c_mute.setChecked(s.mute_sounds)
        self.c_sound = QCheckBox("Play a sound for timers and log alerts"); self.c_sound.setChecked(s.tools_sound)
        self.c_back = QCheckBox("Read old _Skills logs into the skill history on start"); self.c_back.setChecked(s.tools_backfill)
        self.c_ore = QCheckBox("Count mined ore at the 'I'm here' tile on the Map"); self.c_ore.setChecked(s.map_mined_ore)
        self.theme = QComboBox(); self.theme.addItems(["forge", "modern", "fantasy", "classic"])
        i = self.theme.findText(s.ui_theme or "forge")
        self.theme.setCurrentIndex(max(0, i))
        for w in (self.c_mute, self.c_sound, self.c_back, self.c_ore):
            form.addRow(w)
        form.addRow("Look", self.theme)
        v.addLayout(form)
        self.c_upd = QCheckBox("Check for updates on launch (asks before installing anything)"); self.c_upd.setChecked(s.update_check_on_launch)
        urow = QHBoxLayout()
        self.b_check = QPushButton("Check now"); self.upd_status = QLabel(""); self.upd_status.setObjectName("muted")
        self.upd_status.setWordWrap(True)
        urow.addWidget(self.c_upd); urow.addWidget(self.b_check); urow.addWidget(self.upd_status, 1)
        v.addLayout(urow)
        self.updates = getattr(parent, "updates", None)
        if self.updates is None:
            from wurmcompanion.core.gui.update_dialog import UpdateController
            self.updates = UpdateController(ctl, parent)
        self.updates.status.connect(self.upd_status.setText)
        self.b_check.clicked.connect(self._check_now)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.setMinimumWidth(900)

    def _check_now(self):
        self.upd_status.setText("Checking...")
        if not self.updates.check_now():
            self.upd_status.setText("A check is already running.")

    def accept(self):
        s = self.ctl.settings
        s.update_check_on_launch = self.c_upd.isChecked()
        s.mute_sounds, s.tools_sound = self.c_mute.isChecked(), self.c_sound.isChecked()
        s.tools_backfill, s.map_mined_ore = self.c_back.isChecked(), self.c_ore.isChecked()
        s.ui_theme = self.theme.currentText()
        from wurmcompanion.core import alarm
        alarm.set_muted(s.mute_sounds)
        self.ctl.save()
        try:
            from PySide6.QtWidgets import QApplication
            theme.apply(QApplication.instance(), s.ui_theme)
        except Exception:
            pass
        super().accept()


class FirstRunDialog(QDialog):
    """First start: ask for the Wurm folder and the character whose logs to read.  Nothing is guessed silently."""

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("%s - Setup" % TITLE)
        s = ctl.settings
        v = QVBoxLayout(self)
        note = QLabel("Welcome to Wurm Companion. Choose your Wurm folder (the one that contains 'players') and the character "
                      "whose logs you want to read. You can change both later under Settings > Log source. "
                      "Wurm Companion only reads files and public web pages; it never sends input to the game.")
        note.setWordWrap(True)
        v.addWidget(note)
        from wurmcompanion.core.deed_export_help import FIRSTRUN_TIP
        tip = QLabel(FIRSTRUN_TIP)
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        v.addWidget(tip)
        form = QFormLayout()
        row = QHBoxLayout()
        self.folder = QLineEdit(s.wurm_dir or "")
        self.folder.setPlaceholderText("Wurm folder (contains 'players')")
        b = QPushButton("Browse...")
        b.clicked.connect(self._browse)
        row.addWidget(self.folder, 1); row.addWidget(b)
        rw = QWidget(); rw.setLayout(row)
        self.character = QComboBox(); self.character.setEditable(False)
        form.addRow("Wurm folder", rw)
        form.addRow("Character", self.character)
        v.addLayout(form)
        self.status = QLabel(""); self.status.setObjectName("muted"); self.status.setWordWrap(True)
        v.addWidget(self.status)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Start")
        bb.button(QDialogButtonBox.Cancel).setText("Later")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.setMinimumWidth(560)
        self.folder.textChanged.connect(lambda _: self._fill_characters())
        self._fill_characters(s.character)

    def _browse(self):
        from PySide6.QtWidgets import QFileDialog
        start = self.folder.text().strip() or os.path.expanduser("~")
        d = QFileDialog.getExistingDirectory(self, "Choose your Wurm folder (the one that contains 'players')", start)
        if d:
            self.folder.setText(d)

    def _fill_characters(self, select: str = ""):
        cur = select or self.character.currentText()
        self.character.clear()
        d = self.folder.text().strip().strip('"')
        names = []
        try:
            from wurmcompanion.core import discovery
            if d and os.path.isdir(os.path.join(d, "players")):
                names = list(discovery.list_characters(d))
        except Exception:
            names = []
        if len(names) != 1 and not (cur and cur in names):
            self.character.addItem("")                  # nothing is picked for the user when there is a choice
        self.character.addItems(names)
        if cur and cur in names:
            self.character.setCurrentText(cur)
        elif len(names) != 1:
            self.character.setCurrentIndex(0)
        if not d:
            self.status.setText("")
        elif not os.path.isdir(os.path.join(d, "players")):
            self.status.setText("That folder has no 'players' folder. Choose the Wurm folder itself.")
        elif not names:
            self.status.setText("No character folders found in players.")
        else:
            self.status.setText("%d character%s found." % (len(names), "" if len(names) == 1 else "s"))

    def accept(self):
        d = self.folder.text().strip().strip('"')
        ch = self.character.currentText().strip()
        if d and ch and hasattr(self.ctl, "switch_log_source"):
            self.ctl.switch_log_source(d, ch)
        elif d:
            self.ctl.settings.wurm_dir = d
            self.ctl.save()
        super().accept()


class CompanionWindow(QMainWindow):
    tools_signal = Signal(str, str)                 # timer / alert text, emitted from any thread, handled on the GUI thread

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("%s  -  read-only Wurm Online tools" % TITLE)
        self.resize(1260, 800)
        self.setMinimumSize(1100, 700)
        central = ForgeCentral()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        root.addWidget(self._header())

        self.tabs = QTabWidget(); self.tabs.setObjectName("maintabs"); self.tabs.setDocumentMode(True)
        self.tabs_wrap = QWidget()                  # gives the Forge look an iron frame around the pages
        QVBoxLayout(self.tabs_wrap).setContentsMargins(0, 0, 0, 0)
        self.tabs_wrap.layout().addWidget(self.tabs)
        central.wrap = self.tabs_wrap
        self.holders = {}
        for name in TAB_NAMES:
            h = QWidget(); h.setObjectName(name.lower().replace(" ", "") + "holder")
            m = (12, 10, 12, 10) if name not in ("Map", "Cave Map") else (0, 0, 0, 0)
            QVBoxLayout(h).setContentsMargins(*m)
            self.holders[name] = h
            self.tabs.addTab(h, name)
        self.info_tab = self.map_tab = self.cavemap_tab = self.deed_tab = self.tools_tab = self.journal_tab = self.husbandry_tab = None
        from wurmcompanion.core.gui.update_dialog import UpdateController
        self.updates = UpdateController(ctl, self)
        self.tabs.currentChanged.connect(self._tab_changed)
        root.addWidget(self.tabs_wrap, 1)
        self._look_applied = ""
        self._apply_look()

        self.statusBar().showMessage("Ready - Wurm Companion only reads; it never sends input to the game.")
        ctl_tools = getattr(ctl, "tools", None)
        if ctl_tools is not None:
            self.tools_signal.connect(self._on_tools_alert)
            ctl_tools.listeners.append(self.tools_signal.emit)
        self.tray = None
        self.timer = QTimer(self); self.timer.timeout.connect(self._tick); self.timer.start(1000)
        self._tick()
        QTimer.singleShot(0, lambda: self._tab_changed(self.tabs.currentIndex()))

    # ------------------------------------------------------------------ look
    def _apply_look(self):
        """Things the style sheet cannot do: header banner, frame margins, tab icons (re-run when the look is changed)."""
        forge = theme.CURRENT == "forge"
        self._look_applied = theme.CURRENT
        self.banner.setVisible(forge)
        self.app_icon_lbl.setVisible(not forge)
        self.app_name_lbl.setVisible(not forge)
        self.header_frame.layout().setContentsMargins(*((22, 4, 22, 4) if forge else (22, 12, 22, 12)))
        m = 10 if forge else 0
        self.tabs_wrap.layout().setContentsMargins(m, 0, m, m)
        self.tabs.setDocumentMode(not forge)        # document mode draws no page frame; the Forge look wants the parchment page
        self.ro_badge.setStyleSheet(theme.badge_style())
        for tw in (self.tabs, self.tools_tab, self.journal_tab):
            self._decorate_tabs(tw)
        self.centralWidget().update()
        self._dark_title_bar()

    def _decorate_tabs(self, tw):
        """Tab icons: iron-and-ember glyphs (anvil, pot, banner, quill, ...) in the Forge look, the plain line icons otherwise."""
        if tw is None:
            return
        try:
            from wurmcompanion.core.gui.icons import TAB_GLYPHS, glyph_icon, tab_icon
            forge = theme.CURRENT == "forge"
            main = tw is self.tabs
            tw.setIconSize(QSize(18, 18) if forge else QSize(16, 16))
            for i in range(tw.count()):
                name = tw.tabText(i)
                glyph = TAB_GLYPHS.get(name) or (TAB_GLYPHS.get("Map") if main and name == "Cave Map" else None)
                if forge and glyph:
                    tw.setTabIcon(i, glyph_icon(glyph, "#b3a487", "#2a1204"))
                elif main:
                    line = {"Info": "info", "Map": "map", "Cave Map": "map", "Deed": "deed", "Tools": "tools"}.get(name, "info")
                    tw.setTabIcon(i, tab_icon(line, theme.ACCENT))
                else:
                    tw.setTabIcon(i, QIcon())
        except Exception:
            pass

    def _dark_title_bar(self):
        """Windows 10/11: ask for a dark caption (iron coloured on Windows 11) so the title bar matches the frame."""
        if not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            hwnd = int(self.winId())
            dwm = ctypes.windll.dwmapi
            forge = theme.CURRENT == "forge"
            on = ctypes.c_int(1 if theme.CURRENT != "classic" else 0)
            for attr in (20, 19):
                dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), ctypes.sizeof(on))
            if forge:
                for attr, rgb in ((35, 0x181A1C), (34, 0x103A8A), (36, 0xB8D8E6)):      # caption, border, text (BGR order)
                    c = ctypes.c_int(rgb)
                    dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(c), ctypes.sizeof(c))
        except Exception:
            pass

    def showEvent(self, ev):
        super().showEvent(ev)
        self._dark_title_bar()

    # ------------------------------------------------------------------ tabs
    def _add_character_badge(self, holder: str):
        """A slim coloured strip at the top of a character-specific tab: 'Viewing: <character>'."""
        from PySide6.QtWidgets import QLabel
        badges = self.__dict__.setdefault("_char_badges", {})
        if holder in badges:
            return
        lab = QLabel("")
        lab.setObjectName("characterBadge")
        lab.setFixedHeight(20)
        self.holders[holder].layout().insertWidget(0, lab)
        badges[holder] = lab
        self.refresh_character_badges()

    def refresh_character_badges(self):
        badges = self.__dict__.get("_char_badges", {})
        ctl = self.ctl
        watched = ctl.watched_characters() if hasattr(ctl, "watched_characters") else []
        name = ctl.settings.character
        show = len(watched) > 1 and bool(name)
        col = ctl.character_color(name) if hasattr(ctl, "character_color") else "#1f9e8f"
        for lab in badges.values():
            lab.setVisible(show)
            if show:
                lab.setText("  Viewing: %s  —  character-specific data" % name)
                lab.setStyleSheet("QLabel#characterBadge { border-left: 6px solid %s; background: rgba(0,0,0,18); "
                                  "font-weight: bold; padding-left: 4px; }" % col)

    def _tab_changed(self, idx: int):
        name = TAB_NAMES[idx] if 0 <= idx < len(TAB_NAMES) else ""
        {"Info": self.ensure_info_tab, "Map": self.ensure_map_tab, "Cave Map": self.ensure_cavemap_tab, "Deed": self.ensure_deed_tab, "Tools": self.ensure_tools_tab,
         "Journal": self.ensure_journal_tab,
         "Animal Husbandry": self.ensure_animalhusbandry_tab}.get(name, lambda: None)()

    def ensure_info_tab(self):
        if self.info_tab is None:
            from wurmcompanion.core.gui.info_tab import InfoTab
            self.info_tab = InfoTab(self.ctl, parent=self.holders["Info"])
            # The log-source row above the tabs takes ~90 px; the cards must keep their natural height
            # (a squeezed upkeep form overlapped its rows), so the tab scrolls when the window is short.
            sc = QScrollArea(); sc.setObjectName("infoscroll"); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            sc.setWidget(self.info_tab)
            self.info_scroll = sc
            self.holders["Info"].layout().addWidget(sc)
            self.info_tab.refresh(force=False)
        return self.info_tab

    def ensure_map_tab(self):
        if self.map_tab is None:
            from wurmcompanion.core.gui.map_tab import MapTab
            self.map_tab = MapTab(self.ctl, parent=self.holders["Map"])
            self.holders["Map"].layout().addWidget(self.map_tab)
        return self.map_tab

    def ensure_cavemap_tab(self):
        if self.cavemap_tab is None:
            from wurmcompanion.core.gui.cave_tab import CaveMapTab
            self.cavemap_tab = CaveMapTab(self.ctl, parent=self.holders["Cave Map"])
            self.holders["Cave Map"].layout().addWidget(self.cavemap_tab)
        return self.cavemap_tab

    def show_cavemap(self):
        return self._show("Cave Map")

    def ensure_deed_tab(self):
        if self.deed_tab is None:
            from wurmcompanion.core.gui.deed_tab import DeedTab
            self.deed_tab = DeedTab(self.ctl, parent=self.holders["Deed"])
            self.holders["Deed"].layout().addWidget(self.deed_tab)
            self.deed_tab.deed_loaded.connect(self._deed_loaded)
        return self.deed_tab

    def ensure_tools_tab(self):
        if self.tools_tab is None:
            from wurmcompanion.core.gui.tools_tab import ToolsTab
            self.tools_tab = ToolsTab(self.ctl, parent=self.holders["Tools"])
            self.holders["Tools"].layout().addWidget(self.tools_tab)
            self._add_character_badge("Tools")
            self._decorate_tabs(self.tools_tab)
        return self.tools_tab

    def _show(self, name: str):
        self.tabs.setCurrentWidget(self.holders[name])
        return getattr(self, "ensure_%s_tab" % name.lower().replace(" ", ""))()

    def show_info(self):
        return self._show("Info")

    def show_map(self):
        return self._show("Map")

    def show_deed(self):
        return self._show("Deed")

    def ensure_journal_tab(self):
        if self.journal_tab is None:
            from wurmcompanion.core.gui.journal_tab import JournalTab
            self.journal_tab = JournalTab(self.ctl, parent=self.holders["Journal"])
            self.holders["Journal"].layout().addWidget(self.journal_tab)
            self._add_character_badge("Journal")
            self._decorate_tabs(self.journal_tab)
        return self.journal_tab

    def ensure_animalhusbandry_tab(self):
        if self.husbandry_tab is None:
            from wurmcompanion.core.gui.animal_husbandry_tab import AnimalHusbandryTab
            self.husbandry_tab = AnimalHusbandryTab(self.ctl, parent=self.holders["Animal Husbandry"])
            self.holders["Animal Husbandry"].layout().addWidget(self.husbandry_tab)
            self._add_character_badge("Animal Husbandry")
        return self.husbandry_tab

    def show_husbandry(self):
        return self._show("Animal Husbandry")

    def show_journal(self, page: str = "deliveries"):
        t = self._show("Journal")
        t.show_page(page)
        return t

    def show_tools(self, page: str = "skills"):
        t = self._show("Tools")
        t.show_page(page)
        return t

    def _deed_loaded(self, plan):
        """A deed plan was opened: hand its size to the upkeep calculator (Info tab) if that exists already."""
        if self.info_tab is not None:
            self.info_tab.apply_deed(plan)

    # ------------------------------------------------------------------ header
    def _header(self):
        h = ForgeHeader(); h.setObjectName("header")
        self.header_frame = h
        lay = QHBoxLayout(h)
        lay.setContentsMargins(22, 12, 22, 12)
        ico = QLabel(); ico.setObjectName("appicon")
        ip = os.path.join(assets_dir(), "icon.png")
        if os.path.exists(ip):
            ico.setPixmap(QPixmap(ip).scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        name = QLabel("WURM <span style='color:%s'>COMPANION</span>" % theme.ACCENT)
        name.setObjectName("appname"); name.setTextFormat(Qt.RichText)
        self.app_name_lbl = name
        ver = QLabel("v%s" % __version__); ver.setObjectName("muted")
        self.version_lbl = ver
        self.app_icon_lbl = ico
        self.banner = ForgeBanner()
        lay.addWidget(ico); lay.addWidget(self.banner); lay.addWidget(name); lay.addWidget(ver)
        lay.addSpacing(14)
        self.ro_badge = QLabel("READ-ONLY"); self.ro_badge.setObjectName("badge")
        self.ro_badge.setToolTip("Wurm Companion reads your log files and public web pages only.\nIt never sends a key press, a mouse move or a click.")
        self.ro_badge.setStyleSheet(theme.badge_style())
        self.ro_badge.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self._badge_font(self.ro_badge, 11)
        self._set_badge(self.ro_badge, "READ-ONLY", 20)
        lay.addWidget(self.ro_badge)
        self.char_label = QLabel(""); self.char_label.setObjectName("muted")
        self.char_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.char_label.setMinimumWidth(0)
        lay.addSpacing(10)
        lay.addWidget(self.char_label)
        from wurmcompanion.core.gui.accounts import CharacterSwitcher
        self.accounts = CharacterSwitcher(self.ctl)
        lay.addSpacing(8)
        lay.addWidget(self.accounts)
        lay.addStretch(1)
        self.currency_badge = QLabel("Bank —"); self.currency_badge.setObjectName("currency")
        self.currency_badge.setToolTip("Type /balances in Wurm to update")
        self.currency_badge.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self.currency_badge.setMinimumWidth(140)
        self._currency_full_text = "Bank —"
        self._badge_font(self.currency_badge, 12)
        lay.addWidget(self.currency_badge, 0, Qt.AlignVCenter)
        lay.addSpacing(10)
        b1 = QPushButton("Settings"); b1.clicked.connect(self.open_settings)
        lay.addWidget(b1)
        self.b_settings = b1
        b2 = QPushButton("What's new"); b2.setToolTip("What changed in each version of Wurm Companion")
        b2.clicked.connect(self.open_whats_new)
        lay.insertWidget(lay.indexOf(b1), b2)
        self.b_whats_new = b2
        self._header_ready = True
        return h

    def open_settings(self):
        SettingsDialog(self.ctl, self).exec()

    def open_whats_new(self, after_update: bool = False):
        from wurmcompanion.core.gui.whats_new import WhatsNewDialog
        dlg = WhatsNewDialog(self.ctl, self, after_update=after_update)
        self.whats_new_dialog = dlg
        dlg.exec()
        return dlg

    def whats_new_on_start(self, settings_existed: bool) -> str:
        """Once per new version: open What's new after an update (not on a brand-new install), then remember this version."""
        from wurmcompanion.core import changelog
        s = self.ctl.settings
        action = changelog.startup_action(settings_existed, getattr(s, "whats_new_seen_version", ""),
                                          bool(getattr(s, "whats_new_auto", True)))
        if action in ("show", "record"):
            s.whats_new_seen_version = __version__
            self.ctl.save()
        if action == "show":
            self.open_whats_new(after_update=True)
        return action

    def _badge_font(self, lab, px: int):
        """QSS font-size does not reach sizeHint / fontMetrics before polish; the font is set here (DPI scaled) so metrics and painting agree."""
        f = QFont(lab.font())
        f.setPixelSize(_px(lab, px, 10))
        f.setBold(True)
        lab.setFont(f)

    def _set_badge(self, lab, text: str, pad: int):
        if lab.text() != text:
            lab.setText(text)
        lab.setMinimumWidth(lab.fontMetrics().horizontalAdvance(text) + pad + 8)
        if getattr(self, "_header_ready", False) and lab is not getattr(self, "currency_badge", None):
            self._fit_currency_badge()

    def _header_room(self) -> int:
        """Pixels the header can give to the character name + currency together (window width minus everything else in the header)."""
        h = getattr(self, "header_frame", None)
        if h is None or h.layout() is None:
            return 400
        lay = h.layout()
        m = lay.contentsMargins()
        total = self.width() - m.left() - m.right()
        skip = (getattr(self, "currency_badge", None), getattr(self, "char_label", None))
        used = 0
        n = lay.count()
        for i in range(n):
            it = lay.itemAt(i)
            w = it.widget()
            if w is None:
                used += it.sizeHint().width()
            elif w is skip[0] or w is skip[1]:
                continue
            elif not w.isHidden():
                used += max(w.sizeHint().width(), w.minimumWidth())
        sp = lay.spacing()
        used += (sp if sp >= 0 else 6) * max(0, n - 1)
        return max(0, total - used - 6)

    def _fit_currency_badge(self):
        badge = getattr(self, "currency_badge", None)
        if badge is None:
            return
        full = getattr(self, "_currency_full_text", "") or badge.text()
        fm = badge.fontMetrics()
        need = fm.horizontalAdvance(full) + 16 + 8
        ext = badge.maximumWidth()
        external = ext < 10000 and ext != getattr(self, "_cur_w_set", -1)
        if external:
            w = min(max(need, 140), ext)
        else:
            room = self._header_room()
            w = max(min(need, 140), min(max(need, 140), 280, room))
            badge.setFixedWidth(w)
            self._cur_w_set = w
        shown = full if need <= w else fm.elidedText(full, Qt.ElideRight, max(24, w - 20))
        if badge.text() != shown:
            badge.setText(shown)
        if not external:
            self._fit_char_label()

    def _fit_char_label(self):
        lab = getattr(self, "char_label", None)
        if lab is None:
            return
        full = getattr(self, "_char_full_text", "") or lab.text()
        lab.setToolTip(full)
        cur = getattr(self, "currency_badge", None)
        cw = cur.width() if (cur is not None and cur.isVisible()) else (cur.minimumWidth() if cur is not None else 0)
        cw = max(cw, getattr(self, "_cur_w_set", 0)) if cur is not None else 0
        avail = max(0, self._header_room() - cw - 10)
        fm = lab.fontMetrics()
        w = min(avail, fm.horizontalAdvance(full) + 4)
        lab.setFixedWidth(max(0, w))
        lab.setText(fm.elidedText(full, Qt.ElideRight, max(0, w)) if fm.horizontalAdvance(full) > w else full)

    def _refresh_currency(self):
        from wurmcompanion.core.info.currency import HINT, format_as_of, format_coins, format_marks
        cur = getattr(getattr(self.ctl, "info", None), "currency", None)
        badge = self.currency_badge
        if not cur or (cur.irons is None and cur.marks is None and cur.rift is None):
            reads = getattr(getattr(getattr(self.ctl, "journal", None), "bank", None), "readings", None) or []
            if reads:
                ts, bal = reads[-1]
                self._currency_full_text = "Bank " + format_coins(bal)
                badge.setToolTip("Last bank balance in your event log, %s\n%s"
                                 % (time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)), HINT))
                badge.setVisible(True)
            else:
                self._currency_full_text = ""
                badge.setToolTip(HINT)
                badge.setVisible(False)
            self._fit_currency_badge()
            return
        bits = []
        if cur.irons is not None:
            bits.append(format_coins(cur.irons))
        if cur.marks is not None:
            bits.append("%s mk" % format_marks(cur.marks))
        if cur.rift is not None:
            bits.append("%s rp" % format_marks(cur.rift))
        full = "  ·  ".join(bits) if bits else "Bank —"
        self._currency_full_text = full
        badge.setVisible(True)
        tip = full
        asof = format_as_of(cur.as_of())
        if asof:
            tip += "\n" + asof
        badge.setToolTip(tip + "\n" + HINT)
        self._fit_currency_badge()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit_currency_badge()
        self._fit_char_label()

    # ------------------------------------------------------------------ once a second
    def _stripe_tables(self):
        """Modern look: light alternating rows and no gridlines on every table (cheap; only touches new tables)."""
        modern = theme.CURRENT in ("modern", "forge")
        seen = getattr(self, "_striped", None)
        if seen is None:
            seen = self._striped = {}
        for t in self.findChildren(QTableView):
            key = id(t)
            if seen.get(key) == modern:
                continue
            seen[key] = modern
            t.setAlternatingRowColors(modern)
            hh = t.horizontalHeader() if hasattr(t, "horizontalHeader") else None
            if hh is not None:                      # headers line up with the (left-aligned) cell text
                if modern:
                    if not hasattr(t, "_wc_hdr_align"):
                        t._wc_hdr_align = hh.defaultAlignment()
                    hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                elif hasattr(t, "_wc_hdr_align"):
                    hh.setDefaultAlignment(t._wc_hdr_align)
            if isinstance(t, QTableView):
                t.setShowGrid(not modern)

    def _tick(self):
        if self._look_applied != theme.CURRENT:
            self._apply_look()
        self._stripe_tables()
        s = self.ctl.settings
        watched = self.ctl.watched_characters() if hasattr(self.ctl, "watched_characters") else []
        if s.character and len(watched) > 1:
            self._char_full_text = "Active: %s (%d watched)" % (s.character, len(watched))
        else:
            self._char_full_text = s.character or "no character chosen"
        if hasattr(self, "accounts"):
            self.accounts.refresh()
            self.refresh_character_badges()
        self._fit_char_label()
        self._refresh_currency()
        tools = getattr(self.ctl, "tools", None)
        if hasattr(self.ctl, "tick"):
            self.ctl.tick()                          # timers of every watched character
        elif tools is not None:
            tools.tick()
            if self.tools_tab is not None and self.tabs.currentWidget() is self.holders["Tools"]:
                self.tools_tab.refresh()
        if self.journal_tab is not None and self.tabs.currentWidget() is self.holders["Journal"]:
            self.journal_tab.refresh()
        if self.husbandry_tab is not None and self.tabs.currentWidget() is self.holders["Animal Husbandry"]:
            self.husbandry_tab.refresh()
        if hasattr(self.ctl, "refresh_area_feed"):
            self.ctl.refresh_area_feed()             # official server message feed, throttled to every 5 minutes
        for n in list(getattr(self.ctl, "notices", []))[-1:]:
            if getattr(self, "_last_notice", "") != n:
                self._last_notice = n
                self.statusBar().showMessage(n, 10000)

    def _on_tools_alert(self, title: str, text: str):
        """A Tools timer / log alert fired: status bar + Windows notification.  Never touches the game."""
        self.statusBar().showMessage("%s - %s" % (title, text), 15000)
        try:
            from PySide6.QtWidgets import QApplication, QSystemTrayIcon
            from wurmcompanion.core.alarm import toasts_muted
            if toasts_muted():
                return
            QApplication.alert(self, 0)
            if QSystemTrayIcon.isSystemTrayAvailable():
                if self.tray is None:
                    self.tray = QSystemTrayIcon(self.windowIcon(), self)
                self.tray.show()
                self.tray.showMessage("%s - %s" % (TITLE, title), text, QSystemTrayIcon.Information, 10000)
        except Exception:
            pass

    def closeEvent(self, ev):
        self.timer.stop()
        if self.map_tab is not None:
            try:
                self.map_tab.save_view_state()
            except Exception:
                pass
        self.ctl.shutdown()
        super().closeEvent(ev)
