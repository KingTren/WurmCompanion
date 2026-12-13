"""Shared HTTPS access for every network call in Wurm Companion.

A frozen Python on macOS has no usable set of trusted certificate authorities of its own, so the default SSL context
can fail with CERTIFICATE_VERIFY_FAILED.  ssl_context() therefore trusts the certificates bundled with certifi as
well as the system's own (on Windows the Windows certificate store, so setups with a corporate or antivirus
certificate keep working as before).  Certificate checks are never turned off.
"""
from __future__ import annotations

import os
import ssl
import sys
import urllib.request
from typing import Optional

CERT_ERROR = "secure connection failed (certificate)"


def certifi_cafile() -> str:
    """Path of certifi's CA bundle, or '' when certifi (or its file) is not available."""
    try:
        import certifi
        p = certifi.where()
        return p if p and os.path.isfile(p) else ""
    except Exception:
        return ""


def ssl_context() -> ssl.SSLContext:
    """Default context (system certificates) plus certifi's certificates.  Verification stays on."""
    ctx = ssl.create_default_context()
    ca = certifi_cafile()
    if ca:
        try:
            ctx.load_verify_locations(cafile=ca)
        except (OSError, ssl.SSLError):
            pass
    if sys.platform.startswith("win"):
        try:
            ctx.load_default_certs(ssl.Purpose.SERVER_AUTH)
        except Exception:
            pass
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def urlopen(req, timeout: Optional[float] = None):
    """urllib.request.urlopen with the shared SSL context."""
    if timeout is None:
        return urllib.request.urlopen(req, context=ssl_context())
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())


def build_opener(*handlers):
    """urllib.request.build_opener with the shared SSL context for https."""
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl_context()), *handlers)


def is_cert_error(e: BaseException) -> bool:
    reason = getattr(e, "reason", None)
    for x in (e, reason):
        if isinstance(x, ssl.SSLError):
            return True
        if isinstance(x, BaseException) and "CERTIFICATE_VERIFY_FAILED" in str(x):
            return True
    return False


def cert_error_text(e: BaseException) -> str:
    r = getattr(e, "reason", None)
    detail = str(r if r is not None else e)
    return "%s: %s" % (CERT_ERROR, detail) if detail else CERT_ERROR
