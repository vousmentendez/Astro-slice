from __future__ import annotations

import math
import os
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageFilter
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from .adjustments import ColorAdjustments, apply_adjustments_pil
from .background import paint_canvas_background
from .bento_renderer import _bsp_bento_rects, compute_bento_rects
from .geometry import clamp, compute_dims_for_long_edge
from .i18n import tr
from .image_utils import load_original_pil, pil_to_qimage, qimage_to_pil
from .models import BentoSettings, WatermarkConfig
from .presets import resolve_raw_dimensions
from .wrapped_models import WrappedCardItem, WrappedDeckSettings, WrappedSlide


@dataclass
class WrappedHitRegions:
    """Interactive hit regions returned by render_wrapped_slide_to_painter for canvas dragging."""

    photo_rect: Optional[QRectF] = None
    card_rects: List[QRectF] = None  # type: ignore[assignment]
    loupe_center: Optional[QPointF] = None
    loupe_radius_px: float = 0.0
    target_center: Optional[QPointF] = None
    target_radius_px: float = 0.0

    def __post_init__(self) -> None:
        if self.card_rects is None:
            self.card_rects = []


def get_wrapped_aspect_ratio(settings: WrappedDeckSettings) -> float:
    w, h = resolve_raw_dimensions(
        settings.aspect_preset,
        settings.orientation,
        settings.custom_width,
        settings.custom_height,
    )
    return w / max(1, h)


def get_wrapped_logical_dimensions(settings: WrappedDeckSettings) -> Tuple[int, int]:
    ratio = get_wrapped_aspect_ratio(settings)
    return compute_dims_for_long_edge(1350, ratio)


def _compute_rect_clearance(
    rect: QRectF,
    nat_w: float,
    nat_h: float,
    offset_x: float,
    offset_y: float,
    scale: float,
    rotation: float,
) -> float:
    base_scale = max(rect.width() / max(1.0, nat_w), rect.height() / max(1.0, nat_h))
    final_scale = base_scale * max(0.2, scale)
    half_w = (nat_w * final_scale) / 2.0
    half_h = (nat_h * final_scale) / 2.0
    cx = rect.center().x() + offset_x * rect.width()
    cy = rect.center().y() + offset_y * rect.height()
    rad = math.radians(-rotation)
    cos_r, sin_r = math.cos(rad), math.sin(rad)
    min_cl = 1e9
    for px, py in (
        (rect.left(), rect.top()),
        (rect.right(), rect.top()),
        (rect.right(), rect.bottom()),
        (rect.left(), rect.bottom()),
    ):
        dx, dy = px - cx, py - cy
        lx = dx * cos_r - dy * sin_r
        ly = dx * sin_r + dy * cos_r
        c = min(half_w - abs(lx), half_h - abs(ly))
        if c < min_cl:
            min_cl = c
    return min_cl


def _draw_edge_fill_indicator(
    painter: QPainter,
    rect: QRectF,
    clip_path: QPainterPath,
    canvas_w: float,
    canvas_h: float,
    clearance: float,
) -> None:
    edge_tol = max(6.0, max(canvas_w, canvas_h) * 0.0055)
    if clearance < -1.5:
        pen = QPen(QColor("#f59e0b"), max(3.0, max(canvas_w, canvas_h) * 0.003), Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip_path)

        badge_txt = tr("slice_unfilled_tip")
        bf = QFont("Segoe UI")
        bf.setPixelSize(max(11, round(min(canvas_w, canvas_h) * 0.017)))
        bf.setBold(True)
        fm = QFontMetricsF(bf)
        bw = fm.horizontalAdvance(badge_txt) + 16.0
        bh = fm.height() + 8.0
        bx = clamp(rect.center().x() - bw / 2.0, 6.0, canvas_w - bw - 6.0)
        by = clamp(rect.center().y() - bh / 2.0, 6.0, canvas_h - bh - 6.0)
        pill_rect = QRectF(bx, by, bw, bh)
        pp = QPainterPath()
        pp.addRoundedRect(pill_rect, bh / 2.0, bh / 2.0)
        painter.fillPath(pp, QColor(120, 53, 15, 225))
        painter.setPen(QPen(QColor("#f59e0b"), 1.3))
        painter.drawPath(pp)
        painter.setFont(bf)
        painter.setPen(QColor("#fef3c7"))
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, badge_txt)
    elif -1.5 <= clearance <= edge_tol:
        pen = QPen(QColor("#38bdf8"), max(3.5, max(canvas_w, canvas_h) * 0.0034))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip_path)


def _draw_cover_image_in_path(
    painter: QPainter,
    rect: QRectF,
    clip_path: QPainterPath,
    qimg: QImage,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    scale: float = 1.0,
    rotation: float = 0.0,
) -> None:
    painter.save()
    painter.setClipPath(clip_path)
    nat_w = max(1.0, float(qimg.width()))
    nat_h = max(1.0, float(qimg.height()))
    base_scale = max(rect.width() / nat_w, rect.height() / nat_h)
    final_scale = base_scale * max(0.2, scale)
    draw_w = nat_w * final_scale
    draw_h = nat_h * final_scale
    cx = rect.center().x() + offset_x * rect.width()
    cy = rect.center().y() + offset_y * rect.height()
    painter.translate(cx, cy)
    if rotation != 0.0:
        painter.rotate(rotation)
    painter.drawImage(QRectF(-draw_w / 2.0, -draw_h / 2.0, draw_w, draw_h), qimg)
    painter.restore()


def _draw_text_scrim(
    painter: QPainter,
    rect: QRectF,
    slide: WrappedSlide,
    backdrop_qimg: Optional[QImage] = None,
) -> None:
    if slide.scrim_mode == "none" or slide.scrim_opacity <= 0:
        return

    h_frac = clamp(slide.scrim_height / 100.0, 0.14, 0.75)
    scrim_h = rect.height() * h_frac
    alpha = round(clamp(slide.scrim_opacity / 100.0, 0.0, 1.0) * 255.0)
    is_top = slide.text_pos == "top"
    scrim_rect = (
        QRectF(rect.x(), rect.y(), rect.width(), scrim_h)
        if is_top
        else QRectF(rect.x(), rect.bottom() - scrim_h, rect.width(), scrim_h)
    )

    if slide.scrim_mode == "blur" and backdrop_qimg is not None and not backdrop_qimg.isNull():
        # Frosted blur band behind the text
        try:
            pil = qimage_to_pil(backdrop_qimg)
            sw, sh = pil.size
            y0 = 0 if is_top else max(0, round(sh * (1.0 - h_frac)))
            y1 = min(sh, round(sh * h_frac)) if is_top else sh
            strip = pil.crop((0, y0, sw, max(y0 + 2, y1)))
            strip.thumbnail((360, 360), Image.Resampling.BILINEAR)
            blurred = strip.filter(ImageFilter.GaussianBlur(radius=12))
            dark = Image.new("RGBA", blurred.size, (0, 0, 0, round(alpha * 0.65)))
            frosted = Image.alpha_composite(blurred.convert("RGBA"), dark)
            painter.drawImage(scrim_rect, pil_to_qimage(frosted))
            return
        except Exception:
            pass

    # Smooth Black Gradient scrim
    grad = QLinearGradient(
        scrim_rect.left(),
        scrim_rect.top() if is_top else scrim_rect.bottom(),
        scrim_rect.left(),
        scrim_rect.bottom() if is_top else scrim_rect.top(),
    )
    grad.setColorAt(0.0, QColor(0, 0, 0, alpha))
    grad.setColorAt(0.55, QColor(0, 0, 0, round(alpha * 0.65)))
    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(scrim_rect, grad)


def _qt_align(align_str: str) -> Qt.AlignmentFlag:
    if align_str == "center":
        return Qt.AlignmentFlag.AlignHCenter
    if align_str == "right":
        return Qt.AlignmentFlag.AlignRight
    return Qt.AlignmentFlag.AlignLeft


def _auto_text_colors(slide: WrappedSlide) -> Tuple[QColor, QColor]:
    if slide.text_color:
        primary = QColor(slide.text_color)
    else:
        primary = QColor("#111111") if slide.theme == "light" else QColor("#ffffff")
    secondary = QColor(primary)
    secondary.setAlpha(185 if slide.theme == "light" else 205)
    return primary, secondary


def _draw_wrapped_text_block(
    painter: QPainter,
    area: QRectF,
    slide: WrappedSlide,
    ref: float,
    primary: QColor,
    secondary: QColor,
    draw_label: bool = True,
    draw_headline: bool = True,
    draw_subtitle: bool = True,
    align_bottom: bool = True,
) -> None:
    al = _qt_align(slide.text_align)
    lines: List[Tuple[str, QFont, QColor, float]] = []

    if draw_label and slide.label_above.strip():
        f = QFont(slide.font_family)
        f.setPixelSize(max(14, round(34 * ref)))
        f.setWeight(QFont.Weight.DemiBold)
        lines.append((slide.label_above.strip(), f, secondary, 8 * ref))

    if draw_headline and slide.headline.strip():
        f = QFont(slide.font_family)
        f.setPixelSize(max(22, round(slide.headline_size * ref)))
        f.setWeight(QFont.Weight.Bold)
        lines.append((slide.headline.strip(), f, primary, 10 * ref))

    if draw_subtitle and slide.subtitle.strip():
        f = QFont(slide.font_family)
        f.setPixelSize(max(13, round(30 * ref)))
        f.setWeight(QFont.Weight.Normal)
        lines.append((slide.subtitle.strip(), f, secondary, 0.0))

    if not lines:
        return

    # Measure total height with word wrap
    measured = []
    total_h = 0.0
    for txt, fnt, col, gap in lines:
        fm = QFontMetricsF(fnt)
        br = fm.boundingRect(
            QRectF(0, 0, area.width(), 2000),
            int(al | Qt.TextFlag.TextWordWrap),
            txt,
        )
        lh = max(fm.height(), br.height())
        measured.append((txt, fnt, col, lh, gap))
        total_h += lh + gap

    y = (area.bottom() - total_h) if align_bottom else area.top()
    for txt, fnt, col, lh, gap in measured:
        painter.setFont(fnt)
        painter.setPen(col)
        painter.drawText(
            QRectF(area.x(), y, area.width(), lh + 6 * ref),
            int(al | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
            txt,
        )
        y += lh + gap


def render_wrapped_slide_to_painter(
    painter: QPainter,
    width: float,
    height: float,
    slide: WrappedSlide,
    images_by_path: Dict[str, QImage],
    pixmaps_cache: Optional[Dict[str, QPixmap]] = None,
    is_export: bool = False,
    watermark_layer: Optional[Tuple[QImage, QRectF]] = None,
) -> WrappedHitRegions:
    """Renders any of the 6 Astro Wrapped templates cleanly for preview or 8K export."""
    hits = WrappedHitRegions()
    ref = width / 1080.0
    pad = 54.0 * ref

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    # Gather representative image paths for blurred backdrop mode
    bg_paths: List[str] = []
    if slide.image is not None:
        bg_paths.append(slide.image.file_path)
    for c in slide.cards:
        if c.image is not None:
            bg_paths.append(c.image.file_path)
    for wi in slide.wall_images[:4]:
        bg_paths.append(wi.file_path)

    solid_bg = "#ffffff" if slide.theme == "light" else (slide.bg_color or "#000000")
    paint_canvas_background(
        painter,
        width,
        height,
        "blur" if slide.theme == "blur" else "solid",
        solid_bg,
        slide.bg_blur,
        slide.bg_dim,
        bg_paths,
        pixmaps_cache=pixmaps_cache,
    )

    primary_col, secondary_col = _auto_text_colors(slide)
    main_qimg = images_by_path.get(slide.image.file_path) if slide.image else None

    # Helper to draw top-left kicker ("2026 Wrapped")
    def _draw_kicker(top_y: float) -> float:
        if not slide.show_kicker or not slide.kicker.strip():
            return top_y
        kf = QFont(slide.font_family)
        kf.setPixelSize(max(12, round(27 * ref)))
        kf.setWeight(QFont.Weight.Medium)
        painter.setFont(kf)
        painter.setPen(secondary_col)
        fm = QFontMetricsF(kf)
        kh = fm.height()
        painter.drawText(
            QRectF(pad, top_y, width - pad * 2, kh + 6 * ref),
            int(_qt_align(slide.text_align) | Qt.AlignmentFlag.AlignVCenter),
            slide.kicker.strip(),
        )
        return top_y + kh + 14 * ref

    # =========================================================================
    # TEMPLATE 1: FULL-BLEED STAT / COVER (with customizable Zoom-Out Frame + Scrim)
    # =========================================================================
    if slide.template == "full_stat":
        fw = width * (clamp(slide.frame_w_pct, 40, 100) / 100.0)
        fh = height * (clamp(slide.frame_h_pct, 30, 100) / 100.0)
        fx = (width - fw) / 2.0
        fy = clamp((height - fh) / 2.0 + (slide.frame_y_offset / 100.0) * height, 0.0, max(0.0, height - fh))
        photo_rect = QRectF(fx, fy, max(40.0, fw), max(40.0, fh))
        hits.photo_rect = photo_rect
        is_inset = (slide.frame_w_pct < 100) or (slide.frame_h_pct < 100)
        p_path = QPainterPath()
        if is_inset and slide.corner_radius > 0:
            r = min(slide.corner_radius * ref, min(photo_rect.width(), photo_rect.height()) * 0.25)
            p_path.addRoundedRect(photo_rect, r, r)
        else:
            p_path.addRect(photo_rect)

        if main_qimg is not None and not main_qimg.isNull():
            _draw_cover_image_in_path(
                painter,
                photo_rect,
                p_path,
                main_qimg,
                slide.offset_x,
                slide.offset_y,
                slide.scale,
                slide.rotation,
            )
            painter.save()
            painter.setClipPath(p_path)
            _draw_text_scrim(painter, photo_rect, slide, main_qimg)
            painter.restore()
            if is_inset:
                rim_col = QColor(0, 0, 0, 50) if slide.theme == "light" else QColor(255, 255, 255, 45)
                painter.setPen(QPen(rim_col, max(1.5, 2.0 * ref)))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(p_path)
            if not is_export:
                cl = _compute_rect_clearance(
                    photo_rect, float(main_qimg.width()), float(main_qimg.height()),
                    slide.offset_x, slide.offset_y, slide.scale, slide.rotation,
                )
                _draw_edge_fill_indicator(painter, photo_rect, p_path, width, height, cl)
        elif not is_export:
            painter.fillPath(p_path, QColor("#18181c"))
            hf = QFont("Segoe UI")
            hf.setPixelSize(max(14, round(24 * ref)))
            painter.setFont(hf)
            painter.setPen(QColor("#666666"))
            painter.drawText(photo_rect, Qt.AlignmentFlag.AlignCenter, tr("wrapped_drop_hint"))

        # Kicker at top
        k_bottom = _draw_kicker(pad)
        if slide.text_pos == "top":
            text_area = QRectF(pad, k_bottom + 14 * ref, width - pad * 2, height * 0.45)
            _draw_wrapped_text_block(
                painter, text_area, slide, ref, primary_col, secondary_col, align_bottom=False
            )
        else:
            text_area = QRectF(pad, height * 0.45, width - pad * 2, height * 0.55 - pad)
            _draw_wrapped_text_block(
                painter, text_area, slide, ref, primary_col, secondary_col, align_bottom=True
            )

    # =========================================================================
    # TEMPLATE 2: FRAMED SHOWCASE (Light / Dark / Blur + Centered Rounded Frame)
    # =========================================================================
    elif slide.template == "framed":
        y_cur = _draw_kicker(pad)
        # Top heading (label_above)
        if slide.label_above.strip():
            hf = QFont(slide.font_family)
            hf.setPixelSize(max(20, round(62 * ref)))
            hf.setWeight(QFont.Weight.Bold)
            painter.setFont(hf)
            painter.setPen(primary_col)
            fm = QFontMetricsF(hf)
            hh = fm.height()
            painter.drawText(
                QRectF(pad, y_cur, width - pad * 2, hh + 8 * ref),
                int(_qt_align(slide.text_align) | Qt.AlignmentFlag.AlignVCenter),
                slide.label_above.strip(),
            )
            y_cur += hh + 26 * ref
        else:
            y_cur += 16 * ref

        fw = (width - pad * 2.0) * (clamp(slide.frame_w_pct, 40, 100) / 100.0)
        fh = (height * 0.56) * (clamp(slide.frame_h_pct, 30, 100) / 100.0)
        fx = (width - fw) / 2.0
        min_fy = y_cur
        max_fy = max(min_fy, height - fh - pad)
        fy = clamp(y_cur + (slide.frame_y_offset / 100.0) * height * 0.4, min_fy, max_fy)
        frame_rect = QRectF(fx, fy, max(60.0, fw), max(60.0, fh))
        hits.photo_rect = frame_rect
        rad = min(max(4.0, slide.corner_radius * ref), frame_rect.height() * 0.25)
        f_path = QPainterPath()
        f_path.addRoundedRect(frame_rect, rad, rad)

        if main_qimg is not None and not main_qimg.isNull():
            _draw_cover_image_in_path(
                painter,
                frame_rect,
                f_path,
                main_qimg,
                slide.offset_x,
                slide.offset_y,
                slide.scale,
                slide.rotation,
            )
            if not is_export:
                cl = _compute_rect_clearance(
                    frame_rect, float(main_qimg.width()), float(main_qimg.height()),
                    slide.offset_x, slide.offset_y, slide.scale, slide.rotation,
                )
                _draw_edge_fill_indicator(painter, frame_rect, f_path, width, height, cl)
        elif not is_export:
            painter.fillPath(f_path, QColor("#e5e5e5" if slide.theme == "light" else "#1a1a1f"))
            pf = QFont("Segoe UI")
            pf.setPixelSize(max(13, round(22 * ref)))
            painter.setFont(pf)
            painter.setPen(QColor("#777777"))
            painter.drawText(frame_rect, Qt.AlignmentFlag.AlignCenter, tr("wrapped_drop_hint"))

        # Bottom giant stat & subtitle
        bot_area = QRectF(pad, frame_rect.bottom() + 30 * ref, width - pad * 2, height - frame_rect.bottom() - pad - 30 * ref)
        _draw_wrapped_text_block(
            painter,
            bot_area,
            slide,
            ref,
            primary_col,
            secondary_col,
            draw_label=False,
            align_bottom=False,
        )

    # =========================================================================
    # TEMPLATE 3: MAGNIFIER / LOUPE CALLOUT (Draggable Target + Zoom Circle!)
    # =========================================================================
    elif slide.template == "magnifier":
        photo_rect = QRectF(0.0, 0.0, width, height)
        hits.photo_rect = photo_rect
        p_path = QPainterPath()
        p_path.addRect(photo_rect)

        if main_qimg is not None and not main_qimg.isNull():
            _draw_cover_image_in_path(
                painter,
                photo_rect,
                p_path,
                main_qimg,
                slide.offset_x,
                slide.offset_y,
                slide.scale,
                slide.rotation,
            )
            _draw_text_scrim(painter, photo_rect, slide, main_qimg)
        elif not is_export:
            painter.fillRect(photo_rect, QColor("#101014"))

        # Magnifier geometry
        tx = clamp(slide.loupe_target_x, 0.04, 0.96) * width
        ty = clamp(slide.loupe_target_y, 0.04, 0.96) * height
        lx = clamp(slide.loupe_pos_x, 0.14, 0.86) * width
        ly = clamp(slide.loupe_pos_y, 0.14, 0.86) * height
        l_rad = clamp(slide.loupe_radius, 0.09, 0.28) * width
        t_rad = max(10.0 * ref, 16.0 * ref)

        hits.target_center = QPointF(tx, ty)
        hits.target_radius_px = t_rad
        hits.loupe_center = QPointF(lx, ly)
        hits.loupe_radius_px = l_rad

        # Connecting line from edge of target ring to edge of loupe ring
        dx, dy = lx - tx, ly - ty
        dist = math.hypot(dx, dy)
        ring_pen = QPen(QColor("#ffffff"), max(1.8, 2.4 * ref))
        if dist > (l_rad + t_rad + 4.0):
            ux, uy = dx / dist, dy / dist
            painter.setPen(ring_pen)
            painter.drawLine(
                QPointF(tx + ux * t_rad, ty + uy * t_rad),
                QPointF(lx - ux * l_rad, ly - uy * l_rad),
            )

        # Target small circle
        painter.setPen(ring_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(tx, ty), t_rad, t_rad)

        # Magnified circular loupe view
        loupe_path = QPainterPath()
        loupe_path.addEllipse(QPointF(lx, ly), l_rad, l_rad)
        painter.save()
        painter.setClipPath(loupe_path)
        painter.fillPath(loupe_path, QColor("#050508"))

        if main_qimg is not None and not main_qimg.isNull():
            nat_w = max(1.0, float(main_qimg.width()))
            nat_h = max(1.0, float(main_qimg.height()))
            base_scale = max(width / nat_w, height / nat_h)
            img_scale = base_scale * max(0.2, slide.scale)
            img_cx = width / 2.0 + slide.offset_x * width
            img_cy = height / 2.0 + slide.offset_y * height
            # Map canvas target (tx, ty) to source image pixel coordinates
            src_x = (tx - img_cx) / img_scale + nat_w / 2.0
            src_y = (ty - img_cy) / img_scale + nat_h / 2.0
            zoom = clamp(slide.loupe_zoom, 2.0, 24.0)
            sample_half = l_rad / (img_scale * zoom)
            src_rect = QRectF(
                src_x - sample_half,
                src_y - sample_half,
                sample_half * 2.0,
                sample_half * 2.0,
            )
            dst_rect = QRectF(lx - l_rad, ly - l_rad, l_rad * 2.0, l_rad * 2.0)
            painter.drawImage(dst_rect, main_qimg, src_rect)
        painter.restore()

        # Loupe outer ring + tiny inner center ring
        painter.setPen(ring_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(lx, ly), l_rad, l_rad)
        painter.drawEllipse(QPointF(lx, ly), max(12.0 * ref, l_rad * 0.16), max(12.0 * ref, l_rad * 0.16))

        # Optional catalog label beside the loupe
        if slide.loupe_label.strip():
            lf = QFont(slide.font_family)
            lf.setPixelSize(max(13, round(30 * ref)))
            lf.setWeight(QFont.Weight.DemiBold)
            painter.setFont(lf)
            painter.setPen(QColor("#ffffff"))
            fm = QFontMetricsF(lf)
            lw = fm.horizontalAdvance(slide.loupe_label.strip()) + 12 * ref
            lh = fm.height() + 6 * ref
            if lx < width * 0.55:
                lbl_x = min(width - pad - lw, lx + l_rad + 18 * ref)
            else:
                lbl_x = max(pad, lx - l_rad - 18 * ref - lw)
            painter.drawText(
                QRectF(lbl_x, ly - lh / 2.0, lw, lh),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                slide.loupe_label.strip(),
            )

        _draw_kicker(pad)
        text_area = QRectF(pad, height * 0.52, width - pad * 2, height * 0.48 - pad)
        _draw_wrapped_text_block(
            painter, text_area, slide, ref, QColor("#ffffff"), QColor(255, 255, 255, 205), align_bottom=True
        )

    # =========================================================================
    # TEMPLATE 4: STACKED BANNER CARDS (2 or 3 rows + optional Gear PNG overlay)
    # =========================================================================
    elif slide.template == "cards":
        y_cur = _draw_kicker(pad)
        if slide.label_above.strip():
            hf = QFont(slide.font_family)
            hf.setPixelSize(max(20, round(64 * ref)))
            hf.setWeight(QFont.Weight.Bold)
            painter.setFont(hf)
            painter.setPen(primary_col)
            fm = QFontMetricsF(hf)
            hh = fm.height()
            painter.drawText(
                QRectF(pad, y_cur, width - pad * 2, hh + 8 * ref),
                int(_qt_align(slide.text_align) | Qt.AlignmentFlag.AlignVCenter),
                slide.label_above.strip(),
            )
            y_cur += hh + 24 * ref

        cards = slide.cards[:5] if slide.cards else [WrappedCardItem("c0")]
        n_cards = len(cards)
        gap_y = 18.0 * ref
        avail_h = max(120.0, height - y_cur - pad)
        card_h = (avail_h - gap_y * max(0, n_cards - 1)) / float(max(1, n_cards))
        rad = min(max(8.0, slide.corner_radius * ref), card_h * 0.25)

        for idx, card in enumerate(cards):
            has_gear = bool(card.gear_png_path and os.path.isfile(card.gear_png_path))
            left_shift = (95.0 * ref) if (has_gear and card.gear_side == "left") else 0.0
            crect = QRectF(
                pad + left_shift,
                y_cur + idx * (card_h + gap_y),
                width - pad * 2.0 - left_shift,
                card_h,
            )
            hits.card_rects.append(crect)
            cpath = QPainterPath()
            cpath.addRoundedRect(crect, rad, rad)

            cqimg = images_by_path.get(card.image.file_path) if card.image else None
            if cqimg is not None and not cqimg.isNull():
                _draw_cover_image_in_path(
                    painter, crect, cpath, cqimg, card.offset_x, card.offset_y, card.scale, card.rotation
                )
            else:
                painter.fillPath(cpath, QColor("#18181d"))

            # Bottom dark gradient inside each card for crisp white text
            grad = QLinearGradient(crect.left(), crect.bottom(), crect.left(), crect.top() + crect.height() * 0.25)
            grad.setColorAt(0.0, QColor(0, 0, 0, 200))
            grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.save()
            painter.setClipPath(cpath)
            painter.fillRect(crect, grad)
            painter.restore()

            # Optional Gear PNG overlay (camera / telescope / mount)
            if has_gear:
                g_qimg = images_by_path.get(card.gear_png_path)
                if g_qimg is None:
                    try:
                        g_qimg = pil_to_qimage(load_original_pil(card.gear_png_path))
                    except Exception:
                        g_qimg = None
                if g_qimg is not None and not g_qimg.isNull():
                    gh = card_h * 0.78
                    gw = gh * (g_qimg.width() / max(1.0, float(g_qimg.height())))
                    gw = min(gw, crect.width() * 0.42)
                    gh = gw * (g_qimg.height() / max(1.0, float(g_qimg.width())))
                    if card.gear_side == "right":
                        gx = crect.right() - gw - 16 * ref
                        gy = crect.center().y() - gh / 2.0
                    else:
                        gx = pad + 4 * ref
                        gy = crect.top() + (card_h - gh) * 0.35
                    painter.drawImage(QRectF(gx, gy, gw, gh), g_qimg)

            # Card text (Left: Title + Subtitle, Right: Stat)
            t_pad = 26.0 * ref
            tf = QFont(slide.font_family)
            tf.setPixelSize(max(15, round(40 * ref)))
            tf.setWeight(QFont.Weight.Bold)
            sf = QFont(slide.font_family)
            sf.setPixelSize(max(12, round(28 * ref)))
            sf.setWeight(QFont.Weight.Normal)

            sub_h = QFontMetricsF(sf).height() + 4 * ref if card.subtitle.strip() else 0.0
            title_h = QFontMetricsF(tf).height()

            painter.setFont(tf)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(
                QRectF(crect.x() + t_pad, crect.bottom() - t_pad - sub_h - title_h, crect.width() * 0.68, title_h + 6 * ref),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                card.title,
            )
            if card.subtitle.strip():
                painter.setFont(sf)
                painter.setPen(QColor(255, 255, 255, 215))
                painter.drawText(
                    QRectF(crect.x() + t_pad, crect.bottom() - t_pad - sub_h, crect.width() * 0.68, sub_h + 4 * ref),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                    card.subtitle,
                )
            if card.stat_right.strip():
                rf = QFont(slide.font_family)
                rf.setPixelSize(max(14, round(34 * ref)))
                rf.setWeight(QFont.Weight.Medium)
                painter.setFont(rf)
                painter.setPen(QColor("#ffffff"))
                painter.drawText(
                    QRectF(crect.x() + t_pad, crect.bottom() - t_pad - title_h, crect.width() - t_pad * 2, title_h + 6 * ref),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                    card.stat_right,
                )

    # =========================================================================
    # TEMPLATE 5: ADAPTIVE CATEGORY GRID (1..6 dynamic cards!)
    # =========================================================================
    elif slide.template == "grid_2x2":
        y_cur = _draw_kicker(pad)
        if slide.label_above.strip():
            hf = QFont(slide.font_family)
            hf.setPixelSize(max(20, round(64 * ref)))
            hf.setWeight(QFont.Weight.Bold)
            painter.setFont(hf)
            painter.setPen(primary_col)
            fm = QFontMetricsF(hf)
            hh = fm.height()
            painter.drawText(
                QRectF(pad, y_cur, width - pad * 2, hh + 8 * ref),
                int(_qt_align(slide.text_align) | Qt.AlignmentFlag.AlignVCenter),
                slide.label_above.strip(),
            )
            y_cur += hh + 24 * ref

        cards = list(slide.cards[:6]) if slide.cards else [WrappedCardItem("g0", title="Category 1")]
        n_c = len(cards)
        gap = 16.0 * ref
        avail_w = width - pad * 2.0
        avail_h = max(120.0, height - y_cur - pad)

        # Smart adaptive geometry for 1, 2, 3, 4, 5, or 6 categories!
        card_geoms: List[QRectF] = []
        if n_c == 1:
            card_geoms.append(QRectF(pad, y_cur, avail_w, avail_h))
        elif n_c == 2:
            cw = (avail_w - gap) / 2.0
            card_geoms.append(QRectF(pad, y_cur, cw, avail_h))
            card_geoms.append(QRectF(pad + cw + gap, y_cur, cw, avail_h))
        elif n_c == 3:
            cw = (avail_w - gap) / 2.0
            ch = (avail_h - gap) / 2.0
            card_geoms.append(QRectF(pad, y_cur, cw, ch))
            card_geoms.append(QRectF(pad + cw + gap, y_cur, cw, ch))
            card_geoms.append(QRectF(pad, y_cur + ch + gap, avail_w, ch))
        elif n_c == 4:
            cw = (avail_w - gap) / 2.0
            ch = (avail_h - gap) / 2.0
            for idx in range(4):
                r, c = idx // 2, idx % 2
                card_geoms.append(QRectF(pad + c * (cw + gap), y_cur + r * (ch + gap), cw, ch))
        else:
            # 5 or 6 cards: 2 columns x 3 rows (last card spans full width when n_c == 5!)
            cw = (avail_w - gap) / 2.0
            ch = (avail_h - gap * 2.0) / 3.0
            for idx in range(n_c):
                r, c = idx // 2, idx % 2
                if n_c == 5 and idx == 4:
                    card_geoms.append(QRectF(pad, y_cur + 2 * (ch + gap), avail_w, ch))
                else:
                    card_geoms.append(QRectF(pad + c * (cw + gap), y_cur + r * (ch + gap), cw, ch))

        for idx, (card, crect) in enumerate(zip(cards, card_geoms)):
            rad = min(max(8.0, slide.corner_radius * ref), min(crect.width(), crect.height()) * 0.2)
            hits.card_rects.append(crect)
            cpath = QPainterPath()
            cpath.addRoundedRect(crect, rad, rad)

            cqimg = images_by_path.get(card.image.file_path) if card.image else None
            if cqimg is not None and not cqimg.isNull():
                _draw_cover_image_in_path(
                    painter, crect, cpath, cqimg, card.offset_x, card.offset_y, card.scale, card.rotation
                )
                if not is_export:
                    cl = _compute_rect_clearance(
                        crect, float(cqimg.width()), float(cqimg.height()),
                        card.offset_x, card.offset_y, card.scale, card.rotation,
                    )
                    _draw_edge_fill_indicator(painter, crect, cpath, width, height, cl)
            else:
                painter.fillPath(cpath, QColor("#18181d"))

            grad = QLinearGradient(crect.left(), crect.bottom(), crect.left(), crect.top() + crect.height() * 0.35)
            grad.setColorAt(0.0, QColor(0, 0, 0, 210))
            grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.save()
            painter.setClipPath(cpath)
            painter.fillRect(crect, grad)
            painter.restore()

            t_pad = 22.0 * ref
            tf = QFont(slide.font_family)
            tf.setPixelSize(max(14, round(38 * ref)))
            tf.setWeight(QFont.Weight.Bold)
            sf = QFont(slide.font_family)
            sf.setPixelSize(max(11, round(24 * ref)))
            sf.setWeight(QFont.Weight.Normal)
            sub_h = QFontMetricsF(sf).height() + 4 * ref if card.subtitle.strip() else 0.0
            title_h = QFontMetricsF(tf).height()

            painter.setFont(tf)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(
                QRectF(crect.x() + t_pad, crect.bottom() - t_pad - sub_h - title_h, crect.width() - t_pad * 2, title_h + 6 * ref),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                card.title,
            )
            if card.subtitle.strip():
                painter.setFont(sf)
                painter.setPen(QColor(255, 255, 255, 215))
                painter.drawText(
                    QRectF(crect.x() + t_pad, crect.bottom() - t_pad - sub_h, crect.width() - t_pad * 2, sub_h + 4 * ref),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                    card.subtitle,
                )

    # =========================================================================
    # TEMPLATE 7: BEFORE & AFTER (Magic Post-Processing Split!)
    # =========================================================================
    elif slide.template == "before_after":
        y_cur = _draw_kicker(pad)
        if slide.label_above.strip():
            hf = QFont(slide.font_family)
            hf.setPixelSize(max(20, round(58 * ref)))
            hf.setWeight(QFont.Weight.Bold)
            painter.setFont(hf)
            painter.setPen(primary_col)
            fm = QFontMetricsF(hf)
            hh = fm.height()
            painter.drawText(
                QRectF(pad, y_cur, width - pad * 2, hh + 8 * ref),
                int(_qt_align(slide.text_align) | Qt.AlignmentFlag.AlignVCenter),
                slide.label_above.strip(),
            )
            y_cur += hh + 20 * ref

        cards = list(slide.cards[:2])
        while len(cards) < 2:
            cards.append(WrappedCardItem(f"ba{len(cards)}", title="BEFORE" if len(cards) == 0 else "AFTER"))

        box_h = height * 0.56
        box_rect = QRectF(pad, y_cur, width - pad * 2.0, box_h)
        gap = 12.0 * ref
        if slide.split_dir == "vertical":
            h_each = (box_rect.height() - gap) / 2.0
            rects_ba = [
                QRectF(box_rect.x(), box_rect.y(), box_rect.width(), h_each),
                QRectF(box_rect.x(), box_rect.y() + h_each + gap, box_rect.width(), h_each),
            ]
        else:
            w_each = (box_rect.width() - gap) / 2.0
            rects_ba = [
                QRectF(box_rect.x(), box_rect.y(), w_each, box_rect.height()),
                QRectF(box_rect.x() + w_each + gap, box_rect.y(), w_each, box_rect.height()),
            ]

        for idx, (card, crect) in enumerate(zip(cards, rects_ba)):
            rad = min(max(6.0, slide.corner_radius * ref), min(crect.width(), crect.height()) * 0.16)
            hits.card_rects.append(crect)
            cpath = QPainterPath()
            cpath.addRoundedRect(crect, rad, rad)
            cqimg = images_by_path.get(card.image.file_path) if card.image else None
            if cqimg is not None and not cqimg.isNull():
                _draw_cover_image_in_path(
                    painter, crect, cpath, cqimg, card.offset_x, card.offset_y, card.scale, card.rotation
                )
                if not is_export:
                    cl = _compute_rect_clearance(
                        crect, float(cqimg.width()), float(cqimg.height()),
                        card.offset_x, card.offset_y, card.scale, card.rotation,
                    )
                    _draw_edge_fill_indicator(painter, crect, cpath, width, height, cl)
            elif not is_export:
                painter.fillPath(cpath, QColor("#18181c"))
                pf = QFont("Segoe UI")
                pf.setPixelSize(max(12, round(20 * ref)))
                painter.setFont(pf)
                painter.setPen(QColor("#666666"))
                painter.drawText(crect, Qt.AlignmentFlag.AlignCenter, tr("wrapped_drop_hint"))

            # Minimal B&W BEFORE / AFTER pill badge
            badge_txt = card.title.strip() or ("BEFORE" if idx == 0 else "AFTER")
            bf = QFont(slide.font_family)
            bf.setPixelSize(max(11, round(20 * ref)))
            bf.setBold(True)
            fm = QFontMetricsF(bf)
            bw = fm.horizontalAdvance(badge_txt) + 22 * ref
            bh = fm.height() + 10 * ref
            brect = QRectF(crect.x() + 14 * ref, crect.top() + 14 * ref, bw, bh)
            bpath = QPainterPath()
            bpath.addRoundedRect(brect, bh / 2.0, bh / 2.0)
            painter.fillPath(bpath, QColor(0, 0, 0, 185) if idx == 0 else QColor(255, 255, 255, 225))
            painter.setFont(bf)
            painter.setPen(QColor("#ffffff") if idx == 0 else QColor("#111111"))
            painter.drawText(brect, Qt.AlignmentFlag.AlignCenter, badge_txt)

        bot_area = QRectF(pad, box_rect.bottom() + 24 * ref, width - pad * 2, height - box_rect.bottom() - pad - 24 * ref)
        _draw_wrapped_text_block(
            painter, bot_area, slide, ref, primary_col, secondary_col, draw_label=False, align_bottom=False
        )

    # =========================================================================
    # TEMPLATE 6: MEGA COLLAGE WALL ("XX photos published")
    # =========================================================================
    elif slide.template == "mega_wall":
        y_cur = _draw_kicker(pad)
        if slide.label_above.strip():
            hf = QFont(slide.font_family)
            hf.setPixelSize(max(20, round(64 * ref)))
            hf.setWeight(QFont.Weight.Bold)
            painter.setFont(hf)
            painter.setPen(primary_col)
            fm = QFontMetricsF(hf)
            hh = fm.height()
            painter.drawText(
                QRectF(pad, y_cur, width - pad * 2, hh + 8 * ref),
                int(_qt_align(slide.text_align) | Qt.AlignmentFlag.AlignVCenter),
                slide.label_above.strip(),
            )
            y_cur += hh + 20 * ref

        wall_rect = QRectF(pad, y_cur, width - pad * 2.0, max(80.0, height - y_cur - pad))
        hits.photo_rect = wall_rect
        n_imgs = len(slide.wall_images)

        if n_imgs == 0:
            if not is_export:
                tpath = QPainterPath()
                tpath.addRoundedRect(wall_rect, 14.0 * ref, 14.0 * ref)
                painter.fillPath(tpath, QColor("#e5e5e5" if slide.theme == "light" else "#18181c"))
                pf = QFont("Segoe UI")
                pf.setPixelSize(max(13, round(22 * ref)))
                painter.setFont(pf)
                painter.setPen(QColor("#777777"))
                painter.drawText(wall_rect, Qt.AlignmentFlag.AlignCenter, tr("wrapped_drop_multi_hint"))
        elif n_imgs == 1:
            # Support dropping a single finished Mosaic / Slice / Bento photo seamlessly!
            tpath = QPainterPath()
            rad = min(18.0 * ref, min(wall_rect.width(), wall_rect.height()) * 0.1)
            tpath.addRoundedRect(wall_rect, rad, rad)
            wq = images_by_path.get(slide.wall_images[0].file_path)
            if wq is not None and not wq.isNull():
                _draw_cover_image_in_path(
                    painter, wall_rect, tpath, wq,
                    slide.offset_x, slide.offset_y, slide.scale, slide.rotation,
                )
                if not is_export:
                    cl = _compute_rect_clearance(
                        wall_rect, float(wq.width()), float(wq.height()),
                        slide.offset_x, slide.offset_y, slide.scale, slide.rotation,
                    )
                    _draw_edge_fill_indicator(painter, wall_rect, tpath, width, height, cl)
        else:
            gap = 8.0 * ref
            if slide.wall_bento:
                # Randomized Dynamic Bento Wall!
                rng = random.Random(slide.wall_seed)
                tile_rects = _bsp_bento_rects(n_imgs, wall_rect, gap, rng)
            else:
                cols = max(1, min(6, math.ceil(math.sqrt(n_imgs * 0.9))))
                rows = max(1, math.ceil(n_imgs / float(cols)))
                cw = (wall_rect.width() - gap * (cols - 1)) / float(cols)
                ch = (wall_rect.height() - gap * (rows - 1)) / float(rows)
                tile_rects = [
                    QRectF(
                        wall_rect.x() + (idx % cols) * (cw + gap),
                        wall_rect.y() + (idx // cols) * (ch + gap),
                        cw,
                        ch,
                    )
                    for idx in range(n_imgs)
                ]

            for wi, tr_rect in zip(slide.wall_images, tile_rects):
                rad = min(10.0 * ref, min(tr_rect.width(), tr_rect.height()) * 0.2)
                tpath = QPainterPath()
                tpath.addRoundedRect(tr_rect, rad, rad)
                wq = images_by_path.get(wi.file_path)
                if wq is not None and not wq.isNull():
                    _draw_cover_image_in_path(painter, tr_rect, tpath, wq)

    if watermark_layer is not None:
        wm_img, wm_rect = watermark_layer
        painter.drawImage(wm_rect, wm_img)

    painter.restore()
    return hits


def export_wrapped_deck(
    output_path: str,
    slide_width: int,
    slide_height: int,
    slides: List[WrappedSlide],
    watermark_layer: Optional[Tuple[QImage, QRectF]],
    fmt: str,
    jpeg_quality: int,
    adjustments: Optional[ColorAdjustments] = None,
    adjustments_by_path: Optional[Dict[str, ColorAdjustments]] = None,
    wechat_stitch: bool = False,
    wechat_per_strip: int = 5,
    wechat_gap: int = 0,
    strip_groups: Optional[List[List[WrappedSlide]]] = None,
) -> List[str]:
    """
    Exports the entire Astro Wrapped deck from ORIGINAL full-resolution files.
    - When `wechat_stitch=False`: exports 1 file per slide (`base_1.jpg`, `base_2.jpg`, ...).
    - When `wechat_stitch=True`:
      - If `strip_groups` is provided, each group (with any number of slides!) is stitched
        vertically into its own long image (`base_1.jpg`, `base_2.jpg`, `base_3.jpg`, ...).
      - Otherwise falls back to chunking every `wechat_per_strip` slides.
    """
    from .exporter import _save_pil_image

    if not slides and not strip_groups:
        raise RuntimeError("No slides in Wrapped deck to export.")

    # Cache loaded full-res QImages across slides so shared photos load only once
    full_cache: Dict[str, QImage] = {}

    def _ensure_img(fp: str) -> None:
        if fp and os.path.isfile(fp) and fp not in full_cache:
            pil = load_original_pil(fp)
            eff_adj = (
                adjustments_by_path.get(fp)
                if adjustments_by_path is not None
                else adjustments
            )
            if eff_adj is not None and not eff_adj.is_identity():
                pil = apply_adjustments_pil(pil, eff_adj)
            full_cache[fp] = pil_to_qimage(pil)

    def _render_slide_pil(slide: WrappedSlide) -> Image.Image:
        if slide.image:
            _ensure_img(slide.image.file_path)
        for c in slide.cards:
            if c.image:
                _ensure_img(c.image.file_path)
            if c.gear_png_path and os.path.isfile(c.gear_png_path) and c.gear_png_path not in full_cache:
                full_cache[c.gear_png_path] = pil_to_qimage(load_original_pil(c.gear_png_path))
        for wi in slide.wall_images:
            _ensure_img(wi.file_path)

        canvas = QImage(slide_width, slide_height, QImage.Format.Format_RGBA8888)
        canvas.fill(QColor("#ffffff" if slide.theme == "light" else (slide.bg_color or "#000000")))
        painter = QPainter(canvas)
        render_wrapped_slide_to_painter(
            painter=painter,
            width=float(slide_width),
            height=float(slide_height),
            slide=slide,
            images_by_path=full_cache,
            is_export=True,
            watermark_layer=watermark_layer,
        )
        painter.end()
        return qimage_to_pil(canvas)

    base, ext = os.path.splitext(output_path)
    saved_paths: List[str] = []

    if not wechat_stitch:
        rendered_pils = [_render_slide_pil(s) for s in slides]
        for idx, pil_img in enumerate(rendered_pils):
            p = f"{base}_{idx + 1}{ext}"
            _save_pil_image(pil_img, p, fmt, jpeg_quality)
            saved_paths.append(p)
        return saved_paths

    # WeChat Vertical Long-Strip Stitching (_1, _2, _3, ...)
    gap = max(0, int(wechat_gap))
    if strip_groups is not None:
        groups = [g for g in strip_groups if g]
    else:
        per_strip = max(1, min(20, int(wechat_per_strip)))
        groups = [slides[start : start + per_strip] for start in range(0, len(slides), per_strip)]

    if not groups:
        raise RuntimeError("No slides in any WeChat strip to export.")

    for strip_idx, group in enumerate(groups, start=1):
        chunk = [_render_slide_pil(s) for s in group]
        total_h = sum(im.height for im in chunk) + gap * max(0, len(chunk) - 1)
        stitched = Image.new("RGBA", (slide_width, total_h), (0, 0, 0, 255))
        y = 0
        for im in chunk:
            stitched.paste(im.convert("RGBA"), (0, y))
            y += im.height + gap
        p = f"{base}_{strip_idx}{ext}"
        _save_pil_image(stitched, p, fmt, jpeg_quality)
        saved_paths.append(p)

    return saved_paths
