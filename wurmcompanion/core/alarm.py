"""Loud alert sound (Windows: winsound; macOS: one system sound via afplay; elsewhere a no-op).  Runs in a daemon thread so it never blocks the caller.

Safety rules: a GLOBAL MUTE (``set_muted`` / the "Mute all sounds" setting / env ``WC_MUTE=1``) silences every real sound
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


# ------------------------------------------------------------------ alert sound presets
# Each preset is a short pattern of (frequency Hz, duration ms).  "custom" plays a .wav file chosen by the user.
PRESETS = {
    "classic": [(880, 160), (1320, 160)] * 2,
    "high_ping": [(2093, 90), (60, 50), (2637, 140)],
    "low_double": [(330, 220), (262, 300)],
    "triple_rise": [(659, 120), (880, 120), (1319, 220)],
    "soft_bell": [(1047, 260), (784, 380)],
}
PRESET_LABELS = {
    "classic": "Classic Chime",
    "high_ping": "High Ping",
    "low_double": "Low Double",
    "triple_rise": "Triple Rise",
    "soft_bell": "Soft Bell",
    "custom": "Custom .wav file",
}
PRESET_ORDER = ["classic", "high_ping", "low_double", "triple_rise", "soft_bell"]
_QUEUE_MAX = 3                                   # sounds waiting behind the one playing now (anti-spam)
_pending = []                                    # [(preset, wav path)]
_queue_lock = threading.Lock()


def preset_pattern(preset: str):
    return PRESETS.get(preset) or PRESETS["classic"]


def _play_wav(path: str) -> bool:
    """Play a .wav once.  False when it cannot be played (missing, unreadable, unsupported platform)."""
    try:
        if not path or not os.path.isfile(path) or not path.lower().endswith(".wav"):
            return False
        if sys.platform.startswith("win"):
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            time.sleep(1.5)                      # keep the 'playing' guard for a moment so sounds do not pile up
            return True
        if sys.platform == "darwin":
            import subprocess
            p = subprocess.Popen(["/usr/bin/afplay", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            try:
                p.wait(timeout=MAX_MS / 1000.0)
            except Exception:
                p.kill()
            return True
        return False
    except Exception:
        return False


def play_sound(preset: str = "classic", wav: str = "", beep=None) -> threading.Thread:
    """Play an alert sound preset (or a custom .wav).  Always silent when muted (setting, WC_MUTE=1, tests).

    While another alert sound is still playing, this one waits its turn (at most _QUEUE_MAX waiting) instead of being
    dropped, so two accounts firing back-to-back each get their own distinct sound."""
    global _active
    if beep is None and muted():
        t = threading.Thread(target=lambda: None, name="DmAlarmMuted", daemon=True); t.start()
        return t
    with _queue_lock:
        if beep is None and _active is not None and _active.is_alive():
            if len(_pending) < _QUEUE_MAX and (preset, wav) not in _pending:
                _pending.append((preset, wav))
            return _active
        t = _start_sound(preset, wav, beep)
        if beep is None:
            _active = t
        return t


def _start_sound(preset, wav, beep):
    def run():
        global _active
        try:
            if beep is not None:
                for hz, ms in preset_pattern(preset):
                    beep(hz, ms)
            else:
                played = preset == "custom" and _play_wav(wav)
                if not played:
                    pat = preset_pattern("classic" if preset == "custom" else preset)
                    if sys.platform.startswith("win"):
                        import winsound
                        budget = MAX_MS
                        for hz, ms in pat:
                            if budget <= 0 or muted():
                                break
                            if hz < 100:          # a short pause inside a pattern
                                time.sleep(ms / 1000.0)
                            else:
                                winsound.Beep(max(37, min(32767, int(hz))), max(1, min(2000, int(ms))))
                            budget -= ms
                    elif sys.platform == "darwin":
                        snd = "/System/Library/Sounds/Sosumi.aiff"
                        if os.path.exists(snd) and not muted():
                            import subprocess
                            p = subprocess.Popen(["/usr/bin/afplay", snd], stdin=subprocess.DEVNULL,
                                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            try:
                                p.wait(timeout=MAX_MS / 1000.0)
                            except Exception:
                                p.kill()
        except Exception:
            pass
        finally:
            if beep is None:
                nxt = None
                with _queue_lock:
                    if _pending:
                        nxt = _pending.pop(0)
                    elif _active is threading.current_thread():
                        _active = None
                if nxt is not None and not muted():
                    _active = _start_sound(nxt[0], nxt[1], None)
    t = threading.Thread(target=run, name="WcAlertSound", daemon=True)
    t.start()
    return t
