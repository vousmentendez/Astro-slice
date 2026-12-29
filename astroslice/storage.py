from __future__ import annotations

import base64
import json
import os
from typing import List, Tuple

from .models import LoadedImage, MosaicItem, MosaicSettings, WatermarkConfig, WatermarkPreset
from .paths import app_base_dir

CONFIG_FILE = app_base_dir() / "config.json"
SESSION_FILE = app_base_dir() / "session.json"


def save_mosaic_session(settings: MosaicSettings, items: List[MosaicItem]) -> bool:
    """Auto-saves the Nebula Mosaic items (including all Lasso masks!) so user never re-lassos."""
    payload = {
        "settings": {
            "aspect_preset": settings.aspect_preset,
            "orientation": settings.orientation,
            "custom_width": settings.custom_width,
            "custom_height": settings.custom_height,
            "background_color": settings.background_color,
            "bg_mode": settings.bg_mode,
            "bg_blur": settings.bg_blur,
            "bg_dim": settings.bg_dim,
            "carousel_splits": settings.carousel_splits,
            "layout_style": settings.layout_style,
            "hero_item_id": settings.hero_item_id,
            "target_utilization": settings.target_utilization,
            "spacing": settings.spacing,
            "preview_expand": settings.preview_expand,
            "show_labels": settings.show_labels,
            "label_font_family": settings.label_font_family,
            "label_font_size": settings.label_font_size,
            "label_color": settings.label_color,
            "label_opacity": settings.label_opacity,
        },
        "items": [
            {
                "item_id": it.item_id,
                "file_path": it.image.file_path,
                "name": it.image.name,
                "natural_width": it.image.natural_width,
                "natural_height": it.image.natural_height,
                "mask_type": it.mask_type,
                "lasso_points": it.lasso_points,
                "ellipse_rect": list(it.ellipse_rect),
                "feather": it.feather,
                "black_cut": it.black_cut,
                "blend_mode": it.blend_mode,
                "pos_x": it.pos_x,
                "pos_y": it.pos_y,
                "scale": it.scale,
                "rotation": it.rotation,
                "label": it.label,
                "show_label": it.show_label,
                "expanded_mask_box": list(it.expanded_mask_box) if it.expanded_mask_box else None,
                "expanded_mask_b64": base64.b64encode(it.expanded_mask_png).decode("ascii")
                if it.expanded_mask_png
                else None,
                "pre_expand_pose": list(it.pre_expand_pose) if it.pre_expand_pose else None,
            }
            for it in items
        ],
    }
    try:
        SESSION_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception:
        return False


def load_mosaic_session() -> Tuple[MosaicSettings, List[MosaicItem]]:
    if not SESSION_FILE.exists():
        return MosaicSettings(), []
    try:
        raw = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
        s_raw = raw.get("settings", {})
        valid_s = {f.name for f in MosaicSettings.__dataclass_fields__.values()}
        settings = MosaicSettings(**{k: v for k, v in s_raw.items() if k in valid_s})

        items: List[MosaicItem] = []
        for entry in raw.get("items", []):
            fp = str(entry.get("file_path", ""))
            if not fp or not os.path.isfile(fp):
                continue
            meta = LoadedImage(
                file_path=fp,
                name=str(entry.get("name", os.path.basename(fp))),
                natural_width=int(entry.get("natural_width", 100)),
                natural_height=int(entry.get("natural_height", 100)),
            )
            er = entry.get("ellipse_rect", [0.04, 0.04, 0.92, 0.92])
            eb = entry.get("expanded_mask_box")
            eb64 = entry.get("expanded_mask_b64")
            pep = entry.get("pre_expand_pose")
            items.append(
                MosaicItem(
                    item_id=str(entry.get("item_id", f"m-{len(items)}")),
                    image=meta,
                    mask_type=str(entry.get("mask_type", "ellipse")),
                    lasso_points=[tuple(p) for p in entry.get("lasso_points", [])],
                    ellipse_rect=(float(er[0]), float(er[1]), float(er[2]), float(er[3])),
                    feather=float(entry.get("feather", 22.0)),
                    black_cut=int(entry.get("black_cut", 10)),
                    blend_mode=str(entry.get("blend_mode", "screen")),
                    pos_x=float(entry.get("pos_x", 0.5)),
                    pos_y=float(entry.get("pos_y", 0.5)),
                    scale=float(entry.get("scale", 0.34)),
                    rotation=float(entry.get("rotation", 0.0)),
                    label=str(entry.get("label", "")),
                    show_label=bool(entry.get("show_label", True)),
                    expanded_mask_box=(float(eb[0]), float(eb[1]), float(eb[2]), float(eb[3]))
                    if eb
                    else None,
                    expanded_mask_png=base64.b64decode(eb64) if eb64 else None,
                    pre_expand_pose=(float(pep[0]), float(pep[1]), float(pep[2])) if pep else None,
                )
            )
        return settings, items
    except Exception:
        return MosaicSettings(), []


def load_app_config() -> Tuple[WatermarkConfig, List[WatermarkPreset], str, str]:
    if not CONFIG_FILE.exists():
        return WatermarkConfig(), [], "en", "dark"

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
        theme = str(raw.get("theme", "dark"))
        if theme not in ("dark", "gray", "light"):
            theme = "dark"
        return wm, presets, lang, theme
    except Exception:
        return WatermarkConfig(), [], "en", "dark"


def save_app_config(
    watermark: WatermarkConfig,
    presets: List[WatermarkPreset],
    language: str = "en",
    theme: str = "dark",
) -> bool:
    payload = {
        "language": language,
        "theme": theme,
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
