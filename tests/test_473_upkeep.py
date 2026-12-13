"""deed upkeep calculator: WU rates, labelled estimate, days left."""
from __future__ import annotations

from wurmcompanion.core.info.upkeep import (MINIMUM_UPKEEP, estimate, format_irons, perimeter_tiles)


def test_11x11_hits_the_one_silver_floor():
    # 11×11 = 121 tiles × 20i = 2420; perimeter 5 is entirely free; no guards → 2420, floor 1s
    est = estimate(11, 11, perimeter=5, guards=0)
    assert est.tiles == 121
    assert est.perimeter_tiles == perimeter_tiles(11, 11, 5) == 0
    assert est.tile_cost == 2420 and est.perimeter_cost == 0
    assert est.subtotal == 2420
    assert est.monthly == MINIMUM_UPKEEP == 10_000
    assert est.monthly_label == "1s"
    assert not est.doubled


def test_21x21_is_above_the_floor():
    # 21×21 = 441 × 20 = 8820; perimeter 5 free; total 8820i, raised to the 1s minimum
    est = estimate(21, 21, perimeter=5, guards=0)
    assert est.tiles == 441 and est.perimeter_tiles == 0 and est.subtotal == 8_820
    assert est.monthly == MINIMUM_UPKEEP
    # perimeter 7: paid ring between 5 and 7 tiles out = 31×31 - 27×27 = 232 tiles × 5i
    est = estimate(21, 21, perimeter=7, guards=2)
    assert est.perimeter_tiles == 264 and est.perimeter_cost == 1320 and est.guard_cost == 20_000
    assert est.monthly == 8820 + 1320 + 20_000
    assert format_irons(11_420) == "1s, 14c, 20i"


def test_citizen_doubling_and_days_left():
    # citizen limit = 441 / 11 = 40
    est = estimate(21, 21, perimeter=5, citizens=41, unlimited_citizens=True)
    assert est.citizen_limit == 40 and est.doubled
    assert est.monthly == 8_820 * 2
    est = estimate(21, 21, perimeter=5, citizens=40)
    assert not est.doubled
    est = estimate(21, 21, perimeter=5, citizens=41, unlimited_citizens=False)
    assert not est.doubled
    # month length is not specified as Wurm or real days on Wurmpedia: no days-left conversion
    assert est.real_days_left is None and est.wurm_days_left is None


def test_guards_cost_one_silver_each_on_freedom():
    est = estimate(21, 21, perimeter=5, guards=3, ladder=True)     # the old unverified ladder is gone
    assert est.guard_cost == 30_000
    assert not any("unverified" in n.lower() or "ladder" in n.lower() for n in est.notes)


def test_epic_guard_salary_scales_by_half_silver_per_guard():
    est = estimate(21, 21, guards=3, server_type="epic")
    assert est.guard_cost == 45_000  # 1s + 1.5s + 2s
    assert "Epic" in est.notes[1]


def test_upkeep_card_shows_an_estimate(qapp=None):
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.controller import CompanionController as Controller
    from wurmcompanion.core.gui.info_tab import InfoTab
    from wurmcompanion.settings import CompanionSettings as Settings
    QApplication.instance() or QApplication([])
    s = Settings(); s.first_run_done = True
    tab = InfoTab(Controller(s, save=False))
    assert "wurmpedia" in tab.upkeep_lbl.text().lower()
    assert "1s" in tab.upkeep_lbl.text()  # 11×11 default hits the floor
    tab.up_w.setValue(21); tab.up_h.setValue(21)
    assert "88c, 20i" in tab.upkeep_lbl.text()
    tab.up_cits.setValue(41); tab.up_unlimited.setChecked(True)
    text = tab.upkeep_lbl.text().lower()
    assert "doubled" in text
    assert "1s, 76c, 40i" in tab.upkeep_lbl.text()
    assert tab.up_ladder is None and tab.up_citmax is None
    tab.up_server.setCurrentIndex(1)
    tab.up_guards.setValue(3)
    assert "4s, 50c" in tab.upkeep_lbl.text()


