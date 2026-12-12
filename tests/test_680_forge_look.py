"""The Forge look: iron frame, parchment pages, readable colours, bundled textures, settings migration."""
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core.gui import forge, theme                         # noqa: E402
from wurmcompanion.settings import CompanionSettings                    # noqa: E402


def _lum(h: str) -> float:
    c = [int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_forge_is_the_default_look():
    assert theme.THEMES[0] == "forge"
    assert CompanionSettings().ui_theme == "forge"
    assert "forge" in theme.stylesheet("forge") or "qlineargradient" in theme.stylesheet("forge")
    assert theme.stylesheet("no-such-look") == theme.stylesheet("forge")


def test_text_is_readable_on_parchment_and_iron():
    p = forge.PALETTE
    assert _ratio(p["TEXT"], p["PANEL"]) >= 7.0                # ink on parchment
    assert _ratio(p["TEXT"], p["PANEL2"]) >= 6.0
    assert _ratio(p["MUTED"], p["PANEL"]) >= 4.5               # secondary ink
    assert _ratio(p["ACCENT"], p["PANEL"]) >= 4.5              # ember accent used as text on parchment
    for k in ("GOOD", "WARN", "BAD", "INFO"):
        assert _ratio(p[k], p["PANEL"]) >= 4.5, k
    assert _ratio(p["LIGHT"], p["BG"]) >= 9.0                  # light text on iron
    assert _ratio(p["LIGHT_DIM"], p["BG"]) >= 6.0


def test_textures_are_bundled_and_tile_seamlessly():
    import numpy as np
    from PySide6.QtGui import QImage
    for name, size in (("parchment.png", 512), ("iron.png", 256)):
        path = os.path.join(forge.tex_dir(), name)
        assert os.path.exists(path), name
        img = QImage(path).convertToFormat(QImage.Format_Grayscale8)
        assert (img.width(), img.height()) == (size, size)
        a = np.frombuffer(img.constBits(), dtype=np.uint8).reshape(size, img.bytesPerLine())[:, :size].astype(float)
        inner = np.abs(a[:, 1:] - a[:, :-1]).mean()
        wrap = np.abs(a[:, 0] - a[:, -1]).mean()
        assert wrap < inner * 2.0 + 2.0, name                  # the left and right edges join like any two neighbouring columns
        wrap_v = np.abs(a[0, :] - a[-1, :]).mean()
        assert wrap_v < np.abs(a[1:, :] - a[:-1, :]).mean() * 2.0 + 2.0, name
    for name in ("arrow_up.png", "arrow_down.png"):
        assert os.path.exists(os.path.join(forge.tex_dir(), name))
    assert "parchment.png" in theme.stylesheet("forge") and "iron.png" in theme.stylesheet("forge")


def test_old_settings_move_to_forge_once(tmp_path):
    import json
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"ui_theme": "modern", "look_version": 2}))
    s = CompanionSettings.load(str(f))
    assert s.ui_theme == "forge" and s.look_version == 3
    f.write_text(json.dumps({"ui_theme": "classic", "look_version": 2}))
    assert CompanionSettings.load(str(f)).ui_theme == "classic"            # a deliberate choice stays
    f.write_text(json.dumps({"ui_theme": "modern", "look_version": 3}))
    assert CompanionSettings.load(str(f)).ui_theme == "modern"             # chosen after the move: kept


def test_window_has_title_banner_and_tab_glyphs():
    from PySide6.QtWidgets import QApplication
    from wurmcompanion.controller import CompanionController
    from wurmcompanion.window import CompanionWindow
    app = QApplication.instance() or QApplication([])
    theme.apply(app, "forge")
    ctl = CompanionController(CompanionSettings(), save=False)
    w = CompanionWindow(ctl)
    try:
        w.show()
        assert forge.ForgeBanner.TITLE == "WurmCompanion" and forge.ForgeBanner.BYLINE == "by KingTren"
        assert w.banner.isVisibleTo(w) and not w.app_name_lbl.isVisibleTo(w)
        assert w.banner.width() > 200 and w.banner.height() >= 50
        assert all(not w.tabs.tabIcon(i).isNull() for i in range(w.tabs.count()))
        t = w.show_tools("skills")
        assert all(not t.tabIcon(i).isNull() for i in range(t.count()))
        j = w.show_journal("affinities")
        assert [j.tabText(i) for i in range(j.count())].count("Affinities") == 1
        assert not j.tabIcon(j.PAGES.index("affinities")).isNull()
        assert w.grab().width() > 800                                       # paints without errors
        # switching away and back re-applies the look
        theme.apply(app, "classic")
        w._tick()
        assert not w.banner.isVisibleTo(w) and w.app_name_lbl.isVisibleTo(w)
        theme.apply(app, "forge")
        w._tick()
        assert w.banner.isVisibleTo(w)
    finally:
        ctl.shutdown()
        w.close()
