"""Builds the Wurm Companion icon files from the source picture.

    python scripts/make_icon.py [source.jpg]

The source (wurmcompanion/assets/icon_source.jpg by default) shows the iron shield with the forged W, hammer and quill on a
near-black background.  The script removes that background (flood fill from the edges, so dark areas inside the shield stay),
softens the edge, crops to a square around the shield, hammer and quill, and writes:

    wurmcompanion/assets/icon.png   256 px, transparent background (window, taskbar and tray icon)
    wurmcompanion/assets/icon.ico   16, 24, 32, 48, 64, 128 and 256 px (exe icon); the small sizes are sharpened a little
    wurmcompanion/assets/icon.icns  16 to 512 px (macOS app icon, used by wurmcompanion-mac.spec)

Needs numpy, OpenCV and Pillow (development only).
"""
import os
import sys

import cv2
import numpy as np
from PIL import Image, ImageFilter

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "wurmcompanion", "assets")
SIZES = (16, 24, 32, 48, 64, 128, 256)
ICNS_SIZES = (16, 32, 64, 128, 256, 512)


def cut_out(src: str) -> Image.Image:
    bgr = cv2.imread(src, cv2.IMREAD_COLOR)
    lum = bgr.max(axis=2)
    # background = near-black pixels connected to the image border
    dark = (lum <= 22).astype(np.uint8)
    n, labels = cv2.connectedComponents(dark, connectivity=4)
    border = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))) - {0}
    bg = np.isin(labels, list(border))
    fg = (~bg).astype(np.uint8)
    # drop tiny specks (stray embers far from the shield) but keep the sparks close to it
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    keep = np.zeros_like(fg)
    main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    mx, my, mw, mh = stats[main][:4]
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        near = x + w > mx - 40 and x < mx + mw + 40 and y + h > my - 40 and y < my + mh + 40
        if i == main or (area >= 6 and near):
            keep[lab == i] = 1
    # alpha: the artwork mask, pulled in by a pixel so the dark JPEG fringe is left out, then softened
    core = cv2.erode(keep, np.ones((3, 3), np.uint8), iterations=1)
    alpha = cv2.GaussianBlur(core.astype(np.float32), (0, 0), 1.0)
    alpha = np.clip((alpha - 0.15) / 0.7, 0, 1)
    # the soft ember glow just outside the shield: faint warm pixels near the artwork, kept as a see-through glow
    near = cv2.dilate(keep, np.ones((9, 9), np.uint8), iterations=2).astype(bool) & ~keep.astype(bool)
    glow = np.clip((lum.astype(np.float32) - 14) / 60.0, 0, 1) * near
    alpha = np.maximum(alpha, glow * 0.8)
    rgb = bgr[:, :, ::-1].astype(np.float32)
    # glow pixels are dark-orange on black; lift them to their glow colour so they show on light backgrounds too
    g = (glow > 0.02) & (alpha < 0.95)
    lift = np.maximum(alpha, 0.3)[:, :, None]
    out = np.dstack([rgb, alpha * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def square_crop(im: Image.Image, margin: float = 0.03) -> Image.Image:
    a = np.asarray(im)[:, :, 3]
    ys, xs = np.nonzero(a > 24)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    side = int(max(x1 - x0, y1 - y0) * (1 + 2 * margin))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(im, (int(round(side / 2 - cx)), int(round(side / 2 - cy))))
    return canvas


def scaled(im: Image.Image, size: int) -> Image.Image:
    # shrink in steps (each at most half) for cleaner small sizes
    cur = im
    while cur.width >= size * 2:
        cur = cur.resize((cur.width // 2, cur.height // 2), Image.LANCZOS)
    out = cur.resize((size, size), Image.LANCZOS)
    if size <= 48:
        out = out.filter(ImageFilter.UnsharpMask(radius=0.8, percent=90 if size <= 32 else 60, threshold=2))
    return out


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ASSETS, "icon_source.jpg")
    art = square_crop(cut_out(src))
    png = scaled(art, 256)
    png.save(os.path.join(ASSETS, "icon.png"), optimize=True)
    frames = [scaled(art, s) for s in SIZES]
    frames[-1].save(os.path.join(ASSETS, "icon.ico"), format="ICO", sizes=[(s, s) for s in SIZES], append_images=frames[:-1])
    icns = [scaled(art, s) for s in ICNS_SIZES]
    icns[-1].save(os.path.join(ASSETS, "icon.icns"), format="ICNS", append_images=icns[:-1])
    print("wrote icon.png, icon.ico and icon.icns in", os.path.normpath(ASSETS))


if __name__ == "__main__":
    main()
