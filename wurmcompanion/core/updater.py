"""Update check and (Windows) self-update for Wurm Companion.  Network access: public GitHub release data only.

Nothing here runs by itself except the once-a-day check for a newer release; an update is downloaded and installed only
after the user clicks "Update now" in the dialog.  Every download is verified against the SHA-256 file that belongs to the
same release before it replaces anything.  It never talks to the game.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional, Tuple

from .. import APP_NAME, __version__
from . import net, paths

REPO = "KingTren/WurmCompanion"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
RELEASES_PAGE = "https://github.com/%s/releases" % REPO
CHECK_INTERVAL = 24 * 3600.0          # at most one automatic check a day
API_TIMEOUT = 8.0
DOWNLOAD_TIMEOUT = 30.0
MAX_EXE_BYTES = 400 * 1024 * 1024     # sanity limit for one download
WIN_ASSET = "WurmCompanion.exe"
MAC_ASSET = "WurmCompanion-mac.zip"
LINUX_ASSET = "WurmCompanion-linux-x86_64.tar.gz"
# Where a download may come from: the first URL must be this repository's release asset on github.com; GitHub then
# redirects to its own release-asset hosts, which are the only other hosts a redirect may lead to (https only).
DOWNLOAD_HOST = "github.com"
REDIRECT_HOSTS = ("objects.githubusercontent.com", "release-assets.githubusercontent.com",
                  "github-releases.githubusercontent.com")
NOTES_EXCERPT_CHARS = 600


class UpdateError(Exception):
    """An update step failed; the message is shown to the user."""


# ------------------------------------------------------------------ versions
_VER_RE = re.compile(r"^\s*[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?\s*(?:[-+._ ]?([0-9A-Za-z.\-+]*))?\s*$")


def parse_version(text: str) -> Optional[Tuple[int, int, int, int, int]]:
    """'v2.1.0' / '2.1' / '2.2.0-beta1' -> a sortable tuple (a release sorts after its own pre-releases); None if unreadable."""
    m = _VER_RE.match(text or "")
    if not m:
        return None
    nums = [int(x) if x else 0 for x in m.groups()[:4]]
    final = 0 if m.group(5) else 1                    # any suffix (beta, rc, ...) is a pre-release of that number
    return (nums[0], nums[1], nums[2], nums[3], final)


def is_newer(tag: str, current: str = __version__) -> bool:
    a, b = parse_version(tag), parse_version(current)
    return a is not None and b is not None and a > b


# ------------------------------------------------------------------ release data
@dataclass
class ReleaseInfo:
    tag: str
    version: str
    name: str = ""
    notes: str = ""
    page: str = ""
    assets: Dict[str, str] = field(default_factory=dict)     # asset name -> browser_download_url

    def excerpt(self, limit: int = NOTES_EXCERPT_CHARS) -> str:
        return notes_excerpt(self.notes, limit)


def notes_excerpt(body: str, limit: int = NOTES_EXCERPT_CHARS) -> str:
    """Short plain-text excerpt of release notes: markdown marks dropped, cut before the 'Verify your download' part."""
    text = (body or "").replace("\r", "")
    cut = re.search(r"^#+\s*Verify your download", text, re.M | re.I)
    if cut:
        text = text[:cut.start()]
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^#+\s*", "", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
    return text


def _safe_page(url: str, tag: str) -> str:
    """The release page link: only a page of this repository is ever offered; otherwise the tag's own page."""
    if isinstance(url, str) and url.startswith("https://github.com/%s/" % REPO):
        return url
    return "https://github.com/%s/releases/tag/%s" % (REPO, urllib.parse.quote(tag or ""))


def parse_release(data: bytes) -> ReleaseInfo:
    """Read the GitHub 'latest release' JSON.  Raises UpdateError when it is not a usable release."""
    try:
        d = json.loads(data.decode("utf-8", "replace"))
    except ValueError as e:
        raise UpdateError("unreadable release data") from e
    if not isinstance(d, dict) or not isinstance(d.get("tag_name"), str) or parse_version(d["tag_name"]) is None:
        raise UpdateError("no usable release")
    if d.get("draft") or d.get("prerelease"):
        raise UpdateError("latest release is not a final release")
    tag = d["tag_name"]
    assets = {}
    for a in d.get("assets") or []:
        if isinstance(a, dict) and isinstance(a.get("name"), str) and isinstance(a.get("browser_download_url"), str):
            assets[a["name"]] = a["browser_download_url"]
    return ReleaseInfo(tag=tag, version=tag.lstrip("vV"), name=str(d.get("name") or ""), notes=str(d.get("body") or ""),
                       page=_safe_page(str(d.get("html_url") or ""), tag), assets=assets)


def _headers() -> Dict[str, str]:
    return {"User-Agent": paths.user_agent("(update check)"), "Accept": "application/vnd.github+json"}


def http_get(url: str, timeout: float = API_TIMEOUT, headers: Optional[Dict[str, str]] = None, max_bytes: int = 2_000_000) -> bytes:
    req = urllib.request.Request(url, headers=headers or _headers())
    with net.urlopen(req, timeout=timeout) as r:
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise UpdateError("response too large")
    return data


def fetch_latest(get: Optional[Callable[..., bytes]] = None) -> ReleaseInfo:
    """GET the latest release.  Raises on any network / format problem (callers decide whether to stay silent)."""
    return parse_release((get or http_get)(API_LATEST))


# ------------------------------------------------------------------ when to check / offer
def should_check(settings, now: Optional[float] = None) -> bool:
    """Automatic check: switched on, and the last attempt was more than a day ago (a clock set back also allows it)."""
    if not getattr(settings, "update_check_on_launch", True):
        return False
    now = time.time() if now is None else now
    last = float(getattr(settings, "update_last_check", 0.0) or 0.0)
    return last <= 0 or now - last >= CHECK_INTERVAL or last > now


def should_offer(info: ReleaseInfo, settings, manual: bool = False, current: str = __version__) -> bool:
    """A newer release is offered unless the user skipped exactly that version (a manual check always offers it)."""
    if not is_newer(info.tag, current):
        return False
    if not manual and (getattr(settings, "update_skipped_version", "") or "") == info.tag:
        return False
    return True


# ------------------------------------------------------------------ what can be installed here
def can_self_update() -> bool:
    """Only a frozen Windows exe replaces itself; macOS and a source checkout just point to the release page."""
    return bool(getattr(sys, "frozen", False)) and sys.platform.startswith("win")


def asset_name() -> str:
    if sys.platform == "darwin":
        return MAC_ASSET
    return LINUX_ASSET if sys.platform.startswith("linux") else WIN_ASSET


def current_exe() -> str:
    return os.path.abspath(sys.executable)


def folder_writable(folder: str) -> bool:
    """Can a new file be created (and removed) in this folder?"""
    probe = os.path.join(folder, ".wc_write_test_%d" % os.getpid())
    try:
        with open(probe, "wb") as f:
            f.write(b"x")
        os.remove(probe)
        return True
    except OSError:
        try:
            os.remove(probe)
        except OSError:
            pass
        return False


# ------------------------------------------------------------------ download + verify
def allowed_asset_url(url: str, tag: str) -> bool:
    """The first download URL must be this repository's release asset for this tag on github.com (https)."""
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    prefix = "/%s/releases/download/%s/" % (REPO, tag)
    return (u.scheme == "https" and u.hostname == DOWNLOAD_HOST and u.port in (None, 443) and not u.username
            and u.path.startswith(prefix) and len(u.path) > len(prefix) and ".." not in u.path)


def allowed_redirect_url(url: str) -> bool:
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return (u.scheme == "https" and not u.username and u.port in (None, 443)
            and (u.hostname == DOWNLOAD_HOST or u.hostname in REDIRECT_HOSTS))


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_redirect_url(newurl):
            raise UpdateError("download redirected to a host that is not allowed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_download(url: str, timeout: float = DOWNLOAD_TIMEOUT):
    """Open one release-asset download (redirects are checked host by host).  Returns the response object."""
    opener = net.build_opener(_CheckedRedirects)
    req = urllib.request.Request(url, headers={"User-Agent": paths.user_agent("(update download)"), "Accept": "application/octet-stream"})
    return opener.open(req, timeout=timeout)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sha256(text: str, name: str = WIN_ASSET) -> str:
    """The hash from a '<hex>  <file>' checksum file (the line for 'name' if several); '' when there is none."""
    first = ""
    for line in (text or "").splitlines():
        m = re.match(r"^\s*([0-9A-Fa-f]{64})\b\s*\*?(.*)$", line)
        if not m:
            continue
        if not first:
            first = m.group(1).lower()
        if m.group(2).strip().lstrip("*./\\") == name:
            return m.group(1).lower()
    return first


def download_and_verify(info: ReleaseInfo, dest: str, progress: Optional[Callable[[int, int], None]] = None,
                        cancelled: Optional[Callable[[], bool]] = None,
                        open_url: Optional[Callable[[str], object]] = None, get: Optional[Callable[..., bytes]] = None,
                        name: str = WIN_ASSET) -> str:
    """Download the release's exe to 'dest', then check it against the release's .sha256 asset.  On any failure the
    partial file is deleted and UpdateError is raised; on success 'dest' is the verified file."""
    url, sum_url = info.assets.get(name, ""), info.assets.get(name + ".sha256", "")
    if not url or not sum_url:
        raise UpdateError("this release has no %s or no checksum file" % name)
    if not allowed_asset_url(url, info.tag) or not allowed_asset_url(sum_url, info.tag):
        raise UpdateError("the release's download address is not on this repository's release page")
    try:
        expected = parse_sha256((get or http_get)(sum_url, DOWNLOAD_TIMEOUT, {"User-Agent": paths.user_agent("(update checksum)")}).decode("utf-8", "replace"), name)
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError("could not read the checksum file (%s)" % (net.cert_error_text(e) if net.is_cert_error(e) else e))
    if not expected:
        raise UpdateError("the checksum file has no SHA-256")
    tmp = dest
    try:
        r = (open_url or open_download)(url)
        total = int(getattr(r, "headers", {}).get("Content-Length") or 0) if hasattr(r, "headers") else 0
        if total > MAX_EXE_BYTES:
            raise UpdateError("the download is too large")
        got = 0
        with open(tmp, "wb") as f:
            while True:
                if cancelled and cancelled():
                    raise UpdateError("cancelled")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_EXE_BYTES:
                    raise UpdateError("the download is too large")
                f.write(chunk)
                if progress:
                    progress(got, total)
        try:
            r.close()
        except Exception:
            pass
        if total and got != total:
            raise UpdateError("the download was incomplete")
        if sha256_file(tmp) != expected:
            raise UpdateError("the downloaded file does not match the release checksum, so it was not installed")
        return tmp
    except UpdateError:
        _remove(tmp)
        raise
    except Exception as e:
        _remove(tmp)
        raise UpdateError("download failed (%s)" % (net.cert_error_text(e) if net.is_cert_error(e) else e))


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


# ------------------------------------------------------------------ the swap (Windows: a running exe can be renamed)
def old_path(exe: str) -> str:
    return exe + ".old"


def swap_exe(current: str, new_file: str) -> str:
    """Rename the running exe to '<exe>.old', then move the verified new exe into its place.  If the second step fails the
    old exe is put back.  Returns the '.old' path.  Raises UpdateError on failure (nothing is left half-done)."""
    old = old_path(current)
    if not os.path.isfile(new_file):
        raise UpdateError("the new file is missing")
    try:
        if os.path.exists(old):
            os.remove(old)
    except OSError as e:
        raise UpdateError("could not remove the previous .old file (%s)" % e)
    try:
        os.replace(current, old)
    except OSError as e:
        raise UpdateError("could not rename the running program (%s)" % e)
    try:
        os.replace(new_file, current)
    except OSError as e:
        try:
            os.replace(old, current)
        except OSError:
            pass
        raise UpdateError("could not put the new program in place (%s)" % e)
    return old


def cleanup_old(exe: str) -> bool:
    """Delete '<exe>.old' left by an earlier update.  True when nothing is left (the file may still be locked just after a swap)."""
    old = old_path(exe)
    if not os.path.exists(old):
        return True
    try:
        os.remove(old)
        return True
    except OSError:
        return False


AFTER_UPDATE_ENV = "WURM_COMPANION_AFTER_UPDATE"


def relaunch(exe: str, args: Tuple[str, ...] = ()) -> None:
    """Start the (new) exe as a separate process.  PyInstaller's one-file reset variable makes it unpack its own copy.
    The "just updated" hint travels in the environment, not as a command-line flag, so an older or newer build that has
    never heard of it still starts normally."""
    import subprocess
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env[AFTER_UPDATE_ENV] = "1"
    flags = 0x00000008 | 0x00000200 if sys.platform.startswith("win") else 0      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe] + list(args), env=env, close_fds=True, creationflags=flags, cwd=os.path.dirname(exe))
