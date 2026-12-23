"""Animal Husbandry tab: herds, animal records, breeding advisor, pregnancies and births.

Read-only towards the game: it shows what your own event logs say and stores your own edits in animal_husbandry.json.
Import and export only use files you pick in a file dialog."""
from __future__ import annotations

import time
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QStyledItemDelegate, QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                               QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import animal_husbandry as ah
from ..animal_husbandry import (AGE_STAGES, DEFAULT_HERD, DEFAULT_OPTIONS, STARTER_TEMPLATES, TRAITS, TRAIT_CATALOG,
                                AnimalHusbandry, normalize_name, value_text)
from . import theme
from .tools_tab import _note

FILTER_LABELS = [
    ("skip_not_in_mood", "Skip 'not in mood'"), ("skip_pregnant", "Skip pregnant"),
    ("skip_recent_birth", "Skip gave birth < 24 h"), ("skip_foals_young", "Skip foals / young"),
    ("skip_adolescent", "Skip adolescents"), ("skip_dead_sold", "Hide dead / sold"),
    ("skip_other_herds", "Skip other herds"), ("skip_paired", "Skip already paired"),
    ("discard_bad_traits", "Discard candidates with bad traits"),
    ("discard_inbreeding", "Discard inbreeding (off = penalty)"),
]
TAGS = ("dead", "sold", "fat", "diseased", "starving")


def _t(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else ""


def _left(ts, now) -> str:
    if not ts:
        return ""
    d = ts - now
    if d <= 0:
        return "due"
    days, rem = divmod(int(d), 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days:
        return "%d d %d h" % (days, hours)
    if hours:
        return "%d h %d min" % (hours, mins)
    return "%d min" % mins


def _table(headers: List[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def breed_tint(value: Optional[float], lo: float, hi: float) -> Optional[QColor]:
    """Red (worst) -> yellow -> green (best) across the candidate values."""
    if value is None:
        return None
    if value == float("-inf"):
        return QColor(120, 40, 40, 150)
    f = 0.5 if hi <= lo else max(0.0, min(1.0, (value - lo) / (hi - lo)))
    if f < 0.5:
        r, g = 200, int(60 + 2 * f * 140)
    else:
        r, g = int(200 - (f - 0.5) * 2 * 140), 200
    return QColor(r, g, 60, 170)


class TintDelegate(QStyledItemDelegate):
    """Paints the breed-value tint under each cell (the app style sheets draw item backgrounds themselves)."""

    def paint(self, painter, option, index):
        from PySide6.QtWidgets import QStyle
        brush = index.data(Qt.BackgroundRole)
        if brush is not None:
            self.initStyleOption(option, index)
            selected = bool(option.state & QStyle.State_Selected)
            if not selected:
                col = brush.color() if hasattr(brush, "color") else brush
                painter.save()
                painter.fillRect(option.rect, col)
                painter.restore()
        super().paint(painter, option, index)


# ====================================================================== dialogs
class AnimalDialog(QDialog):
    """Add or edit an animal (your edits are stored locally and laid over what the logs say)."""

    def __init__(self, hub: AnimalHusbandry, animal: Optional[dict] = None, parent=None):
        super().__init__(parent)
        self.hub, self.animal = hub, animal
        self.setWindowTitle("Edit animal" if animal else "Add animal")
        f = QFormLayout(self)
        a = animal or {}
        self.name = QLineEdit(a.get("name", ""))
        self.herd = QComboBox(); self.herd.addItems(hub.herds)
        i = self.herd.findText(a.get("herd") or hub.user["active_herd"])
        self.herd.setCurrentIndex(max(0, i))
        self.species = QLineEdit(a.get("species", ""))
        self.sex = QComboBox(); self.sex.addItems(["", "female", "male"])
        self.sex.setCurrentText(a.get("sex", ""))
        self.age = QComboBox(); self.age.addItems([""] + list(AGE_STAGES))
        self.age.setCurrentText(a.get("age", ""))
        self.points = QLineEdit("" if a.get("trait_points") is None else str(a.get("trait_points")))
        self.colour = QLineEdit(a.get("colour", ""))
        self.mother = QLineEdit(a.get("mother", ""))
        self.father = QLineEdit(a.get("father", ""))
        self.notes = QPlainTextEdit(a.get("notes", "")); self.notes.setMaximumHeight(70)
        for label, w in (("Name", self.name), ("Herd", self.herd), ("Species", self.species), ("Sex", self.sex),
                         ("Age", self.age), ("Trait points", self.points), ("Colour", self.colour),
                         ("Mother", self.mother), ("Father", self.father), ("Notes", self.notes)):
            f.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self) -> dict:
        pts = self.points.text().strip()
        return dict(name=normalize_name(self.name.text()) or self.name.text().strip(), herd=self.herd.currentText(),
                    species=self.species.text().strip().lower(), sex=self.sex.currentText(), age=self.age.currentText(),
                    trait_points=int(pts) if pts.isdigit() else None, colour=self.colour.text().strip(),
                    mother=self.mother.text().strip(), father=self.father.text().strip(),
                    notes=self.notes.toPlainText().strip())


class HerdsDialog(QDialog):
    def __init__(self, hub: AnimalHusbandry, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.setWindowTitle("Manage herds")
        v = QVBoxLayout(self)
        self.list = QListWidget(); v.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in (("New herd", self._new), ("Rename", self._rename), ("Delete", self._delete)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        v.addLayout(row)
        v.addWidget(_note("Deleting a herd moves its animals to '%s'. The default herd cannot be renamed or deleted." % DEFAULT_HERD))
        bb = QDialogButtonBox(QDialogButtonBox.Close); bb.rejected.connect(self.reject); bb.accepted.connect(self.accept)
        v.addWidget(bb)
        self.reload()

    def reload(self):
        self.list.clear()
        counts: Dict[str, int] = {}
        for a in self.hub.animals():
            counts[a["herd"]] = counts.get(a["herd"], 0) + 1
        for h in self.hub.herds:
            self.list.addItem("%s  (%d)" % (h, counts.get(h, 0)))

    def _sel(self) -> str:
        i = self.list.currentRow()
        return self.hub.herds[i] if 0 <= i < len(self.hub.herds) else ""

    def _new(self):
        name, ok = QInputDialog.getText(self, "New herd", "Herd name:")
        if ok and name.strip():
            self.hub.add_herd(name)
            self.reload()

    def _rename(self):
        old = self._sel()
        if not old:
            return
        name, ok = QInputDialog.getText(self, "Rename herd", "New name:", text=old)
        if ok and name.strip():
            if not self.hub.rename_herd(old, name):
                QMessageBox.information(self, "Rename herd", "That herd cannot be renamed to this name.")
            self.reload()

    def _delete(self):
        h = self._sel()
        if h and QMessageBox.question(self, "Delete herd", "Delete herd '%s'? Its animals move to '%s'." % (h, DEFAULT_HERD)) == QMessageBox.Yes:
            self.hub.delete_herd(h)
            self.reload()


class PresetsDialog(QDialog):
    """Trait value presets: per-trait weights (start at 0), bad-trait weight, unique-trait bonus, colour weights."""

    def __init__(self, hub: AnimalHusbandry, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.setWindowTitle("Trait value presets")
        self.resize(640, 640)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.preset = QComboBox(); self.preset.addItems(sorted(hub.user["presets"]))
        self.preset.setCurrentText(hub.user["preset"])
        top.addWidget(QLabel("Preset")); top.addWidget(self.preset, 1)
        b_new = QPushButton("New"); b_new.clicked.connect(self._new); top.addWidget(b_new)
        b_del = QPushButton("Delete"); b_del.clicked.connect(self._delete); top.addWidget(b_del)
        top.addWidget(QLabel("Starter template"))
        self.template = QComboBox(); self.template.addItems(sorted(STARTER_TEMPLATES))
        top.addWidget(self.template)
        b_t = QPushButton("Apply"); b_t.clicked.connect(self._template); top.addWidget(b_t)
        v.addLayout(top)
        v.addWidget(_note("Give each trait the value it has for you (negative = unwanted). All values start at 0. "
                          "Trait points of both animals are always added to the score."))
        self.table = QTableWidget(len(TRAIT_CATALOG), 3)
        self.table.setHorizontalHeaderLabels(["Trait", "Category", "Value"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.spins: Dict[str, QSpinBox] = {}
        for i, (k, text, short, cat, neg) in enumerate(TRAIT_CATALOG):
            it = QTableWidgetItem(text); it.setToolTip(short)
            self.table.setItem(i, 0, it)
            c = QTableWidgetItem(cat)
            if neg:
                c.setForeground(QColor(theme.BAD))
            self.table.setItem(i, 1, c)
            sp = QSpinBox(); sp.setRange(-100, 100)
            self.table.setCellWidget(i, 2, sp)
            self.spins[k] = sp
        v.addWidget(self.table, 1)
        form = QFormLayout()
        self.bad = QDoubleSpinBox(); self.bad.setRange(0, 20); self.bad.setSingleStep(0.5)
        self.unique = QCheckBox("Prefer unique traits (good traits only one parent has count extra)")
        self.uw = QDoubleSpinBox(); self.uw.setRange(0, 20); self.uw.setSingleStep(0.5)
        self.inb = QDoubleSpinBox(); self.inb.setRange(0, 1000)
        self.colors = QLineEdit(); self.colors.setPlaceholderText("e.g. black=1.2, grey=0.9 (empty = no colour weights)")
        form.addRow("Bad trait weight", self.bad)
        form.addRow(self.unique)
        form.addRow("Unique trait weight", self.uw)
        form.addRow("Inbreeding penalty", self.inb)
        form.addRow("Colour weights", self.colors)
        v.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        bb.accepted.connect(self._save); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.preset.currentTextChanged.connect(lambda _s: self.load())
        self.load()

    def load(self):
        p = self.hub.preset(self.preset.currentText())
        for k, sp in self.spins.items():
            sp.setValue(int(p["weights"].get(k, 0)))
        self.bad.setValue(float(p.get("bad_weight", 1.0)))
        self.unique.setChecked(bool(p.get("prefer_unique")))
        self.uw.setValue(float(p.get("unique_weight", 3.0)))
        self.inb.setValue(float(p.get("inbreeding_penalty", 5.0)))
        self.colors.setText(", ".join("%s=%s" % (k, v) for k, v in (p.get("color_weights") or {}).items()))

    def _save(self):
        cw = {}
        for part in self.colors.text().split(","):
            if "=" in part:
                k, val = part.split("=", 1)
                try:
                    cw[k.strip().lower()] = float(val)
                except ValueError:
                    pass
        data = {"weights": {k: sp.value() for k, sp in self.spins.items()}, "bad_weight": self.bad.value(),
                "prefer_unique": self.unique.isChecked(), "unique_weight": self.uw.value(),
                "inbreeding_penalty": self.inb.value(), "color_weights": cw}
        name = self.preset.currentText()
        self.hub.save_preset(name, data)
        self.hub.set_preset(name)
        self.accept()

    def _new(self):
        name, ok = QInputDialog.getText(self, "New preset", "Preset name:")
        name = name.strip()
        if ok and name:
            if name not in self.hub.user["presets"]:
                self.hub.save_preset(name, self.hub.preset(self.preset.currentText()))
            self.preset.clear(); self.preset.addItems(sorted(self.hub.user["presets"])); self.preset.setCurrentText(name)

    def _delete(self):
        if not self.hub.delete_preset(self.preset.currentText()):
            QMessageBox.information(self, "Delete preset", "The Default preset cannot be deleted.")
        self.preset.clear(); self.preset.addItems(sorted(self.hub.user["presets"]))

    def _template(self):
        self.hub.apply_template(self.preset.currentText(), self.template.currentText())
        self.load()


# ====================================================================== the tab
class AnimalHusbandryTab(QWidget):
    COLS = ["Name", "Name source", "Herd", "Species", "Sex", "Age", "Traits / pts", "Colour", "Mother", "Father",
            "Status / tags", "Due", "Breed value"]

    def __init__(self, ctl, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.hub: AnimalHusbandry = ctl.animal_husbandry
        self.selected_id = ""
        self._rows: List[dict] = []
        self._loading = False
        v = QVBoxLayout(self)
        v.addWidget(_note("Herds and breeding from your own event logs. Smile at an animal before examining it to record "
                          "its name for sure; names taken from leading, tending or mounting are marked 'inferred'. "
                          "Pregnancy dates are the game's own estimate. Nothing is sent to the game."))

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Herd"))
        self.herd = QComboBox(); self.herd.currentIndexChanged.connect(lambda _i: self.refresh(True)); bar.addWidget(self.herd)
        b = QPushButton("Manage herds"); b.clicked.connect(self._herds); bar.addWidget(b)
        bar.addWidget(QLabel("New animals go to"))
        self.active = QComboBox(); self.active.currentIndexChanged.connect(self._active_changed); bar.addWidget(self.active)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search name, parent, colour...")
        self.search.textChanged.connect(lambda _s: self.refresh(True)); bar.addWidget(self.search, 1)
        self.sex = QComboBox(); self.sex.addItems(["All sexes", "female", "male"]); self.sex.currentIndexChanged.connect(lambda _i: self.refresh(True)); bar.addWidget(self.sex)
        self.age = QComboBox(); self.age.addItems(["All ages"] + list(AGE_STAGES)); self.age.currentIndexChanged.connect(lambda _i: self.refresh(True)); bar.addWidget(self.age)
        self.preg = QCheckBox("Pregnant only"); self.preg.toggled.connect(lambda _b: self.refresh(True)); bar.addWidget(self.preg)
        self.hide_ds = QCheckBox("Hide dead/sold"); self.hide_ds.setChecked(True); self.hide_ds.toggled.connect(lambda _b: self.refresh(True)); bar.addWidget(self.hide_ds)
        v.addLayout(bar)

        bar2 = QHBoxLayout()
        for text, fn in (("Refresh from logs", self._reload_logs), ("Add animal", self._add), ("Edit animal", self._edit),
                         ("Merge duplicates", self._merge), ("Move to herd", self._move), ("Presets", self._presets),
                         ("Import Granger XML", self._import), ("Export CSV", self._export)):
            btn = QPushButton(text); btn.clicked.connect(fn); bar2.addWidget(btn)
        bar2.addStretch(1)
        self.status = QLabel(""); self.status.setObjectName("muted"); bar2.addWidget(self.status)
        v.addLayout(bar2)

        split = QSplitter(Qt.Vertical)
        self.table = _table(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setSortingEnabled(True)
        self._tint = TintDelegate(self.table)
        self.table.setItemDelegate(self._tint)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.itemSelectionChanged.connect(self._selected)
        split.addWidget(self.table)

        self.side = QTabWidget()
        self.side.addTab(self._advisor_page(), "Breeding Advisor")
        self.side.addTab(self._preg_page(), "Pregnancies && Births")
        self.side.addTab(self._details_page(), "Animal Details && Traits")
        split.addWidget(self.side)
        split.setStretchFactor(0, 2); split.setStretchFactor(1, 3)
        split.setSizes([360, 400])
        v.addWidget(split, 1)
        self._last = 0.0
        self.refresh(True)

    # ------------------------------------------------------------ pages
    def _advisor_page(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w)
        self.adv_head = QLabel("Select an animal in the herd table to find mates."); self.adv_head.setWordWrap(True)
        v.addWidget(self.adv_head)
        row = QHBoxLayout()
        row.addWidget(QLabel("Preset"))
        self.adv_preset = QComboBox(); self.adv_preset.currentTextChanged.connect(self._preset_changed)
        row.addWidget(self.adv_preset, 1)
        v.addLayout(row)
        grid = QHBoxLayout()
        col1, col2 = QVBoxLayout(), QVBoxLayout()
        self.filters: Dict[str, QCheckBox] = {}
        for i, (k, label) in enumerate(FILTER_LABELS):
            cb = QCheckBox(label); cb.setChecked(bool(self.hub.user["options"].get(k, DEFAULT_OPTIONS[k])))
            cb.toggled.connect(lambda on, key=k: self._filter_changed(key, on))
            self.filters[k] = cb
            (col1 if i < 5 else col2).addWidget(cb)
        grid.addLayout(col1); grid.addLayout(col2)
        v.addLayout(grid)
        self.adv = _table(["Mate", "Breed value", "Inbreeding", "Status", "Combined traits", "Breakdown"])
        self.adv.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        v.addWidget(self.adv, 1)
        row = QHBoxLayout()
        b = QPushButton("Pair selected mate"); b.clicked.connect(self._pair); row.addWidget(b)
        b = QPushButton("Clear pair"); b.clicked.connect(self._unpair); row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        return w

    def _preg_page(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w)
        v.addWidget(_note("Pregnant females: the estimate comes from the game (examine or the message after breeding). "
                          "The due time is that estimate added to when it was logged."))
        self.ptable = _table(["Mother", "Mate", "Game estimate", "Estimated due", "Time left", "Herd"])
        v.addWidget(self.ptable, 2)
        v.addWidget(QLabel("Recorded births"))
        self.btable = _table(["When", "Mother", "Young"])
        v.addWidget(self.btable, 1)
        return w

    def _details_page(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w)
        self.d_head = QLabel("Select an animal in the herd table."); self.d_head.setWordWrap(True)
        v.addWidget(self.d_head)
        form = QFormLayout()
        self.d_name = QLineEdit()
        self.d_herd = QComboBox()
        self.d_notes = QPlainTextEdit(); self.d_notes.setMaximumHeight(60)
        form.addRow("Name", self.d_name)
        form.addRow("Herd", self.d_herd)
        form.addRow("Notes", self.d_notes)
        v.addLayout(form)
        tags = QHBoxLayout(); tags.addWidget(QLabel("Tags"))
        self.d_tags: Dict[str, QCheckBox] = {}
        for t in TAGS:
            cb = QCheckBox(t); self.d_tags[t] = cb; tags.addWidget(cb)
        tags.addStretch(1)
        v.addLayout(tags)
        mood = QHBoxLayout(); mood.addWidget(QLabel("'Not in mood'"))
        for label, secs in (("Clear", 0), ("45 min", 45 * 60), ("1 h", 3600), ("24 h", 86400)):
            b = QPushButton(label); b.clicked.connect(lambda _c=False, s=secs: self._mood(s)); mood.addWidget(b)
        mood.addStretch(1)
        v.addLayout(mood)
        v.addWidget(QLabel("Traits (tick the ones this animal has; logs only show trait sentences at higher skill)"))
        self.d_traits = QListWidget()
        for k, text, short, cat, neg in TRAIT_CATALOG:
            it = QListWidgetItem("%s  [%s]" % (text, cat))
            it.setData(Qt.UserRole, k)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            if neg:
                it.setForeground(QColor(theme.BAD))
            self.d_traits.addItem(it)
        v.addWidget(self.d_traits, 1)
        row = QHBoxLayout()
        b = QPushButton("Save details"); b.clicked.connect(self._save_details); row.addWidget(b)
        b = QPushButton("More fields..."); b.clicked.connect(self._edit); row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        return w

    # ------------------------------------------------------------ data -> view
    def refresh(self, force: bool = False):
        now = time.time()
        if not force and now - self._last < 5:
            return
        self._last = now
        with self.hub.lock:                      # close an examine block that ended without a later line
            sc = self.hub.scanner
            if sc._block is not None and time.time() - sc._last_block_ts > ah.BLOCK_GAP:
                sc._close_block()
            sc.settle_now(time.time())
        self._loading = True
        try:
            herds = self.hub.herds
            for combo, extra in ((self.herd, ["All herds"]), (self.active, [])):
                items = extra + herds
                if [combo.itemText(i) for i in range(combo.count())] != items:
                    cur = combo.currentText()
                    combo.clear(); combo.addItems(items)
                    if cur in items:
                        combo.setCurrentText(cur)
            self.active.setCurrentText(self.hub.user["active_herd"])
            presets = sorted(self.hub.user["presets"])
            if [self.adv_preset.itemText(i) for i in range(self.adv_preset.count())] != presets:
                self.adv_preset.clear(); self.adv_preset.addItems(presets)
            self.adv_preset.setCurrentText(self.hub.user["preset"])
            if [self.d_herd.itemText(i) for i in range(self.d_herd.count())] != herds:
                self.d_herd.clear(); self.d_herd.addItems(herds)
        finally:
            self._loading = False
        self._fill_table()
        self._fill_preg()

    def _visible(self) -> List[dict]:
        herd = self.herd.currentText()
        q = self.search.text().strip().lower()
        sex = self.sex.currentText()
        age = self.age.currentText()
        now = time.time()
        out = []
        for a in self.hub.animals():
            if herd and herd != "All herds" and a["herd"] != herd:
                continue
            if sex in ("female", "male") and a["sex"] != sex:
                continue
            if age in AGE_STAGES and a["age"] != age:
                continue
            if self.preg.isChecked() and not ((a.get("pregnant_until") or 0) > now):
                continue
            if self.hide_ds.isChecked() and set(a["tags"]) & {"dead", "sold"}:
                continue
            if q and q not in " ".join([a["name"], a["mother"], a["father"], a["colour"], a["species"], a["notes"]]).lower():
                continue
            out.append(a)
        return out

    def _status_text(self, a: dict, now: float) -> str:
        bits = list(a["tags"])
        if (a.get("pregnant_until") or 0) > now:
            bits.append("pregnant")
        if (a.get("not_in_mood_until") or 0) > now:
            bits.append("not in mood " + _left(a["not_in_mood_until"], now))
        if a.get("mate"):
            m = self.hub.animal(a["mate"])
            if m:
                bits.append("paired with " + m["name"])
        return ", ".join(bits)

    def _fill_table(self):
        now = time.time()
        rows = self._visible()
        self._rows = rows
        values: Dict[str, Optional[float]] = {}
        if self.selected_id:
            for r in self.hub.advise(self.selected_id, now=now):
                values[r["animal"]["id"]] = r["value"] if r["status"] != "skipped" else None
        finite = [v for v in values.values() if v is not None and v != float("-inf")]
        lo, hi = (min(finite), max(finite)) if finite else (0.0, 0.0)
        t = self.table
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        for i, a in enumerate(rows):
            traits = ", ".join(TRAITS[k]["short"] for k in a["traits"] if k in TRAITS)
            pts = "" if a["trait_points"] is None else str(a["trait_points"])
            tp = ("%s (%s)" % (traits, pts)) if traits and pts else (traits or pts)
            bv = values.get(a["id"]) if a["id"] != self.selected_id else None
            due = ""
            if (a.get("pregnant_until") or 0) > now - 86400 and a.get("pregnant_until"):
                due = _t(a["pregnant_until"])
            vals = [a["name"], a.get("name_source", ""), a["herd"], a["species"], a["sex"], a["age"], tp, a["colour"],
                    a["mother"], a["father"], self._status_text(a, now), due,
                    "selected" if a["id"] == self.selected_id else value_text(bv)]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(str(val))
                if c == 0:
                    it.setData(Qt.UserRole, a["id"])
                if c == 1 and val == "inferred":
                    it.setForeground(QColor(theme.WARN))
                if c == 6 and pts:
                    it.setData(Qt.DisplayRole, tp)
                t.setItem(i, c, it)
            if a["id"] in values and bv is not None:
                col = breed_tint(bv, lo, hi)
                if col is not None:
                    for c in range(t.columnCount()):
                        t.item(i, c).setBackground(col)
            if a["id"] == self.selected_id:
                for c in range(t.columnCount()):
                    f = t.item(i, c).font(); f.setBold(True); t.item(i, c).setFont(f)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
        for c, wmax in ((0, 130), (1, 86), (2, 100), (6, 150), (7, 100), (10, 150)):
            if t.columnWidth(c) > wmax:
                t.setColumnWidth(c, wmax)
        for i in range(t.rowCount()):
            for c in range(t.columnCount()):
                it = t.item(i, c)
                if it is not None and it.text():
                    it.setToolTip(it.text())
        named = sum(1 for a in self.hub.animals() if a.get("name_source") != "unnamed")
        self.status.setText("%d animals shown, %d named" % (len(rows), named))
        if self.selected_id:
            for i in range(t.rowCount()):
                if t.item(i, 0).data(Qt.UserRole) == self.selected_id:
                    t.selectRow(i)
                    break
        self._fill_advisor()
        self._fill_details()

    def _selected(self):
        if self._loading:
            return
        r = self.table.currentRow()
        it = self.table.item(r, 0) if r >= 0 else None
        aid = it.data(Qt.UserRole) if it is not None else ""
        if aid and aid != self.selected_id:
            self.selected_id = aid
            self._loading = True
            try:
                self._fill_table()
            finally:
                self._loading = False

    def _fill_advisor(self):
        me = self.hub.animal(self.selected_id) if self.selected_id else None
        if me is None:
            self.adv_head.setText("Select an animal in the herd table to find mates.")
            self.adv.setRowCount(0)
            return
        now = time.time()
        pts = "" if me["trait_points"] is None else "%s trait points" % me["trait_points"]
        traits = ", ".join(TRAITS[k]["short"] for k in me["traits"] if k in TRAITS) or "no individual traits recorded"
        self.adv_head.setText("<b>%s</b> - %s %s %s, %s, %s. Candidates are tinted red (low) to green (high) in the herd table."
                              % (me["name"], me["age"], me["colour"], me["species"], me["sex"] or "sex unknown",
                                 ", ".join(x for x in (pts, traits) if x)))
        res = self.hub.advise(me["id"], now=now)
        self.adv.setRowCount(len(res))
        for i, r in enumerate(res):
            c = r["animal"]
            status = r["status"] + (": " + ", ".join(r["reasons"]) if r["reasons"] else "")
            comb = ", ".join(TRAITS[k]["short"] for k in r["combined"] if k in TRAITS) or \
                "points only: %s + %s" % (me["trait_points"] if me["trait_points"] is not None else "?",
                                          c["trait_points"] if c["trait_points"] is not None else "?")
            br = ", ".join("%s %s" % (n, ("%g" % v) if n == "colour factor" else ("%+g" % v)) for n, v in r["parts"])
            vals = [c["name"], value_text(r["value"]), r["inbreeding"] or "", status, comb, br]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(str(val))
                if j == 0:
                    it.setData(Qt.UserRole, c["id"])
                if j == 2 and val:
                    it.setForeground(QColor(theme.BAD))
                self.adv.setItem(i, j, it)
        self.adv.resizeColumnsToContents()
        for c, wmax in ((4, 230), (5, 220)):
            if self.adv.columnWidth(c) > wmax:
                self.adv.setColumnWidth(c, wmax)
        for i in range(self.adv.rowCount()):
            for c in range(self.adv.columnCount()):
                it = self.adv.item(i, c)
                if it is not None and it.text():
                    it.setToolTip(it.text())

    def _fill_preg(self):
        now = time.time()
        ps = self.hub.pregnancies(now)
        self.ptable.setRowCount(len(ps))
        for i, a in enumerate(ps):
            vals = [a["name"], a.get("pregnant_mate", ""), a.get("pregnant_estimate", ""), _t(a["pregnant_until"]),
                    _left(a["pregnant_until"], now) if a["pregnant_until"] > now else "estimate passed", a["herd"]]
            for j, val in enumerate(vals):
                self.ptable.setItem(i, j, QTableWidgetItem(str(val)))
        bs = self.hub.births()
        self.btable.setRowCount(len(bs))
        for i, b in enumerate(bs):
            for j, val in enumerate([_t(b["ts"]), b["mother"], b["young"]]):
                self.btable.setItem(i, j, QTableWidgetItem(str(val)))

    def _fill_details(self):
        a = self.hub.animal(self.selected_id) if self.selected_id else None
        if a is None:
            self.d_head.setText("Select an animal in the herd table.")
            return
        self.d_head.setText("<b>%s</b> - name source: %s; last seen %s; last groomed %s" % (
            a["name"], a.get("name_source") or "?", _t(a.get("last_seen")) or "-", _t(a.get("last_groomed")) or "-"))
        self.d_name.setText(a["name"])
        self.d_herd.setCurrentText(a["herd"])
        self.d_notes.setPlainText(a.get("notes", ""))
        for t, cb in self.d_tags.items():
            cb.setChecked(t in a["tags"])
        for i in range(self.d_traits.count()):
            it = self.d_traits.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in a["traits"] else Qt.Unchecked)

    # ------------------------------------------------------------ actions
    def _active_changed(self, _i):
        if not self._loading and self.active.currentText():
            self.hub.set_active_herd(self.active.currentText())

    def _preset_changed(self, name):
        if not self._loading and name:
            self.hub.set_preset(name)
            self._fill_table()

    def _filter_changed(self, key, on):
        if not self._loading:
            self.hub.set_options(**{key: on})
            self._fill_table()

    def _reload_logs(self):
        d = getattr(self.ctl, "log_dir", "")
        self.hub.backfill(d)
        self.refresh(True)

    def _herds(self):
        HerdsDialog(self.hub, self).exec()
        self.refresh(True)

    def _add(self):
        dlg = AnimalDialog(self.hub, None, self)
        if dlg.exec() == QDialog.Accepted:
            v = dlg.values()
            if v["name"]:
                herd = v.pop("herd")
                self.selected_id = self.hub.add_animal(v.pop("name"), herd, **v)
                self.refresh(True)

    def _edit(self):
        a = self.hub.animal(self.selected_id) if self.selected_id else None
        if a is None:
            return
        dlg = AnimalDialog(self.hub, a, self)
        if dlg.exec() == QDialog.Accepted:
            self.hub.edit_animal(a["id"], **dlg.values())
            self.refresh(True)

    def _merge(self):
        a = self.hub.animal(self.selected_id) if self.selected_id else None
        if a is None:
            return
        others = [x for x in self.hub.animals() if x["id"] != a["id"]]
        if not others:
            return
        label, ok = QInputDialog.getItem(self, "Merge duplicates", "Merge which row into '%s'? (the chosen row disappears)" % a["name"],
                                         ["%s  [%s]" % (x["name"], x["id"]) for x in others], 0, False)
        if ok and label:
            other = others[["%s  [%s]" % (x["name"], x["id"]) for x in others].index(label)]
            self.hub.merge(a["id"], other["id"])
            self.refresh(True)

    def _move(self):
        a = self.hub.animal(self.selected_id) if self.selected_id else None
        if a is None:
            return
        h, ok = QInputDialog.getItem(self, "Move to herd", "Herd:", self.hub.herds, 0, False)
        if ok and h:
            self.hub.move_to_herd([a["id"]], h)
            self.refresh(True)

    def _presets(self):
        PresetsDialog(self.hub, self).exec()
        self.refresh(True)

    def _import(self):
        path, _f = QFileDialog.getOpenFileName(self, "Import Granger herd (XML)", "", "Granger herd (*.xml)")
        if not path:
            return
        try:
            herd, n = self.hub.import_granger_xml(path)
            QMessageBox.information(self, "Import", "Imported %d animals into herd '%s'." % (n, herd))
        except Exception as e:
            QMessageBox.warning(self, "Import", "Could not import this file: %s" % e)
        self.refresh(True)

    def _export(self):
        path, _f = QFileDialog.getSaveFileName(self, "Export herd to CSV", "herd.csv", "CSV (*.csv)")
        if not path:
            return
        herd = self.herd.currentText()
        n = self.hub.export_csv(path, "" if herd == "All herds" else herd)
        self.status.setText("Exported %d animals" % n)

    def _pair(self):
        r = self.adv.currentRow()
        it = self.adv.item(r, 0) if r >= 0 else None
        if it is not None and self.selected_id:
            self.hub.set_mates(self.selected_id, it.data(Qt.UserRole))
            self.refresh(True)

    def _unpair(self):
        if self.selected_id:
            self.hub.clear_mate(self.selected_id)
            self.refresh(True)

    def _mood(self, secs):
        if self.selected_id:
            self.hub.set_not_in_mood(self.selected_id, secs)
            self.refresh(True)

    def _save_details(self):
        a = self.hub.animal(self.selected_id) if self.selected_id else None
        if a is None:
            return
        traits = [self.d_traits.item(i).data(Qt.UserRole) for i in range(self.d_traits.count())
                  if self.d_traits.item(i).checkState() == Qt.Checked]
        tags = [t for t in a["tags"] if t not in TAGS] + [t for t, cb in self.d_tags.items() if cb.isChecked()]
        name = normalize_name(self.d_name.text()) or self.d_name.text().strip()
        fields = dict(herd=self.d_herd.currentText(), notes=self.d_notes.toPlainText().strip(), traits=traits, tags=tags)
        if name and name != a["name"]:
            fields["name"] = name
        self.hub.edit_animal(a["id"], **fields)
        self.refresh(True)
