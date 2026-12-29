from __future__ import annotations

import math
import os
from typing import Dict, List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from .adjustments import ColorAdjustments, apply_adjustments_pil
from .background import paint_canvas_background
from .geometry import compute_diagonal_strips
from .image_utils import load_original_pil, pil_to_qimage, qimage_to_pil
from .models import CropRect, GridSettings, LoadedImage, StripItem, WatermarkConfig


def compute_watermark_rect(
    canvas_w: float,
    canvas_h: float,
    watermark: WatermarkConfig,
    logo_size: Optional[Tuple[int, int]] = None,
) -> Optional[QRectF]:
    """
    Computes the exact bounding box of the watermark in canvas coordinates (W x H).
    Shared between QGraphicsView preview and high-res export for 100% parity.
    """
    if not watermark.enabled:
        return None

    wm_w = 0.0
    wm_h = 0.0

    if watermark.wm_type == "image":
        if not logo_size or logo_size[0] <= 0 or logo_size[1] <= 0:
            return None
        aspect = logo_size[0] / logo_size[1]
        wm_w = max(12.0, canvas_w * (watermark.scale / 100.0))
        wm_h = wm_w / aspect
    else:
        text = watermark.text.strip()
        if not text:
            return None
        font = build_watermark_font(canvas_w, watermark)
        fm = QFontMetricsF(font)
        wm_w = max(10.0, fm.horizontalAdvance(text))
        wm_h = max(10.0, fm.height() * 1.05)

    short_edge = min(canvas_w, canvas_h)
    pad = short_edge * (watermark.padding / 100.0)

    if watermark.anchor == "custom":
        x = watermark.custom_x * canvas_w - wm_w / 2.0
        y = watermark.custom_y * canvas_h - wm_h / 2.0
    else:
        if watermark.anchor.endswith("left"):
            x = pad
        elif watermark.anchor.endswith("right"):
            x = canvas_w - pad - wm_w
        else:
            x = (canvas_w - wm_w) / 2.0

        if watermark.anchor.startswith("top"):
            y = pad
        elif watermark.anchor.startswith("bottom"):
            y = canvas_h - pad - wm_h
        else:
            y = (canvas_h - wm_h) / 2.0

    return QRectF(x, y, wm_w, wm_h)


def build_watermark_font(canvas_w: float, watermark: WatermarkConfig) -> QFont:
    ref_ratio = canvas_w / 1920.0
    pixel_size = max(8, round(watermark.font_size * (watermark.scale / 25.0) * ref_ratio))
    font = QFont(watermark.font_family)
    font.setPixelSize(pixel_size)
    font.setBold(watermark.font_bold)
    return font


def render_watermark_layer(
    canvas_w: int,
    canvas_h: int,
    watermark: WatermarkConfig,
    logo_qimage: Optional[QImage] = None,
) -> Optional[Tuple[QImage, QRectF]]:
    """
    Pre-renders the watermark (text or logo) onto a tight transparent QImage
    at target export resolution. Called safely on the GUI thread so Windows system
    fonts render flawlessly, then composited in the export worker thread.
    """
    if not watermark.enabled:
        return None

    logo_size = (
        (logo_qimage.width(), logo_qimage.height())
        if logo_qimage is not None and not logo_qimage.isNull()
        else None
    )
    rect = compute_watermark_rect(canvas_w, canvas_h, watermark, logo_size)
    if rect is None:
        return None

    shadow_pad = max(12, int(rect.height() * 0.25)) if watermark.wm_type == "text" else 2
    layer_w = max(1, math.ceil(rect.width()) + shadow_pad * 2)
    layer_h = max(1, math.ceil(rect.height()) + shadow_pad * 2)

    layer = QImage(layer_w, layer_h, QImage.Format.Format_RGBA8888)
    layer.fill(Qt.GlobalColor.transparent)

    painter = QPainter(layer)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setOpacity(max(0.0, min(1.0, watermark.opacity / 100.0)))

    if watermark.wm_type == "image" and logo_qimage is not None and not logo_qimage.isNull():
        # Use Pillow LANCZOS resampling for razor-sharp custom PNG watermarks (no pixelation!)
        target_w = max(1, round(rect.width()))
        target_h = max(1, round(rect.height()))
        logo_pil = qimage_to_pil(logo_qimage)
        if logo_pil.size != (target_w, target_h):
            logo_pil = logo_pil.resize((target_w, target_h), Image.Resampling.LANCZOS)
        sharp_qimg = pil_to_qimage(logo_pil)
        painter.drawImage(QPointF(shadow_pad, shadow_pad), sharp_qimg)
    elif watermark.wm_type == "text":
        font = build_watermark_font(canvas_w, watermark)
        painter.setFont(font)
        text = watermark.text.strip()
        text_rect = QRectF(shadow_pad, shadow_pad, rect.width(), rect.height())

        if watermark.text_shadow:
            offset = max(1.5, font.pixelSize() * 0.045)
            shadow_color = QColor(0, 0, 0, 185)
            painter.setPen(shadow_color)
            painter.drawText(
                text_rect.translated(offset, offset),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                text,
            )

        painter.setPen(QColor(watermark.text_color))
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            text,
        )

    painter.end()

    draw_rect = QRectF(
        rect.x() - shadow_pad,
        rect.y() - shadow_pad,
        layer_w,
        layer_h,
    )
    return layer, draw_rect


def export_diagonal_grid(
    output_path: str,
    width: int,
    height: int,
    grid_settings: GridSettings,
    strips: List[StripItem],
    watermark_layer: Optional[Tuple[QImage, QRectF]],
    fmt: str,
    jpeg_quality: int,
    carousel_splits: int = 1,
    adjustments: Optional[ColorAdjustments] = None,
    adjustments_by_path: Optional[Dict[str, ColorAdjustments]] = None,
) -> List[str]:
    """
    Renders the Diagonal Strip Grid directly from ORIGINAL high-res image files
    using Pillow (EXIF-correct load + final PNG/JPG encode) and Qt6 QImage rasterizer
    for anti-aliased diagonal clipping and exact preview parity.
    """
    canvas = QImage(width, height, QImage.Format.Format_RGBA8888)
    canvas.fill(QColor(grid_settings.background_color or "#121212"))

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    strip_paths = [
        s.image.file_path for s in strips[: grid_settings.strip_count] if s.image is not None
    ]
    paint_canvas_background(
        painter=painter,
        width=float(width),
        height=float(height),
        bg_mode=grid_settings.bg_mode,
        bg_color=grid_settings.background_color or "#121212",
        bg_blur=grid_settings.bg_blur,
        bg_dim=grid_settings.bg_dim,
        image_paths=strip_paths,
    )

    strip_geoms, dividers = compute_diagonal_strips(
        float(width), float(height), grid_settings.strip_count, grid_settings.angle
    )

    for i, geom in enumerate(strip_geoms):
        if i >= len(strips) or strips[i].image is None:
            continue
        item = strips[i]
        img_meta = item.image
        if img_meta is None or not os.path.isfile(img_meta.file_path):
            continue

        # Load ORIGINAL full-resolution image via Pillow
        pil_img = load_original_pil(img_meta.file_path)
        eff_adj = (
            adjustments_by_path.get(img_meta.file_path)
            if adjustments_by_path is not None
            else adjustments
        )
        if eff_adj is not None and not eff_adj.is_identity():
            pil_img = apply_adjustments_pil(pil_img, eff_adj)
        src_qimg = pil_to_qimage(pil_img)
        nat_w = src_qimg.width()
        nat_h = src_qimg.height()

        base_scale = max(geom.bbox_width / nat_w, geom.bbox_height / nat_h)
        final_scale = base_scale * item.scale
        draw_w = nat_w * final_scale
        draw_h = nat_h * final_scale

        center_x = geom.center_x + item.offset_x * width
        center_y = geom.center_y + item.offset_y * height

        # Clip to diagonal strip polygon
        clip_path = QPainterPath()
        clip_path.addPolygon(QPolygonF([QPointF(px, py) for px, py in geom.polygon]))
        clip_path.closeSubpath()

        painter.save()
        painter.setClipPath(clip_path)
        painter.translate(center_x, center_y)
        if item.rotation != 0.0:
            painter.rotate(item.rotation)
        painter.drawImage(
            QRectF(-draw_w / 2.0, -draw_h / 2.0, draw_w, draw_h),
            src_qimg,
        )
        painter.restore()

    # Draw dividing borders between strips
    if grid_settings.border_width > 0:
        ref_scale = max(width, height) / 1920.0
        eff_line_w = max(1.0, grid_settings.border_width * ref_scale)
        tan_a = math.tan(math.radians(grid_settings.angle))
        bleed = eff_line_w * 2.0

        pen = QPen(QColor(grid_settings.border_color or "#000000"))
        pen.setWidthF(eff_line_w)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)

        for div in dividers:
            painter.drawLine(
                QPointF(div.x_top + bleed * tan_a, div.y_top - bleed),
                QPointF(div.x_bot - bleed * tan_a, div.y_bot + bleed),
            )

    # Composite watermark layer
    if watermark_layer is not None:
        wm_img, wm_rect = watermark_layer
        painter.drawImage(wm_rect, wm_img)

    painter.end()

    # Convert to Pillow Image and save (single file or N Instagram carousel slides)
    final_pil = qimage_to_pil(canvas)
    return save_pil_with_splits(final_pil, output_path, fmt, jpeg_quality, carousel_splits)


def export_single_cropped(
    output_path: str,
    width: int,
    height: int,
    image_meta: LoadedImage,
    crop: CropRect,
    watermark_layer: Optional[Tuple[QImage, QRectF]],
    fmt: str,
    jpeg_quality: int,
) -> None:
    """
    Renders the cropped Single Image + Watermark directly from the ORIGINAL file
    using Pillow LANCZOS resampling for maximum sharpness.
    """
    pil_img = load_original_pil(image_meta.file_path)
    nat_w, nat_h = pil_img.size

    left = max(0, min(nat_w - 1, round(crop.x * nat_w)))
    top = max(0, min(nat_h - 1, round(crop.y * nat_h)))
    right = max(left + 1, min(nat_w, round((crop.x + crop.width) * nat_w)))
    bottom = max(top + 1, min(nat_h, round((crop.y + crop.height) * nat_h)))

    cropped = pil_img.crop((left, top, right, bottom))
    if cropped.size != (width, height):
        cropped = cropped.resize((width, height), Image.Resampling.LANCZOS)

    if watermark_layer is not None:
        wm_qimg, wm_rect = watermark_layer
        wm_pil = qimage_to_pil(wm_qimg)
        # Paste with alpha compositing at exact rounded coordinates
        overlay = Image.new("RGBA", cropped.size, (0, 0, 0, 0))
        overlay.paste(wm_pil, (round(wm_rect.x()), round(wm_rect.y())))
        cropped = Image.alpha_composite(cropped.convert("RGBA"), overlay)

    _save_pil_image(cropped, output_path, fmt, jpeg_quality)


def save_pil_with_splits(
    final_pil: Image.Image,
    output_path: str,
    fmt: str,
    jpeg_quality: int,
    carousel_splits: int = 1,
    adjustments: Optional[ColorAdjustments] = None,
    adjustments_by_path: Optional[Dict[str, ColorAdjustments]] = None,
) -> List[str]:
    """Saves `final_pil` either as 1 file or split cleanly into N Instagram Carousel slides."""
    splits = max(1, min(10, int(carousel_splits)))
    if splits <= 1:
        _save_pil_image(final_pil, output_path, fmt, jpeg_quality)
        return [output_path]

    width, height = final_pil.size
    base, ext = os.path.splitext(output_path)
    saved_paths: List[str] = []
    for k in range(splits):
        x0 = round(k * width / float(splits))
        x1 = round((k + 1) * width / float(splits))
        tile = final_pil.crop((x0, 0, max(x0 + 1, x1), height))
        tile_path = f"{base}_{k + 1}{ext}"
        _save_pil_image(tile, tile_path, fmt, jpeg_quality)
        saved_paths.append(tile_path)
    return saved_paths


def _save_pil_image(img: Image.Image, output_path: str, fmt: str, jpeg_quality: int) -> None:
    fmt_lower = fmt.lower()
    if fmt_lower == "png":
        img.convert("RGBA").save(output_path, format="PNG", compress_level=6)
    else:
        rgb = img.convert("RGB")
        rgb.save(
            output_path,
            format="JPEG",
            quality=max(80, min(100, int(jpeg_quality))),
            subsampling=0,
            optimize=True,
        )
