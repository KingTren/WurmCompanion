"""The 'no input code' guard of Wurm Companion.

Wurm Companion is a read-only helper for Wurm Online: it must never contain, import or bundle anything that can send a key
press, a mouse movement or a click, or that can look at the game window.  This module is the single list of what is
forbidden.  It is used by tests/test_510_companion.py (static import closure + a fresh interpreter that opens every tab),
by ``--selftest`` in the built exe (what is loaded and what is bundled), and mirrored in wurmcompanion.spec's ``excludes``.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from typing import Dict, Iterable, List

# third-party packages that send input, read the screen or find windows (plus the screen-reading OCR stack)
FORBIDDEN_THIRD_PARTY = (
    "pynput", "pyautogui", "pydirectinput", "keyboard", "mouse", "pywinauto", "win32api", "win32gui", "win32con", "win32com",
    "win32process", "win32clipboard", "pyscreeze", "pymsgbox", "pytweening", "mss", "rapidocr_onnxruntime", "onnxruntime",
    "autoit", "".join(chr(c) for c in (117, 105, 97, 117, 116, 111, 109, 97, 116, 105, 111, 110)),
)

FORBIDDEN_MODULES = FORBIDDEN_THIRD_PARTY

# words that must not appear in the source of any module Wurm Companion can import (Windows input / window APIs)
_SOURCE_WORDS = ("Send" + "Input", "keybd" + "_event", "mouse" + "_event", "SetCursor" + "Pos", "Post" + "Message", "Send" + "Message",
                 "user" + "32", "SetForeground" + "Window", "RegisterHot" + "Key", "VkKey" + "Scan",
                 "INPUT_" + "KEYBOARD", "INPUT_" + "MOUSE", "WM_KEY" + "DOWN", "WM_LBUTTON" + "DOWN")
SOURCE_PATTERN = re.compile("|".join(re.escape(w) for w in _SOURCE_WORDS))


def is_forbidden(name: str) -> bool:
    """True when ``name`` is a forbidden module or lives inside one."""
    return any(name == f or name.startswith(f + ".") for f in FORBIDDEN_MODULES)


def audit_loaded(modules: Iterable[str] = ()) -> List[str]:
    """Names among the loaded modules (default: sys.modules) that are forbidden.  Empty list = clean."""
    names = list(modules) or list(sys.modules)
    return sorted(n for n in names if is_forbidden(n))


def audit_bundled() -> Dict[str, bool]:
    """For every forbidden module: can the interpreter find it?  In the built exe all of these must be False (not bundled)."""
    out: Dict[str, bool] = {}
    for n in FORBIDDEN_MODULES:
        try:
            out[n] = importlib.util.find_spec(n) is not None
        except (ImportError, ValueError, AttributeError):
            out[n] = False
    return out
