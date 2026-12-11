"""Base images rendered locally from the public heightmap (wurmmaps.xyz/<Server>/heightmap.png).

The heightmap is 8-bit grey, 1 pixel = 1 tile; 0 = at/below water level.  It has no tile types (grass, forest, rock...),
so "Terrain" here is a shaded relief with height tints, and "Topographic" is contour lines - an approximation of the
official map dumps, which the user can load instead with "Load map image".
"""
from __future__ import annotations

import numpy as np

WATER = np.array([58, 86, 140], np.float32)
WATER_TOPO = np.array([170, 199, 232], np.float32)
LAND_TOPO = np.array([238, 233, 216], np.float32)
# (height, rgb) stops for the land tint
_STOPS = [(1, (214, 201, 140)), (6, (126, 166, 88)), (40, (88, 136, 66)), (80, (120, 128, 70)),
          (115, (139, 121, 92)), (150, (150, 148, 146)), (187, (236, 236, 236))]


def to_height(arr: np.ndarray) -> np.ndarray:
    """RGB / RGBA / grey image array -> 2-D uint8 height."""
    a = np.asarray(arr)
    if a.ndim == 3:
        a = a[..., 0]
    if a.dtype != np.uint8:
        a = np.clip(a, 0, 255).astype(np.uint8)
    return a


def _tint(h: np.ndarray) -> np.ndarray:
    xs = np.array([s[0] for s in _STOPS], np.float32)
    out = np.empty(h.shape + (3,), np.float32)
    hf = h.astype(np.float32)
    for c in range(3):
        out[..., c] = np.interp(hf, xs, np.array([s[1][c] for s in _STOPS], np.float32))
    return out


def hillshade(h: np.ndarray, z: float = 6.0) -> np.ndarray:
    """Lambert shade 0..1 with the light from the north-west."""
    hf = h.astype(np.float32) * z
    gy, gx = np.gradient(hf)
    lx, ly, lz = -0.6, -0.6, 0.53
    n = np.sqrt(gx * gx + gy * gy + 1.0)
    shade = (-gx * lx - gy * ly + lz) / n
    return np.clip(shade / lz, 0.25, 1.35)


def render_terrain(h: np.ndarray) -> np.ndarray:
    h = to_height(h)
    land = h > 0
    rgb = _tint(h) * hillshade(h)[..., None]
    rgb = np.where(land[..., None], rgb, WATER)
    return np.clip(rgb, 0, 255).astype(np.uint8)


def contour_mask(h: np.ndarray, step: int) -> np.ndarray:
    b = (h.astype(np.int32) // step)
    m = np.zeros(h.shape, bool)
    m[:, 1:] |= b[:, 1:] != b[:, :-1]
    m[1:, :] |= b[1:, :] != b[:-1, :]
    return m


def render_topo(h: np.ndarray, step: int = 8, index_every: int = 5) -> np.ndarray:
    h = to_height(h)
    land = h > 0
    rgb = np.where(land[..., None], LAND_TOPO, WATER_TOPO).astype(np.float32)
    rgb = rgb * (0.85 + 0.15 * hillshade(h, 3.0)[..., None] / 1.35)
    minor = contour_mask(h, step) & land
    major = contour_mask(h, step * index_every) & land
    coast = contour_mask((h > 0).astype(np.uint8), 1)
    rgb[minor] = (176, 130, 92)
    rgb[major] = (120, 76, 40)
    rgb[coast] = (40, 70, 120)
    return np.clip(rgb, 0, 255).astype(np.uint8)


def load_png(path: str) -> np.ndarray:
    import cv2
    a = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if a is None:
        raise ValueError("cannot read image %s" % path)
    if a.ndim == 3:
        a = cv2.cvtColor(a, cv2.COLOR_BGR2RGB if a.shape[2] == 3 else cv2.COLOR_BGRA2RGB)
    return a


def save_png(path: str, rgb: np.ndarray):
    import cv2, os, threading
    tmp = "%s.%d-%d.tmp.png" % (path, os.getpid(), threading.get_ident())   # unique: two renders may race
    if not cv2.imwrite(tmp, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)):
        raise OSError("cannot write %s" % path)
    os.replace(tmp, path)


def ensure_rendered(cache, kind: str) -> str:
    """Path of the rendered 'terrain' / 'topo' PNG, rendering it from the cached heightmap when missing.  '' if no heightmap."""
    import os
    out = cache.path(kind)
    src = cache.path("heightmap")
    if os.path.exists(out) and (not os.path.exists(src) or os.path.getmtime(out) >= os.path.getmtime(src)):
        return out
    if not os.path.exists(src):
        return ""
    h = to_height(load_png(src))
    save_png(out, render_terrain(h) if kind == "terrain" else render_topo(h))
    return out
