"""0.4.5 currency readout: /balances compact lines, word-form bank updates, cache, no auto-typing."""
from __future__ import annotations

from wurmcompanion.core.events import Kind, parse_line
from wurmcompanion.core.info.currency import (HINT, Currency, apply_update, format_as_of, format_coins, format_marks,
                                   parse_compact_coins, parse_line_text, parse_word_coins, scan_log_dir)
from wurmcompanion.core.info.service import InfoService


def ev(text):
    return parse_line(text, "event")


def test_real_balances_lines_from_event_log():
    b = ev("[16:33:42] Bank balance: 55s, 21i")
    m = ev("[16:33:42] Marks: 36500")
    r = ev("[16:33:42] Rift Points: 258")
    assert b.kind == Kind.BANK_BALANCE and b.data["raw"].startswith("55s")
    assert m.kind == Kind.MARKS and m.data["count"] == "36500"
    assert r.kind == Kind.RIFT_POINTS and r.data["count"] == "258"
    assert parse_line_text(b.text) == ("bank", 55 * 10000 + 21)
    assert parse_line_text(m.text) == ("marks", 36500)
    assert parse_line_text(r.text) == ("rift", 258)


def test_compact_coin_formats_and_gold():
    assert parse_compact_coins("55s, 21i") == 550021
    assert parse_compact_coins("8s, 22c, 55i") == 8 * 10000 + 22 * 100 + 55
    assert parse_compact_coins("12s, 23c") == 12 * 10000 + 23 * 100
    assert parse_compact_coins("1g, 2s, 3c, 4i") == 1_000_000 + 2 * 10000 + 3 * 100 + 4
    assert parse_compact_coins("not money") is None
    assert format_coins(550021) == "55s, 21i"
    assert format_coins(0) == "0i"
    assert format_coins(1_000_000 + 4) == "1g, 4i"
    assert format_marks(36500) == "36,500"


def test_word_form_bank_updates():
    assert ev("[17:26:36] New balance: 8 silver and 98 copper.").kind == Kind.BANK_NOW
    assert ev("[20:13:43] Your available money in the bank is now 15 silver and 40 copper.").kind == Kind.BANK_NOW
    assert ev("[19:07:26] You have no money in the bank.").kind == Kind.BANK_EMPTY
    assert parse_line_text("New balance: 8 silver and 98 copper.") == ("bank", 8 * 10000 + 98 * 100)
    assert parse_line_text("New balance: 13 silver, 24 copper and 73 iron.") == ("bank", 13 * 10000 + 24 * 100 + 73)
    assert parse_line_text("New balance: 57 silver and 21 iron.") == ("bank", 57 * 10000 + 21)
    assert parse_line_text("Your available money in the bank is now 85 silver and 21 iron.") == ("bank", 85 * 10000 + 21)
    assert parse_line_text("You have no money in the bank.") == ("bank", 0)


def test_chat_is_not_parsed_as_currency():
    # Freedom / CA_HELP quotes must not look like an event-log /balances reading
    chat = parse_line("[13:28:43] <Littlenoodle> [21:28:35] Bank balance: 19s, 51c, 49i sorry", "event")
    # the event body does not start with 'Bank balance:'
    assert chat.kind != Kind.BANK_BALANCE
    assert parse_line_text("<Littlenoodle> [21:28:35] Bank balance: 19s, 51c, 49i sorry") is None


def test_info_service_persists_currency(tmp_path):
    s = InfoService(base=str(tmp_path), persist=True, fetch=lambda url: b"", clock=lambda: 1000)
    assert s.note_currency("Bank balance: 55s, 21i", when=1000)
    assert s.note_currency("Marks: 36500", when=1000)
    assert s.note_currency("Rift Points: 258", when=1000)
    assert s.currency.irons == 550021 and s.currency.marks == 36500 and s.currency.rift == 258
    s2 = InfoService(base=str(tmp_path), persist=True, fetch=lambda url: b"", clock=lambda: 2000)
    assert s2.currency and s2.currency.marks == 36500
    snap = s2.snapshot(2000)
    assert snap["currency_hint"] == HINT == "Type /balances in Wurm to update"
    # later word-form bank update keeps marks/rift
    s2.clock = lambda: 3000
    s2.note_currency("New balance: 8 silver and 98 copper.", when=3000)
    assert s2.currency.irons == 8 * 10000 + 98 * 100 and s2.currency.marks == 36500


def test_seed_from_event_log_not_chat(tmp_path):
    logs = tmp_path / "logs"; logs.mkdir()
    (logs / "_Event.2026-12.txt").write_text(
        "Logging started 2026-12-04\n"
        "[16:33:38] Unknown command: /balance\n"
        "[16:33:42] Bank balance: 55s, 21i\n"
        "[16:33:42] Marks: 36500\n"
        "[16:33:42] Rift Points: 258\n",
        encoding="utf-8",
    )
    (logs / "Freedom.2026-12.txt").write_text(
        "Logging started 2026-12-04\n"
        "[13:28:43] <Littlenoodle> [21:28:35] Bank balance: 19s, 51c, 49i sorry\n",
        encoding="utf-8",
    )
    cur = scan_log_dir(str(logs))
    assert cur and cur.irons == 550021 and cur.marks == 36500 and cur.rift == 258
    s = InfoService(base=str(tmp_path / "cache"), persist=True, clock=lambda: 1)
    assert s.seed_currency(str(logs))
    assert s.currency.marks == 36500
    assert "as of" in format_as_of(cur.as_of(), cur.as_of())
