"""2.3.1: every network call goes through core/net.py, whose SSL context trusts certifi's certificates
(a frozen Python on macOS has no usable CA store of its own) and keeps certificate checks on."""
import io
import os
import re
import ssl
import urllib.error
import urllib.request

import certifi

from wurmcompanion.core import net

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "wurmcompanion")


def _sources():
    for d, _dirs, files in os.walk(ROOT):
        if "__pycache__" in d:
            continue
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(d, f)


def test_no_bare_urlopen_outside_the_helper():
    bare = []
    users = set()
    for p in _sources():
        if os.path.basename(p) == "net.py":
            continue
        s = open(p, encoding="utf-8").read()
        for m in re.finditer(r"(?<![\w.])(urllib\.request\.)?(urlopen|build_opener)\s*\(", s):
            if not m.group(0).startswith("net."):
                bare.append((os.path.relpath(p, ROOT), m.group(0)))
        if "net.urlopen(" in s or "net.build_opener(" in s:
            users.add(os.path.relpath(p, ROOT).replace(os.sep, "/"))
    assert bare == []
    assert {"core/worldmap/store.py", "core/worldmap/cavemap.py", "core/areafeed.py", "core/gui/map_tab.py",
            "core/info/service.py", "core/updater.py"} <= users


def test_context_loads_certifi_and_keeps_verification_on():
    assert net.certifi_cafile() == certifi.where()
    ctx = net.ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    bundled = ssl.create_default_context(cafile=certifi.where())
    have = {c for c in (bytes(x) for x in ctx.get_ca_certs(binary_form=True))}
    want = {bytes(x) for x in bundled.get_ca_certs(binary_form=True)}
    assert want and want <= have


def test_urlopen_passes_the_shared_context(monkeypatch):
    seen = {}

    def fake(req, timeout=None, context=None):
        seen.update(timeout=timeout, context=context)
        return io.BytesIO(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    assert net.urlopen(urllib.request.Request("https://example.invalid/"), timeout=7).read() == b"ok"
    assert seen["timeout"] == 7
    assert isinstance(seen["context"], ssl.SSLContext)
    assert seen["context"].verify_mode == ssl.CERT_REQUIRED


def test_without_certifi_falls_back_to_default_context(monkeypatch):
    monkeypatch.setattr(net, "certifi_cafile", lambda: "")
    ctx = net.ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_opener_uses_the_shared_context():
    op = net.build_opener()
    hs = [h for h in op.handlers if isinstance(h, urllib.request.HTTPSHandler)]
    assert hs and all(h._context.verify_mode == ssl.CERT_REQUIRED for h in hs)


def test_certificate_errors_are_named_clearly():
    from wurmcompanion.core.worldmap.store import _why
    from wurmcompanion.core.gui.map_tab import explain_error
    from wurmcompanion.core.info import service
    err = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    wrapped = urllib.error.URLError(err)
    for fn in (_why, explain_error, service._why):
        assert "secure connection failed (certificate)" in fn(wrapped)
    assert not net.is_cert_error(urllib.error.URLError(OSError("no route")))


def test_specs_bundle_certifi():
    base = os.path.dirname(ROOT)
    for name in ("wurmcompanion.spec", "wurmcompanion-mac.spec"):
        s = open(os.path.join(base, name), encoding="utf-8").read()
        assert 'collect_data_files("certifi")' in s
    assert "certifi==" in open(os.path.join(base, "requirements-lock.txt")).read()
    assert "certifi==" in open(os.path.join(base, "requirements-lock-macos.txt")).read()
