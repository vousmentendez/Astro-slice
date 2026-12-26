from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class CanvasPreset:
    preset_id: str
    category: str  # 'ratio' | 'social'
    label: str
    width: int
    height: int
    allow_flip: bool = True
    # Optional safe area (x_frac, y_frac, w_frac, h_frac) e.g. YouTube Channel Banner
    safe_area: Optional[Tuple[float, float, float, float]] = None


STANDARD_PRESETS: List[CanvasPreset] = [
    CanvasPreset("16:9", "ratio", "16:9", 1920, 1080),
    CanvasPreset("21:9", "ratio", "21:9", 2100, 900),
    CanvasPreset("3:1", "ratio", "3:1", 2400, 800),
    CanvasPreset("3:2", "ratio", "3:2", 1800, 1200),
    CanvasPreset("4:3", "ratio", "4:3", 1600, 1200),
    CanvasPreset("4:5", "ratio", "4:5", 1200, 1500),
    CanvasPreset("1:1", "ratio", "1:1", 1440, 1440, allow_flip=False),
    CanvasPreset("custom", "ratio", "Custom", 1920, 1080),
]

SOCIAL_PRESETS: List[CanvasPreset] = [
    CanvasPreset("fb_cover", "social", "FB Cover", 2460, 936, allow_flip=False),
    CanvasPreset("fb_post", "social", "FB Post", 1200, 630),
    CanvasPreset("ig_feed", "social", "IG Feed (4:5)", 1080, 1350),
    CanvasPreset("ig_story", "social", "IG Story / Reels", 1080, 1920),
    CanvasPreset("tiktok", "social", "TikTok (9:16)", 1080, 1920),
    CanvasPreset("yt_thumb", "social", "YT Thumbnail", 1920, 1080, allow_flip=False),
    CanvasPreset(
        "yt_banner",
        "social",
        "YT Banner",
        2560,
        1440,
        allow_flip=False,
        # YouTube desktop/mobile safe area: 1546x423 centered in 2560x1440
        safe_area=(
            (2560 - 1546) / 2.0 / 2560.0,
            (1440 - 423) / 2.0 / 1440.0,
            1546.0 / 2560.0,
            423.0 / 1440.0,
        ),
    ),
    CanvasPreset("phone_wall", "social", "Phone (9:19.5)", 1290, 2796),
    CanvasPreset("poster_2x3", "social", "Poster (2:3)", 1600, 2400),
]

ALL_PRESETS: Dict[str, CanvasPreset] = {
    p.preset_id: p for p in (*STANDARD_PRESETS, *SOCIAL_PRESETS)
}


def resolve_canvas_dimensions(
    preset_id: str,
    orientation: str,
    custom_width: int,
    custom_height: int,
    max_preview: int = 2000,
) -> Tuple[int, int]:
    """
    Returns (logical_preview_w, logical_preview_h) respecting preset + orientation.
    """
    raw_w, raw_h = resolve_raw_dimensions(
        preset_id, orientation, custom_width, custom_height
    )
    scale = min(1.0, max_preview / max(raw_w, raw_h))
    return max(100, round(raw_w * scale)), max(100, round(raw_h * scale))


def resolve_raw_dimensions(
    preset_id: str,
    orientation: str,
    custom_width: int,
    custom_height: int,
) -> Tuple[int, int]:
    if preset_id == "custom":
        w = max(100, min(16000, int(custom_width or 1920)))
        h = max(100, min(16000, int(custom_height or 1080)))
        if orientation == "portrait" and w > h:
            return h, w
        if orientation == "landscape" and h > w:
            return h, w
        return w, h

    preset = ALL_PRESETS.get(preset_id, ALL_PRESETS["16:9"])
    w, h = preset.width, preset.height
    if preset.allow_flip:
        if orientation == "portrait" and w > h:
            return h, w
        if orientation == "landscape" and h > w:
            return h, w
    return w, h


def get_safe_area_for_preset(preset_id: str) -> Optional[Tuple[float, float, float, float]]:
    p = ALL_PRESETS.get(preset_id)
    return p.safe_area if p else None
