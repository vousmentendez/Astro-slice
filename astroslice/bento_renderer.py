from __future__ import annotations

import math
import os
import random
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from .adjustments import ColorAdjustments, apply_adjustments_pil
from .background import paint_canvas_background
from .geometry import clamp
from .i18n import tr
from .image_utils import load_original_pil, pil_to_qimage, qimage_to_pil
from .models import BentoSettings, BentoSlot

MAX_BENTO_SLOTS = 500


def create_default_bento_slots(count: int = 36) -> List[BentoSlot]:
    return [BentoSlot(slot_id=f"bento-{i + 1}") for i in range(count)]


def ensure_bento_slots(slots: List[BentoSlot], needed: int) -> None:
    target = min(MAX_BENTO_SLOTS, max(1, needed))
    while len(slots) < target:
        slots.append(BentoSlot(slot_id=f"bento-{len(slots) + 1}"))


def active_bento_slot_count(settings: BentoSettings) -> int:
    if settings.style == "bento":
        return max(2, min(MAX_BENTO_SLOTS, int(settings.bento_count)))
    return max(1, min(MAX_BENTO_SLOTS, int(settings.rows) * int(settings.cols)))


def _bsp_bento_rects(
    count: int,
    rect: QRectF,
    gap: float,
    rng: random.Random,
) -> List[QRectF]:
    """Recursively partitions `rect` into `count` dynamic magazine/Bento tiles with crisp uniform gaps."""
    if count <= 1:
        return [rect]

    # Pick a clean asymmetric split (e.g. 1 vs rest, or ~40/60) so 1-2 hero nebulae stand out!
    if count == 2:
        left_n = 1
        ratio = rng.choice([0.38, 0.5, 0.62])
    elif count == 3:
        left_n = 1
        ratio = rng.choice([0.54, 0.60])
    else:
        left_n = max(1, min(count - 1, round(count * rng.uniform(0.32, 0.55))))
        ratio = left_n / float(count)
        ratio = max(0.32, min(0.68, ratio + rng.uniform(-0.08, 0.08)))

    right_n = count - left_n
    split_vertical = rect.width() >= rect.height() * 0.92

    if split_vertical:
        avail_w = max(4.0, rect.width() - gap)
        w1 = avail_w * ratio
        r1 = QRectF(rect.x(), rect.y(), w1, rect.height())
        r2 = QRectF(rect.x() + w1 + gap, rect.y(), avail_w - w1, rect.height())
    else:
        avail_h = max(4.0, rect.height() - gap)
        h1 = avail_h * ratio
        r1 = QRectF(rect.x(), rect.y(), rect.width(), h1)
        r2 = QRectF(rect.x(), rect.y() + h1 + gap, rect.width(), avail_h - h1)

    # Randomly swap big/small side on shuffle
    if rng.random() < 0.5:
        return _bsp_bento_rects(left_n, r1, gap, rng) + _bsp_bento_rects(right_n, r2, gap, rng)
    return _bsp_bento_rects(right_n, r2, gap, rng) + _bsp_bento_rects(left_n, r1, gap, rng)


def compute_bento_rects(
    width: float, height: float, settings: BentoSettings
) -> List[QRectF]:
    ref = max(width, height) / 1920.0
    pad = max(0.0, settings.outer_padding * ref)
    gap = max(0.0, settings.gap * ref)

    inner = QRectF(pad, pad, max(20.0, width - pad * 2.0), max(20.0, height - pad * 2.0))

    if settings.style == "bento":
        n = active_bento_slot_count(settings)
        rng = random.Random(settings.bento_seed)
        rects = _bsp_bento_rects(n, inner, gap, rng)
        # Put largest tile first (#1 Hero) so slot #1 is always the showcase nebula!
        rects.sort(key=lambda r: r.width() * r.height(), reverse=True)
        return rects

    # Classic Equal Grid (rows x cols)
    rows = max(1, min(20, int(settings.rows)))
    cols = max(1, min(25, int(settings.cols)))
    cell_w = max(8.0, (inner.width() - gap * (cols - 1)) / float(cols))
    cell_h = max(8.0, (inner.height() - gap * (rows - 1)) / float(rows))

    rects: List[QRectF] = []
    for r in range(rows):
        for c in range(cols):
            rects.append(
                QRectF(
                    inner.x() + c * (cell_w + gap),
                    inner.y() + r * (cell_h + gap),
                    cell_w,
                    cell_h,
                )
            )
    return rects


def render_bento_to_painter(
    painter: QPainter,
    width: float,
    height: float,
    settings: BentoSettings,
    slots: List[BentoSlot],
    images_by_path: Dict[str, QImage],
    pixmaps_cache: Optional[Dict[str, QPixmap]] = None,
    is_export: bool = False,
    selected_index: Optional[int] = None,
    hovered_drop_index: Optional[int] = None,
    watermark_layer: Optional[Tuple[QImage, QRectF]] = None,
) -> List[QRectF]:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    n = active_bento_slot_count(settings)
    loaded_paths = [s.image.file_path for s in slots[:n] if s.image is not None]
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

    rects = compute_bento_rects(width, height, settings)
    ref = max(width, height) / 1920.0
    radius = max(0.0, settings.corner_radius * ref)

    edge_tol = max(6.0, max(width, height) * 0.0055)
    for i, rect in enumerate(rects):
        if i >= len(slots):
            break
        slot = slots[i]
        clip_path = QPainterPath()
        if radius > 0.5:
            r_clamped = min(radius, rect.width() * 0.45, rect.height() * 0.45)
            clip_path.addRoundedRect(rect, r_clamped, r_clamped)
        else:
            clip_path.addRect(rect)

        qimg = images_by_path.get(slot.image.file_path) if slot.image else None
        clearance: Optional[float] = None

        if qimg is not None and not qimg.isNull():
            painter.save()
            painter.setClipPath(clip_path)

            nat_w = float(qimg.width())
            nat_h = float(qimg.height())
            base_scale = max(rect.width() / nat_w, rect.height() / nat_h)
            final_scale = base_scale * slot.scale
            draw_w = nat_w * final_scale
            draw_h = nat_h * final_scale

            cx = rect.center().x() + slot.offset_x * rect.width()
            cy = rect.center().y() + slot.offset_y * rect.height()

            painter.translate(cx, cy)
            if slot.rotation != 0.0:
                painter.rotate(slot.rotation)
            painter.drawImage(QRectF(-draw_w / 2.0, -draw_h / 2.0, draw_w, draw_h), qimg)
            painter.restore()

            if not is_export:
                half_w = draw_w / 2.0
                half_h = draw_h / 2.0
                rad_a = math.radians(-slot.rotation)
                cos_r, sin_r = math.cos(rad_a), math.sin(rad_a)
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
                    c_val = min(half_w - abs(lx), half_h - abs(ly))
                    if c_val < min_cl:
                        min_cl = c_val
                clearance = min_cl
        elif not is_export:
            painter.fillPath(clip_path, QColor("#181818" if i % 2 == 0 else "#1d1d1d"))
            font = QFont("Segoe UI")
            font.setPixelSize(max(14, min(32, round(min(rect.width(), rect.height()) * 0.16))))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#d4d4d4" if selected_index == i else "#525252"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"#{i + 1}")

        if not is_export and hovered_drop_index == i:
            painter.fillPath(clip_path, QColor(255, 255, 255, 45))

        if not is_export:
            is_sel = selected_index == i
            is_unfilled = clearance is not None and clearance < -1.5
            is_touching = clearance is not None and -1.5 <= clearance <= edge_tol

            if is_unfilled:
                pen = QPen(QColor("#f59e0b"), max(3.0, max(width, height) * 0.0028), Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(clip_path)

                badge_txt = tr("slice_unfilled_tip")
                bf = QFont("Segoe UI")
                bf.setPixelSize(max(11, round(min(width, height) * 0.015)))
                bf.setBold(True)
                fm = QFontMetricsF(bf)
                bw = fm.horizontalAdvance(badge_txt) + 16.0
                bh = fm.height() + 8.0
                bx = clamp(rect.center().x() - bw / 2.0, 6.0, width - bw - 6.0)
                by = clamp(rect.center().y() - bh / 2.0, 6.0, height - bh - 6.0)
                pill_rect = QRectF(bx, by, bw, bh)
                pp = QPainterPath()
                pp.addRoundedRect(pill_rect, bh / 2.0, bh / 2.0)
                painter.fillPath(pp, QColor(120, 53, 15, 225))
                painter.setPen(QPen(QColor("#f59e0b"), 1.2))
                painter.drawPath(pp)
                painter.setFont(bf)
                painter.setPen(QColor("#fef3c7"))
                painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, badge_txt)
            elif is_sel and is_touching:
                pen = QPen(QColor("#38bdf8"), max(3.5, max(width, height) * 0.0032))
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(clip_path)
            elif is_sel:
                pen = QPen(QColor("#ffffff"), max(2.5, max(width, height) * 0.0024))
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(clip_path)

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

    if watermark_layer is not None:
        wm_img, wm_rect = watermark_layer
        painter.drawImage(wm_rect, wm_img)

    painter.restore()
    return rects


def export_bento(
    output_path: str,
    width: int,
    height: int,
    settings: BentoSettings,
    slots: List[BentoSlot],
    watermark_layer: Optional[Tuple[QImage, QRectF]],
    fmt: str,
    jpeg_quality: int,
    carousel_splits: int = 1,
    adjustments: Optional[ColorAdjustments] = None,
    adjustments_by_path: Optional[Dict[str, ColorAdjustments]] = None,
) -> List[str]:
    """Renders the Classic / Bento Grid directly from ORIGINAL high-res JPG/PNG/TIFF files."""
    from .exporter import save_pil_with_splits

    n = active_bento_slot_count(settings)
    full_images: Dict[str, QImage] = {}
    for slot in slots[:n]:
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
    canvas.fill(QColor(settings.background_color or "#0c0c0e"))

    painter = QPainter(canvas)
    render_bento_to_painter(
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
