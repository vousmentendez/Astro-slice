from __future__ import annotations

import os
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageFilter
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from .image_utils import load_original_pil, pil_to_qimage, qimage_to_pil

# In-memory LRU cache for blurred backdrops -> 0ms redraw when moving/typing/zooming!
_BACKDROP_CACHE: "OrderedDict[Tuple, QImage]" = OrderedDict()
_BACKDROP_CACHE_MAX = 16


def build_blurred_backdrop_qimage(
    width: int,
    height: int,
    image_paths: List[str],
    blur_strength: int = 35,
    dim_pct: int = 45,
    fallback_color: str = "#0a0a0c",
    pixmaps_cache: Optional[Dict[str, QPixmap]] = None,
) -> QImage:
    """
    Creates a smooth ambient blurred-photo backdrop from the layout's loaded images.
    Works at a compact working resolution (~420px) and caches results in RAM so live
    interactions (typing, dragging, sliding) incur 0ms overhead.
    """
    valid_paths = [p for p in image_paths if p and os.path.isfile(p)]
    if not valid_paths:
        img = QImage(max(1, width), max(1, height), QImage.Format.Format_RGBA8888)
        img.fill(QColor(fallback_color or "#0a0a0c"))
        return img

    # Working resolution proportional to canvas aspect
    aspect = width / max(1.0, float(height))
    if aspect >= 1.0:
        ww = 420
        wh = max(64, round(420 / aspect))
    else:
        wh = 420
        ww = max(64, round(420 * aspect))

    # Composite up to 4 representative photos softly across the backdrop so neighboring colors match!
    sample_paths = valid_paths[:4]
    cache_key = (ww, wh, tuple(sample_paths), int(blur_strength), int(dim_pct))
    cached = _BACKDROP_CACHE.get(cache_key)
    if cached is not None:
        _BACKDROP_CACHE.move_to_end(cache_key)
        return cached

    work = Image.new("RGBA", (ww, wh), (0, 0, 0, 255))

    def _get_pil(fp: str) -> Optional[Image.Image]:
        try:
            if pixmaps_cache and fp in pixmaps_cache and not pixmaps_cache[fp].isNull():
                return qimage_to_pil(pixmaps_cache[fp].toImage())
            return load_original_pil(fp)
        except Exception:
            return None

    if len(sample_paths) == 1:
        src = _get_pil(sample_paths[0])
        if src is not None:
            work = _cover_resize(src, ww, wh)
    else:
        cols = 2
        rows = 2 if len(sample_paths) > 2 else 1
        cw = max(1, ww // cols)
        ch = max(1, wh // rows)
        for idx, fp in enumerate(sample_paths):
            src = _get_pil(fp)
            if src is None:
                continue
            r = idx // cols
            c = idx % cols
            tile = _cover_resize(src, cw + 4, ch + 4)
            work.paste(tile, (c * cw, r * ch))

    # Apply Gaussian blur proportional to blur_strength (5..100)
    radius = max(2.0, min(ww, wh) * (max(5, min(100, int(blur_strength))) / 100.0) * 0.22)
    blurred = work.filter(ImageFilter.GaussianBlur(radius=radius))

    # Apply darkening dim layer so foreground subjects pop cleanly
    dim = max(0, min(90, int(dim_pct)))
    if dim > 0:
        dark = Image.new("RGBA", (ww, wh), (0, 0, 0, round(255 * (dim / 100.0))))
        blurred = Image.alpha_composite(blurred.convert("RGBA"), dark)

    result = pil_to_qimage(blurred)
    _BACKDROP_CACHE[cache_key] = result
    if len(_BACKDROP_CACHE) > _BACKDROP_CACHE_MAX:
        _BACKDROP_CACHE.popitem(last=False)
    return result


def _cover_resize(src: Image.Image, target_w: int, target_h: int) -> Image.Image:
    sw, sh = src.size
    if sw <= 0 or sh <= 0:
        return Image.new("RGBA", (target_w, target_h), (0, 0, 0, 255))
    scale = max(target_w / float(sw), target_h / float(sh))
    nw = max(target_w, round(sw * scale))
    nh = max(target_h, round(sh * scale))
    resized = src.convert("RGBA").resize((nw, nh), Image.Resampling.BILINEAR)
    x0 = (nw - target_w) // 2
    y0 = (nh - target_h) // 2
    return resized.crop((x0, y0, x0 + target_w, y0 + target_h))


def paint_canvas_background(
    painter: QPainter,
    width: float,
    height: float,
    bg_mode: str,
    bg_color: str,
    bg_blur: int,
    bg_dim: int,
    image_paths: List[str],
    pixmaps_cache: Optional[Dict[str, QPixmap]] = None,
) -> None:
    """Paints either a solid color or a smooth blurred-photo backdrop onto `painter`."""
    if bg_mode == "blur" and image_paths:
        backdrop = build_blurred_backdrop_qimage(
            round(width),
            round(height),
            image_paths,
            blur_strength=bg_blur,
            dim_pct=bg_dim,
            fallback_color=bg_color,
            pixmaps_cache=pixmaps_cache,
        )
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(QRectF(0.0, 0.0, width, height), backdrop)
        painter.restore()
    else:
        painter.fillRect(QRectF(0.0, 0.0, width, height), QColor(bg_color or "#000000"))
