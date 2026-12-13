"""Journal tab (1.1): read-only logbooks built from your own log files (see core/journal.py)."""
from __future__ import annotations

import collections
import math
import re
import time
from typing import List, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QStyledItemDelegate, QCheckBox, QComboBox, QHeaderView, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter, QTableWidget, QTabWidget, QVBoxLayout,
                               QWidget)

from ..tools.market import fmt_money
from ..journal import AE_TYPES, UNIT_LABEL, price_summary
from . import theme
from .tools_tab import Chart, _fill, _note, _sel_id, _table


def _t(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "-"


def _m(iron) -> str:
    return "-" if iron is None else fmt_money(int(iron))


class _Page(QWidget):
    every = 5.0

    def __init__(self, ctl, note: str, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.v = QVBoxLayout(self)
        self.v.addWidget(_note(note))
        self._last = 0.0

    @property
    def j(self):
        return self.ctl.journal

    def refresh(self, force=False):
        now = time.time()
        if not force and now - self._last < self.every:
            return
        self._last = now
        with self.j.lock:
            self.fill()

    def fill(self):
        pass


ARRIVED_ROLE = Qt.UserRole + 1          # the delivery's "arrived" flag, kept on the Arrived cell


class DeliveryButtonsDelegate(QStyledItemDelegate):
    """Paints an 'Arrived' and a 'Not arrived' button in the Arrived cell of each delivery row (no widget per row, so
    thousands of deliveries stay fast) and turns a click on one of them into a mark for that row only."""
    LABELS = (("Arrived", True, "Mark this delivery as arrived"), ("Not arrived", False, "Mark this delivery as not arrived"))
    PAD_X, GAP, MARGIN, PAD_Y = 11, 4, 4, 3

    def __init__(self, page):
        super().__init__(page.table)
        self.page = page
        self._hover = None                     # (row, button index) under the mouse

    @staticmethod
    def button_font(base):
        from PySide6.QtGui import QFont
        f = QFont(base)
        f.setBold(True)
        f.setPixelSize(12)
        return f

    def metrics(self, base):
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(self.button_font(base))
        widths = [fm.horizontalAdvance(t) + 2 * self.PAD_X + 2 for t, _o, _tip in self.LABELS]
        height = max(fm.height(), 16) + 2 * self.PAD_Y + 2
        return widths, height

    def size_hint(self, base):
        widths, height = self.metrics(base)
        return sum(widths) + self.GAP + 2 * self.MARGIN + 6, height + 6

    def button_rects(self, rect, base):
        widths, height = self.metrics(base)
        y = rect.y() + (rect.height() - height) / 2.0
        x = rect.x() + self.MARGIN
        out = []
        for w in widths:
            out.append(QRectF(x, y, w, height))
            x += w + self.GAP
        return out

    def paint(self, painter, option, index):
        from PySide6.QtGui import QLinearGradient, QBrush
        self.initStyleOption(option, index)
        opt = option
        style = opt.widget.style() if opt.widget is not None else None
        text = opt.text
        opt.text = ""
        if style is not None:
            style.drawControl(style.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        arrived = bool(index.data(ARRIVED_ROLE))
        forge = theme.CURRENT == "forge"
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setFont(self.button_font(opt.font))
        for k, (r, (label, on, _tip)) in enumerate(zip(self.button_rects(opt.rect, opt.font), self.LABELS)):
            checked = arrived == on
            hover = self._hover == (index.row(), k)
            if checked:
                if forge:
                    g = QLinearGradient(r.topLeft(), r.bottomLeft()); g.setColorAt(0, QColor("#ffb45a")); g.setColorAt(1, QColor("#c2520f"))
                    painter.setBrush(QBrush(g)); painter.setPen(QPen(QColor("#ffd08a"), 1))
                else:
                    painter.setBrush(QColor(theme.ACCENT)); painter.setPen(QPen(QColor(theme.ACCENT), 1))
                fg = QColor("#1e0d03") if forge else QColor(theme.PANEL)
            else:
                if forge:
                    g = QLinearGradient(r.topLeft(), r.bottomLeft())
                    if hover:
                        g.setColorAt(0, QColor("#5a4a3c")); g.setColorAt(0.5, QColor("#3d3027")); g.setColorAt(1, QColor("#2a211a"))
                    else:
                        g.setColorAt(0, QColor("#46413b")); g.setColorAt(0.5, QColor("#2f2b27")); g.setColorAt(1, QColor("#211f1c"))
                    painter.setBrush(QBrush(g)); painter.setPen(QPen(QColor("#e8731c" if hover else "#0c0b0a"), 1))
                    fg = QColor("#ffe6bf" if hover else "#e6d8b8")
                else:
                    painter.setBrush(QColor(theme.PANEL2)); painter.setPen(QPen(QColor(theme.BORDER), 1))
                    fg = QColor(theme.TEXT)
            painter.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
            painter.setPen(fg)
            painter.drawText(r, Qt.AlignCenter, label)
        painter.restore()

    def _button_at(self, pos, rect, base):
        for k, r in enumerate(self.button_rects(rect, base)):
            if r.contains(QPointF(pos)):
                return k
        return None

    def editorEvent(self, event, model, option, index):
        from PySide6.QtCore import QEvent
        t = event.type()
        if t in (QEvent.MouseButtonRelease, QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            if event.button() == Qt.LeftButton:
                k = self._button_at(event.position().toPoint(), option.rect, option.font)
                if k is not None:
                    if t == QEvent.MouseButtonRelease:
                        eid = index.sibling(index.row(), 0).data(Qt.UserRole)
                        self.page._mark(eid, self.LABELS[k][1])
                    return True
        return super().editorEvent(event, model, option, index)

    def helpEvent(self, event, view, option, index):
        from PySide6.QtWidgets import QToolTip
        k = self._button_at(event.pos(), option.rect, option.font)
        if k is None:
            QToolTip.hideText()
            return True
        QToolTip.showText(event.globalPos(), self.LABELS[k][2], view)
        return True


class DeliveriesPage(_Page):
    COL_ARRIVED = 5

    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Deliveries and mail read from your event log.  The game does not log when a delivery arrives, "
                              "so mark it yourself with the 'Arrived' / 'Not arrived' buttons on its row; examining the sealed "
                              "crate marks it 'crate seen'.  The bank column is your balance when you accepted, if the game "
                              "logged one.", parent)
        self.status = QLabel(); self.v.addWidget(self.status)
        self.table = _table(["When", "Type", "Who", "Status", "Bank", "Arrived", "Note"])
        self.delegate = DeliveryButtonsDelegate(self)
        self.table.setItemDelegateForColumn(self.COL_ARRIVED, self.delegate)
        self.table.setMouseTracking(True)
        self.table.horizontalHeader().setSectionResizeMode(self.COL_ARRIVED, QHeaderView.Interactive)
        self.v.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.note = QLineEdit(); self.note.setPlaceholderText("note for the selected delivery")
        b = QPushButton("Save note"); b.clicked.connect(self._save_note)
        row.addWidget(self.note, 1); row.addWidget(b)
        self.v.addLayout(row)
        self._shown = None                     # what the table currently shows (ids + cell texts)
        self._fit_buttons()

    def _fit_buttons(self):
        """Column wide enough and rows tall enough for both button labels, from the current font (any DPI / scaling)."""
        w, h = self.delegate.size_hint(self.table.font())
        self.table.horizontalHeader().setMinimumSectionSize(min(self.table.horizontalHeader().minimumSectionSize(), 20))
        if self.table.columnWidth(self.COL_ARRIVED) < w:
            self.table.setColumnWidth(self.COL_ARRIVED, w)
        vh = self.table.verticalHeader()
        if vh.defaultSectionSize() < h:
            vh.setDefaultSectionSize(h)
        for i in range(self.table.rowCount()):
            if self.table.rowHeight(i) < h:
                self.table.setRowHeight(i, h)

    def _mark(self, eid, on):
        """Mark one delivery: save its flag and repaint only its own row (no table rebuild)."""
        if not eid:
            return
        self.j.delivery_mark(eid, on)
        t = self.table
        for i in range(t.rowCount()):
            it = t.item(i, 0)
            if it is not None and it.data(Qt.UserRole) == eid:
                cell = t.item(i, self.COL_ARRIVED)
                if cell is not None:
                    cell.setData(ARRIVED_ROLE, bool(on))
                break

    def _save_note(self):
        eid = _sel_id(self.table)
        if eid:
            note = self.note.text().strip()
            self.j.delivery_note(eid, note); self.note.clear()
            for i in range(self.table.rowCount()):
                it = self.table.item(i, 0)
                if it is not None and it.data(Qt.UserRole) == eid and self.table.item(i, 6) is not None:
                    self.table.item(i, 6).setText(note)
                    break
            self.refresh(True)

    def arrived_state(self, row: int) -> bool:
        it = self.table.item(row, self.COL_ARRIVED)
        return bool(it.data(ARRIVED_ROLE)) if it is not None else False

    def fill(self):
        d = self.j.deliveries
        w = d.waiting_to_accept()
        self.status.setText("Deliveries waiting to be accepted: %d    Mail waiting: %d" % (w, d.mail_waiting[1]))
        es = list(reversed(d.entries))
        kinds = {"in": "delivery in", "out": "delivery out", "mail_in": "mail in", "mail_out": "mail out"}
        rows, ids, states = [], [], []
        for e in es:
            u = self.j.delivery_user(e["id"])
            states.append(bool(u.get("arrived")))
            ids.append(e["id"])
            rows.append([_t(e["ts"]), kinds.get(e["kind"], e["kind"]), e["who"], e["status"], _m(e["bank"]),
                         "", u.get("note", "")])
        key = (tuple(ids), tuple(tuple(r) for r in rows))
        if key == self._shown and self.table.rowCount() == len(ids):
            for i, arrived in enumerate(states):          # same rows: only sync the flags, nothing is rebuilt
                cell = self.table.item(i, self.COL_ARRIVED)
                if cell is not None and bool(cell.data(ARRIVED_ROLE)) != arrived:
                    cell.setData(ARRIVED_ROLE, arrived)
            return
        _fill(self.table, rows, ids)
        for i, arrived in enumerate(states):
            self.table.item(i, self.COL_ARRIVED).setData(ARRIVED_ROLE, arrived)
        self._shown = key
        self._fit_buttons()


class PricesPage(_Page):
    """Trade price search.  Searches run on Enter / the Search button / after a short typing pause, never on the 1 s
    window tick unless something changed; the table shows at most MAX_ROWS rows and uses fixed column widths (resizing
    columns to their contents on every refill of a visible table took tens of seconds)."""
    every = 5.0
    MAX_ROWS = 250
    DEBOUNCE_MS = 400

    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Search what people asked for an item in Trade chat (your Trade logs).  Press Enter or Search.  "
                              "Prices are turned into a price per 1k (bulk, by weight), per kg or each, so offers can be compared; "
                              "lot prices like '6k mortar 18s' or a linked stack are divided by the amount.  When a message lists "
                              "several items the price is matched to your search word, which can be wrong - check the full message.",
                         parent)
        row = QHBoxLayout()
        self.q = QLineEdit(); self.q.setPlaceholderText("item, e.g. pickaxe")
        self.q.returnPressed.connect(self._search_now)
        self._debounce = QTimer(self); self._debounce.setSingleShot(True); self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self._search_now)
        self.q.textChanged.connect(lambda _t: self._debounce.start())
        b = QPushButton("Search"); b.clicked.connect(self._search_now)
        row.addWidget(self.q, 1); row.addWidget(b)
        self.v.addLayout(row)
        self.summary = QLabel(""); self.summary.setWordWrap(True); self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f = self.summary.font(); f.setBold(True); f.setPointSizeF(max(f.pointSizeF(), 9.0) + 1.5); self.summary.setFont(f)
        self.v.addWidget(self.summary)
        self.detail = QLabel(""); self.detail.setWordWrap(True); self.detail.setProperty("role", "muted")
        self.v.addWidget(self.detail)
        sp = QSplitter(Qt.Vertical)
        self.table = _table(["When", "Who", "Type", "Price", "Listed", "QL", "Message"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        for c, w in enumerate((125, 120, 50, 150, 110, 60)):
            self.table.setColumnWidth(c, w)
        self.chart = Chart(title="Price over time (silver)", money=True)
        sp.addWidget(self.table); sp.addWidget(self.chart)
        self._split = sp
        sp.setStretchFactor(0, 3); sp.setStretchFactor(1, 2)
        sp.setSizes([420, 240])
        sp.splitterMoved.connect(lambda *_a: self._snap_rows())
        self.table.setVerticalScrollMode(QTableWidget.ScrollPerItem)
        self.v.addWidget(sp, 1)
        self._done = None                      # (term, number of Trade lines, loaded) of the results shown
        self._rows: List[dict] = []

    def _search_now(self):
        self._debounce.stop()
        self.refresh(True)

    def refresh(self, force=False):
        j = self.j
        key = (self.q.text().strip().lower(), len(j.prices.msgs), bool(getattr(j, "loaded", True)))
        if not force and key == self._done:
            return
        if self._debounce.isActive() and not force:
            return                             # the user is still typing
        now = time.time()
        if not force and now - self._last < self.every:
            return
        self._last = now
        with j.lock:
            self.fill()

    @staticmethod
    def price_text(r: dict) -> str:
        if not r.get("norm"):
            return "-"
        u = r.get("unit", "")
        if u == "piece":
            return _m(r["norm"]) + " each"
        return _m(r["norm"]) + " " + UNIT_LABEL.get(u, u)

    def fill(self):
        term = self.q.text().strip()
        rows = self.j.prices.search(term, limit=5000) if len(term) >= 2 else []
        self._rows = rows
        self._done = (term.lower(), len(self.j.prices.msgs), bool(getattr(self.j, "loaded", True)))
        if not term:
            self.summary.setText("%d Trade lines loaded." % len(self.j.prices.msgs))
            self.detail.setText("")
        elif len(term) < 2:
            self.summary.setText("Type at least 2 letters."); self.detail.setText("")
        else:
            self.summary.setText("\n".join(price_summary(rows)))
            priced = sum(1 for r in rows if r.get("norm"))
            extra = "  Showing the newest %d." % self.MAX_ROWS if len(rows) > self.MAX_ROWS else ""
            self.detail.setText("'%s': %d Trade messages, %d with a price.%s" % (term, len(rows), priced, extra))
        shown = rows[:self.MAX_ROWS]
        self.table.setUpdatesEnabled(False)
        try:
            _fill(self.table, [[_t(r["ts"]), r["sender"], r["intent"] or "-", self.price_text(r),
                                (_m(r["listed"]) + (" (" + r["how"] + ")" if r.get("how") else "")) if r.get("listed") else "-",
                                "" if r["ql"] is None else "%g" % r["ql"], r["text"]] for r in shown])
        finally:
            self.table.setUpdatesEnabled(True)
        # chart: the unit with the most offers, WTS and WTB separately, at most 400 points each
        quoted = [r for r in rows if r.get("norm")]
        series = []
        if quoted:
            units: dict = {}
            for r in quoted:
                units[r["unit"]] = units.get(r["unit"], 0) + 1
            unit = max(units, key=units.get)
            for intent, colour in ((("WTS", "#1f6f9a"), ("WTB", "#b3590a"), ("", "#6b7480")) if theme.CURRENT == "forge"
                                   else (("WTS", "#4fc3f7"), ("WTB", "#ffb74d"), ("", "#b0bec5"))):
                pts = sorted((r["ts"], r["norm"]) for r in quoted if r["unit"] == unit
                             and (r["intent"] == intent or (intent == "" and r["intent"] not in ("WTS", "WTB"))))
                if len(pts) > 400:
                    step = len(pts) / 400.0
                    pts = [pts[int(k * step)] for k in range(400)]
                if pts:
                    series.append((("%s " % intent) + UNIT_LABEL.get(unit, unit), colour, pts, "line"))
        self.chart.set_series(series)


    def _snap_rows(self):
        """Keep the table pane a whole number of rows tall, so the last visible row is never cut in half."""
        t = self.table
        rh = t.rowHeight(0) if t.rowCount() else t.verticalHeader().defaultSectionSize()
        if rh <= 0:
            return
        base = t.horizontalHeader().height() + 2 * t.frameWidth()
        avail = t.height() - base
        sizes = self._split.sizes()
        total = sum(sizes)
        rows = max(3, avail // rh)
        want = base + rows * rh
        if avail - rows * rh < 2 or total - want < 140:
            return
        self._split.blockSignals(True)
        self._split.setSizes([want, total - want])
        self._split.blockSignals(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._snap_rows)


class AffinitiesPage(_Page):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Foods the game said might give an insight (affinity) and the insights you actually got.", parent)
        sp = QSplitter(Qt.Horizontal)
        self.foods = _table(["Food", "Skill", "Times", "Last"])
        self.gains = _table(["When", "Skill", "Likely food"])
        sp.addWidget(self.foods); sp.addWidget(self.gains)
        self.v.addWidget(sp, 1)

    def fill(self):
        a = self.j.affinities
        f = sorted(a.foods.items(), key=lambda kv: -kv[1][-1])
        _fill(self.foods, [[k[0], k[1], len(v), _t(v[-1])] for k, v in f])
        _fill(self.gains, [[_t(g["ts"]), g["skill"], g["food"] or "-"] for g in reversed(a.gains)])



# ------------------------------------------------------------------ rarity charts (1.1.2)
ACTIVITY_NAMES = [
    (r"^mine\b", "Mining"),
    (r"^dig\b", "Digging"),
    (r"^chip away", "Chipping rock"),
    (r"^create a smaller log|^cut down|^cut ", "Cutting wood"),
    (r"clear away", "Clearing dirt and rock"),
    (r"^add a little bit more|^add ", "Crafting"),
    (r"^improve\b", "Improving"),
    (r"^harvest\b", "Harvesting"),
    (r"^forage\b", "Foraging"),
    (r"^fish", "Fishing"),
]


def activity_label(key: str) -> str:
    """Readable activity name for the rarity chart ('mine' -> 'Mining')."""
    if not key or key.startswith("(unknown"):
        return "Unknown activity"
    low = key.lower()
    for rx, name in ACTIVITY_NAMES:
        if re.search(rx, low):
            return name
    return key[:1].upper() + key[1:]


def group_activities(pairs) -> List[Tuple[str, int]]:
    c: collections.Counter = collections.Counter()
    for k, n in pairs:
        c[activity_label(k)] += n
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


def by_month(moments) -> List[Tuple[str, int]]:
    """[('2024-10', 4), ...] for months that had moments, oldest first."""
    c = collections.Counter(time.strftime("%Y-%m", time.localtime(m["ts"])) for m in moments)
    return sorted(c.items())


class _Panel(QWidget):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.title = title

    def _frame(self, p: QPainter):
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(0, 0, -1, -1)
        p.fillRect(r, QColor(theme.PANEL))
        p.setPen(QPen(QColor(theme.BORDER))); p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(12, 6, r.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        return r


class ActivityBars(_Panel):
    """Horizontal bars, one per activity, largest first, count at the end of each bar."""

    def __init__(self, parent=None):
        super().__init__("Moments of inspiration by activity", parent)
        self.rows: List[Tuple[str, int]] = []
        self.setMinimumHeight(170)

    def set_rows(self, rows):
        self.rows = list(rows); self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        r = self._frame(p)
        if not self.rows:
            p.drawText(r.adjusted(0, 24, 0, 0), Qt.AlignCenter, "No moments of inspiration in your event logs yet.")
            p.end(); return
        fm = p.fontMetrics()
        rows = self.rows[:10]
        top, bottom = 32, r.height() - 10
        slot = (bottom - top) / max(1, len(rows))
        bh = max(6.0, min(22.0, slot * 0.62))
        lab_w = min(max(fm.horizontalAdvance(k) for k, _ in rows) + 12, int(r.width() * 0.42))
        x0 = 12 + lab_w
        cnt_w = fm.horizontalAdvance(str(max(n for _, n in rows))) + 10
        avail = max(10.0, r.right() - 12 - cnt_w - x0)
        mx = max(n for _, n in rows)
        for i, (k, n) in enumerate(rows):
            cy = top + slot * i + slot / 2
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(12, cy - 9, lab_w - 8, 18), Qt.AlignRight | Qt.AlignVCenter,
                       fm.elidedText(k, Qt.ElideRight, lab_w - 8))
            w = max(2.0, avail * n / mx)
            p.setPen(Qt.NoPen); p.setBrush(QColor(theme.ACCENT if theme.CURRENT in ("modern", "forge") else "#ffd54f"))
            p.drawRoundedRect(QRectF(x0, cy - bh / 2, w, bh), 3, 3)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(x0 + w + 6, cy - 9, cnt_w + 4, 18), Qt.AlignLeft | Qt.AlignVCenter, str(n))
        if len(self.rows) > len(rows):
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(12, r.height() - 20, r.width() - 24, 16), Qt.AlignRight, "+%d more" % (len(self.rows) - len(rows)))
        p.end()


class MonthColumns(_Panel):
    """One column per month that had moments (at most the latest 18), month labels like 'Dec 26'."""

    MAX_MONTHS = 18

    def __init__(self, parent=None):
        super().__init__("Moments per month", parent)
        self.rows: List[Tuple[str, int]] = []
        self.setMinimumHeight(170)

    def set_rows(self, rows):
        self.rows = list(rows)[-self.MAX_MONTHS:]; self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        r = self._frame(p)
        if not self.rows:
            p.drawText(r.adjusted(0, 24, 0, 0), Qt.AlignCenter, "No moments of inspiration in your event logs yet.")
            p.end(); return
        fm = p.fontMetrics()
        mx = max(n for _, n in self.rows)
        step = 1
        while mx / step > 5:
            step += 1 if step < 5 else 5
        top_v = int(math.ceil(mx / step) * step)
        ticks = top_v // step
        left = 12 + max(fm.horizontalAdvance(str(top_v * i // ticks)) for i in range(ticks + 1)) + 8
        plot = QRectF(left, 34, max(10.0, r.width() - left - 14), max(10.0, r.height() - 34 - 26))
        p.setPen(QPen(QColor(theme.BORDER), 1, Qt.DotLine))
        for i in range(ticks + 1):
            y = plot.bottom() - plot.height() * i / ticks
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, str(top_v * i // ticks))
            p.setPen(QPen(QColor(theme.BORDER), 1, Qt.DotLine))
        n = len(self.rows)
        slot = plot.width() / n
        bw = max(4.0, min(46.0, slot * 0.6))
        label_every = max(1, int(math.ceil(fm.horizontalAdvance("Sep 25") + 8) / max(1.0, slot)))
        for i, (ym, cnt) in enumerate(self.rows):
            cx = plot.left() + slot * i + slot / 2
            h = plot.height() * cnt / top_v
            p.setPen(Qt.NoPen); p.setBrush(QColor(theme.ACCENT if theme.CURRENT in ("modern", "forge") else "#ffd54f"))
            p.drawRoundedRect(QRectF(cx - bw / 2, plot.bottom() - h, bw, h), 3, 3)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(cx - slot / 2, plot.bottom() - h - 17, slot, 16), Qt.AlignCenter, str(cnt))
            if i % label_every == 0 or label_every == 1:
                try:
                    lab = time.strftime("%b %y", time.strptime(ym, "%Y-%m"))
                except ValueError:
                    lab = ym
                p.setPen(QColor(theme.MUTED))
                p.drawText(QRectF(cx - 30, plot.bottom() + 4, 60, 16), Qt.AlignCenter, lab)
        p.end()


class RarityPage(_Page):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Moments of inspiration (the activity is the next action you logged) and rare, supreme or fantastic "
                              "items you examined.", parent)
        top = QHBoxLayout()
        self.summary = QLabel(); top.addWidget(self.summary)
        top.addStretch(1)
        self.rarity_counts = QLabel(); self.rarity_counts.setTextFormat(Qt.RichText); top.addWidget(self.rarity_counts)
        self.v.addLayout(top)
        charts = QSplitter(Qt.Horizontal)
        self.acts = ActivityBars()
        self.months = MonthColumns()
        charts.addWidget(self.acts); charts.addWidget(self.months)
        charts.setStretchFactor(0, 3); charts.setStretchFactor(1, 2)
        charts.setChildrenCollapsible(False)
        self.charts = charts
        self.items = _table(["When", "Rarity", "Item", "QL"])
        vs = QSplitter(Qt.Vertical)
        vs.addWidget(charts); vs.addWidget(self.items)
        vs.setStretchFactor(0, 3); vs.setStretchFactor(1, 2)
        vs.setChildrenCollapsible(False)
        self.v.addWidget(vs, 1)

    def fill(self):
        r = self.j.rarity
        self.summary.setText("%d moments of inspiration, %d rare+ items examined." % (len(r.moments), len(r.items)))
        c = collections.Counter(i["rarity"] for i in r.items)
        colours = ({"rare": "#1f5f99", "supreme": "#7a3fa0", "fantastic": "#b3590a"} if theme.CURRENT == "forge"
                   else {"rare": "#6bb0e8", "supreme": "#c792ea", "fantastic": "#f0a84b"})
        bits = ['<span style="color:%s">&#9632; %d %s</span>' % (colours[k], c[k], k) for k in ("rare", "supreme", "fantastic") if c[k]]
        self.rarity_counts.setText("&nbsp;&nbsp;".join(bits))
        self.acts.set_rows(group_activities(r.activities_full()))
        self.months.set_rows(by_month(r.moments))
        _fill(self.items, [[_t(i["ts"]), i["rarity"], i["item"], "" if i["ql"] is None else "%.2f" % i["ql"]] for i in reversed(r.items)])


class AnimalsPage(_Page):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Animals you examined. Examine text does not include the name: smile at (or lead) the animal "
                              "just before examining it and the name is picked up. Pregnancy due values are the game's "
                              "skill-qualified estimate, not an exact timer; precision and server timing can vary.", parent)
        self.table = _table(["When", "Name", "Species", "Sex", "Traits", "Colour", "Mother", "Father", "Brand", "Care", "Due"])
        ah = self.table.horizontalHeader()
        ah.setSectionResizeMode(QHeaderView.Interactive)
        ah.setStretchLastSection(False)
        ah.setSectionResizeMode(1, QHeaderView.Stretch)      # the name takes the spare width; no horizontal scrollbar
        for c, w in enumerate((128, 0, 76, 62, 58, 100, 104, 104, 64, 60, 104)):
            if c != 1:
                self.table.setColumnWidth(c, w)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setTextElideMode(Qt.ElideRight)
        self.v.addWidget(self.table, 1)

    def fill(self):
        rs = list(reversed(self.j.animals.records))
        _fill(self.table, [[_t(r["ts"]), r["name"], r["species"], r["sex"], r["traits"], r["colour"], r["mother"], r["father"],
                            r["brand"], r["care"], r["due"]] for r in rs])
        for i in range(self.table.rowCount()):           # full text on hover where a narrow column cuts it off
            for c in range(self.table.columnCount()):
                it = self.table.item(i, c)
                if it is not None and it.text():
                    it.setToolTip(it.text())


class BankPage(_Page):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Every bank balance the game logged, the change since the previous one, and the nearest line "
                              "that probably caused it (within 10 seconds - a guess, not a statement).", parent)
        sp = QSplitter(Qt.Vertical)
        self.table = _table(["When", "Balance", "Change", "Likely cause"])
        self.chart = Chart(title="Bank balance (silver)", money=True)
        sp.addWidget(self.table); sp.addWidget(self.chart)
        self.v.addWidget(sp, 1)

    def fill(self):
        rows = self.j.bank.rows()
        ch = lambda c: "" if c is None else ("+" if c > 0 else "-" if c < 0 else "") + fmt_money(abs(c))
        _fill(self.table, [[_t(r["ts"]), _m(r["balance"]), ch(r["change"]), r["cause"]] for r in reversed(rows)])
        self.chart.set_series([("balance", theme.ACCENT if theme.CURRENT in ("modern", "forge") else "#81c784", [(r["ts"], r["balance"]) for r in rows], "line")])


class ItemsPage(_Page):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Quality and damage each time you examined an item (the same item = same description).", parent)
        self.table = _table(["Item", "First QL", "Latest QL", "Change", "Damage", "Readings", "Last seen", "Description"])
        self.v.addWidget(self.table, 1)

    def fill(self):
        its = sorted(self.j.items.items.values(), key=lambda i: -i["readings"][-1][0])[:2000]
        _fill(self.table, [[i["name"], "%.2f" % i["readings"][0][1], "%.2f" % i["readings"][-1][1],
                            "%+.2f" % (i["readings"][-1][1] - i["readings"][0][1]), "%.2f" % i["readings"][-1][2],
                            len(i["readings"]), _t(i["readings"][-1][0]), i["desc"]] for i in its])


class FriendsPage(_Page):
    every = 2.0
    FRESH = 12 * 3600

    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Friends from your _Friends log (the game writes it when a friend logs in or out).  'online' = logged in within the last 12 hours with no logout since; older sightings show as 'seen online'.", parent)
        self.alert = QCheckBox("Alert when a friend logs in")
        self.alert.setChecked(bool(ctl.journal.user.get("friend_alerts", True)))
        self.alert.toggled.connect(lambda on: self.j.set_friend_alerts(on))
        self.v.addWidget(self.alert)
        self.table = _table(["Friend", "Status", "Server", "Since"])
        self.v.addWidget(self.table, 1)

    def fill(self):
        # the game does not always log a logout (e.g. when you close the client), so an old 'online' is only a last sighting
        now = time.time()
        on = lambda s: bool(s.get("online")) and now - (s.get("ts") or 0) < self.FRESH
        st = sorted(self.j.friends.state.values(), key=lambda s: (not on(s), -(s.get("ts") or 0)))
        _fill(self.table, [[s["name"], "online" if on(s) else ("seen online" if s.get("online") else "offline"), s.get("server", ""),
                            _t(s.get("ts"))] for s in st])


class DeedsPage(_Page):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Deed disband warnings from your event log.  A new warning also pops up and plays the alert sound.",
                         parent)
        self.table = _table(["When", "Deed", "What"])
        self.v.addWidget(self.table, 1)

    def fill(self):
        _fill(self.table, [[_t(e["ts"]), e["deed"], e["what"]] for e in reversed(self.j.deeds.events)])


class AreaEventsPage(_Page):
    MAX_ROWS = 1000

    def __init__(self, ctl, parent=None):
        super().__init__(ctl, "Settlements founded or disbanded, unique creatures slain and rifts, in your local time.",
                         parent)
        tip = ("Sources: the shared archive of the official Wurm server message feeds (used while it is updated within the "
               "last 60 minutes), otherwise the official feed itself (the last 50 messages per server, cleared at every "
               "server restart).  Every message is kept in a local history, and the same announcements in your own event "
               "log are merged in.  The game only logs announcements made while you were online.")
        self.v.itemAt(0).widget().setToolTip(tip)
        info = QLabel("ⓘ"); info.setObjectName("muted"); info.setToolTip(tip)
        self.info = info
        self.v.itemAt(0).widget().hide()                  # the one-line note moves next to the status line
        srow = QHBoxLayout(); srow.setSpacing(6)
        note = QLabel("Settlements founded or disbanded, unique creatures slain and rifts, in your local time.")
        note.setObjectName("muted"); note.setToolTip(tip)
        self.status = QLabel(); self.status.setWordWrap(False); self.status.setObjectName("muted")
        srow.addWidget(note); srow.addWidget(self.info); srow.addStretch(1)
        self.v.addLayout(srow)
        self.v.addWidget(self.status)
        self.counts = QLabel(); self.counts.setWordWrap(True); self.v.addWidget(self.counts)
        row = QHBoxLayout()
        self.kind = QComboBox()
        self.kind.addItem("All types", "")
        for k, name in AE_TYPES.items():
            self.kind.addItem(name, k)
        self.kind.currentIndexChanged.connect(lambda _i: self.refresh(True))
        self.search = QLineEdit(); self.search.setPlaceholderText("search settlement, creature, player or server")
        self.search.textChanged.connect(lambda _t: self.refresh(True))
        self.server = QComboBox()
        self.server.addItem("My server", False); self.server.addItem("All servers", True)
        self.server.setCurrentIndex(1 if ctl.journal.user.get("area_all_servers") else 0)
        self.server.currentIndexChanged.connect(self._servers_changed)
        self.btn = QPushButton("Refresh"); self.btn.clicked.connect(self._manual)
        row.addWidget(self.kind); row.addWidget(self.search, 1); row.addWidget(self.server); row.addWidget(self.btn)
        self.v.addLayout(row)
        row2 = QHBoxLayout()
        self.popup = QCheckBox("Pop up when a unique is slain")
        self.popup.setChecked(bool(ctl.journal.user.get("unique_alerts", False)))
        self.popup.toggled.connect(lambda on: self.j.set_unique_alerts(on))
        row2.addWidget(self.popup); row2.addStretch(1)
        self.v.addLayout(row2)
        self.table = _table(["When", "Server", "Type", "Settlement or creature", "Player / players", "Source"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        for c, w in enumerate((130, 95, 170, 240, 220)):
            self.table.setColumnWidth(c, w)
        self.v.addWidget(self.table, 1)

    def _servers_changed(self, _i):
        self.j.set_area_all_servers(bool(self.server.currentData()))
        self.ctl.refresh_area_feed()
        self.refresh(True)

    def _manual(self):
        self.ctl.refresh_area_feed(force=True)
        self.refresh(True)

    def rows(self):
        from wurmcompanion.core.areafeed import merge_rows
        a = self.j.area
        feed = self.j.area_feed.history.all()
        if not self.j.user.get("area_all_servers") and a.server:
            feed = [d for d in feed if d["server"].lower() == a.server.lower()]
        return merge_rows(feed, a.events, a.server)

    def fill(self):
        self.ctl.refresh_area_feed()                 # throttled: at most once every 5 minutes per server
        a = self.j.area
        rows = self.rows()
        c = {k: 0 for k in AE_TYPES}
        for r in rows:
            c[r["kind"]] = c.get(r["kind"], 0) + 1
        scope = "all servers" if self.j.user.get("area_all_servers") else (a.server or "server not known yet")
        st = self.j.area_feed.status or "Server feed not checked yet."
        if not a.server and not self.j.user.get("area_all_servers"):
            st += "  Your server is read from the login line in your event log; choose All servers meanwhile."
        n = len(self.j.area_feed.history.all())
        self.status.setText("Showing %s.  %s  %d message%s in the local history." % (scope, st, n, "" if n == 1 else "s"))
        self.counts.setText("    ".join("%s: %d" % (AE_TYPES[k], c[k]) for k in AE_TYPES) + "    (total %d)" % len(rows))
        kind = self.kind.currentData() or ""
        q = self.search.text().strip().lower()
        shown = [r for r in rows if (not kind or r["kind"] == kind) and
                 (not q or q in " ".join((r["server"], r["type"], r["name"], r["who"])).lower())]
        _fill(self.table, [[_t(r["ts"]), r["server"] or "-", r["type"], r["name"], r["who"], r["source"]]
                           for r in shown[:self.MAX_ROWS]])
        for i in range(self.table.rowCount()):          # long lists of slayers: full text on hover
            for c in (3, 4):
                it = self.table.item(i, c)
                if it is not None and len(it.text()) > 30:
                    it.setToolTip(it.text())


class JournalTab(QTabWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setObjectName("journaltabs")
        # The Prices and Items pages are not shown for now (set aside until their data can be made more reliable);
        # their classes stay in this file, unused.
        pages = [(DeliveriesPage(ctl), "Deliveries"), (AffinitiesPage(ctl), "Affinities"),
                 (RarityPage(ctl), "Rarity"), (AnimalsPage(ctl), "Animals"), (BankPage(ctl), "Bank"),
                 (FriendsPage(ctl), "Friends"), (AreaEventsPage(ctl), "Area events"), (DeedsPage(ctl), "Deeds")]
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
