"""The app icon: multi-size .ico with a transparent background, and a 256 px PNG."""
import os
import struct

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "wurmcompanion", "assets")


def ico_sizes(path):
    with open(path, "rb") as f:
        data = f.read()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert reserved == 0 and kind == 1
    out = []
    for i in range(count):
        w, h = struct.unpack_from("<BB", data, 6 + 16 * i)
        out.append((w or 256, h or 256))
    return sorted(out)


def test_ico_has_all_sizes():
    assert ico_sizes(os.path.join(ASSETS, "icon.ico")) == [(s, s) for s in (16, 24, 32, 48, 64, 128, 256)]
    assert os.path.exists(os.path.join(ASSETS, "icon_source.jpg"))


def test_icon_background_is_transparent_and_shield_is_solid():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage
    png = QImage(os.path.join(ASSETS, "icon.png")).convertToFormat(QImage.Format_ARGB32)
    assert (png.width(), png.height()) == (256, 256)
    assert png.pixelColor(0, 0).alpha() == 0 and png.pixelColor(255, 255).alpha() == 0
    assert png.pixelColor(128, 128).alpha() == 255
    from PySide6.QtGui import QIcon
    icon = QIcon(os.path.join(ASSETS, "icon.ico"))
    assert not icon.isNull()
    for s in (16, 32):
        f = icon.pixmap(s, s).toImage().convertToFormat(QImage.Format_ARGB32)
        assert f.pixelColor(0, 0).alpha() == 0
        assert f.pixelColor(f.width() // 2, f.height() // 2).alpha() > 200
