"""Fresh 2026-12-10 export: still no pottery / sandstone brick ids (game exporter writes them as gr),
Wurmpedia-style tree names without invented ages, and Deed / Perimeter wording."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from wurmcompanion.core import deedcatalog as cat
from wurmcompanion.core import deedplan as dp

DATA = Path(__file__).parent / "data" / "deedplan"


@pytest.fixture
def new():
    return dp.load_file(str(DATA / "export_20261210.MAP"))


def test_new_export_has_no_brick_ids_and_no_unknown_data(new):
    g = Counter(t.ground for t in new.tiles.values())
    assert len(new.tiles) == 3450 and new.bounds() == (0, 0, 68, 49)
    assert not ({"pb", "sab", "sas"} & set(g))
    assert dict(g) == {"cs": 96, "csr": 16, "di": 273, "eg": 15, "gr": 1758, "gv": 94, "lw": 17, "mb": 234,
                       "msl": 121, "pd": 226, "ro": 58, "sa": 4, "sl": 11, "ssl": 453, "ssl2": 73, "wcaDoor": 1}
    assert not new.unknown and not new.unknown_attrs
    assert all(dp.ground_known(k) for k in g)
    # crossing centres and the east road centre are plain grass in the file
    for p in ((8, 26), (31, 26), (31, 45), (43, 13), (43, 45)):
        assert new.get(*p).ground == "gr"
        assert all(new.get(p[0] + dx, p[1] + dy).ground == "msl" for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    assert all(new.get(59, y).ground == "gr" for y in range(0, 42))
    assert new.get(58, 20).ground == "mb" and new.get(60, 20).ground == "mb"


def test_catalog_knows_brick_ids_if_an_export_ever_writes_them():
    assert cat.ground_name("pb") == "Pottery brick" and cat.ground_color("pb") == "#5a321c"
    assert cat.ground_name("sab") == "Sandstone brick" and cat.ground_name("sas") == "Sandstone slab"


def test_tree_and_bush_names_are_wurmpedia_style_without_ages():
    assert dp.object_label("oak") == "Oak tree" and dp.object_label("laven") == "Lavender bush"
    assert dp.object_label("mapleB") == "Maple tree (big)" and dp.object_label("firS") == "Fir tree (small)"
    ages = ("young", "adolescent", "mature", "old", "overaged", "shriveled", "sprouting")
    for oid, name in cat.OBJECTS.items():
        assert not any(a in name.lower() for a in ages), (oid, name)


def test_export_objects_carry_no_age(new):
    text = (DATA / "export_20261210.MAP").read_text(encoding="utf-8", errors="replace")
    attrs = set()
    for m in re.finditer(r"<object ([^>]*)/>", text):
        attrs |= set(re.findall(r'(\w+)="', m.group(1)))
    assert attrs == {"id", "position", "rotation"}


@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_tooltip_says_deed_or_perimeter(qapp, new):
    from wurmcompanion.core.gui.deed_tab import DeedCanvas
    cv = DeedCanvas(); cv.resize(700, 560); cv.set_plan(new)
    assert new.deed.status == "closed"
    assert "Deed (inside the deed line)" in cv.describe(31, 26)
    assert "Perimeter (outside the deed line)" in cv.describe(1, 1)


def test_panel_uses_wurmpedia_names_and_perimeter(qapp, tmp_path):
    import shutil
    from PySide6.QtWidgets import QLabel, QTableWidget
    from wurmcompanion.controller import CompanionController as Controller
    from wurmcompanion.core.gui.deed_tab import DeedTab
    from wurmcompanion.settings import CompanionSettings as Settings
    d = tmp_path / "wurm"; d.mkdir()
    shutil.copy(DATA / "export_20261210.MAP", d / "deed.Sample_Deed.20261210.1727.MAP")
    st = Settings(); st.wurm_dir = str(d)
    tab = DeedTab(Controller(st, save=False))
    tab.load_path(str(d / "deed.Sample_Deed.20261210.1727.MAP"))
    tab._build_summary()
    rows = [tb.item(r, 0).text() for tb in tab.body.findChildren(QTableWidget) for r in range(tb.rowCount())]
    trees = [r for r in rows if " tree" in r]
    assert trees and all(("Maple tree" in r or "tree" in r) for r in trees)
    assert not any(re.search(r"\b(normal|big|small)\b", r) and "tree (" not in r for r in rows)
    assert any("Maple tree" in r for r in rows)
    labels = " ".join(l.text() for l in tab.body.findChildren(QLabel))
    assert "perimeter" in labels and "surroundings" not in labels
