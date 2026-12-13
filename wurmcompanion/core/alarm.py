"""Loud alert sound (Windows: winsound; macOS: one system sound via afplay; elsewhere a no-op).  Runs in a daemon thread so it never blocks the caller.

Safety rules (0.4.1): a GLOBAL MUTE (``set_muted`` / the "Mute all sounds" setting / env ``WC_MUTE=1``) silences every real sound
and system toast; it is always on under pytest and for ``--screenshot`` / ``--selftest`` runs, so tests and self-tests never beep.
A pattern is played ONCE (never looped), is cut at ``MAX_MS`` in total, and a new alarm is ignored while the previous one is
still playing."""
from __future__ import annotations

import os
import sys
import threading
import time

PATTERN = [(1200, 220), (800, 220)] * 8        # ~3.5 s siren: alternating two-tone beeps
MAX_MS = 6000                                   # hard cap for one alarm, whatever pattern is passed in
_muted = False
_forced = False
_active = None                                  # the alarm thread that is playing now


def set_muted(on: bool):
    global _muted
    _muted = bool(on)


def toasts_muted() -> bool:
    """True for tests / self-tests / screenshots (env WC_MUTE=1, pytest, or ``force_mute()``): no system toast, no taskbar flash."""
    if _forced or os.environ.get("WC_MUTE", "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    return "PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules


def force_mute():
    """Used by --screenshot / --selftest: this process never makes a sound or toast."""
    global _forced
    _forced = True


def muted() -> bool:
    """True when no real sound may be produced (the user's 'Mute all sounds' setting, or a forced / test mute)."""
    return _muted or toasts_muted()


def play_alarm(pattern=PATTERN, beep=None) -> threading.Thread:
    """Play ``pattern`` once.  ``beep`` (hz, ms) is for tests: with it nothing real is ever played."""
    global _active
    if beep is None and muted():
        t = threading.Thread(target=lambda: None, name="DmAlarmMuted", daemon=True); t.start()
        return t
    if beep is None and _active is not None and _active.is_alive():
        return _active                          # already sounding: never stack or loop alarms

    def run():
        budget = MAX_MS
        try:
            if beep is not None:
                for hz, ms in pattern:
                    if budget <= 0:
                        break
                    beep(hz, ms); budget -= ms
            elif sys.platform.startswith("win"):
                import winsound
                try:
                    winsound.MessageBeep(winsound.MB_ICONHAND)
                except Exception:
                    pass
                for hz, ms in pattern:
                    if budget <= 0 or muted():
                        break
                    winsound.Beep(max(37, min(32767, int(hz))), max(1, min(2000, int(ms)))); budget -= ms
            elif sys.platform == "darwin":
                # macOS: one short system sound through the built-in player (never looped, cut at MAX_MS, never when muted)
                snd = "/System/Library/Sounds/Sosumi.aiff"
                if os.path.exists(snd) and not muted():
                    import subprocess
                    p = subprocess.Popen(["/usr/bin/afplay", snd], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
                    try:
                        p.wait(timeout=MAX_MS / 1000.0)
                    except Exception:
                        p.kill()
            else:
                time.sleep(0)
        except Exception:
            pass
    t = threading.Thread(target=run, name="DmAlarm", daemon=True)
    if beep is None:
        _active = t
    t.start()
    return t
