"""0.4.4 event kinds for prayer, meditation and animal care.

Patterns were written from the game's own wording.  Verified lines are copied from the
owner's _Event / _Skills logs.  A few extra wordings were seen only as quotes in Freedom / GL-Freedom chat
(not in his _Event yet) and are tested as such.
"""
from wurmcompanion.core.events import Kind, parse_line


def ev(line, source="event"):
    return parse_line(line if line.startswith("[") else "[12:00:00] " + line, source)


def test_prayer_lines_from_owner_event_log():
    s = ev("[10:19:43] You start to pray at the altar of Vynora.")
    assert s.kind == Kind.PRAY_START and s.data["deity"] == "Vynora"
    d = ev("[10:20:11] You feel sincere devotion to Vynora.")
    assert d.kind == Kind.PRAY_OK and d.data["deity"] == "Vynora"
    c = ev("[10:20:11] You can gain Faith from praying again in 20 minutes, and can do so 4 more times today.")
    assert c.kind == Kind.PRAY_COOLDOWN and c.data["minutes"] == "20" and c.data["left"] == "4"
    f = ev("[10:20:11] Faith increased by 0.4665 to 18.1197", source="skills")
    assert f.kind == Kind.SKILL_GAIN and f.data["skill"] == "Faith"


def test_meditation_lines_from_owner_event_log():
    assert ev("[15:02:48] You start meditating.").kind == Kind.MEDITATE_START
    assert ev("[15:04:45] You finish your meditation.").kind == Kind.MEDITATE_OK
    m = ev("[15:04:45] Meditating increased by 0.5935 to 6.8622", source="skills")
    assert m.kind == Kind.SKILL_GAIN and m.data["skill"] == "Meditating"


def test_animal_tend_lines_from_owner_event_log():
    e = ev("[16:15:05] You have now tended to aged fat Kickerpure and he seems pleased.")
    assert e.kind == Kind.ANIMAL_TEND and e.data["who"] == "aged fat Kickerpure" and e.data["they"] == "he"
    e2 = ev("[16:15:34] You have now tended to adolescent fat Kickerhalt and she seems pleased.")
    assert e2.kind == Kind.ANIMAL_TEND and e2.data["they"] == "she"


def test_breeding_wording_quoted_in_chat_but_not_yet_in_event_log():
    # Quoted by other players in Freedom / GL-Freedom; same wording the client prints to _Event.
    i = ev("The adolescent fat slow Walnut and the aged fat slow Walnut get intimate.")
    assert i.kind == Kind.CREATURE_INTIMATE
    g = ev("You guess that she might give birth in 6 days.")
    assert g.kind == Kind.BIRTH_GUESS and g.data["when"] == "6 days"


def test_sermon_end_wording_not_yet_in_owner_logs():
    assert ev("You finish this sermon.").kind == Kind.SERMON_END
