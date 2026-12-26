from __future__ import annotations

import sys
from pathlib import Path


def app_base_dir() -> Path:
    """
    Returns the writable application directory for user config.json & session.json:
    - Windows frozen (.exe): next to AstroSlice.exe
    - macOS frozen (.app): ~/Library/Application Support/AstroSlice
    - Source mode: project root directory
    """
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            d = Path.home() / "Library" / "Application Support" / "AstroSlice"
            d.mkdir(parents=True, exist_ok=True)
            return d
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(relative_path: str) -> Path:
    """
    Returns the absolute path to a bundled read-only asset (works in both source mode
    and PyInstaller --onedir / --onefile / macOS .app bundles).
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent / relative_path
