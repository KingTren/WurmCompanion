"""The "Tools" tab - Skills / Timers / Alerts / Session / Market.  Reads only the user's own log events
(via the Controller's ToolsHub).  No input is ever sent to the game from here."""
from __future__ import annotations

import math
import time
from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QToolTip, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox,
                               QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import theme
from .. import paths
from ..tools.market import fmt_money, parse_money
from ..tools.timers import PRESETS
from ..tools import session as session_mod


def fmt_dur(sec: Optional[float]) -> str:
    if sec is None:
        return "-"
    neg = sec < 0
    sec = abs(int(sec))
    d, r = divmod(sec, 86400); h, r = divmod(r, 3600); m, s = divmod(r, 60)
    out = ("%dd %02dh" % (d, h)) if d else ("%dh %02dm" % (h, m)) if h else ("%dm %02ds" % (m, s))
    return ("-" if neg else "") + out


def fmt_money_axis(iron: float) -> str:
    """Axis tick for a money value stored in iron: s/c/i money text, never scientific notation ('85s', '84s 50c',
    '1g 20s').  Parts smaller than 1c are dropped on the axis (the exact value is in the hover text) unless the tick is
    below 1c; fractions of an iron are shown with one decimal."""
    neg = iron < 0
    v = abs(float(iron))
    if 0 < v < 1:
        return ("-" if neg else "") + ("%.1f" % v).rstrip("0").rstrip(".") + "i"
    whole = int(round(v))
    if whole >= 100:
        whole -= whole % 100
    txt = fmt_money(whole)
    return ("-" if neg and whole else "") + txt


def fmt_plain_axis(v: float) -> str:
    """Axis tick for a plain number (counts, skill levels): never scientific notation."""
    if abs(v - round(v)) < 1e-9:
        return "%d" % int(round(v))
    if abs(v) >= 100:
        return "%.0f" % v
    return ("%.3f" % v).rstrip("0").rstrip(".") if v else "0"


class Chart(QWidget):
    """Tiny QPainter line/bar chart.  series: [(label, colour, [(x, y), ...], 'line'|'bar')]; x = epoch seconds."""

    def __init__(self, parent=None, title: str = "", money: bool = False):
        super().__init__(parent)
        self.title = title
        self.money = money              # y values are iron amounts: ticks and hover text use the s/c/i money format
        self.series: List[Tuple[str, str, Sequence[Tuple[float, float]], str]] = []
        self.setMinimumHeight(180)
        self.setMouseTracking(True)
        self._hover_pts: List[Tuple[float, float, float, str]] = []   # (px, py, x, text) of the last paint

    def fmt_y(self, v: float, axis: bool = True) -> str:
        if self.money:
            return fmt_money_axis(v) if axis else fmt_money(int(round(v)))
        return fmt_plain_axis(v)

    def hover_text(self, pos) -> str:
        """Text for the point nearest to ``pos`` (pixel distance), '' when there is none."""
        best, bd = None, 18.0
        for px, py, x, txt in self._hover_pts:
            d = math.hypot(px - pos.x(), py - pos.y())
            if d < bd:
                best, bd = (x, txt), d
        if best is None:
            return ""
        return "%s  %s" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(best[0])), best[1])

    def mouseMoveEvent(self, ev):
        txt = self.hover_text(ev.position())
        if txt:
            QToolTip.showText(ev.globalPosition().toPoint(), txt, self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(ev)

    def set_series(self, series):
        self.series = list(series); self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(0, 0, -1, -1)
        p.fillRect(r, QColor(theme.PANEL))
        p.setPen(QPen(QColor(theme.BORDER))); p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(12, 6, r.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        left = 78 if self.money else 54
        plot = QRectF(left, 30, max(10, r.width() - left - 16), max(10, r.height() - 58))
        pts_all = [pt for s in self.series for pt in s[2]]
        if not pts_all:
            p.drawText(plot, Qt.AlignCenter, "no data yet")
            p.end(); return
        xs = [x for x, _ in pts_all]; x0, x1 = min(xs), max(xs)
        if x1 - x0 < 1:
            x0, x1 = x0 - 30, x1 + 30
        # each series gets its own y range (left axis = first series)
        p.setPen(QPen(QColor(theme.BORDER), 1, Qt.DotLine))
        for i in range(5):
            y = plot.top() + plot.height() * i / 4
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        self._hover_pts = []
        for idx, (label, colour, pts, style) in enumerate(self.series):
            if not pts:
                continue
            ys = [y for _, y in pts]; y0, y1 = min(ys), max(ys)
            if style == "bar":
                y0 = min(0.0, y0)
            if y1 - y0 < 1e-9:
                y0, y1 = y0 - 0.5, y1 + 0.5
            fx = lambda x: plot.left() + (x - x0) / (x1 - x0) * plot.width()
            fy = lambda y: plot.bottom() - (y - y0) / (y1 - y0) * plot.height()
            col = QColor(colour)
            if style == "bar":
                w = max(2.0, plot.width() / max(1, len(pts)) * 0.7)
                p.setPen(Qt.NoPen); p.setBrush(col)
                for x, y in pts:
                    p.drawRect(QRectF(fx(x) - w / 2, fy(y), w, plot.bottom() - fy(y)))
            else:
                path = QPainterPath(QPointF(fx(pts[0][0]), fy(pts[0][1])))
                for x, y in pts[1:]:
                    path.lineTo(fx(x), fy(y))
                p.setBrush(Qt.NoBrush); p.setPen(QPen(col, 2)); p.drawPath(path)
            for x, y in pts:
                self._hover_pts.append((fx(x), fy(y), x,
                                        ("%s: " % label if len(self.series) > 1 else "") + self.fmt_y(y, axis=False)))
            p.setPen(col)
            if idx == 0:
                left_w = plot.left() - 4
                step = 1 if plot.height() >= 110 else 2   # short charts: label every other grid line
                for i in range(5):                       # one label per grid line
                    if i % step and i != 4:
                        continue
                    yv = y1 - (y1 - y0) * i / 4
                    yy = plot.top() + plot.height() * i / 4
                    p.drawText(QRectF(0, yy - 8, left_w, 16), Qt.AlignRight | Qt.AlignVCenter, self.fmt_y(yv))
            else:
                p.drawText(QRectF(plot.right() + 2, plot.top() - 24, 66, 16), Qt.AlignRight, self.fmt_y(y1))
            p.drawText(QRectF(plot.left() + 8 + idx * 160, r.height() - 22, 150, 16), Qt.AlignLeft, "■ " + label)
        p.setPen(QColor(theme.MUTED))
        def _short(ts):
            lt = time.localtime(ts)
            if x1 - x0 < 2 * 86400:
                return time.strftime("%H:%M", lt)
            s = "%s %d" % (time.strftime("%b", lt), lt.tm_mday)
            return s if lt.tm_year == time.localtime().tm_year else "%s '%02d" % (s, lt.tm_year % 100)
        txt = "%s  –  %s" % (_short(x0), _short(x1))
        tw = p.fontMetrics().horizontalAdvance(txt) + 4
        lx = plot.left() + 8 + len(self.series) * 160 + 8          # right of the legend entries
        p.drawText(QRectF(max(lx, plot.right() - tw), r.height() - 22, min(tw, plot.right() - lx), 16),
                   Qt.AlignRight | Qt.AlignVCenter, txt)
        p.end()


def _table(headers: List[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _fill(t: QTableWidget, rows: List[List[str]], ids: Optional[List[str]] = None):
    sel = t.currentRow()
    t.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            it = QTableWidgetItem(str(v))
            if ids is not None and j == 0:
                it.setData(Qt.UserRole, ids[i])
            t.setItem(i, j, it)
    if 0 <= sel < len(rows):
        t.selectRow(sel)


def _sel_id(t: QTableWidget) -> str:
    r = t.currentRow()
    it = t.item(r, 0) if r >= 0 else None
    return it.data(Qt.UserRole) if it else ""


def _note(text: str) -> QLabel:
    l = QLabel(text); l.setProperty("role", "muted"); l.setWordWrap(True)
    return l


# ---------------------------------------------------------------------------------------------------------------- pages
class SkillsPage(QWidget):
    """Skill list (searchable, sortable, grouped), summary of recent gains, top skills and a gain history chart."""

    COLS = ["Skill", "Group", "Level", "To next level", "Last session", "Today", "7 days", "30 days", "Last logged change"]
    RANGES = [("Last 7 days", 7 * 86400), ("Last 30 days", 30 * 86400), ("Last 90 days", 90 * 86400), ("All", 1e12)]

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl, self.hub = ctl, ctl.tools
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12); v.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search skills")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._apply_filter())
        self.group = QComboBox(); self.group.addItem("All groups", "")
        self.group.currentIndexChanged.connect(lambda _i: self._apply_filter())
        self.b_import = QPushButton("Refresh skill sheet")
        self.b_import.setToolTip("Read the latest skill dump and import changes from this character's skill logs.")
        self.b_import.clicked.connect(self._import)
        top.addWidget(self.search, 1); top.addWidget(self.group); top.addWidget(self.b_import)
        v.addLayout(top)

        self.sheet_status = QLabel()
        v.addWidget(self.sheet_status)
        self._dump = (0, {})
        self._dump_check = 0.0
        self._source = None

        cards = QHBoxLayout(); cards.setSpacing(8)
        self.cards = {}
        for key, label in (("skills", "Skills tracked"), ("session", "Last session"), ("today", "Today"),
                           ("week", "Last 7 days")):
            f = QFrame(); f.setObjectName("card")
            fl = QHBoxLayout(f); fl.setContentsMargins(12, 5, 12, 5); fl.setSpacing(8)
            val = QLabel("-"); val.setObjectName("cardValue")
            vf = val.font(); vf.setPixelSize(16); val.setFont(vf)
            cap = QLabel(label); cap.setObjectName("muted")
            sub = QLabel(""); sub.setObjectName("muted"); sub.setWordWrap(False)
            fl.addWidget(val); fl.addWidget(cap); fl.addStretch(1); fl.addWidget(sub)
            cards.addWidget(f, 1)
            self.cards[key] = (val, sub)
        v.addLayout(cards)

        sp = QSplitter(Qt.Vertical)
        self.table = _table(self.COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        for c, w in enumerate((170, 150, 105, 130, 100, 90, 90, 90)):
            self.table.setColumnWidth(c, w)
        self.table.setSortingEnabled(True)
        self.table.sortItems(8, Qt.DescendingOrder)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        sp.addWidget(self.table)

        bottom = QSplitter(Qt.Horizontal)
        chartbox = QWidget()
        rv = QVBoxLayout(chartbox); rv.setContentsMargins(0, 0, 0, 0); rv.setSpacing(4)
        head = QHBoxLayout(); head.setSpacing(8)
        self.chart_title = QLabel("Select a skill"); self.chart_title.setObjectName("section")
        self.range = QComboBox()
        for name, _s in self.RANGES:
            self.range.addItem(name)
        self.range.setCurrentIndex(1)
        self.range.currentIndexChanged.connect(lambda _i: self._draw_chart())
        head.addWidget(self.chart_title, 1); head.addWidget(self.range)
        rv.addLayout(head)
        self.chart = Chart(title="")
        self.chart.setMinimumHeight(70)
        self.table.setMinimumHeight(self.table.horizontalHeader().sizeHint().height()
                                    + 4 * self.table.verticalHeader().defaultSectionSize() + 4)
        rv.addWidget(self.chart, 1)
        self.detail = QLabel(""); self.detail.setWordWrap(True); self.detail.setObjectName("muted")
        rv.addWidget(self.detail)
        bottom.addWidget(chartbox)

        topbox = QWidget()
        tv = QVBoxLayout(topbox); tv.setContentsMargins(0, 0, 0, 0); tv.setSpacing(4)
        lab = QLabel("Top skills by level"); lab.setObjectName("section")
        tv.addWidget(lab)
        self.top = _table(["#", "Skill", "Level"])
        th = self.top.horizontalHeader()
        th.setSectionResizeMode(QHeaderView.Interactive); th.setStretchLastSection(True)
        self.top.setColumnWidth(0, 36); self.top.setColumnWidth(1, 170)
        self.top.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.top.verticalHeader().setSectionResizeMode(QHeaderView.Stretch)   # rows share the height: no empty gap below
        self.top.cellClicked.connect(self._top_clicked)
        tv.addWidget(self.top, 1)
        bottom.addWidget(topbox)
        bottom.setSizes([820, 340])
        bottom.setMinimumHeight(170)                   # keep the chart and top list readable at the minimum window size
        sp.addWidget(bottom)
        sp.setStretchFactor(0, 3)                   # the skill list gets the spare height
        sp.setStretchFactor(1, 1)
        sp.setCollapsible(0, False)
        sp.setSizes([520, 220])
        self._split = sp
        sp.splitterMoved.connect(lambda *_a: self._snap_rows())
        v.addWidget(sp, 1)
        self._stamp = -1
        self._rows: List[dict] = []
        self._selected = ""
        self._sig = None

    def _snap_rows(self):
        """Keep the skill list a whole number of rows tall, so the last visible row is never cut in half."""
        t = self.table
        rh = t.rowHeight(0) if t.rowCount() else t.verticalHeader().defaultSectionSize()
        if rh <= 0:
            return
        base = t.horizontalHeader().height() + 2 * t.frameWidth()
        if t.horizontalScrollBar().isVisible():
            base += t.horizontalScrollBar().height()
        sizes = self._split.sizes()
        total = sum(sizes)
        avail = sizes[0] - base
        rows = avail // rh
        want = base + rows * rh
        if rows < 3 or avail - rows * rh < 2 or total - want < 150:
            return
        self._split.blockSignals(True)
        self._split.setSizes([want, total - want])
        self._split.blockSignals(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._snap_rows)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._snap_rows)

    # ------------------------------------------------------------------ data
    def _import(self):
        self.ctl.backfill_skills(background=False)
        self.refresh(force=True)

    def _build_rows(self, now: float) -> List[dict]:
        from ..tools.skills import gain_since, session_starts, skill_group
        sk = self.hub.skills
        with self.hub._lock:
            skills = list(sk.skills.values())
            data = [(s.name, list(s.points)) for s in skills]
        starts = session_starts(t for _n, pts in data for t, _v in pts)
        sess = starts[-1] if starts else now
        lt = time.localtime(now)
        midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        rows = []
        dump_time, sheet = self._dump
        history = {name.casefold(): (name, pts) for name, pts in data}
        entries = {name.casefold(): (name, level) for name, level in sheet.items()}
        for key in dict.fromkeys([*history, *entries]):
            name, pts = history.get(key, ("", []))
            sheet_name, level_text = entries.get(key, (name, None))
            if not pts and level_text is None:
                continue
            last = pts[-1][0] if pts else 0
            from_dump = level_text is not None and (not pts or last <= dump_time)
            val = float(level_text) if from_dump else pts[-1][1]
            display = level_text if from_dump else format(val, ".4f")
            rows.append({"skill": sheet_name, "group": skill_group(sheet_name), "value": val, "display": display,
                         "source": "Skill dump" if from_dump else "Skill log", "progress": val - math.floor(val),
                         "session": gain_since(pts, sess - 1), "today": gain_since(pts, midnight),
                         "week": gain_since(pts, now - 7 * 86400), "month": gain_since(pts, now - 30 * 86400),
                         "last": last, "points": pts})
        self._sess_start = sess
        return rows

    @staticmethod
    def _g(x: float) -> str:
        return "+%.3f" % x if x > 0.0005 else "–"

    def refresh(self, force=False):
        from ..tools.skills import latest_skill_dump
        sk = self.hub.skills
        now = time.time()
        source = self.ctl.log_dir
        if force or source != self._source or time.monotonic() >= self._dump_check:
            dump = latest_skill_dump(source)
            force = force or dump != self._dump or source != self._source
            self._dump, self._source = dump, source
            self._dump_check = time.monotonic() + 3
            self.sheet_status.setText(
                "Skill dump from %s · %d entries · newer log changes update levels" %
                (time.strftime("%Y-%m-%d %H:%M", time.localtime(dump[0])), len(dump[1]))
                if dump[1] else "Showing logged levels. For the full sheet, open Wurm’s console (F1) and enter dump skills.")
        minute = int(now // 60)
        if not force and sk.stamp == self._stamp and minute == getattr(self, "_minute", -1):
            return
        self._stamp, self._minute = sk.stamp, minute
        self._rows = self._build_rows(now)
        self._fill_table()
        self._fill_cards()
        self._fill_top()
        self._draw_chart()

    def _fill_table(self):
        rows = self._rows
        sig = tuple(tuple(r[key] for key in ("skill", "display", "source", "session", "today", "week", "month", "last"))
                    for r in rows)
        groups = sorted({r["group"] for r in rows})
        if [self.group.itemData(i) for i in range(1, self.group.count())] != groups:
            cur = self.group.currentData()
            self.group.blockSignals(True)
            while self.group.count() > 1:
                self.group.removeItem(1)
            for g in groups:
                self.group.addItem(g, g)
            i = self.group.findData(cur)
            self.group.setCurrentIndex(max(0, i))
            self.group.blockSignals(False)
        if sig == self._sig:
            return
        self._sig = sig
        t = self.table
        sel = self._selected
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            it = QTableWidgetItem(r["skill"]); it.setData(Qt.UserRole, r["skill"])
            t.setItem(i, 0, it)
            t.setItem(i, 1, QTableWidgetItem(r["group"]))
            level = _NumItem(r["value"], r["display"])
            level.setToolTip(r["source"])
            t.setItem(i, 2, level)
            pct = math.floor(r["progress"] * 100)
            nxt = _NumItem(r["progress"], "%d%%  to %d" % (pct, math.floor(r["value"]) + 1) if r["value"] < 100 else "Max")
            nxt.setToolTip("%.4f of the way from %d to %d" % (r["progress"], math.floor(r["value"]), math.floor(r["value"]) + 1))
            t.setItem(i, 3, nxt)
            for c, k in ((4, "session"), (5, "today"), (6, "week"), (7, "month")):
                it = _NumItem(r[k], self._g(r[k]))
                it.setForeground(QColor(theme.GOOD if r[k] > 0.0005 else theme.MUTED))
                t.setItem(i, c, it)
            t.setItem(i, 8, _NumItem(r["last"], time.strftime("%Y-%m-%d %H:%M", time.localtime(r["last"])) if r["last"] else "–"))
        t.setSortingEnabled(True)
        self._apply_filter()
        if sel:
            self._select(sel)
        elif t.rowCount():
            # start on the skill gained most recently, so the chart opens on something current
            vis = [i for i in range(t.rowCount()) if not t.isRowHidden(i)] or [0]
            last = {r["skill"]: r["last"] for r in rows}
            t.selectRow(max(vis, key=lambda i: last.get(t.item(i, 0).text(), 0)))

    def _apply_filter(self):
        q = self.search.text().strip().lower()
        g = self.group.currentData() or ""
        t = self.table
        for i in range(t.rowCount()):
            name = t.item(i, 0).text().lower()
            grp = t.item(i, 1).text()
            t.setRowHidden(i, bool((q and q not in name and q not in grp.lower()) or (g and grp != g)))

    def _select(self, name: str):
        t = self.table
        for i in range(t.rowCount()):
            if t.item(i, 0).text() == name:
                t.selectRow(i)
                return

    def _selection_changed(self):
        r = self.table.currentRow()
        if r >= 0 and self.table.item(r, 0) is not None:
            name = self.table.item(r, 0).text()
            if name != self._selected:
                self._selected = name
                self._draw_chart()

    def _top_clicked(self, row, _col):
        it = self.top.item(row, 1)
        if it is not None:
            self.search.clear(); self.group.setCurrentIndex(0)
            self._select(it.text())

    def _fill_cards(self):
        rows = self._rows
        self.cards["skills"][0].setText(str(len(rows)))
        self.cards["skills"][1].setText("%d groups" % len({r["group"] for r in rows}) if rows else "no skill gains recorded yet")
        for key, k in (("session", "session"), ("today", "today"), ("week", "week")):
            tot = sum(r[k] for r in rows)
            n = sum(1 for r in rows if r[k] > 0.0005)
            best = max(rows, key=lambda r: r[k]) if rows else None
            self.cards[key][0].setText("+%.3f" % tot)
            if best and best[k] > 0.0005:
                self.cards[key][1].setText("%s +%.3f" % (best["skill"], best[k]))
            else:
                self.cards[key][1].setText("no gains")
            f = self.cards[key][0].parentWidget()
            f.setToolTip("%d skill%s gained" % (n, "" if n == 1 else "s") if best and best[k] > 0.0005 else "no gains")
        if getattr(self, "_sess_start", None) and rows:
            self.cards["session"][0].parentWidget().setToolTip(
                time.strftime("Last session started %b %d %H:%M", time.localtime(self._sess_start)) + "  ·  "
                + self.cards["session"][0].parentWidget().toolTip())

    def _fill_top(self):
        rows = sorted(self._rows, key=lambda r: -r["value"])[:10]
        self.top.setRowCount(len(rows))
        for i, r in enumerate(rows):
            self.top.setItem(i, 0, _NumItem(i + 1, str(i + 1)))
            self.top.setItem(i, 1, QTableWidgetItem(r["skill"]))
            self.top.setItem(i, 2, _NumItem(r["value"], r["display"]))

    def _draw_chart(self):
        name = self._selected
        row = next((r for r in self._rows if r["skill"] == name), None)
        if row is None and self._rows:
            row = self._rows[0]; name = row["skill"]
        label, span = self.RANGES[self.range.currentIndex()]
        since = time.time() - span
        pts = [p for p in row["points"] if p[0] >= since] if row else []
        if row and not pts:
            pts = row["points"][-1:]
        self.chart_title.setText("%s  ·  %s" % (name, label) if name else "Select a skill")
        self.chart.title = ""
        self.chart.set_series([(name or "level", theme.ACCENT, pts, "line")])
        if row:
            from ..tools.skills import gain_since
            self.detail.setText("Level %s · %s · logged gain in range +%.4f · %s" % (
                row["display"], row["source"], gain_since(row["points"], since),
                "Last logged change " + time.strftime("%Y-%m-%d %H:%M", time.localtime(row["last"]))
                if row["last"] else "No logged changes"))
        else:
            self.detail.setText("No skill gains in your _Skills logs yet.")


class TimersPage(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.hub = ctl.tools
        # only presets that start from a real log line; no guessed durations
        self._preset_ix = [i for i, p in enumerate(PRESETS) if p["trigger"]]
        v = QVBoxLayout(self)
        v.addWidget(_note("Timers keep running when the app is closed (due times are saved).  You set every duration yourself; "
                          "nothing here is a guess.  A log trigger starts a timer when a matching line appears in your own "
                          "event log; '{1}' in the name = the first (group) of the trigger."))
        self.cooldowns = QCheckBox("Cooldown timers from your log: prayer (minutes the game states), meditation (~30 min) and sermon (~3 h) "
                              "start from your event log - the last two are Wurmpedia figures, approximate")
        self.cooldowns.setChecked(bool(getattr(self.hub.timers, "cooldowns_on", True)))
        self.cooldowns.toggled.connect(lambda on: self.hub.timers.set_cooldowns(on))
        v.addWidget(self.cooldowns)
        row = QHBoxLayout()
        self.preset = QComboBox()
        for i in self._preset_ix:
            p = PRESETS[i]
            self.preset.addItem("%s  (%s)" % (p["name"], fmt_dur(p["seconds"]) if p["seconds"] else "on line"))
        b = QPushButton("Add preset")
        b.clicked.connect(lambda: (self.hub.timers.add_preset(self._preset_ix[max(0, self.preset.currentIndex())]), self.refresh(True)))
        row.addWidget(self.preset, 1); row.addWidget(b)
        v.addLayout(row)
        form = QHBoxLayout()
        self.name = QLineEdit(); self.name.setPlaceholderText("name, e.g. Sow field north")
        self.hours = QDoubleSpinBox(); self.hours.setRange(0, 24 * 60); self.hours.setDecimals(2); self.hours.setValue(1.0); self.hours.setSuffix(" h")
        self.repeat = QCheckBox("repeat")
        self.trigger = QLineEdit(); self.trigger.setPlaceholderText("optional log trigger (regex)")
        b2 = QPushButton("Add timer"); b2.clicked.connect(self._add)
        for w in (self.name, self.hours, self.repeat, self.trigger, b2):
            form.addWidget(w, 2 if w in (self.name, self.trigger) else 0)
        v.addLayout(form)
        self.table = _table(["Timer", "Remaining", "Due", "Length", "Repeat", "Trigger", "Note"])
        v.addWidget(self.table, 1)
        btns = QHBoxLayout()
        for text, fn in (("Start / restart", self.hub.timers.start), ("Stop", self.hub.timers.stop), ("Remove", self.hub.timers.remove)):
            bb = QPushButton(text); bb.clicked.connect(lambda _=False, f=fn: (f(_sel_id(self.table)), self.refresh(True)))
            btns.addWidget(bb)
        btns.addStretch(1)
        v.addLayout(btns)
        self.refresh(True)

    def _add(self):
        try:
            self.hub.timers.add(self.name.text().strip() or "Timer", self.hours.value() * 3600, self.repeat.isChecked(),
                                self.trigger.text().strip())
        except Exception as e:
            QMessageBox.warning(self, "Timer", "Bad trigger pattern: %s" % e); return
        self.name.clear(); self.trigger.clear(); self.refresh(True)

    def refresh(self, force=False):
        now = time.time()
        with self.hub._lock:
            ts = list(self.hub.timers.timers)
        rows = []
        for t in ts:
            rem = t.remaining(now)
            status = ("DUE" if rem is not None and rem <= 0 else fmt_dur(rem)) if t.due else ("waiting for line" if t.trigger else "stopped")
            if t.template:
                status = "template (per match)"
            rows.append([t.name, status, time.strftime("%a %H:%M", time.localtime(t.due)) if t.due else "",
                         fmt_dur(t.seconds) if t.seconds else "now", "yes" if t.repeat else "", t.trigger, t.note])
        _fill(self.table, rows, [t.id for t in ts])


class AlertsPage(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.hub = ctl.tools
        v = QVBoxLayout(self)
        v.addWidget(_note("Sound + %s notification when a line in YOUR logs matches.  Separate from the DM safety shut-off "
                          ".  For private messages only the sender is shown - message text "
                          "is never stored." % paths.notification_name()))
        self.table = _table(["Rule", "On", "Sound", "Popup", "Source", "Cooldown", "Pattern"])
        self.table.cellDoubleClicked.connect(self._toggle)
        v.addWidget(self.table, 2)
        row = QHBoxLayout()
        for text, attr in (("Toggle on", "enabled"), ("Toggle sound", "sound"), ("Toggle popup", "popup")):
            b = QPushButton(text); b.clicked.connect(lambda _=False, a=attr: self._flip(a)); row.addWidget(b)
        rm = QPushButton("Remove"); rm.clicked.connect(self._remove); row.addWidget(rm)
        row.addStretch(1)
        v.addLayout(row)
        add = QHBoxLayout()
        self.name = QLineEdit(); self.name.setPlaceholderText("rule name")
        self.pattern = QLineEdit(); self.pattern.setPlaceholderText("regex, e.g. ^You are hungry")
        self.source = QComboBox(); self.source.addItems(["event", "pm", "chat", "skills", "any"])
        b = QPushButton("Add rule"); b.clicked.connect(self._add)
        add.addWidget(self.name, 1); add.addWidget(self.pattern, 2); add.addWidget(self.source); add.addWidget(b)
        v.addLayout(add)
        test = QHBoxLayout()
        self.sample = QLineEdit(); self.sample.setPlaceholderText("paste a log line to test the selected rule")
        self.test_out = QLabel("")
        tb = QPushButton("Test"); tb.clicked.connect(self._test)
        test.addWidget(self.sample, 3); test.addWidget(tb); test.addWidget(self.test_out, 1)
        v.addLayout(test)
        v.addWidget(QLabel("Recent alerts"))
        self.history = QListWidget(); v.addWidget(self.history, 1)
        self._n = -1
        self.refresh(True)

    def _rule(self):
        rid = _sel_id(self.table)
        return next((r for r in self.hub.alerts.rules if r.id == rid), None)

    def _flip(self, attr):
        r = self._rule()
        if r:
            setattr(r, attr, not getattr(r, attr)); self.hub.alerts.save(); self.refresh(True)

    def _toggle(self, row, col):
        self._flip({1: "enabled", 2: "sound", 3: "popup"}.get(col, "enabled"))

    def _remove(self):
        r = self._rule()
        if r:
            self.hub.alerts.rules.remove(r); self.hub.alerts.save(); self.refresh(True)

    def _add(self):
        try:
            self.hub.alerts.add(self.name.text().strip() or "Custom", self.pattern.text(), self.source.currentText())
        except Exception as e:
            QMessageBox.warning(self, "Alert", "Bad pattern: %s" % e); return
        self.name.clear(); self.pattern.clear(); self.refresh(True)

    def _test(self):
        import re
        r = self._rule()
        if not r:
            self.test_out.setText("select a rule"); return
        try:
            ok = bool(re.search(r.pattern, self.sample.text())) if r.pattern else False
        except re.error as e:
            self.test_out.setText("bad regex: %s" % e); return
        self.test_out.setText("MATCH" if ok else "no match")

    def refresh(self, force=False):
        a = self.hub.alerts
        if force or self._n == -1:
            _fill(self.table, [[r.name, "on" if r.enabled else "off", "yes" if r.sound else "", "yes" if r.popup else "", r.source,
                                "%gs" % r.cooldown, r.pattern or "(any private message)"] for r in a.rules], [r.id for r in a.rules])
        if len(a.history) != self._n:
            self._n = len(a.history)
            self.history.clear()
            for f in reversed(list(a.history)):
                self.history.addItem("%s  %s - %s" % (time.strftime("%H:%M:%S", time.localtime(f.ts)), f.rule, f.text))


class _NumItem(QTableWidgetItem):
    """A right-aligned table cell that sorts by its numeric value, not by its text."""

    def __init__(self, value: float, text: str):
        super().__init__(text)
        self.setData(Qt.UserRole, float(value))
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def __lt__(self, other):
        try:
            return float(self.data(Qt.UserRole)) < float(other.data(Qt.UserRole))
        except (TypeError, ValueError):
            return super().__lt__(other)


def _session_table(headers: List[str], numeric_cols: Sequence[int]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.setWordWrap(False)
    hh = t.horizontalHeader()
    hh.setStretchLastSection(False)
    hh.setSectionResizeMode(0, QHeaderView.Stretch)                 # the name column takes the spare width ...
    for c in range(1, len(headers)):
        hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)    # ... numeric columns stay as wide as their content
    hh.setSortIndicatorShown(True)
    for c in numeric_cols:
        it = t.horizontalHeaderItem(c)
        if it is not None:
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    it0 = t.horizontalHeaderItem(0)
    if it0 is not None:
        it0.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.setSortingEnabled(True)
    t.sortItems(1, Qt.DescendingOrder)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return t


def _fill_session_table(t: QTableWidget, rows: List[Tuple[str, str, List[Tuple[float, str]]]]):
    """rows: [(raw id, name, [(value, text), ...])].  Keeps the user's sort column and order."""
    hh = t.horizontalHeader()
    col, order = hh.sortIndicatorSection(), hh.sortIndicatorOrder()
    t.setSortingEnabled(False)
    sel = _sel_id(t)
    t.setRowCount(len(rows))
    for i, (rid, name, nums) in enumerate(rows):
        it = QTableWidgetItem(name)
        it.setData(Qt.UserRole, rid)
        it.setToolTip(name if name == rid else "%s  (%s)" % (name, rid))
        t.setItem(i, 0, it)
        for j, (val, text) in enumerate(nums):
            t.setItem(i, 1 + j, _NumItem(val, text))
    t.setSortingEnabled(True)
    t.sortItems(col, order)
    if sel:
        for i in range(t.rowCount()):
            if t.item(i, 0) is not None and t.item(i, 0).data(Qt.UserRole) == sel:
                t.selectRow(i); break


def _nice_max(v: float, integer: bool) -> Tuple[float, int]:
    """Axis top and tick count so ticks land on round numbers (whole numbers for counts)."""
    if v <= 0:
        return (1.0, 1) if integer else (1.0, 2)
    import math
    if integer:
        for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000):
            if v <= step * 5:
                top = math.ceil(v / step) * step
                return float(top), int(round(top / step))
        step = 10 ** math.ceil(math.log10(v / 5))
        top = math.ceil(v / step) * step
        return float(top), int(round(top / step))
    raw = v / 4.0
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw - 1e-12)
    top = math.ceil(v / step - 1e-9) * step
    return top, int(round(top / step))


def _fmt_tick(v: float, integer: bool) -> str:
    if integer:
        return "%d" % int(round(v))
    if abs(v) >= 100:
        return "%.0f" % v
    return ("%.3f" % v).rstrip("0").rstrip(".") if v else "0"


class SessionChart(QWidget):
    """Session activity chart: actions per time bin as bars centred in their bins, skill gain per bin as a line on its own
    right-hand axis (only when there were skill gains).  Bins come from session.chart_bins()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(200)
        self.bins: List[Tuple[float, int, float]] = []
        self.bin_s = 300
        self.now = None
        self.has_activity = False
        self.skill_drawn = False
        self.empty_text = "No activity yet - actions and skill gains from your event log will appear here."
        self.last_layout: dict = {}          # geometry of the last paint, for tests

    def set_data(self, bin_s: int, bins, has_activity: bool, now: Optional[float] = None):
        self.bin_s, self.bins, self.has_activity = int(bin_s), list(bins), bool(has_activity)
        self.now = now
        self.update()

    def paintEvent(self, ev):
        from PySide6.QtGui import QFont, QFontMetrics
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(0, 0, -1, -1)
        p.fillRect(r, QColor(theme.PANEL))
        p.setPen(QPen(QColor(theme.BORDER))); p.drawRoundedRect(r, 8, 8)
        base = QFont(self.font()); base.setPixelSize(11)
        title_f = QFont(base); title_f.setBold(True)
        fm = QFontMetrics(base)
        p.setFont(title_f); p.setPen(QColor(theme.TEXT))
        bins = self.bins
        acts = [b[1] for b in bins]; gains = [b[2] for b in bins]
        show_skill = any(g > 0 for g in gains)
        self.skill_drawn = show_skill
        title = "Actions per %s" % session_mod.fmt_bin(self.bin_s) + (" and skill gain" if show_skill else "")
        p.drawText(QRectF(12, 6, r.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, title)
        p.setFont(base)
        layout = {"bars": [], "left_labels": [], "right_labels": [], "x_labels": [], "skill_points": []}
        self.last_layout = layout
        if not self.has_activity or not bins:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(12, 28, r.width() - 24, r.height() - 40), Qt.AlignCenter | Qt.TextWordWrap, self.empty_text)
            p.end(); return
        atop, aticks = _nice_max(max(acts) if acts else 0, True)
        gtop, gticks = _nice_max(max(gains) if gains else 0, False)
        left_w = max(fm.horizontalAdvance(_fmt_tick(atop * i / aticks, True)) for i in range(aticks + 1)) + 14
        right_w = (max(fm.horizontalAdvance(_fmt_tick(gtop * i / gticks, False)) for i in range(gticks + 1)) + 14) if show_skill else 12
        top = 32
        bottom_h = fm.height() + 26
        plot = QRectF(left_w, top, max(10.0, r.width() - left_w - right_w), max(10.0, r.height() - top - bottom_h))
        layout["plot"] = (plot.left(), plot.top(), plot.right(), plot.bottom())
        # grid + left axis ticks (actions)
        for i in range(aticks + 1):
            y = plot.bottom() - plot.height() * i / aticks
            p.setPen(QPen(QColor(theme.BORDER), 1, Qt.SolidLine if i == 0 else Qt.DotLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            txt = _fmt_tick(atop * i / aticks, True)
            p.setPen(QColor(theme.INFO))
            rect = QRectF(2, y - fm.height() / 2, left_w - 8, fm.height())
            p.drawText(rect, Qt.AlignRight | Qt.AlignVCenter, txt)
            layout["left_labels"].append((rect.left(), rect.top(), rect.right(), rect.bottom(), txt))
        if show_skill:
            for i in range(gticks + 1):
                y = plot.bottom() - plot.height() * i / gticks
                txt = _fmt_tick(gtop * i / gticks, False)
                rect = QRectF(plot.right() + 6, y - fm.height() / 2, right_w - 8, fm.height())
                p.setPen(QColor(theme.ACCENT))
                p.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, txt)
                layout["right_labels"].append((rect.left(), rect.top(), rect.right(), rect.bottom(), txt))
        n = len(bins)
        slot = plot.width() / n
        bw = max(2.0, min(slot * 0.66, 48.0))
        p.setPen(Qt.NoPen); p.setBrush(QColor(theme.INFO))
        for i, (ts, a, g) in enumerate(bins):
            cx = plot.left() + slot * (i + 0.5)
            if a > 0:
                h = plot.height() * a / atop
                p.drawRoundedRect(QRectF(cx - bw / 2, plot.bottom() - h, bw, h), 2, 2)
            layout["bars"].append((cx, a))
        if show_skill:
            path = QPainterPath()
            for i, (ts, a, g) in enumerate(bins):
                cx = plot.left() + slot * (i + 0.5)
                y = plot.bottom() - plot.height() * g / gtop
                if self.now is not None and ts > self.now + 1:
                    break                                   # bins after 'now' are padding, not zero skill gain
                path.moveTo(cx, y) if i == 0 else path.lineTo(cx, y)
                layout["skill_points"].append((cx, y))
            p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(theme.ACCENT), 2)); p.drawPath(path)
            p.setPen(Qt.NoPen); p.setBrush(QColor(theme.ACCENT))
            for cx, y in layout["skill_points"]:
                p.drawEllipse(QPointF(cx, y), 2.5, 2.5)
        # x axis: local-time labels at bin starts, thinned so they never overlap
        p.setPen(QColor(theme.MUTED))
        span = bins[-1][0] + self.bin_s - bins[0][0]
        fmt = "%H:%M" if span < 2 * 86400 else "%d %b %H:%M"
        labels = [time.strftime(fmt, time.localtime(b[0])) for b in bins]
        lw = max(fm.horizontalAdvance(t) for t in labels) + 12
        step = max(1, int(math.ceil(lw / slot)))
        for i in range(0, n, step):
            x = plot.left() + slot * i
            p.setPen(QPen(QColor(theme.BORDER), 1)); p.drawLine(QPointF(x, plot.bottom()), QPointF(x, plot.bottom() + 4))
            p.setPen(QColor(theme.MUTED))
            rect = QRectF(x - lw / 2, plot.bottom() + 5, lw, fm.height())
            if rect.left() < 0:
                rect.moveLeft(0)
            if rect.right() > r.width():
                rect.moveRight(r.width())
            p.drawText(rect, Qt.AlignCenter, labels[i])
            layout["x_labels"].append((rect.left(), rect.top(), rect.right(), rect.bottom(), labels[i]))
        # legend
        ly = r.height() - fm.height() - 4
        lx = plot.left()
        p.setPen(Qt.NoPen); p.setBrush(QColor(theme.INFO)); p.drawRect(QRectF(lx, ly + fm.height() / 2 - 4, 9, 9))
        p.setPen(QColor(theme.MUTED))
        t1 = "actions per %s" % session_mod.fmt_bin(self.bin_s)
        p.drawText(QRectF(lx + 13, ly, 200, fm.height()), Qt.AlignLeft | Qt.AlignVCenter, t1)
        lx += 13 + fm.horizontalAdvance(t1) + 18
        if show_skill:
            p.setPen(QPen(QColor(theme.ACCENT), 2)); p.drawLine(QPointF(lx, ly + fm.height() / 2), QPointF(lx + 14, ly + fm.height() / 2))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(lx + 18, ly, 200, fm.height()), Qt.AlignLeft | Qt.AlignVCenter, "skill gain per %s" % session_mod.fmt_bin(self.bin_s))
        else:
            p.drawText(QRectF(lx, ly, 200, fm.height()), Qt.AlignLeft | Qt.AlignVCenter, "no skill gains yet")
        p.end()


class SessionPage(QWidget):
    CARDS = (("duration", "Duration (h:mm)"), ("actions", "Actions"), ("per_hour", "Actions / hour"),
             ("gains", "Skill gains"), ("gained", "Total skill gained"), ("pms", "Private messages"))

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        from PySide6.QtGui import QFont, QFontMetrics
        self.hub = ctl.tools
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        tl = QVBoxLayout(); tl.setSpacing(0)
        self.title = QLabel("Session"); self.title.setObjectName("h2")
        self.explain = _note("Activity since you opened the app, or since you pressed Reset session.  Counted from your own "
                             "event log: completed actions, skill gains and private messages.")
        self.summary = self.explain          # older callers read .summary
        tl.addWidget(self.title); tl.addWidget(self.explain)
        rb = QPushButton("Reset session"); rb.clicked.connect(lambda: (self.hub.session.reset(), self.refresh(True)))
        top.addLayout(tl, 1); top.addWidget(rb, 0, Qt.AlignTop)
        v.addLayout(top)
        cards = QHBoxLayout(); cards.setSpacing(8)
        self.cards = {}
        for key, label in self.CARDS:
            f = QFrame(); f.setObjectName("statcard"); fl = QVBoxLayout(f); fl.setContentsMargins(10, 6, 10, 6); fl.setSpacing(0)
            val = QLabel("-"); val.setObjectName("statvalue")
            lab = QLabel(label); lab.setObjectName("statlabel")
            vf = QFont(val.font()); vf.setPixelSize(22); vf.setBold(True)
            lf = QFont(lab.font()); lf.setPixelSize(11)
            val.setMinimumHeight(QFontMetrics(vf).height() + 2)
            val.setMinimumWidth(QFontMetrics(vf).horizontalAdvance("00:00:00") + 6)
            lab.setMinimumHeight(QFontMetrics(lf).height() + 2)
            f.setMinimumWidth(QFontMetrics(lf).horizontalAdvance(label.upper()) + 24)
            fl.addWidget(val); fl.addWidget(lab); cards.addWidget(f, 1); self.cards[key] = val
        v.addLayout(cards)
        self.chart = SessionChart()
        v.addWidget(self.chart, 2)
        h = QHBoxLayout()
        lv = QVBoxLayout(); rv = QVBoxLayout()
        la = QLabel("Actions"); la.setObjectName("h2")
        lk = QLabel("Log events"); lk.setObjectName("h2")
        self.actions = _session_table(["Action", "Count", "Per hour"], (1, 2))
        self.kinds = _session_table(["Log event", "Count"], (1,))
        lv.addWidget(la); lv.addWidget(self.actions, 1)
        rv.addWidget(lk); rv.addWidget(self.kinds, 1)
        h.addLayout(lv, 1); h.addLayout(rv, 1)
        v.addLayout(h, 1)

    def refresh(self, force=False):
        s = self.hub.session
        with self.hub._lock:
            now = s.clock()
            started = s.started
            acts = dict(s.actions); kinds = dict(s.counts)
            fine = list(s.fine); coarse = list(s.buckets)
            gains, gained, pms = s.skill_lines, s.skill_gain, s.pms
            ph = s.per_hour()
            hours = s.hours()
        total = sum(acts.values())
        self.cards["duration"].setText(session_mod.fmt_hm(now - started))
        self.cards["actions"].setText("%d" % total)
        self.cards["per_hour"].setText("%.0f" % (total / hours))
        self.cards["gains"].setText("%d" % gains)
        self.cards["gained"].setText(("+%.4f" % gained).rstrip("0").rstrip(".") if gained else "0")
        self.cards["pms"].setText("%d" % pms)
        _fill_session_table(self.actions, [(k, session_mod.action_label(k), [(v, "%d" % v), (ph.get(k, 0), "%.0f" % ph.get(k, 0))])
                                           for k, v in acts.items()])
        _fill_session_table(self.kinds, [(k, session_mod.event_label(k), [(v, "%d" % v)]) for k, v in kinds.items()])
        bin_s, bins = session_mod.chart_bins(started, now, fine, coarse)
        active = total > 0 or gains > 0 or bool(kinds) or pms > 0
        self.chart.set_data(bin_s, bins, active, now)


class MarketPage(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl, self.hub = ctl, ctl.tools
        v = QVBoxLayout(self)
        v.addWidget(_note("Merchant purchases, upkeep and delivery charges are logged automatically from your event log (the game "
                          "does not name the item - edit it).  Sales are not in your logs: add them by hand.  Prices like "
                          "'1s 20c', '1 silver 20 copper' or '45c'."))
        cards = QHBoxLayout()
        self.cards = {}
        for k in ("buy", "sell", "cost", "profit"):
            f = QFrame(); f.setObjectName("statcard"); fl = QVBoxLayout(f)
            val = QLabel("0"); val.setObjectName("statvalue"); lab = QLabel({"buy": "bought", "sell": "sold", "cost": "costs / upkeep",
                                                                              "profit": "profit"}[k]); lab.setObjectName("statlabel")
            fl.addWidget(val); fl.addWidget(lab); cards.addWidget(f); self.cards[k] = val
        v.addLayout(cards)
        add = QHBoxLayout()
        self.kind = QComboBox(); self.kind.addItems(["sell", "buy", "cost"])
        self.item = QLineEdit(); self.item.setPlaceholderText("item")
        self.qty = QSpinBox(); self.qty.setRange(1, 100000); self.qty.setPrefix("x ")
        self.price = QLineEdit(); self.price.setPlaceholderText("total price, e.g. 1s 20c")
        b = QPushButton("Add"); b.clicked.connect(self._add)
        imp = QPushButton("Import old _Event logs"); imp.clicked.connect(self._import)
        for w in (self.kind, self.item, self.qty, self.price, b, imp):
            add.addWidget(w, 2 if w in (self.item, self.price) else 0)
        v.addLayout(add)
        sp = QSplitter(Qt.Horizontal)
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 0, 0)
        self.trades = _table(["When", "Type", "Item", "Qty", "Price", "From"])
        lv.addWidget(self.trades, 1)
        er = QHBoxLayout()
        self.rename = QLineEdit(); self.rename.setPlaceholderText("rename selected item")
        rb = QPushButton("Rename"); rb.clicked.connect(self._rename)
        db = QPushButton("Delete"); db.clicked.connect(self._delete)
        er.addWidget(self.rename, 1); er.addWidget(rb); er.addWidget(db)
        lv.addLayout(er)
        self.items = _table(["Item", "Bought", "Avg buy", "Sold", "Avg sell", "Margin/unit", "Profit"])
        ih = self.items.horizontalHeader()
        ih.setSectionResizeMode(QHeaderView.Interactive)
        ih.setSectionResizeMode(0, QHeaderView.Stretch)      # fit the pane instead of a horizontal scrollbar
        for c, w in enumerate((0, 62, 78, 56, 78, 92, 70)):
            if c:
                self.items.setColumnWidth(c, w)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.ElideRight)
        th2 = self.trades.horizontalHeader()
        th2.setSectionResizeMode(QHeaderView.Interactive)
        th2.setSectionResizeMode(2, QHeaderView.Stretch)
        for c, w in enumerate((118, 50, 0, 44, 90, 90)):
            if c != 2:
                self.trades.setColumnWidth(c, w)
        self.trades.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sp.addWidget(left); sp.addWidget(self.items)
        v.addWidget(sp, 1)
        self._stamp = -1

    @staticmethod
    def parse_price(text: str) -> int:
        import re
        t = re.sub(r"(\d+)\s*([gscGSC])\b", lambda m: "%s %s" % (m.group(1), {"g": "gold", "s": "silver", "c": "copper"}[m.group(2).lower()]), text)
        t = re.sub(r"(\d+)\s*i\b", r"\1 iron", t)
        return parse_money(t)

    def _add(self):
        price = self.parse_price(self.price.text())
        if price <= 0 or not self.item.text().strip():
            QMessageBox.warning(self, "Market", "Enter an item and a price (e.g. 1s 20c)."); return
        self.hub.market.add(self.kind.currentText(), self.item.text(), self.qty.value(), price)
        self.item.clear(); self.price.clear(); self.refresh(True)

    def _import(self):
        n = self.ctl.backfill_market()
        QMessageBox.information(self, "Market", "Imported %d charge / upkeep / delivery lines from your _Event logs." % n)
        self.refresh(True)

    def _rename(self):
        tid = _sel_id(self.trades)
        if tid and self.rename.text().strip():
            self.hub.market.edit(tid, item=self.rename.text().strip().lower()); self.rename.clear(); self.refresh(True)

    def _delete(self):
        tid = _sel_id(self.trades)
        if tid:
            self.hub.market.remove(tid); self.refresh(True)

    def refresh(self, force=False):
        m = self.hub.market
        if not force and m.stamp == self._stamp:
            return
        self._stamp = m.stamp
        with self.hub._lock:
            tot = m.totals(); trades = list(m.trades); items = m.by_item()
        for k, lab in self.cards.items():
            lab.setText(fmt_money(tot[k]))
            if k == "profit":
                lab.setStyleSheet("color: %s" % (theme.GOOD if tot[k] >= 0 else theme.BAD))
        trades = sorted(trades, key=lambda t: -t.ts)
        _fill(self.trades, [[time.strftime("%Y-%m-%d %H:%M", time.localtime(t.ts)), t.kind, t.item, "%g" % t.qty, fmt_money(t.price),
                             t.source] for t in trades], [t.id for t in trades])
        f = lambda x: fmt_money(round(x)) if x is not None else "-"
        _fill(self.items, [[a["item"], "%g" % a["bought"], f(a["avg_buy"]), "%g" % a["sold"], f(a["avg_sell"]), f(a["margin_per_unit"]),
                            fmt_money(a["profit"])] for a in items])


class ToolsTab(QTabWidget):
    PAGES = ("skills", "timers", "alerts", "session", "market")

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setObjectName("toolstabs")
        self.skills, self.timers, self.alerts = SkillsPage(ctl), TimersPage(ctl), AlertsPage(ctl)
        self.session, self.market = SessionPage(ctl), MarketPage(ctl)
        pages = [(self.skills, "Skills"), (self.timers, "Timers"), (self.alerts, "Alerts"), (self.session, "Session"),
                 (self.market, "Market")]
        self.PAGES = tuple(name.lower() for _, name in pages)
        for w, name in pages:
            self.addTab(w, name)
        self.currentChanged.connect(lambda _: self.refresh(True))
        self.refresh(True)

    def show_page(self, name: str):
        if name in self.PAGES:
            self.setCurrentIndex(self.PAGES.index(name))
        self.refresh(True)

    def refresh(self, force=False):
        w = self.currentWidget()
        if w is not None and hasattr(w, "refresh"):
            try:
                w.refresh(force)
            except Exception:
                pass
