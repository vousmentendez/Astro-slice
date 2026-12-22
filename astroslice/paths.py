from __future__ import annotations

import sys
from pathlib import Path


def app_base_dir() -> Path:
    """
    Returns the writable application directory (next to AstroSlice.exe when frozen
    by PyInstaller, or the project root when running from source).
    Used for storing user config.json persistently.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(relative_path: str) -> Path:
    """
    Returns the absolute path to a bundled read-only asset (works in both source mode
    and PyInstaller --onedir / --onefile bundles).
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent / relative_path
