from __future__ import annotations

import json
import urllib.request
from typing import Tuple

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
        try:
            with urllib.request.urlopen(req, timeout=4.5) as resp:
                if resp.status != 200:
                    return
                data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name", "")).strip()
            html_url = str(data.get("html_url", "")).strip()
            body = str(data.get("body", "") or "").strip()
            if tag and html_url and is_newer_version(tag, __version__):
                self.update_available.emit(tag.lstrip("vV"), html_url, body)
        except Exception:
            # Silent fail when offline or when no releases have been published yet
            return
