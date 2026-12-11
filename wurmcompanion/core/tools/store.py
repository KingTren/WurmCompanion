"""Small JSON store with atomic writes and throttled saving."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable

from .. import paths


def tools_dir(base: str = "") -> str:
    d = os.path.join(base or paths.user_data_dir(), "tools")
    os.makedirs(d, exist_ok=True)
    return d


class JsonFile:
    def __init__(self, path: str, clock: Callable[[], float] = time.time, every: float = 20.0):
        self.path, self.clock, self.every = path, clock, every
        self._saved = 0.0
        self.dirty = False

    def load(self, default: Any) -> Any:
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def save(self, data: Any) -> bool:
        if not self.path:
            return False
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps(data, separators=(",", ":")))       # C encoder (indent= is pure Python and slow)
            os.replace(tmp, self.path)
        except OSError:
            return False
        self._saved, self.dirty = self.clock(), False
        return True

    def maybe_save(self, data_fn: Callable[[], Any], force: bool = False) -> bool:
        if self.dirty and (force or self.clock() - self._saved >= self.every):
            return self.save(data_fn())
        return False
