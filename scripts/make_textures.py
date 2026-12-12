"""Regenerates the tileable texture images used by the Forge look (wurmcompanion/assets/tex/*.png).

The images are produced procedurally (filtered noise), so they are original to this project and seamless when tiled.
Needs numpy and Pillow (development only; the app itself just loads the PNG files).

    python scripts/make_textures.py
"""
import os

import numpy as np
from PIL import Image, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "wurmcompanion", "assets", "tex")


def periodic_noise(n: int, exponent: float, seed: int) -> np.ndarray:
    """Seamless 1/f^exponent noise in [-1, 1] (built in the Fourier domain, so the tile wraps around)."""
    rng = np.random.default_rng(seed)
    fx = np.fft.fftfreq(n)[:, None]
    fy = np.fft.fftfreq(n)[None, :]
    f = np.sqrt(fx * fx + fy * fy)
    f[0, 0] = 1.0
    spec = (rng.normal(size=(n, n)) + 1j * rng.normal(size=(n, n))) / (f ** exponent)
    spec[0, 0] = 0
    a = np.real(np.fft.ifft2(spec))
    a -= a.mean()
    return a / (np.abs(a).max() + 1e-9)


def parchment(n: int = 512) -> Image.Image:
    base = np.array([222, 200, 154], dtype=np.float64)           # warm aged paper
    blotch = periodic_noise(n, 1.7, 1)                           # large stains
    cloud = periodic_noise(n, 1.1, 2)                            # medium mottling
    grain = periodic_noise(n, 0.15, 3)                           # fine grain
    fibres = periodic_noise(n, 0.6, 4)
    lum = 1.0 + 0.085 * blotch + 0.045 * cloud + 0.025 * grain + 0.02 * fibres
    img = base[None, None, :] * lum[:, :, None]
    tint = 0.5 + 0.5 * blotch                                    # darker areas go slightly browner
    img[:, :, 2] *= 1.0 - 0.09 * tint
    img[:, :, 1] *= 1.0 - 0.03 * tint
    # a few thin fibres, wrapped so the tile stays seamless
    rng = np.random.default_rng(5)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    px = im.load()
    for _ in range(90):
        x, y = int(rng.integers(0, n)), int(rng.integers(0, n))
        dx, dy = float(rng.normal()), float(rng.normal())
        ln = int(rng.integers(6, 22))
        shade = float(rng.choice([0.93, 0.95, 1.04]))
        for t in range(ln):
            xx, yy = int((x + dx * t) % n), int((y + dy * t) % n)
            r, g, b = px[xx, yy]
            px[xx, yy] = (int(min(255, r * shade)), int(min(255, g * shade)), int(min(255, b * shade)))
    return im


def iron(n: int = 256) -> Image.Image:
    base = np.array([46, 43, 40], dtype=np.float64)              # blackened iron
    h = periodic_noise(n, 0.85, 11)                              # height field of hammer dimples
    h = h + 0.5 * periodic_noise(n, 1.3, 12)
    # fake lighting from the top-left: shade by the slope of the height field (wraps, so the tile stays seamless)
    gx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    gy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    light = (gx + gy) * 3.2
    grain = periodic_noise(n, 0.1, 13)
    lum = 1.0 + 0.55 * np.clip(light, -0.6, 0.6) + 0.12 * h + 0.06 * grain
    img = base[None, None, :] * lum[:, :, None]
    img[:, :, 0] *= 1.0 + 0.05 * np.clip(light, 0, 1)            # a faint warm cast on the lit rims
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    return im.filter(ImageFilter.GaussianBlur(0.5))


def arrow(up: bool, w: int = 10, h: int = 6) -> Image.Image:
    """A small dark triangle (combo box / spin box arrow), supersampled for smooth edges."""
    k = 8
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    pts = [(0, h * k), (w * k, h * k), (w * k / 2, 0)] if up else [(0, 0), (w * k, 0), (w * k / 2, h * k)]
    d.polygon(pts, fill=(58, 42, 22, 255))
    return im.resize((w, h), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    arrow(True).save(os.path.join(OUT, "arrow_up.png"))
    arrow(False).save(os.path.join(OUT, "arrow_down.png"))
    parchment(512).save(os.path.join(OUT, "parchment.png"), optimize=True)
    iron(256).save(os.path.join(OUT, "iron.png"), optimize=True)
    print("textures written to", os.path.normpath(OUT))


if __name__ == "__main__":
    main()
