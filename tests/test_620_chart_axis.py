"""Chart axis labels (1.1.2): money axes in s/c/i, never scientific notation."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from wurmcompanion.core.gui.tools_tab import Chart, fmt_money_axis, fmt_plain_axis


def test_money_axis_format():
    assert fmt_money_axis(850000) == "85s"
    assert fmt_money_axis(845000) == "84s 50c"
    assert fmt_money_axis(1200000) == "1g 20s"
    assert fmt_money_axis(5000) == "50c"
    assert fmt_money_axis(0) == "0i"
    assert fmt_money_axis(-850000) == "-85s"
    for v in (850000, 123456789, 1e7, 999999999):
        assert "e+" not in fmt_money_axis(v)


def test_plain_axis_format():
    assert fmt_plain_axis(3) == "3"
    assert fmt_plain_axis(12.5) == "12.5"
    assert fmt_plain_axis(1234567) == "1234567"
    assert "e+" not in fmt_plain_axis(2.5e6)


def test_chart_money_and_hover():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QPointF
    app = QApplication.instance() or QApplication([])
    c = Chart(title="Bank balance (silver)", money=True)
    c.resize(600, 240)
    c.set_series([("balance", "#81c784", [(1_700_000_000.0, 850000), (1_700_003_600.0, 845021)], "line")])
    img = c.grab()
    assert not img.isNull()
    assert c.fmt_y(850000) == "85s" and c.fmt_y(845021, axis=False) == "84s 50c 21i"
    assert len(c._hover_pts) == 2
    px, py, _, _ = c._hover_pts[1]
    assert c.hover_text(QPointF(px, py)).endswith("84s 50c 21i")
    plain = Chart(title="moments")
    assert plain.fmt_y(1234567) == "1234567"
