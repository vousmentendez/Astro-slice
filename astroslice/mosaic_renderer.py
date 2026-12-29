from __future__ import annotations

import io
import os
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPixmap,
)

from .adjustments import ColorAdjustments, apply_adjustments_pil
from .background import paint_canvas_background
from .image_utils import load_original_pil, pil_to_qimage, qimage_to_pil
from .models import MosaicItem, MosaicSettings


def _apply_border_fade_fast(mask: Image.Image, fade_px: int) -> Image.Image:
    """
    C-speed border fade to pure 0 at all 4 cutout edges in O(cw + ch) instead of O(cw * ch).
    Up to 500x faster than nested Python pixel loops while producing identical smooth alpha falloff.
    """
    cw, ch = mask.size
    if fade_px <= 1 or cw <= 2 or ch <= 2:
        return mask
    from PIL import ImageChops

    inv = 1.0 / float(fade_px)
    hx = bytes(
        min(255, round(255.0 * min(x * inv, (cw - 1 - x) * inv, 1.0)))
        for x in range(cw)
    )
    vy = bytes(
        min(255, round(255.0 * min(y * inv, (ch - 1 - y) * inv, 1.0)))
        for y in range(ch)
    )
    h_img = Image.frombytes("L", (cw, 1), hx).resize((cw, ch), Image.Resampling.NEAREST)
    v_img = Image.frombytes("L", (1, ch), vy).resize((cw, ch), Image.Resampling.NEAREST)
    return ImageChops.multiply(ImageChops.multiply(mask, h_img), v_img)


def _build_black_cut_lut(black_cut: int) -> List[int]:
    cut = max(0, min(120, int(black_cut)))
    if cut <= 0:
        return list(range(256))
    span = max(1, 255 - cut)
    return [0 if v <= cut else min(255, round((v - cut) * 255.0 / span)) for v in range(256)]


def build_masked_cutout_pil(
    src_rgba: Image.Image,
    item: MosaicItem,
    max_edge: Optional[int] = None,
) -> Image.Image:
    """
    Crops src_rgba around the item's lasso polygon or ellipse, applies optional black-level cut,
    and feathers the alpha mask via GaussianBlur so edges melt seamlessly into the dark sky.
    """
    nat_w, nat_h = src_rgba.size

    if item.expanded_mask_box is not None and item.expanded_mask_png is not None:
        ex0, ey0, ex1, ey1 = item.expanded_mask_box
        bx0 = max(0, int(ex0 * nat_w))
        by0 = max(0, int(ey0 * nat_h))
        bx1 = min(nat_w, int(ex1 * nat_w) + 1)
        by1 = min(nat_h, int(ey1 * nat_h) + 1)
    elif item.mask_type == "lasso" and len(item.lasso_points) >= 3:
        xs = [p[0] * nat_w for p in item.lasso_points]
        ys = [p[1] * nat_h for p in item.lasso_points]
        bx0 = max(0, int(min(xs)))
        by0 = max(0, int(min(ys)))
        bx1 = min(nat_w, int(max(xs)) + 1)
        by1 = min(nat_h, int(max(ys)) + 1)
    else:
        ex, ey, ew, eh = item.ellipse_rect
        bx0 = max(0, int(ex * nat_w))
        by0 = max(0, int(ey * nat_h))
        bx1 = min(nat_w, int((ex + ew) * nat_w) + 1)
        by1 = min(nat_h, int((ey + eh) * nat_h) + 1)

    if bx1 <= bx0 + 2:
        bx0, bx1 = 0, nat_w
    if by1 <= by0 + 2:
        by0, by1 = 0, nat_h

    crop_w = bx1 - bx0
    crop_h = by1 - by0
    cropped = src_rgba.crop((bx0, by0, bx1, by1)).convert("RGBA")

    # Optional downsample for fast interactive preview
    scale_f = 1.0
    if max_edge is not None and max(crop_w, crop_h) > max_edge:
        scale_f = max_edge / float(max(crop_w, crop_h))
        new_w = max(8, round(crop_w * scale_f))
        new_h = max(8, round(crop_h * scale_f))
        cropped = cropped.resize((new_w, new_h), Image.Resampling.LANCZOS)

    cw, ch = cropped.size

    # Apply black-level cutoff to crush gray sky background to pure black
    if item.black_cut > 0:
        r, g, b, a = cropped.split()
        lut = _build_black_cut_lut(item.black_cut)
        r = r.point(lut)
        g = g.point(lut)
        b = b.point(lut)
        cropped = Image.merge("RGBA", (r, g, b, a))

    # Create feathered alpha mask
    short_edge = min(cw, ch)
    feather_px = short_edge * (max(0.0, min(100.0, item.feather)) / 100.0) * 0.24
    # Inset mask slightly so GaussianBlur fades cleanly to 0 before hitting the crop rectangle edge
    inset = min(short_edge * 0.22, feather_px * 1.15)

    if item.expanded_mask_box is not None and item.expanded_mask_png is not None:
        raw_mask = Image.open(io.BytesIO(item.expanded_mask_png)).convert("L")
        mask = raw_mask.resize((cw, ch), Image.Resampling.BICUBIC)
        exp_feather = max(2.0, short_edge * (max(16.0, item.feather) / 100.0) * 0.22)

        # Pad with pure zeros before GaussianBlur so Pillow NEVER clamps 255 at the image border!
        pad_px = max(4, round(exp_feather * 2.2))
        padded = Image.new("L", (cw + pad_px * 2, ch + pad_px * 2), 0)
        padded.paste(mask, (pad_px, pad_px))
        # Erode inward before blurring so the soft halo stays strictly inside the mask boundary
        k_erode = max(3, min(21, (round(exp_feather * 0.55) * 2) + 1))
        padded = padded.filter(ImageFilter.MinFilter(size=k_erode))
        padded = padded.filter(ImageFilter.GaussianBlur(radius=exp_feather))
        mask = padded.crop((pad_px, pad_px, pad_px + cw, pad_px + ch))

        # Smooth ramp to pure 0 at all 4 cutout edges so a hard rectangular border is IMPOSSIBLE
        fade_px = max(4, round(exp_feather * 0.9))
        mask = _apply_border_fade_fast(mask, fade_px)
    else:
        mask = Image.new("L", (cw, ch), 0)
        mdraw = ImageDraw.Draw(mask)

        if item.mask_type == "lasso" and len(item.lasso_points) >= 3:
            local_pts = [
                ((px * nat_w - bx0) * scale_f, (py * nat_h - by0) * scale_f)
                for px, py in item.lasso_points
            ]
            # Slightly shrink polygon toward its centroid by `inset` so blur doesn't clip at box edges
            if inset > 1.0:
                cx = sum(p[0] for p in local_pts) / len(local_pts)
                cy = sum(p[1] for p in local_pts) / len(local_pts)
                shrunk = []
                for lx, ly in local_pts:
                    vx, vy = lx - cx, ly - cy
                    dist = (vx * vx + vy * vy) ** 0.5
                    if dist > inset:
                        factor = (dist - inset) / dist
                        shrunk.append((cx + vx * factor, cy + vy * factor))
                    else:
                        shrunk.append((cx, cy))
                local_pts = shrunk
            mdraw.polygon(local_pts, fill=255)
        else:
            pad_x = min(cw * 0.28, inset)
            pad_y = min(ch * 0.28, inset)
            mdraw.ellipse(
                [pad_x, pad_y, max(pad_x + 2, cw - pad_x), max(pad_y + 2, ch - pad_y)],
                fill=255,
            )

        if feather_px >= 0.8:
            pad_px = max(4, round(feather_px * 2.0))
            padded = Image.new("L", (cw + pad_px * 2, ch + pad_px * 2), 0)
            padded.paste(mask, (pad_px, pad_px))
            padded = padded.filter(ImageFilter.GaussianBlur(radius=feather_px))
            mask = padded.crop((pad_px, pad_px, pad_px + cw, pad_px + ch))

            # Guarantee smooth fade to 0 at all 4 cutout borders even if lasso touched edge
            fade_px = max(3, round(feather_px * 0.75))
            mask = _apply_border_fade_fast(mask, fade_px)

    # Combine with source alpha if source was transparent PNG
    src_alpha = cropped.getchannel("A")
    if src_alpha.getextrema() != (255, 255):
        from PIL import ImageChops
        mask = ImageChops.multiply(mask, src_alpha)

    cropped.putalpha(mask)
    return cropped


def build_masked_cutout_qimage(
    src_rgba: Image.Image,
    item: MosaicItem,
    max_edge: Optional[int] = None,
) -> QImage:
    """Returns a premultiplied ARGB32 QImage ready for seamless Screen/Lighten/Normal compositing."""
    pil_cutout = build_masked_cutout_pil(src_rgba, item, max_edge=max_edge)
    qimg = pil_to_qimage(pil_cutout)
    return qimg.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def composition_mode_for_blend(blend_mode: str) -> QPainter.CompositionMode:
    if blend_mode == "screen":
        return QPainter.CompositionMode.CompositionMode_Screen
    if blend_mode == "lighten":
        return QPainter.CompositionMode.CompositionMode_Lighten
    return QPainter.CompositionMode.CompositionMode_SourceOver


def draw_mosaic_label(
    painter: QPainter,
    text: str,
    center_x: float,
    bottom_y: float,
    canvas_w: float,
    settings: MosaicSettings,
) -> None:
    if not text.strip():
        return
    ref_ratio = canvas_w / 1920.0
    px_size = max(10, round(settings.label_font_size * ref_ratio))
    font = QFont(settings.label_font_family)
    font.setPixelSize(px_size)
    font.setWeight(QFont.Weight.Medium)

    fm = QFontMetricsF(font)
    tw = fm.horizontalAdvance(text)
    th = fm.height()

    rect = QRectF(center_x - tw / 2.0 - 4, bottom_y + px_size * 0.15, tw + 8, th * 1.15)
    painter.save()
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    painter.setOpacity(max(0.0, min(1.0, settings.label_opacity / 100.0)))
    painter.setFont(font)

    # Subtle dark shadow for readability over bright stars
    painter.setPen(QColor(0, 0, 0, 210))
    painter.drawText(
        rect.translated(max(1.0, px_size * 0.06), max(1.0, px_size * 0.06)),
        Qt.AlignmentFlag.AlignCenter,
        text,
    )
    painter.setPen(QColor(settings.label_color))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    painter.restore()


def export_mosaic(
    output_path: str,
    width: int,
    height: int,
    settings: MosaicSettings,
    items: List[MosaicItem],
    watermark_layer: Optional[Tuple[QImage, QRectF]],
    fmt: str,
    jpeg_quality: int,
    carousel_splits: int = 1,
    adjustments: Optional[ColorAdjustments] = None,
    adjustments_by_path: Optional[Dict[str, ColorAdjustments]] = None,
) -> List[str]:
    """
    Renders the Seamless Nebula Mosaic directly from ORIGINAL full-resolution files
    with feathered masks, Screen/Lighten/Normal blend modes, catalog labels, and watermark.
    Composites nebulae on a transparent foreground layer first so Blurred Photo backgrounds
    NEVER wash out or fog the nebulae when Screen/Lighten blend mode is active!
    """
    from .exporter import save_pil_with_splits

    canvas = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    canvas.fill(QColor(settings.background_color or "#030305"))

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    paint_canvas_background(
        painter,
        float(width),
        float(height),
        settings.bg_mode,
        settings.background_color,
        settings.bg_blur,
        settings.bg_dim,
        [it.image.file_path for it in items],
    )

    # Composite all nebulae on a transparent foreground layer first
    fg_layer = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    fg_layer.fill(Qt.GlobalColor.transparent)
    fg_painter = QPainter(fg_layer)
    fg_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    fg_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    label_positions: List[Tuple[str, float, float]] = []

    for item in items:
        if not os.path.isfile(item.image.file_path):
            continue

        orig_pil = load_original_pil(item.image.file_path)
        eff_adj = (
            adjustments_by_path.get(item.image.file_path)
            if adjustments_by_path is not None
            else adjustments
        )
        if eff_adj is not None and not eff_adj.is_identity():
            orig_pil = apply_adjustments_pil(orig_pil, eff_adj)
        cutout_qimg = build_masked_cutout_qimage(orig_pil, item, max_edge=None)
        cw = cutout_qimg.width()
        ch = cutout_qimg.height()
        if cw <= 0 or ch <= 0:
            continue

        draw_w = max(8.0, item.scale * width)
        draw_h = draw_w * (ch / float(cw))
        cx = item.pos_x * width
        cy = item.pos_y * height

        fg_painter.save()
        fg_painter.setCompositionMode(composition_mode_for_blend(item.blend_mode))
        fg_painter.translate(cx, cy)
        if item.rotation != 0.0:
            fg_painter.rotate(item.rotation)
        fg_painter.drawImage(
            QRectF(-draw_w / 2.0, -draw_h / 2.0, draw_w, draw_h),
            cutout_qimg,
        )
        fg_painter.restore()

        if settings.show_labels and item.show_label and item.label.strip():
            label_positions.append((item.label.strip(), cx, cy + draw_h * 0.44))

    fg_painter.end()

    # Composite crisp foreground nebulae over background using SourceOver (zero milky washout!)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    painter.drawImage(0, 0, fg_layer)

    # Draw catalog labels cleanly on top of all blended nebulae
    for text, lx, ly in label_positions:
        draw_mosaic_label(painter, text, lx, ly, float(width), settings)

    # Composite watermark on top
    if watermark_layer is not None:
        wm_img, wm_rect = watermark_layer
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.drawImage(wm_rect, wm_img)

    painter.end()

    final_pil = qimage_to_pil(canvas)
    return save_pil_with_splits(final_pil, output_path, fmt, jpeg_quality, carousel_splits)
