"""Info tab: harvests, players online, currency (passive /balances), deed upkeep calculator (Wurmpedia Settlement rates).

Network only for public stats.  Currency is parsed from the _Event log; we never type into Wurm.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFrame, QFormLayout, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton, QSizePolicy,
                               QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import theme
from ..info.calendar import CREDIT, STARFALLS, nothing_ripe_message
from ..info.currency import HINT as CURRENCY_HINT, format_as_of, format_coins, format_marks, parse_compact_coins, parse_word_coins
from ..info.service import REFRESH_SECONDS
from ..info import upkeep as upkeep_calc

SEASON_COLOR = {"Winter": "#8ab4d4", "Spring": "#7dcf8a", "Summer": "#e8c15a", "Fall": "#e07a32"}


def _ago(ts: float, now: float) -> str:
    if not ts:
        return "never"
    d = max(0, int(now - ts))
    if d < 60:
        return "%d s ago" % d
    if d < 3600:
        return "%d min ago" % (d // 60)
    return "%d h %d min ago" % (d // 3600, (d % 3600) // 60)


def _until(ts: float, now: float) -> str:
    d = int(ts - now)
    if d <= 0:
        return "now"
    sign = ""
    if d < 0:
        sign, d = "-", -d
    days, r = divmod(d, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    if days:
        return "%s%dd %dh" % (sign, days, h)
    if h:
        return "%s%dh %dm" % (sign, h, m)
    return "%s%dm" % (sign, m)


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%a %b %d %H:%M")


SOURCE_NAMES = {"official": "official stats page (Wurm Time)", "log": "your event log ('It is ...' line)"}


def _dur(sec: float) -> str:
    sec = max(0, int(sec))
    d, r = divmod(sec, 86400); h, r = divmod(r, 3600); m = r // 60
    if d:
        return "%dd %dh" % (d, h)
    if h:
        return "%dh %dm" % (h, m)
    return "%dm" % m if m else "%ds" % sec


def _anchor_warn(snap: dict) -> bool:
    c = snap.get("check")
    return bool(c and not c.get("agree"))


def _anchor_text(snap: dict) -> str:
    """Anchor source + age, the last sanity check, and recent harvest log lines."""
    a = snap.get("anchor")
    if not a:
        return ""
    now = snap["now"]
    lines = ["Clock anchor: %s, %s ago. Runs on its own at 8x real time." % (
        SOURCE_NAMES.get(a.source, a.source or "unknown source"), _dur(now - a.real))]
    c = snap.get("check")
    if c:
        src = SOURCE_NAMES.get(c.get("source"), c.get("source") or "unknown source")
        diff = float(c.get("diff") or 0.0)
        when = _dur(now - float(c.get("real") or now))
        if c.get("agree"):
            lines.append("Last check: %s, %s ago - agrees (off by %s)." % (src, when, _dur(abs(diff))))
        else:
            lines.append("Warning: %s, %s ago, disagreed by %s - clock resynced to that reading." % (src, when, _dur(abs(diff))))
    for h in reversed(snap.get("harvest_log") or []):
        pred = ", ".join(h.get("predicted") or []) or "nothing"
        what = h.get("what") or h.get("text") or ""
        lines.append("Harvest log %s ago: %s - calendar said in season: %s" % (_dur(now - float(h.get("real") or now)), what, pred))
        break
    return "\n".join(lines)


class InfoTab(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self._busy = False
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(10)

        bar = QHBoxLayout()
        title = QLabel("INFO")
        title.setObjectName("statlabel")
        self.status = QLabel("Not refreshed yet")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("Fetch official server stats (players online and Wurm time). Uses WurmNode only if official is unreachable.")
        self.refresh_btn.clicked.connect(lambda: self.refresh(force=True))
        bar.addWidget(title)
        bar.addWidget(self.status, 1)
        bar.addWidget(self.refresh_btn)
        root.addLayout(bar)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)

        clock_box = self._box("Wurm time")
        self.clock_lbl = self._top_label("—", "appname")
        self.season_lbl = self._top_label("", "muted")
        clock_box.layout().addWidget(self.clock_lbl)
        clock_box.layout().addWidget(self.season_lbl)
        self.anchor_lbl = self._top_label("", "muted")
        clock_box.layout().addWidget(self.anchor_lbl)
        clock_box.layout().addStretch(1)
        grid.addWidget(clock_box, 0, 0, Qt.AlignTop)

        pop_box = self._box("Players online")
        self.total_lbl = QLabel("Total —")
        self.total_lbl.setObjectName("appname")
        self.pop_table = QTableWidget(0, 3)
        self.pop_table.setHorizontalHeaderLabels(["Server", "Players", "Cap"])
        self.pop_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.pop_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.pop_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.pop_table.verticalHeader().setVisible(False)
        self.pop_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.pop_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.pop_table.setShowGrid(False)
        pop_box.layout().addWidget(self.total_lbl)
        pop_box.layout().addWidget(self.pop_table, 1)
        grid.addWidget(pop_box, 0, 1)

        now_box = self._box("In season now")
        self.now_list = self._top_label("Need a Wurm-time reading first.")
        now_box.layout().addWidget(self.now_list)
        now_box.layout().addStretch(1)
        grid.addWidget(now_box, 1, 0, Qt.AlignTop)

        soon_box = self._box("Upcoming (approx, next 14 days)")
        self.soon_list = self._top_label("")
        soon_box.layout().addWidget(self.soon_list)
        soon_box.layout().addStretch(1)
        grid.addWidget(soon_box, 1, 1, Qt.AlignTop)

        cur_box = self._box("Currency")
        self.bank_lbl = self._top_label("—", "appname")
        self.marks_lbl = self._top_label("Marks —")
        self.rift_lbl = self._top_label("Rift Points —")
        self.cur_asof = self._top_label("", "muted")
        self.cur_hint = self._top_label(CURRENCY_HINT, "muted")
        cur_box.layout().addWidget(self.bank_lbl)
        cur_box.layout().addWidget(self.marks_lbl)
        cur_box.layout().addWidget(self.rift_lbl)
        cur_box.layout().addWidget(self.cur_asof)
        cur_box.layout().addWidget(self.cur_hint)
        cur_box.layout().addStretch(1)
        grid.addWidget(cur_box, 2, 0, Qt.AlignTop)

        up_box = self._box("Deed upkeep")
        form = QFormLayout(); form.setContentsMargins(0, 0, 0, 0); form.setSpacing(4)
        self.up_w = QSpinBox(); self.up_w.setRange(1, 500); self.up_w.setValue(11)
        self.up_h = QSpinBox(); self.up_h.setRange(1, 500); self.up_h.setValue(11)
        dim = QHBoxLayout(); dim.setSpacing(4); dim.addWidget(self.up_w); dim.addWidget(QLabel("×")); dim.addWidget(self.up_h)
        dimw = QWidget(); dimw.setLayout(dim)
        self.up_peri = QSpinBox(); self.up_peri.setRange(0, 50); self.up_peri.setValue(5)
        self.up_guards = QSpinBox(); self.up_guards.setRange(0, 100); self.up_guards.setValue(0)
        self.up_server = QComboBox()
        self.up_server.addItem("Freedom", "freedom")
        self.up_server.addItem("Epic", "epic")
        self.up_server.setToolTip("Freedom guards cost 1s each monthly. Epic guard upkeep starts at 1s and rises by 50c per additional guard.")
        self.up_cits = QSpinBox(); self.up_cits.setRange(0, 500); self.up_cits.setValue(1)
        self.up_citmax = None
        self.up_unlimited = QCheckBox("Unlimited citizens enabled"); self.up_unlimited.setChecked(False)
        self.up_unlimited.setToolTip("The deed setting 'Unlimited citizens'. Upkeep is doubled while citizens are above the limit (deed tiles / 11).")
        self.up_ladder = None
        self.up_fund = QLineEdit(); self.up_fund.setPlaceholderText("upkeep fund, e.g. 5s, 20c (optional)")
        self.up_fund.setToolTip("Optional: type the current upkeep fund to see how many months of upkeep it covers.")
        form.addRow("Deed tiles (W × H)", dimw)
        form.addRow("Perimeter (tiles)", self.up_peri)
        form.addRow("Server rules", self.up_server)
        form.addRow("Guards", self.up_guards)
        form.addRow("Citizens", self.up_cits)
        form.addRow("", self.up_unlimited)
        form.addRow("Upkeep fund", self.up_fund)
        up_box.layout().addLayout(form)
        self.upkeep_lbl = self._top_label("", "muted")
        self.upkeep_lbl.setWordWrap(True)
        up_box.layout().addWidget(self.upkeep_lbl)
        self.deed_note_lbl = self._top_label("", "muted")             # where W x H came from
        up_box.layout().addWidget(self.deed_note_lbl)
        up_box.layout().addStretch(1)
        for w in (self.up_w, self.up_h, self.up_peri, self.up_guards, self.up_cits):
            w.valueChanged.connect(self._recompute_upkeep)
        self.up_unlimited.toggled.connect(self._recompute_upkeep)
        self.up_server.currentIndexChanged.connect(self._recompute_upkeep)
        self.up_fund.textChanged.connect(self._recompute_upkeep)
        grid.addWidget(up_box, 2, 1, Qt.AlignTop)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 0)
        grid.setRowStretch(2, 0)
        grid.setAlignment(Qt.AlignTop)
        root.addLayout(grid, 1)

        credit = QLabel(CREDIT + ". Official stats: wurmonline.com. Windows vary by a few Wurm days.")
        credit.setObjectName("muted")
        credit.setWordWrap(True)
        root.addWidget(credit)

        self._recompute_upkeep()
        try:                                         # a deed plan that was imported already fills Deed tiles
            from .. import deedplan
            cur = getattr(self.ctl, "current_deed", None)
            plan = cur() if callable(cur) else None
            if isinstance(plan, deedplan.DeedPlan):
                self.apply_deed(plan)
        except Exception:
            pass
        self._paint_timer = QTimer(self)
        self._paint_timer.timeout.connect(self.repaint_clock)
        self._paint_timer.start(1000)
        self.repaint_clock()

    def _box(self, title: str) -> QFrame:
        f = QFrame()
        f.setObjectName("panel")
        f.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignTop)
        t = QLabel(title)
        t.setObjectName("statlabel")
        t.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        lay.addWidget(t, 0, Qt.AlignTop)
        return f

    def _top_label(self, text: str, object_name: str = "") -> QLabel:
        lbl = QLabel(text)
        if object_name:
            lbl.setObjectName(object_name)
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        lbl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        return lbl

    def refresh(self, force: bool = False):
        if self._busy:
            return
        svc = getattr(self.ctl, "info", None)
        if svc is None:
            return
        self._busy = True
        self.refresh_btn.setEnabled(False)
        try:
            if svc.due(force):
                self.status.setText("Fetching official server stats…")
                svc.refresh(force=force)
        finally:
            self._busy = False
            self.refresh_btn.setEnabled(True)
        self.repaint_clock()

    def repaint_clock(self):
        svc = getattr(self.ctl, "info", None)
        if svc is None:
            return
        snap = svc.snapshot()
        now = snap["now"]
        self.clock_lbl.setText(snap["date"] or "No Wurm time yet — refresh, or type /time in game.")
        if snap["season"]:
            left = _until(snap["next_season_at"], now) if snap["next_season_at"] else ""
            self.season_lbl.setText("Season: %s  ·  next %s in %s" % (snap["season"], snap["next_season"], left))
        else:
            self.season_lbl.setText("")

        pop = snap["population"]
        bits = []
        if pop:
            age = _ago(pop.fetched_at, now)
            src = "official stats" if pop.source == "official" else "WurmNode (fallback)"
            bits.append("Players: %s, %s" % (src, age))
            if snap["offline"]:
                bits.append("offline — showing last snapshot")
            self.total_lbl.setText("Total %d%s" % (pop.total, (" / %d" % pop.cap) if pop.cap else ""))
            self._fill_pop(pop, dim=bool(snap["offline"]))
        else:
            bits.append("Players: not fetched yet")
            self.total_lbl.setText("Total —")
            self.pop_table.setRowCount(0)
        if snap["error"]:
            bits.append(snap["error"])
        self.anchor_lbl.setText(_anchor_text(snap))
        self.anchor_lbl.setStyleSheet("color: %s" % theme.WARN if _anchor_warn(snap) else "")
        self.status.setText("  ·  ".join(bits) if bits else "Ready")

        nows, soons = [], []
        season = snap.get("season") or ""
        tint = SEASON_COLOR.get(season, theme.ACCENT)
        for w in snap["harvests"]:
            week = "week %d of %s" % (w.week + 1, STARFALLS[w.starfall])
            col = tint if w.state(now) == "now" else theme.MUTED
            if w.state(now) == "now":
                nows.append("<span style='color:%s'><b>%s</b></span>  <i>approx</i> until %s (%s) — %s" % (
                    col, w.name, _when(w.end), _until(w.end, now), week))
            else:
                soons.append("<span style='color:%s'><b>%s</b></span>  <i>approx</i> %s → %s (in %s) — %s" % (
                    theme.ACCENT, w.name, _when(w.start), _when(w.end), _until(w.start, now), week))
        if nows:
            self.now_list.setText("<br>".join(nows))
        else:
            self.now_list.setText(nothing_ripe_message(snap["harvests"], now, has_clock=bool(snap.get("anchor") or snap.get("date")))
                                  or "Need a Wurm-time reading first.")
        self.soon_list.setText("<br>".join(soons) if soons else "Nothing in the next 14 days.")
        self._fill_currency(snap)

    def _clear_pop_widgets(self):
        """Remove every cell widget so a stale bar cannot sit on a group-header row."""
        table = self.pop_table
        table.clearSpans()
        for r in range(table.rowCount()):
            for c in range(table.columnCount()):
                w = table.cellWidget(r, c)
                if w is not None:
                    table.removeCellWidget(r, c)
                    w.deleteLater()

    def _fill_pop(self, pop, dim: bool = False):
        rows = []
        for title, servers in pop.grouped():
            rows.append((title, "", None, None, True))
            for s in servers:
                rows.append((s.name, str(s.players), int(s.players or 0), int(s.cap or 0), False))
        sig = (tuple(rows), dim, theme.TEXT, theme.ACCENT, theme.MUTED)
        if getattr(self, "_pop_sig", None) == sig and self.pop_table.rowCount() == len(rows):
            return
        self._clear_pop_widgets()
        self._pop_sig = sig
        self.pop_table.setRowCount(len(rows))
        self.pop_table.setHorizontalHeaderLabels(["Server", "Players", ""])
        self.pop_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.pop_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.pop_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        mute = theme.MUTED if dim else theme.TEXT
        for i, (a, b, players, cap, head) in enumerate(rows):
            def item(text, header=False):
                it = QTableWidgetItem(text)
                it.setForeground(QColor(theme.ACCENT if header else mute))
                return it
            self.pop_table.setItem(i, 0, item(a, head))
            if head:
                self.pop_table.setItem(i, 1, QTableWidgetItem(""))
                self.pop_table.setItem(i, 2, QTableWidgetItem(""))
                self.pop_table.setSpan(i, 0, 1, 3)
            else:
                self.pop_table.setItem(i, 1, item(b, False))
                bar = QProgressBar(); bar.setObjectName("popbar")
                top = cap if cap else max(int(players), 1)
                bar.setRange(0, top); bar.setValue(min(int(players), top))
                bar.setTextVisible(False); bar.setFixedHeight(8)
                if cap:
                    bar.setToolTip("%s / %s" % (players, cap))
                self.pop_table.setCellWidget(i, 2, bar)
            self.pop_table.setRowHeight(i, 22)

    def _fill_currency(self, snap):
        cur = snap.get("currency")
        hint = snap.get("currency_hint") or CURRENCY_HINT
        self.cur_hint.setText(hint)
        if not cur or (cur.irons is None and cur.marks is None and cur.rift is None):
            self.bank_lbl.setText("—")
            self.marks_lbl.setText("Marks —")
            self.rift_lbl.setText("Rift Points —")
            self.cur_asof.setText("")
            return
        self.bank_lbl.setText(format_coins(cur.irons) if cur.irons is not None else "—")
        self.marks_lbl.setText("Marks  %s" % (format_marks(cur.marks) if cur.marks is not None else "—"))
        self.rift_lbl.setText("Rift Points  %s" % (format_marks(cur.rift) if cur.rift is not None else "—"))
        self.cur_asof.setText(format_as_of(cur.as_of(), snap.get("now")))

    def apply_deed(self, plan):
        """prefill Deed tiles (W x H) from an imported deed plan, but only from a complete deed line.  The export area
        itself is bigger than the deed (it includes the surroundings), so it is never used.  Perimeter, guards, citizens and
        the fund are not in the file and are left alone."""
        from .. import deedplan
        if plan is None:
            return
        sz = deedplan.upkeep_size(plan)
        if sz is None:
            w, h = plan.size_tiles()
            self.deed_note_lbl.setText("Deed plan \"%s\" has no complete deed line, and its export area (%d × %d) is bigger than "
                                       "the deed, so Deed tiles were not changed." % (plan.display_name, w, h))
            return
        w, h, how = sz
        self.up_w.setValue(w)                       # valueChanged -> _recompute_upkeep
        self.up_h.setValue(h)
        self._recompute_upkeep()
        self.deed_note_lbl.setText("Deed tiles %d × %d come from the %s (%s). The export also contains the perimeter (outside the deed line), so its full "
                                   "size (%d × %d) is not the deed. The file does not say if the in-game perimeter is inside "
                                   "that line, so check Perimeter, guards, citizens and fund yourself, and change W × H if the "
                                   "deed window shows another size." % (w, h, how, plan.display_name, plan.size_tiles()[0],
                                                                        plan.size_tiles()[1]))

    def _recompute_upkeep(self, *_):
        fund = 0
        raw = (self.up_fund.text() or "").strip()
        if raw:
            fund = parse_compact_coins(raw) or parse_word_coins(raw) or 0
            if fund == 0 and raw not in ("", "0", "0i"):
                self.upkeep_lbl.setText("Could not parse the upkeep fund. Use compact coins like 5s, 20c.")
                return
        est = upkeep_calc.estimate(self.up_w.value(), self.up_h.value(), self.up_peri.value(),
                                   self.up_guards.value(), self.up_cits.value(), None, fund,
                                   unlimited_citizens=self.up_unlimited.isChecked(),
                                   server_type=str(self.up_server.currentData()))
        lines = ["%s per month (%d irons)." % (est.monthly_label, est.monthly),
                 "Tiles %d × 20i = %s.  Paid perimeter tiles %d × 5i = %s.  Guards %s." % (
                     est.tiles, upkeep_calc.format_irons(est.tile_cost),
                     est.perimeter_tiles, upkeep_calc.format_irons(est.perimeter_cost),
                     upkeep_calc.format_irons(est.guard_cost))]
        if est.doubled:
            lines.append("Doubled: citizens are above the limit of %d (deed tiles / 11)." % est.citizen_limit)
        else:
            lines.append("Citizen limit %d (deed tiles / 11)." % est.citizen_limit)
        if fund > 0 and est.monthly > 0:
            lines.append("The fund covers %.1f months of upkeep." % (fund / float(est.monthly)))
        lines.extend(est.notes[:2])
        self.upkeep_lbl.setText(" ".join(lines))
