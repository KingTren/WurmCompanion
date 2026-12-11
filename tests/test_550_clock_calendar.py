"""Info-tab clock and harvest calendar checked against Wurmpedia, and the one-anchor clock with sanity checks.

Sources:
- https://www.wurmpedia.com/index.php/Wurm_Universe  (8x time, 1 Wurm day = 3 h, year = 336 Wurm days = 42 real days,
  starfalls, weekdays, harvest seasons per starfall/week, season starts)
- https://www.wurmpedia.com/index.php/Harvest_calendar (same harvest table; harvests can start/end several days off)
"""
from wurmcompanion.core.info.calendar import (DAY, DAYS, HARVESTS, SEASONS, SPEED, STARFALLS, YEAR_DAYS, Anchor, from_absolute,
                                   parse_time_text, season_at)
from wurmcompanion.core.info.service import TOLERANCE_REAL, InfoService

# Wurmpedia "Harvest calendar" table, transcribed: (starfall, week 1..4) -> crop
WURMPEDIA_TABLE = {
    ("Diamonds", 1): "Pinenuts", ("Leaf", 2): "Oleander", ("Leaf", 4): "Camellia", ("Bear", 2): "Lavender",
    ("Bear", 3): "Rose", ("Bear", 4): "Maple sap", ("Snake", 2): "Acorns", ("White Shark", 1): "Cherries",
    ("Fire", 1): "Olives", ("Fire", 2): "Blueberries", ("Fire", 3): "Hops", ("Fire", 4): "Oranges",
    ("Raven", 1): "Grapes", ("Raven", 2): "Lemons", ("Raven", 3): "Apples", ("Raven", 4): "Chestnuts",
    ("Dancer", 1): "Raspberries", ("Dancer", 2): "Walnuts", ("Dancer", 3): "Hazelnuts", ("Dancer", 4): "Lingonberries",
}


def test_time_progression_matches_wurmpedia():
    assert SPEED == 8.0
    assert DAY / SPEED == 3 * 3600                       # 1 Wurm day = 3 real hours
    assert YEAR_DAYS == 336
    assert YEAR_DAYS * DAY / SPEED == 42 * 86400         # 1 Wurm year = 42 real days
    assert len(STARFALLS) == 12 and 12 * 4 * 7 == YEAR_DAYS
    assert STARFALLS == ["Diamonds", "Saw", "Digging", "Leaf", "Bear", "Snake", "White Shark", "Fire", "Raven", "Dancer",
                         "Omen", "Silence"]
    assert DAYS == ["Ant", "Luck", "Wurm", "Wrath", "Tears", "Sleep", "Awakening"]


def test_harvest_table_matches_wurmpedia():
    ours = {(STARFALLS[sf], wk + 1): name for name, sf, wk, _ in HARVESTS}
    assert ours == WURMPEDIA_TABLE


def _day_of_year(starfall_name, week):
    return STARFALLS.index(starfall_name) * 28 + (week - 1) * 7


def test_season_starts_match_wurmpedia():
    starts = dict(SEASONS)
    assert starts["Spring"] == _day_of_year("Diamonds", 3)       # week 3 of the Diamond Starfall
    assert starts["Summer"] == _day_of_year("Leaf", 1)           # week 1 of the Leaf Starfall
    assert starts["Fall"] == _day_of_year("Raven", 4)            # week 4 of the Raven Starfall
    assert starts["Winter"] == _day_of_year("Silence", 2)        # week 2 of the Silent Starfall
    a = Anchor(0, 0.0, "log")
    def season_on(day):
        return season_at(a, (day * DAY + 1) / SPEED)[0]
    assert season_on(13) == "Winter" and season_on(14) == "Spring"
    assert season_on(83) == "Spring" and season_on(84) == "Summer"
    assert season_on(244) == "Summer" and season_on(245) == "Fall"
    assert season_on(314) == "Fall" and season_on(315) == "Winter"


LINE = "It is %02d:%02d:00 on day of the Wurm in week 1 of the starfall of Silence in the year of 1148."


def _svc():
    clock = {"t": 1_000_000.0}
    return InfoService(persist=False, clock=lambda: clock["t"]), clock


def test_anchor_is_kept_when_later_reading_agrees():
    s, clock = _svc()
    assert s.note_log_time(LINE % (10, 0))
    first = s.anchor
    clock["t"] += 600                                   # 10 real minutes later = 80 Wurm minutes
    s.note_log_time(LINE % (11, 20))                    # exactly what the anchor predicts
    assert s.anchor is first
    assert s.last_check()["agree"] is True
    snap = s.snapshot()
    assert snap["anchor_age"] == 600 and snap["check"]["agree"]


def test_anchor_resyncs_only_when_sources_disagree_beyond_tolerance():
    s, clock = _svc()
    s.note_log_time(LINE % (10, 0))
    first = s.anchor
    clock["t"] += 600
    # off by 1 real minute (8 Wurm minutes): within tolerance
    s.note_log_time(LINE % (11, 28))
    assert s.anchor is first and s.last_check()["agree"]
    clock["t"] += 600
    # off by 10 real minutes: resync
    s.note_log_time("It is 14:00:00 on day of the Wurm in week 1 of the starfall of Silence in the year of 1148.")
    assert s.anchor is not first and s.anchor.source == "log"
    assert s.last_check()["resynced"] and abs(s.last_check()["diff"]) > TOLERANCE_REAL


def test_harvest_log_lines_are_recorded_with_prediction():
    s, clock = _svc()
    s.note_log_time(LINE % (10, 0))
    s.note_harvest("farm_harvest_ok", "You harvest some olives from the olive tree.", "some olives from the olive tree")
    assert s.harvest_log and s.harvest_log[-1]["kind"] == "farm_harvest_ok"
    assert isinstance(s.snapshot()["harvest_log"], list)
    w = parse_time_text(LINE % (10, 0))
    assert from_absolute(w.absolute).year == 1148


def test_credit_has_no_unverified_licence_claim():
    from wurmcompanion.core.info.calendar import CREDIT
    assert "Wurmpedia" in CREDIT and "CC BY" not in CREDIT
