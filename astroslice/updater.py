from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.request
from typing import Optional, Tuple

from PySide6.QtCore import QThread, Signal

from . import GITHUB_REPO, __version__


def _parse_version(v: str) -> Tuple[int, ...]:
    cleaned = v.strip().lstrip("vV")
    parts = []
    for token in cleaned.split("."):
        digits = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer_version(latest: str, current: str) -> bool:
    return _parse_version(latest) > _parse_version(current)


def _build_ssl_context() -> ssl.SSLContext:
    """
    Returns a verified SSLContext that works reliably inside PyInstaller bundles
    on both macOS (.app) and Windows (.exe).
    """
    try:
        import certifi  # type: ignore[import-untyped]

        ca_file = certifi.where()
        if ca_file and os.path.isfile(ca_file):
            return ssl.create_default_context(cafile=ca_file)
    except Exception:
        pass

    # macOS system CA bundle fallback
    for sys_ca in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if os.path.isfile(sys_ca):
            try:
                return ssl.create_default_context(cafile=sys_ca)
            except Exception:
                pass

    return ssl.create_default_context()


def _pick_release_url(data: dict) -> str:
    """Prefer the Release page URL (clean & safe with macOS Gatekeeper / Windows SmartScreen)."""
    html_url = str(data.get("html_url", "")).strip()
    if html_url:
        return html_url
    assets = data.get("assets", [])
    if isinstance(assets, list):
        want = "macos" if sys.platform == "darwin" else "windows"
        for a in assets:
            name = str(a.get("name", "")).lower()
            dl = str(a.get("browser_download_url", "")).strip()
            if want in name and dl:
                return dl
    return html_url


class UpdateCheckerThread(QThread):
    """Checks GitHub Releases API asynchronously without blocking startup."""

    # Emits (latest_version_str, release_url, release_notes)
    update_available = Signal(str, str, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

    def run(self) -> None:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"AstroSlice/{__version__}",
            },
        )
        ctx: Optional[ssl.SSLContext] = None
        try:
            ctx = _build_ssl_context()
            with urllib.request.urlopen(req, timeout=8.0, context=ctx) as resp:
                if resp.status != 200:
                    return
                data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name", "")).strip()
            target_url = _pick_release_url(data)
            body = str(data.get("body", "") or "").strip()
            if tag and target_url and is_newer_version(tag, __version__):
                self.update_available.emit(tag.lstrip("vV"), target_url, body)
        except Exception:
            # Silent fail when offline or when no releases have been published yet
            return
