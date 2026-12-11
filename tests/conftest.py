import pytest


@pytest.fixture(autouse=True)
def _no_auto_map_download(monkeypatch):
    """The Map tab starts a download on first show when nothing is cached - never in tests (network)."""
    try:
        from wurmcompanion.core.gui.map_tab import MapTab
    except Exception:
        yield
        return
    monkeypatch.setattr(MapTab, "AUTO_DOWNLOAD", False)
    yield


@pytest.fixture(autouse=True)
def _silent(monkeypatch):
    """Tests never make a sound or show a toast."""
    monkeypatch.setenv("WC_MUTE", "1")
    from wurmcompanion.core import alarm
    monkeypatch.setattr(alarm, "_muted", False)
    monkeypatch.setattr(alarm, "_forced", False)
    yield
