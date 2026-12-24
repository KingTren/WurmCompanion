"""Market tab: Trade & Prices, Cost Projector, Watchlist and the Spending Ledger.

Reads the player's own Trade chat logs (through the controller's shared TradeMarket).  Nothing here sends input to the
game."""
from __future__ import annotations

import time
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import theme
from .map_tab import NoWheelCombo
from ..tools.market import fmt_money
from ..tools.trade_market import BASIS, BASIS_LABEL, KEY_UNIT, SIDES, UNITS, parse_user_money
from ..tools.clusters import CLUSTERS, EPIC, NFI, SFI

CLUSTER_CHOICES = (("", "All clusters"),
                   (NFI, "NFI (%s)" % ", ".join(CLUSTERS[NFI])),
                   (SFI, "SFI (%s)" % ", ".join(CLUSTERS[SFI])),
                   (EPIC, "Epic (Elevation, Affliction, Desertion, Serenity)"))
CLUSTER_TIP = ("Trade chat is shared by a whole cluster. Each Trade post is tagged with the cluster the character was on "
               "at that time, from that character's own Event logs (the server named on login and after a portal).\n"
               "NFI: %s (and Defiance).  SFI: %s (and Chaos, Guidance).\n"
               "Posts from before the first server line in the Event logs are Unknown: they show under All clusters only."
               % (", ".join(CLUSTERS[NFI]), ", ".join(CLUSTERS[SFI])))

RANGES = (("7 days", 7), ("30 days", 30), ("All", 0))


def _table(headers: List[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _item(text, rid: str = "", editable: bool = False) -> QTableWidgetItem:
    it = QTableWidgetItem(str(text))
    if rid:
        it.setData(Qt.UserRole, rid)
    if not editable:
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    return it


def _note(text: str) -> QLabel:
    l = QLabel(text); l.setProperty("role", "muted"); l.setWordWrap(True)
    return l


def _money(v: Optional[int]) -> str:
    return fmt_money(v) if v is not None else "-"


def _sel_id(t: QTableWidget) -> str:
    r = t.currentRow()
    it = t.item(r, 0) if r >= 0 else None
    return (it.data(Qt.UserRole) or "") if it else ""


class ClusterCombo(NoWheelCombo):
    """The Market tab's Cluster drop-down: ignores the mouse wheel, like the Map tab's Server drop-down."""

    def __init__(self, parent=None):
        super().__init__(parent)
        for key, label in CLUSTER_CHOICES:
            self.addItem(label, key)
        self.setToolTip(CLUSTER_TIP)


def cluster_label(cluster: str) -> str:
    return cluster or "Unknown"


def cluster_status(tm) -> str:
    c = tm.index.cluster_counts()
    total = sum(c.values())
    parts = ["%d NFI" % c.get(NFI, 0), "%d SFI" % c.get(SFI, 0)]
    if c.get(EPIC):
        parts.append("%d Epic" % c[EPIC])
    txt = "%d Trade messages loaded from your Trade logs (%s" % (total, ", ".join(parts))
    unk = c.get("", 0)
    txt += ", %d unknown cluster)" % unk if unk else ")"
    if unk:
        txt += "  Unknown = no server line in that character's Event logs for that time; shown under All clusters only."
    sel = tm.cluster_filter
    if sel:
        txt = "Cluster %s: %d posts.  " % (sel, c.get(sel, 0)) + txt
    return txt


def _card(title: str):
    f = QFrame(); f.setObjectName("statcard"); fl = QVBoxLayout(f)
    val = QLabel("-"); val.setObjectName("statvalue"); lab = QLabel(title); lab.setObjectName("statlabel")
    fl.addWidget(val); fl.addWidget(lab)
    return f, val


class _Base(QWidget):
    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.tm = ctl.trade_market


# ================================================================== Trade & Prices
class TradePricesPage(_Base):
    def __init__(self, ctl, market_tab=None, parent=None):
        super().__init__(ctl, parent)
        self.market_tab = market_tab
        v = QVBoxLayout(self)
        v.addWidget(_note("Searches the Trade chat in your own Trade logs (live, and every older month).  Bulk goods are "
                          "priced per 1k, single items each - the stats keep those apart."))
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("item, e.g. mortar, stone bricks, clay, iron lump")
        self.search.textChanged.connect(lambda _: self.refresh(True))
        self.search.returnPressed.connect(lambda: self.refresh(True))
        row.addWidget(QLabel("Search")); row.addWidget(self.search, 1)
        self.side = QComboBox(); self.side.addItems(["All", "WTS", "WTB"])
        self.side.currentIndexChanged.connect(lambda _: self.refresh(True))
        row.addWidget(self.side)
        self.range = QComboBox(); self.range.addItems([r[0] for r in RANGES]); self.range.setCurrentIndex(1)
        self.range.currentIndexChanged.connect(lambda _: self.refresh(True))
        row.addWidget(self.range)
        row.addWidget(QLabel("Cluster"))
        self.cluster = ClusterCombo()
        self.cluster.activated.connect(self._cluster_chosen)
        row.addWidget(self.cluster)
        self.add_btn = QPushButton("+ Add to Cost Projector"); self.add_btn.clicked.connect(self._add_to_project)
        row.addWidget(self.add_btn)
        v.addLayout(row)
        self.summary = QLabel("Type an item to see its going rates.")
        self.summary.setWordWrap(True); self.summary.setTextFormat(Qt.RichText)
        v.addWidget(self.summary)
        self.status = _note("")
        v.addWidget(self.status)
        self.table = _table(["When", "Cluster", "Side", "Speaker", "Price", "Unit", "Message"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setSectionResizeMode(6, QHeaderView.Stretch)
        for c, w in enumerate((120, 62, 46, 110, 80, 64)):
            self.table.setColumnWidth(c, w)
        v.addWidget(self.table, 1)
        self._stamp = None

    def _days(self) -> int:
        return RANGES[self.range.currentIndex()][1]

    def _cluster_chosen(self, i):
        self.tm.set_cluster_filter(self.cluster.itemData(i) or "")
        if self.market_tab is not None:
            self.market_tab.refresh(True)
        self.refresh(True)

    def refresh(self, force=False):
        key = (self.search.text(), self.side.currentText(), self.range.currentIndex(), self.tm.cluster_filter,
               self.tm.index.stamp, len(self.tm.index))
        if not force and key == self._stamp:
            return
        self._stamp = key
        i = self.cluster.findData(self.tm.cluster_filter)
        if i >= 0 and i != self.cluster.currentIndex():
            self.cluster.setCurrentIndex(i)
        term = self.search.text().strip()
        self.status.setText(cluster_status(self.tm))
        if len(term) < 2:
            self.summary.setText("Type an item to see its going rates.")
            self.table.setRowCount(0)
            return
        rows = self.tm.index.search(term, self.side.currentText(), self._days(), cluster=self.tm.cluster_filter)
        st = self.tm.index.stats(rows)
        parts = ["<b>%d</b> matching posts%s, <b>%d</b> with a price" % (
            len(rows), " in %s" % self.tm.cluster_filter if self.tm.cluster_filter else "",
            sum(1 for r in rows if r.price))]
        units = sorted({u for (_, u) in st}, key=lambda u: -sum(st[k]["count"] for k in st if k[1] == u))
        for u in units:
            cells = []
            for side in ("WTS", "WTB"):
                s = st.get((side, u))
                if s:
                    cells.append("<b>%s</b>: low %s &middot; median %s &middot; avg %s &middot; high %s &middot; %d quotes "
                                 "&middot; latest %s" % (side, _money(s["low"]), _money(s["median"]), _money(s["avg"]),
                                                         _money(s["high"]), s["count"],
                                                         time.strftime("%Y-%m-%d", time.localtime(s["newest"]))))
                else:
                    cells.append("<b>%s</b>: no quotes" % side)
            parts.append("<u>%s</u> &nbsp; " % KEY_UNIT.get(u, u) + " &nbsp;|&nbsp; ".join(cells))
        if rows and not units:
            parts.append("No WTS/WTB prices found for this item in this range.")
        self.summary.setText("<br>".join(parts))
        show = rows[:1000]
        self.table.setRowCount(len(show))
        for i, r in enumerate(show):
            price = _money(r.price) if r.price else "-"
            if r.price and r.how:
                price += " (%s)" % r.how
            vals = [time.strftime("%Y-%m-%d %H:%M", time.localtime(r.ts)), cluster_label(r.cluster), r.side or "-",
                    r.speaker, price,
                    KEY_UNIT.get(r.unit, r.unit) if r.price else "", r.text]
            for j, val in enumerate(vals):
                self.table.setItem(i, j, _item(val))

    def _add_to_project(self):
        term = self.search.text().strip()
        if len(term) < 2:
            QMessageBox.information(self, "Cost Projector", "Search for an item first."); return
        if self.market_tab is not None:
            self.market_tab.add_item_to_project(term)


# ================================================================== Cost Projector
PROJ_COLS = ["Item", "Qty", "Unit", "Price source", "Quotes", "Unit price", "Low", "Projected", "High", "Manual override"]


class CostProjectorPage(_Base):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, parent)
        self._loading = False
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Project"))
        self.projects = QComboBox(); self.projects.setMinimumWidth(200)
        self.projects.currentIndexChanged.connect(self._select_project)
        top.addWidget(self.projects, 1)
        for text, fn in (("New", self._new), ("Rename", self._rename), ("Delete", self._delete)):
            b = QPushButton(text); b.clicked.connect(fn); top.addWidget(b)
        top.addSpacing(16)
        top.addWidget(QLabel("Cluster"))
        self.cluster = ClusterCombo()
        self.cluster.activated.connect(self._cluster_chosen)
        top.addWidget(self.cluster)
        v.addLayout(top)
        self.cluster_note = _note("")
        v.addWidget(self.cluster_note)
        add = QHBoxLayout()
        self.item = QLineEdit(); self.item.setPlaceholderText("material, e.g. mortar")
        self.qty = QDoubleSpinBox(); self.qty.setRange(0, 1e9); self.qty.setDecimals(2); self.qty.setValue(1000)
        self.qty.setPrefix("qty ")
        self.unit = QComboBox(); self.unit.addItems(["auto"] + list(UNITS))
        self.basis = QComboBox()
        for b in BASIS:
            self.basis.addItem(BASIS_LABEL[b], b)
        ab = QPushButton("Add"); ab.clicked.connect(self._add_line)
        rb = QPushButton("Remove selected"); rb.clicked.connect(self._remove_line)
        for w in (self.item, self.qty, self.unit, self.basis, ab, rb):
            add.addWidget(w, 2 if w is self.item else 0)
        v.addLayout(add)
        v.addWidget(_note("Qty is weight for per 1k goods (5000 = 5k).  Double-click a cell to edit the item, qty, unit or "
                          "manual override; change Unit / Price source with the drop-downs in the row.  Leave the manual "
                          "override empty to use Trade prices."))
        self.table = _table(PROJ_COLS)
        self.table.itemChanged.connect(self._cell_changed)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        v.addWidget(self.table, 1)
        bar = QFrame(); bar.setObjectName("statcard"); bl = QHBoxLayout(bar)
        self.cards = {}
        for k, title in (("low", "Low estimate"), ("proj", "Projected total"), ("high", "High estimate"),
                         ("unpriced", "unpriced items")):
            f, val = _card(title); bl.addWidget(f, 1); self.cards[k] = val
        cp = QPushButton("Copy Summary"); cp.clicked.connect(self._copy)
        bl.addWidget(cp)
        v.addWidget(bar)
        self._stamp = None
        self.reload_projects()

    # ---- projects
    def reload_projects(self):
        self._loading = True
        self.projects.clear()
        for p in self.tm.projects:
            self.projects.addItem(p.name, p.id)
        i = self.projects.findData(self.tm.current_project)
        if i >= 0:
            self.projects.setCurrentIndex(i)
        self._loading = False
        self.refresh(True)

    def _select_project(self, _i):
        if self._loading:
            return
        pid = self.projects.currentData()
        if pid:
            self.tm.current_project = pid
            self.tm.save()
        self.refresh(True)

    def _new(self):
        name, ok = QInputDialog.getText(self, "New project", "Project name:")
        if ok:
            self.tm.new_project(name)
            self.reload_projects()

    def _rename(self):
        p = self.tm.project()
        if not p:
            return
        name, ok = QInputDialog.getText(self, "Rename project", "Project name:", text=p.name)
        if ok and name.strip():
            self.tm.rename_project(p.id, name)
            self.reload_projects()

    def _delete(self):
        p = self.tm.project()
        if not p:
            return
        if QMessageBox.question(self, "Delete project", "Delete '%s'?" % p.name) == QMessageBox.Yes:
            self.tm.delete_project(p.id)
            self.reload_projects()

    # ---- lines
    def add_item(self, item: str):
        if not self.tm.project():
            self.tm.new_project("My project")
            self.reload_projects()
        p = self.tm.project()
        self.tm.add_line(p.id, item, 1000 if self.tm.detect_unit(item) == "per 1k" else 1)
        self.refresh(True)

    def _add_line(self):
        item = self.item.text().strip()
        if not item:
            return
        if not self.tm.project():
            self.tm.new_project("My project")
            self.reload_projects()
        unit = self.unit.currentText()
        self.tm.add_line(self.tm.project().id, item, self.qty.value(), "" if unit == "auto" else unit,
                         self.basis.currentData())
        self.item.clear()
        self.refresh(True)

    def _remove_line(self):
        p = self.tm.project(); lid = _sel_id(self.table)
        if p and lid:
            self.tm.remove_line(p.id, lid)
            self.refresh(True)

    def _cell_changed(self, it: QTableWidgetItem):
        if self._loading:
            return
        p = self.tm.project()
        lid = self.table.item(it.row(), 0).data(Qt.UserRole) if self.table.item(it.row(), 0) else ""
        if not p or not lid:
            return
        col, text = it.column(), it.text().strip()
        if col == 0 and text:
            self.tm.update_line(p.id, lid, item=text)
        elif col == 1:
            try:
                self.tm.update_line(p.id, lid, qty=float(text.replace(",", ".")))
            except ValueError:
                pass
        elif col == 9:
            self.tm.update_line(p.id, lid, manual_unit_price=parse_user_money(text) if text else None)
        self.refresh(True)

    def _combo_changed(self, lid: str, key: str, value: str):
        p = self.tm.project()
        if p and not self._loading:
            self.tm.update_line(p.id, lid, **{key: value})
            self.refresh(True)

    def _cluster_chosen(self, i):
        self.tm.set_cluster_filter(self.cluster.itemData(i) or "")
        self.refresh(True)

    def refresh(self, force=False):
        key = (self.tm.stamp, self.tm.current_project, self.tm.cluster_filter, self.tm.index.stamp, len(self.tm.index))
        if not force and key == self._stamp:
            return
        self._stamp = key
        i = self.cluster.findData(self.tm.cluster_filter)
        if i >= 0 and i != self.cluster.currentIndex():
            self.cluster.setCurrentIndex(i)
        sel = self.tm.cluster_filter
        self.cluster_note.setText(("Prices from %s Trade posts only.  " % sel if sel else "Prices from all clusters.  ")
                                  + cluster_status(self.tm))
        if self.projects.count() != len(self.tm.projects):
            self.reload_projects(); return
        s = self.tm.project_summary()
        self._loading = True
        try:
            self.table.setRowCount(len(s["lines"]))
            for i, (ln, r) in enumerate(s["lines"]):
                unit_price = _money(r["unit_proj"]) + (" %s" % ln.unit if r["unit_proj"] is not None else "")
                vals = {0: ln.item, 1: "%g" % ln.qty, 4: r["note"], 5: unit_price, 6: _money(r["low"]),
                        7: _money(r["proj"]), 8: _money(r["high"]),
                        9: _money(ln.manual_unit_price) if ln.manual_unit_price else ""}
                for j in range(len(PROJ_COLS)):
                    if j in (2, 3):
                        continue
                    self.table.setItem(i, j, _item(vals[j], ln.id if j == 0 else "", editable=j in (0, 1, 9)))
                uc = QComboBox(); uc.addItems(list(UNITS)); uc.setCurrentText(ln.unit)
                uc.currentTextChanged.connect(lambda v, _l=ln.id: self._combo_changed(_l, "unit", v))
                self.table.setCellWidget(i, 2, uc)
                bc = QComboBox()
                for b in BASIS:
                    bc.addItem(BASIS_LABEL[b], b)
                bc.setCurrentIndex(max(0, bc.findData(ln.basis)))
                bc.currentIndexChanged.connect(lambda _x, c=bc, _l=ln.id: self._combo_changed(_l, "basis", c.currentData()))
                self.table.setCellWidget(i, 3, bc)
        finally:
            self._loading = False
        for k in ("low", "proj", "high"):
            self.cards[k].setText(_money(s[k]) if s["lines"] else "-")
        self.cards["unpriced"].setText(str(s["unpriced"]))
        self.cards["unpriced"].setStyleSheet("color: %s" % theme.BAD if s["unpriced"] else "")

    def _copy(self):
        text = self.tm.summary_text()
        if text:
            QApplication.clipboard().setText(text)


# ================================================================== Watchlist
class WatchlistPage(_Base):
    def __init__(self, ctl, parent=None):
        super().__init__(ctl, parent)
        self._loading = False
        v = QVBoxLayout(self)
        v.addWidget(_note("Get an alert (your account's sound and a popup) when a new Trade post mentions a keyword.  "
                          "With two accounts watched, the same post only alerts once."))
        row = QHBoxLayout()
        self.keyword = QLineEdit(); self.keyword.setPlaceholderText("keyword, e.g. mortar, 90ql")
        self.keyword.returnPressed.connect(self._add)
        self.side = QComboBox(); self.side.addItems(list(SIDES))
        self.maxp = QLineEdit(); self.maxp.setPlaceholderText("max price (optional), e.g. 5s")
        b = QPushButton("Add"); b.clicked.connect(self._add)
        for w in (self.keyword, self.side, self.maxp, b):
            row.addWidget(w, 2 if w is self.keyword else 0)
        v.addLayout(row)
        sp = QSplitter(Qt.Vertical)
        self.table = _table(["On", "Keyword", "Side", "Max price", "Sound", "Popup", ""])
        self.table.itemChanged.connect(self._changed)
        sp.addWidget(self.table)
        box = QWidget(); bv = QVBoxLayout(box); bv.setContentsMargins(0, 0, 0, 0)
        bv.addWidget(QLabel("Recent watchlist alerts"))
        self.hits = _table(["When", "Cluster", "Keyword", "Side", "Price", "Speaker", "Message"])
        self.hits.setEditTriggers(QTableWidget.NoEditTriggers)
        bv.addWidget(self.hits, 1)
        sp.addWidget(box)
        v.addWidget(sp, 1)
        rb = QPushButton("Remove selected"); rb.clicked.connect(self._remove)
        v.addWidget(rb, 0, Qt.AlignLeft)
        self._stamp = None

    def _add(self):
        kw = self.keyword.text().strip()
        if not kw:
            return
        mp = parse_user_money(self.maxp.text()) if self.maxp.text().strip() else None
        if self.maxp.text().strip() and mp is None:
            QMessageBox.warning(self, "Watchlist", "Max price not understood - use e.g. 5s or 40c."); return
        self.tm.add_watch(kw, self.side.currentText(), mp)
        self.keyword.clear(); self.maxp.clear()
        self.refresh(True)

    def _remove(self):
        wid = _sel_id(self.table)
        if wid:
            self.tm.remove_watch(wid)
            self.refresh(True)

    def _changed(self, it: QTableWidgetItem):
        if self._loading:
            return
        wid = self.table.item(it.row(), 0).data(Qt.UserRole)
        col = it.column()
        if col == 0:
            self.tm.update_watch(wid, enabled=it.checkState() == Qt.Checked)
        elif col == 1 and it.text().strip():
            self.tm.update_watch(wid, keyword=it.text().strip())
        elif col == 3:
            t = it.text().strip()
            self.tm.update_watch(wid, max_price=parse_user_money(t) if t and t != "-" else None)
        elif col in (4, 5):
            self.tm.update_watch(wid, **{("sound" if col == 4 else "popup"): it.checkState() == Qt.Checked})

    def _side_changed(self, wid: str, side: str):
        if not self._loading:
            self.tm.update_watch(wid, side=side)

    def refresh(self, force=False):
        key = (self.tm.stamp, len(self.tm.alerts))
        if not force and key == self._stamp:
            return
        self._stamp = key
        self._loading = True
        try:
            rules = list(self.tm.watchlist)
            self.table.setRowCount(len(rules))
            for i, w in enumerate(rules):
                on = _item("", w.id); on.setFlags((on.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsEditable)
                on.setCheckState(Qt.Checked if w.enabled else Qt.Unchecked)
                self.table.setItem(i, 0, on)
                self.table.setItem(i, 1, _item(w.keyword, editable=True))
                sc = QComboBox(); sc.addItems(list(SIDES)); sc.setCurrentText(w.side)
                sc.currentTextChanged.connect(lambda v, _w=w.id: self._side_changed(_w, v))
                self.table.setCellWidget(i, 2, sc)
                self.table.setItem(i, 3, _item(_money(w.max_price) if w.max_price else "", editable=True))
                for j, flag in ((4, w.sound), (5, w.popup)):
                    c = _item(""); c.setFlags((c.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsEditable)
                    c.setCheckState(Qt.Checked if flag else Qt.Unchecked)
                    self.table.setItem(i, j, c)
                self.table.setItem(i, 6, _item(""))
            hits = list(reversed(self.tm.alerts))
            self.hits.setRowCount(len(hits))
            for i, a in enumerate(hits):
                vals = [time.strftime("%Y-%m-%d %H:%M", time.localtime(a["ts"])), cluster_label(a.get("cluster", "")),
                        a["keyword"], a["side"] or "-",
                        _money(a["price"]), a["speaker"], a["text"]]
                for j, val in enumerate(vals):
                    self.hits.setItem(i, j, _item(val))
        finally:
            self._loading = False


# ================================================================== Market tab (sub-tabs)
class MarketTab(QTabWidget):
    def __init__(self, ctl, ledger: QWidget, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setObjectName("markettabs")
        self.ledger = ledger
        self.prices = TradePricesPage(ctl, self)
        self.projector = CostProjectorPage(ctl)
        self.watchlist = WatchlistPage(ctl)
        for w, name in ((self.prices, "Trade & Prices"), (self.projector, "Cost Projector"),
                        (self.watchlist, "Watchlist"), (self.ledger, "Spending Ledger")):
            self.addTab(w, name)
        self.currentChanged.connect(lambda _: self.refresh(True))

    def add_item_to_project(self, item: str):
        self.projector.add_item(item)
        self.setCurrentWidget(self.projector)

    def refresh(self, force=False):
        w = self.currentWidget()
        if w is not None and hasattr(w, "refresh"):
            try:
                w.refresh(force)
            except Exception:
                pass
