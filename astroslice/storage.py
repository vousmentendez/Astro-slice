from __future__ import annotations

import json
from typing import List, Tuple

from .models import WatermarkConfig, WatermarkPreset
from .paths import app_base_dir

CONFIG_FILE = app_base_dir() / "config.json"


def load_app_config() -> Tuple[WatermarkConfig, List[WatermarkPreset], str]:
    if not CONFIG_FILE.exists():
        return WatermarkConfig(), [], "en"

    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        wm = WatermarkConfig.from_dict(raw.get("watermark", {}))
        presets_raw = raw.get("presets", [])
        presets = [
            WatermarkPreset.from_dict(item)
            for item in presets_raw
            if isinstance(item, dict)
        ]
        lang = str(raw.get("language", "en"))
        if lang not in ("en", "zh", "vi"):
            lang = "en"
        return wm, presets, lang
    except Exception:
        return WatermarkConfig(), [], "en"


def save_app_config(
    watermark: WatermarkConfig,
    presets: List[WatermarkPreset],
    language: str = "en",
) -> bool:
    payload = {
        "language": language,
        "watermark": watermark.to_dict(),
        "presets": [p.to_dict() for p in presets],
    }
    try:
        CONFIG_FILE.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return True
    except Exception:
        return False
