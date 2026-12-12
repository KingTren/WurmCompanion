"""Area events: UTC feed times, configurable feed URLs, shared archive with fallback (invented names only)."""
import json
import os
import time
import urllib.error

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core import areafeed as af

T_NEW = 1797017900          # unix seconds, UTC
ARCHIVE = {"server": "testvale", "updated": 2_000_000_000,
           "messages": [{"time": T_NEW, "text": "The settlement of Mossy Vale has just been founded by Alaric."},
                        {"time": T_NEW - 86400 * 40, "text": "The settlement of Fern Hollow has just been disbanded."},
                        {"time": T_NEW - 86400 * 90, "text": "The young grey forest troll has been slain."}]}


class Clock:
    def __init__(self, t=2_000_000_100.0):
        self.t = t

    def __call__(self):
        return self.t


def test_feed_times_are_unix_utc_seconds_shown_in_local_time():
    xml = ('<?xml version="1.0"?><server_feed><generated>%d</generated><messages>'
           '<message text="The settlement of Mossy Vale has just been founded by Alaric." time="%d"/>'
           '<message text="The settlement of Fern Hollow has just been disbanded." time="%d"/>'
           '</messages></server_feed>' % (T_NEW + 60, T_NEW, T_NEW - 3600)).encode()
    msgs = af.parse_feed(xml)
    assert [t for t, _ in msgs] == [float(T_NEW), float(T_NEW - 3600)]        # newest first, kept as epoch seconds
    assert msgs[0][0] == T_NEW                                               # not shifted by any time zone
    rows = af.merge_rows([{"server": "Testvale", "time": t, "text": x} for t, x in msgs], [])
    assert rows[0]["ts"] == T_NEW
    from wurmcompanion.core.gui.journal_tab import _t
    assert _t(rows[0]["ts"]) == time.strftime("%Y-%m-%d %H:%M", time.localtime(T_NEW))
    # the same instant written as UTC equals localtime of the epoch
    import datetime
    utc = datetime.datetime.fromtimestamp(T_NEW, datetime.timezone.utc).astimezone()
    assert _t(T_NEW) == utc.strftime("%Y-%m-%d %H:%M")


def test_default_urls_and_overrides():
    assert af.feed_url_for("Cadence") == "https://cadence.game.wurmonline.com/battles/server_feed.xml"
    for s in ("independence", "celebration", "elevation", "affliction", "desertion", "serenity", "jackal", "defiance",
              "harmony", "melody"):
        assert s in af.DEFAULT_FEED_URLS
    urls = af.feed_urls({"Cadence": "https://example.invalid/cadence.xml", "newserver": "https://example.invalid/n.xml",
                         "melody": "ftp://bad", "xanadu": 5})
    assert af.feed_url_for("cadence", urls) == "https://example.invalid/cadence.xml"
    assert "newserver" in urls
    assert urls["melody"] == af.DEFAULT_FEED_URLS["melody"] and urls["xanadu"] == af.DEFAULT_FEED_URLS["xanadu"]
    assert af.feed_url_for("Unknown Isle", urls) == "https://unknownisle.game.wurmonline.com/battles/server_feed.xml"
    from wurmcompanion.settings import CompanionSettings
    s = CompanionSettings()
    assert s.area_feed_urls == {} and s.area_archive_base == af.DEFAULT_ARCHIVE_BASE


def test_settings_roundtrip_feed_urls(tmp_path):
    from wurmcompanion.settings import CompanionSettings
    p = str(tmp_path / "settings.json")
    s = CompanionSettings()
    s.area_feed_urls = {"cadence": "https://example.invalid/c.xml"}
    s.area_archive_base = ""
    s.save(p)
    back = CompanionSettings.load(p)
    assert back.area_feed_urls == {"cadence": "https://example.invalid/c.xml"} and back.area_archive_base == ""


def test_parse_archive():
    upd, srv, msgs = af.parse_archive(json.dumps(ARCHIVE).encode())
    assert upd == 2_000_000_000 and srv == "testvale" and len(msgs) == 3
    assert af.parse_archive(b"404: Not Found") == (None, "", [])
    assert af.parse_archive(b'{"oops": 1}') == (None, "", [])


def _fresh_index(f, updated=2_000_000_000, servers=None):
    f.fetch_index = lambda base: (updated, servers if servers is not None else {"testvale": {"ok": True}})
    return f


def _feed(calls):
    def fetch(server):
        calls.append(server)
        return [(T_NEW, "The settlement of Mossy Vale has just been founded by Alaric.")]
    return fetch


def test_archive_used_first_and_merged_with_dedup(tmp_path):
    calls, acalls = [], []

    def arch(server, base):
        acalls.append((server, base))
        return af.parse_archive(json.dumps(ARCHIVE).encode())

    f = af.AreaFeed(str(tmp_path / "area_history.json"), fetch=_feed(calls), clock=Clock())
    _fresh_index(f)
    f.fetch_archive = arch
    f.history.add("Testvale", [(T_NEW, "The settlement of Mossy Vale has just been founded by Alaric.")])
    f.refresh(["Testvale"], background=False)
    assert acalls == [("Testvale", af.DEFAULT_ARCHIVE_BASE)] and calls == []
    assert len(f.history.all()) == 3                       # 1 already stored + 2 new, the repeat de-duplicated
    assert "Source: shared archive." in f.status
    f.refresh(["Testvale"], background=False)
    assert len(acalls) == 1                                 # at most once every 5 minutes


def test_archive_404_falls_back_to_official_feed():
    calls = []

    def arch(server, base):
        raise urllib.error.HTTPError(base, 404, "Not Found", None, None)

    f = af.AreaFeed("", fetch=_feed(calls), clock=Clock())
    _fresh_index(f)
    f.fetch_archive = arch
    f.refresh(["Testvale"], background=False)
    assert calls == ["Testvale"] and len(f.history.all()) == 1
    assert "Source: official server feed." in f.status


def test_stale_or_unreadable_archive_falls_back():
    calls = []
    stale = dict(ARCHIVE)
    f = af.AreaFeed("", fetch=_feed(calls), clock=Clock())
    _fresh_index(f, updated=2_000_000_100 - 7200)
    f.fetch_archive = lambda s, b: af.parse_archive(json.dumps(stale).encode())
    f.refresh(["Testvale"], background=False)
    assert calls == ["Testvale"] and "Source: official server feed." in f.status
    calls2 = []
    f2 = af.AreaFeed("", fetch=_feed(calls2), clock=Clock())
    _fresh_index(f2)
    f2.fetch_archive = lambda s, b: af.parse_archive(b"<html>not json</html>")
    f2.refresh(["Testvale"], background=False)
    assert calls2 == ["Testvale"]
    fresh = dict(ARCHIVE, updated=2_000_000_100 - 1799)
    calls3 = []
    f3 = af.AreaFeed("", fetch=_feed(calls3), clock=Clock())
    _fresh_index(f3)
    f3.fetch_archive = lambda s, b: af.parse_archive(json.dumps(fresh).encode())
    f3.refresh(["Testvale"], background=False)
    assert calls3 == [] and len(f3.history.all()) == 3


def test_archive_off_when_base_empty():
    calls, acalls = [], []
    f = af.AreaFeed("", fetch=_feed(calls), clock=Clock())
    f.archive_base = lambda: ""
    _fresh_index(f)
    f.fetch_archive = lambda s, b: acalls.append(s)
    f.refresh(["Testvale"], background=False)
    assert acalls == [] and calls == ["Testvale"]


def test_my_server_is_default_scope():
    from wurmcompanion.core.journal import JournalHub
    assert JournalHub("").user.get("area_all_servers") is False



def test_staleness_uses_index_last_run_not_per_server_updated():
    quiet = dict(ARCHIVE, updated=2_000_000_100 - 5 * 86400)      # quiet server: no new messages for days
    calls, acalls = [], []
    f = af.AreaFeed("", fetch=_feed(calls), clock=Clock())
    _fresh_index(f, updated=2_000_000_100 - 3599)                  # last run 59 min ago: fresh
    f.fetch_archive = lambda s, b: (acalls.append(s), af.parse_archive(json.dumps(quiet).encode()))[1]
    f.refresh(["Testvale"], background=False)
    assert calls == [] and acalls == ["Testvale"] and "Source: shared archive." in f.status

    calls2 = []
    f2 = af.AreaFeed("", fetch=_feed(calls2), clock=Clock())
    _fresh_index(f2, updated=2_000_000_100 - 3601)                 # last run over 60 min ago: stale
    f2.fetch_archive = lambda s, b: af.parse_archive(json.dumps(ARCHIVE).encode())
    f2.refresh(["Testvale"], background=False)
    assert calls2 == ["Testvale"] and "Source: official server feed." in f2.status


def test_index_404_or_server_not_ok_falls_back():
    calls = []
    f = af.AreaFeed("", fetch=_feed(calls), clock=Clock())

    def missing(base):
        raise urllib.error.HTTPError(base, 404, "Not Found", None, None)
    f.fetch_index = missing
    f.fetch_archive = lambda s, b: af.parse_archive(json.dumps(ARCHIVE).encode())
    f.refresh(["Testvale"], background=False)
    assert calls == ["Testvale"]

    calls2, acalls2 = [], []
    f2 = af.AreaFeed("", fetch=_feed(calls2), clock=Clock())
    _fresh_index(f2, servers={"testvale": {"ok": False, "error": "timeout"}, "otherland": {"ok": True}})
    f2.fetch_archive = lambda s, b: (acalls2.append(s), af.parse_archive(json.dumps(ARCHIVE).encode()))[1]
    f2.refresh(["Testvale", "Otherland"], background=False)
    assert calls2 == ["Testvale"] and acalls2 == ["Otherland"]
    assert "Source: official server feed and shared archive." in f2.status


def test_index_read_once_per_refresh():
    n = []
    f = af.AreaFeed("", fetch=_feed([]), clock=Clock())
    f.fetch_index = lambda base: (n.append(base), (2_000_000_000, {}))[1]
    f.fetch_archive = lambda s, b: af.parse_archive(json.dumps(ARCHIVE).encode())
    f.refresh(["Testvale", "Otherland", "Thirdland"], background=False)
    assert len(n) == 1


def test_parse_index():
    assert af.parse_index(b'{"updated": 5, "servers": {"a": {"ok": true}}}') == (5.0, {"a": {"ok": True}})
    assert af.parse_index(b"404: Not Found") == (None, {})


def test_live_archive_or_fallback_smoke():
    """Against the real archive if reachable; either way the history gets messages or the failure is reported."""
    f = af.AreaFeed("")
    f.refresh(["Cadence"], background=False)
    assert f.status.startswith("Server feed checked")
