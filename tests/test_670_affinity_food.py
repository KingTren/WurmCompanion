"""Affinity food names taken from the eating lines next to "more of an insight" (real line formats)."""
from wurmcompanion.core import journal as j

T0 = 1_760_000_000.0
INS = "You suddenly realise that you have more of an insight about %s!"


def _foods(lines):
    a = j.Affinities()
    for dt, text in lines:
        a.line(T0 + dt, text)
    return [g["food"] for g in a.gains]


def test_taste_line_same_second_names_the_food():
    assert _foods([
        (0, "You carefully unwrap the full house pizza before eating it."),
        (0, "The wrapped full house pizza tastes royal, noble, and utterly delicious!"),
        (0, INS % "body stamina"),
    ]) == ["full house pizza"]


def test_other_taste_phrases():
    cases = [
        ("The wrapped dagwood tastes good.", "dagwood"),
        ("The wrapped dagwood tastes very good.", "dagwood"),
        ("The wrapped portion of perch casserole tastes extremely good.", "perch casserole"),
        ("The deep fried haven bar tastes so good you almost feel like singing.", "deep fried haven bar"),
        ("The wrapped full house pizza tastes nutritional.", "full house pizza"),
        ("The unfermented moonshine tastes royal, noble, and utterly delicious! It also seems not at all nutritional.",
         "unfermented moonshine"),
        ("The Egg Nog tastes royal, noble, and utterly delicious!", "egg nog"),
    ]
    for line, want in cases:
        assert _foods([(0, line), (0, "You are tipsy."), (1, INS % "baking")]) == [want], line


def test_unwrap_line_when_no_taste_line():
    assert _foods([(0, "You carefully unwrap the portion of horse casserole before eating it."),
                   (0, INS % "clubs")]) == ["horse casserole"]


def test_old_taste_or_no_food_line_is_not_used():
    assert _foods([(0, "The pumpkin pie tastes very good."), (60, INS % "axes")]) == [""]
    assert _foods([(0, "The water is refreshing and it cools you down."), (5, INS % "papyrusmaking")]) == [""]


def test_think_line_still_wins():
    assert _foods([(0, "The dagwood tastes good."),
                   (0, "You think the pumpkin pie might give you more of an insight about axes!"),
                   (2, INS % "axes")]) == ["pumpkin pie"]
