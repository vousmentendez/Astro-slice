from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTransform,
)

from .adjustments import ColorAdjustments, apply_adjustments_pil
from .background import paint_canvas_background
from .geometry import clamp
from .i18n import tr
from .image_utils import load_original_pil, pil_to_qimage, qimage_to_pil
from .models import SummarySettings, SummarySlot

# Iconic alternating left/right numeral rhythm matching the reference 01..12 poster
DEFAULT_NUMBER_SIDES = [
    "left", "left", "right",
    "left", "right", "right",
    "left", "left", "right",
    "left", "right", "left",
]


def create_default_summary_slots(count: int = 12) -> List[SummarySlot]:
    return [
        SummarySlot(
            slot_id=f"sum-{i + 1}",
            number_text=f"{i + 1:02d}",
            number_side=DEFAULT_NUMBER_SIDES[i % len(DEFAULT_NUMBER_SIDES)],
        )
        for i in range(count)
    ]


@dataclass
class SummarySlotGeometry:
    index: int
    cell_rect: QRectF
    photo_rect: QRectF
    number_path: QPainterPath
    unified_clip: QPainterPath


def compute_summary_geometries(
    width: float,
    height: float,
    settings: SummarySettings,
    slots: List[SummarySlot],
) -> Tuple[QRectF, List[SummarySlotGeometry]]:
    """
    Computes the header title rect and exact vector QPainterPath masks for each numbered slot (01..N).
    Each slot merges a giant condensed bold numeral ('01'..'12') with its adjacent photo rectangle
    into one seamless typographic clipping mask.
    """
    n = max(1, min(len(slots), settings.slot_count))
    cols = max(1, min(4, settings.columns))
    rows = max(1, math.ceil(n / cols))

    ref = width / 1920.0
    pad_x = width * 0.036
    pad_bottom = height * 0.042
    gap_x = max(8.0, settings.cell_gap * ref * 1.15)
    gap_y = max(8.0, settings.cell_gap * ref * 1.10)

    if settings.show_title and settings.title_text.strip():
        header_h = max(height * 0.12, settings.title_size * ref * 1.45)
        title_rect = QRectF(pad_x, height * 0.015, width - pad_x * 2.0, header_h * 0.88)
        grid_top = header_h + height * 0.012
    else:
        title_rect = QRectF()
        grid_top = height * 0.04

    grid_w = max(40.0, width - pad_x * 2.0)
    grid_h = max(40.0, height - grid_top - pad_bottom)

    cell_w = (grid_w - gap_x * (cols - 1)) / float(cols)
    cell_h = (grid_h - gap_y * (rows - 1)) / float(rows)

    geoms: List[SummarySlotGeometry] = []
    # Build numeral vector paths using a large reference font then scale tightly to cell_h
    num_font = QFont(settings.number_font_family)
    num_font.setPixelSize(200)
    num_font.setBold(True)
    num_font.setStretch(QFont.Stretch.Condensed)

    for i in range(n):
        r = i // cols
        c = i % cols
        cx = pad_x + c * (cell_w + gap_x)
        cy = grid_top + r * (cell_h + gap_y)
        cell_rect = QRectF(cx, cy, cell_w, cell_h)

        slot = slots[i]
        raw_path = QPainterPath()
        raw_path.addText(0.0, 0.0, num_font, slot.number_text)
        rb = raw_path.boundingRect()

        # Scale numeral so its exact height == cell_h, and width <= 42% of cell_w
        if rb.height() > 1e-3 and rb.width() > 1e-3:
            sy = cell_h / rb.height()
            max_num_w = cell_w * 0.42
            sx = min(sy * 0.92, max_num_w / rb.width())
            scaled_w = rb.width() * sx

            # Overlap photo rect slightly into the inner 14% of the numeral for the iconic fused look
            overlap = scaled_w * 0.14
            photo_w = max(20.0, cell_w - scaled_w + overlap)

            if slot.number_side == "right":
                photo_rect = QRectF(cx, cy, photo_w, cell_h)
                tx = cx + cell_w - scaled_w - rb.left() * sx
            else:
                photo_rect = QRectF(cx + cell_w - photo_w, cy, photo_w, cell_h)
                tx = cx - rb.left() * sx

            ty = cy - rb.top() * sy
            tf = QTransform()
            tf.translate(tx, ty)
            tf.scale(sx, sy)
            num_path = tf.map(raw_path)
        else:
            photo_rect = QRectF(cell_rect)
            num_path = QPainterPath()

        rect_path = QPainterPath()
        rect_path.addRect(photo_rect)
        unified = rect_path.united(num_path)

        geoms.append(
            SummarySlotGeometry(
                index=i,
                cell_rect=cell_rect,
                photo_rect=photo_rect,
                number_path=num_path,
                unified_clip=unified,
            )
        )

    return title_rect, geoms


def render_summary_to_painter(
    painter: QPainter,
    width: float,
    height: float,
    settings: SummarySettings,
    slots: List[SummarySlot],
    images_by_path: Dict[str, QImage],
    pixmaps_cache: Optional[Dict[str, QPixmap]] = None,
    is_export: bool = False,
    selected_index: Optional[int] = None,
    hovered_drop_index: Optional[int] = None,
    watermark_layer: Optional[Tuple[QImage, QRectF]] = None,
) -> List[SummarySlotGeometry]:
    """Renders the complete Year-End Summary layout cleanly for both preview & 8K export."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    loaded_paths = [
        s.image.file_path for s in slots[: settings.slot_count] if s.image is not None
    ]
    paint_canvas_background(
        painter,
        width,
        height,
        settings.bg_mode,
        settings.background_color,
        settings.bg_blur,
        settings.bg_dim,
        loaded_paths,
        pixmaps_cache=pixmaps_cache,
    )

    title_rect, geoms = compute_summary_geometries(width, height, settings, slots)

    # Header Title
    if settings.show_title and settings.title_text.strip() and not title_rect.isEmpty():
        ref = width / 1920.0
        t_font = QFont(settings.title_font_family)
        t_font.setPixelSize(max(18, round(settings.title_size * ref)))
        t_font.setBold(True)
        painter.setFont(t_font)
        painter.setPen(QColor(settings.title_color or "#ffffff"))
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, settings.title_text.strip())

    # Draw each numbered slot
    shade_alpha = round(max(0, min(85, settings.number_shade)) * 2.55)
    edge_tol = max(6.0, max(width, height) * 0.0055)

    for geom in geoms:
        i = geom.index
        slot = slots[i]
        cell = geom.cell_rect
        qimg = images_by_path.get(slot.image.file_path) if slot.image else None
        clearance: Optional[float] = None

        if qimg is not None and not qimg.isNull():
            painter.save()
            painter.setClipPath(geom.unified_clip)

            nat_w = float(qimg.width())
            nat_h = float(qimg.height())
            base_scale = max(cell.width() / nat_w, cell.height() / nat_h)
            final_scale = base_scale * slot.scale
            draw_w = nat_w * final_scale
            draw_h = nat_h * final_scale

            cx = cell.center().x() + slot.offset_x * cell.width()
            cy = cell.center().y() + slot.offset_y * cell.height()

            painter.translate(cx, cy)
            if slot.rotation != 0.0:
                painter.rotate(slot.rotation)
            painter.drawImage(QRectF(-draw_w / 2.0, -draw_h / 2.0, draw_w, draw_h), qimg)
            painter.restore()

            if not is_export:
                half_w = draw_w / 2.0
                half_h = draw_h / 2.0
                rad = math.radians(-slot.rotation)
                cos_r = math.cos(rad)
                sin_r = math.sin(rad)
                min_cl = 1e9
                for px, py in (
                    (cell.left(), cell.top()),
                    (cell.right(), cell.top()),
                    (cell.right(), cell.bottom()),
                    (cell.left(), cell.bottom()),
                ):
                    dx = px - cx
                    dy = py - cy
                    lx = dx * cos_r - dy * sin_r
                    ly = dx * sin_r + dy * cos_r
                    c_val = min(half_w - abs(lx), half_h - abs(ly))
                    if c_val < min_cl:
                        min_cl = c_val
                clearance = min_cl

            # Subtle dark shade on the numeral wing so digits 01..12 stay super crisp & legible
            if shade_alpha > 0 and not geom.number_path.isEmpty():
                rect_p = QPainterPath()
                rect_p.addRect(geom.photo_rect)
                digit_wing = geom.number_path.subtracted(rect_p)
                painter.fillPath(digit_wing, QColor(0, 0, 0, shade_alpha))
        elif not is_export:
            # Clean dark placeholder showing the giant numeral + photo box silhouette
            painter.fillPath(geom.unified_clip, QColor("#181818"))
            painter.fillPath(geom.number_path, QColor("#262626"))

        # Preview-only drag-over highlight
        if not is_export and hovered_drop_index == i:
            painter.fillPath(geom.unified_clip, QColor(255, 255, 255, 42))

        # Preview-only edge-fill & selection feedback (matches Diagonal Slice!)
        if not is_export:
            is_sel = selected_index == i
            is_unfilled = clearance is not None and clearance < -1.5
            is_touching = clearance is not None and -1.5 <= clearance <= edge_tol

            if is_unfilled:
                pen = QPen(
                    QColor("#f59e0b"),
                    max(3.0, max(width, height) * 0.0028),
                    Qt.PenStyle.DashLine,
                )
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(geom.unified_clip)

                # Speech-bubble warning pill
                badge_txt = tr("slice_unfilled_tip")
                bf = QFont("Segoe UI")
                bf.setPixelSize(max(11, round(min(width, height) * 0.015)))
                bf.setBold(True)
                fm = QFontMetricsF(bf)
                bw = fm.horizontalAdvance(badge_txt) + 16.0
                bh = fm.height() + 8.0
                bx = clamp(cell.center().x() - bw / 2.0, 6.0, width - bw - 6.0)
                by = clamp(cell.center().y() - bh / 2.0, 6.0, height - bh - 6.0)
                pill_rect = QRectF(bx, by, bw, bh)
                pill_path = QPainterPath()
                pill_path.addRoundedRect(pill_rect, bh / 2.0, bh / 2.0)
                painter.fillPath(pill_path, QColor(120, 53, 15, 225))
                painter.setPen(QPen(QColor("#f59e0b"), max(1.2, width * 0.001)))
                painter.drawPath(pill_path)
                painter.setFont(bf)
                painter.setPen(QColor("#fef3c7"))
                painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, badge_txt)
            elif is_sel and is_touching:
                # Electric blue edge-touch glow!
                pen = QPen(QColor("#38bdf8"), max(3.5, max(width, height) * 0.0032))
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(geom.unified_clip)
            elif is_sel:
                pen = QPen(QColor("#ffffff"), max(2.5, width * 0.0022))
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(geom.unified_clip)

    # Preview-only Instagram Carousel Split guides
    if not is_export:
        splits = max(1, min(10, int(settings.carousel_splits)))
        if splits > 1:
            split_pen = QPen(
                QColor(110, 215, 255, 185),
                max(2.0, max(width, height) * 0.0018),
                Qt.PenStyle.DashLine,
            )
            slide_w = width / float(splits)
            bf = QFont("Segoe UI")
            bf.setPixelSize(max(13, round(min(width, height) * 0.022)))
            bf.setBold(True)
            for k in range(splits):
                if k > 0:
                    sx = k * slide_w
                    painter.setPen(split_pen)
                    painter.drawLine(int(sx), 0, int(sx), int(height))
                painter.setFont(bf)
                painter.setPen(QColor(110, 215, 255, 215))
                painter.drawText(
                    QRectF(k * slide_w, max(8.0, height * 0.012), slide_w, 36.0),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    f"{k + 1}/{splits}",
                )

    # Composite watermark on top
    if watermark_layer is not None:
        wm_img, wm_rect = watermark_layer
        painter.drawImage(wm_rect, wm_img)

    painter.restore()
    return geoms


def export_summary(
    output_path: str,
    width: int,
    height: int,
    settings: SummarySettings,
    slots: List[SummarySlot],
    watermark_layer: Optional[Tuple[QImage, QRectF]],
    fmt: str,
    jpeg_quality: int,
    carousel_splits: int = 1,
    adjustments: Optional[ColorAdjustments] = None,
    adjustments_by_path: Optional[Dict[str, ColorAdjustments]] = None,
) -> List[str]:
    """Renders the Year-End Summary poster directly from ORIGINAL JPG/PNG/TIFF files."""
    from .exporter import save_pil_with_splits

    # Load full-resolution original images via Pillow (including 16-bit TIFF support!)
    full_images: Dict[str, QImage] = {}
    for slot in slots[: settings.slot_count]:
        if slot.image and os.path.isfile(slot.image.file_path):
            fp = slot.image.file_path
            if fp not in full_images:
                pil = load_original_pil(fp)
                eff_adj = (
                    adjustments_by_path.get(fp)
                    if adjustments_by_path is not None
                    else adjustments
                )
                if eff_adj is not None and not eff_adj.is_identity():
                    pil = apply_adjustments_pil(pil, eff_adj)
                full_images[fp] = pil_to_qimage(pil)

    canvas = QImage(width, height, QImage.Format.Format_RGBA8888)
    canvas.fill(QColor(settings.background_color or "#000000"))

    painter = QPainter(canvas)
    render_summary_to_painter(
        painter=painter,
        width=float(width),
        height=float(height),
        settings=settings,
        slots=slots,
        images_by_path=full_images,
        is_export=True,
        watermark_layer=watermark_layer,
    )
    painter.end()

    final_pil = qimage_to_pil(canvas)
    return save_pil_with_splits(final_pil, output_path, fmt, jpeg_quality, carousel_splits)
