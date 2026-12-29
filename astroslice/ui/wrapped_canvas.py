from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
)

from ..geometry import clamp
from ..i18n import tr
from ..image_utils import is_supported_image
from ..wrapped_models import (
    WrappedDeckSettings,
    WrappedSlide,
    get_wechat_strip_entries,
)
from ..wrapped_renderer import (
    WrappedHitRegions,
    get_wrapped_logical_dimensions,
    render_wrapped_slide_to_painter,
)


class WrappedCanvasView(QGraphicsView):
    """
    Interactive QGraphicsView for Astro Wrapped slides:
    - Single Slide mode OR live WeChat Multi-Strip Vertical Preview
    - In WeChat mode, renders a clickable B&W `+ Add Slide` card at the bottom of every strip!
    - Drag & drop photos onto main slide, individual cards, or Mega Wall
    - Double-click empty photo area to open file picker immediately
    - Drag to pan / mouse wheel to zoom inside main photo or any card
    - In Magnifier template: directly drag the Target Ring OR the Loupe Circle on canvas!
    """

    files_dropped = Signal(int, list)  # card_idx (-1 = main/wall), List[str]
    photo_double_clicked = Signal(int)  # card_idx (-1 = main/wall) -> opens file picker!
    slide_clicked_in_strip = Signal(int)  # global slide_idx when clicking inside WeChat vertical strip
    add_slide_clicked_in_strip = Signal()  # clicked "+ Add Slide" footer at bottom of strip
    photo_transformed = Signal(int, float, float, float)  # card_idx (-1=main), ox, oy, scale
    loupe_moved = Signal(str, float, float)  # 'target' | 'loupe', nx, ny
    card_clicked = Signal(int)
    zoom_scale_changed = Signal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setBackgroundBrush(QBrush(QColor("#121212")))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        self._deck_settings = WrappedDeckSettings()
        self._slides: List[WrappedSlide] = []
        self._selected_idx: int = 0
        self._slide: Optional[WrappedSlide] = None
        self._visible_entries: List[Tuple[int, WrappedSlide]] = []
        self._add_slide_rect: Optional[QRectF] = None
        self._scene_total_h: int = 0
        self._pixmaps: Dict[str, QPixmap] = {}
        self._qimages: Dict[str, QImage] = {}
        self._hits = WrappedHitRegions()
        self._last_dims: tuple[int, int] = (0, 0)

        self._zoom_mode: str = "fit"
        self._manual_scale: float = 1.0

        self._drag_kind: Optional[str] = None  # 'main' | 'card' | 'target' | 'loupe'
        self._drag_card_idx: int = -1
        self._drag_start = QPointF()
        self._drag_orig_ox: float = 0.0
        self._drag_orig_oy: float = 0.0

    def invalidate_qimage_cache(self) -> None:
        self._qimages.clear()

    def set_state(
        self,
        deck_settings: WrappedDeckSettings,
        slides_or_slide,
        pixmaps: Dict[str, QPixmap],
        selected_idx: int = 0,
    ) -> None:
        self._deck_settings = deck_settings
        if isinstance(slides_or_slide, list):
            self._slides = slides_or_slide
            self._selected_idx = (
                max(0, min(len(self._slides) - 1, selected_idx)) if self._slides else -1
            )
            self._slide = (
                self._slides[self._selected_idx]
                if 0 <= self._selected_idx < len(self._slides)
                else None
            )
        else:
            self._slide = slides_or_slide
            self._slides = [slides_or_slide] if slides_or_slide is not None else []
            self._selected_idx = 0 if self._slides else -1
        self._pixmaps = pixmaps

        # Convert needed pixmaps to QImage on demand for all visible slides
        for _gidx, sl in self._visible_strip_entries():
            needed: List[str] = []
            if sl.image:
                needed.append(sl.image.file_path)
            for c in sl.cards:
                if c.image:
                    needed.append(c.image.file_path)
                if c.gear_png_path:
                    needed.append(c.gear_png_path)
            for wi in sl.wall_images:
                needed.append(wi.file_path)
            for fp in needed:
                if fp in pixmaps and fp not in self._qimages:
                    self._qimages[fp] = pixmaps[fp].toImage()

        self.rebuild_scene()

    def _visible_strip_entries(self) -> List[Tuple[int, WrappedSlide]]:
        if not self._slides:
            return []
        if not self._deck_settings.wechat_stitch:
            if 0 <= self._selected_idx < len(self._slides):
                return [(self._selected_idx, self._slides[self._selected_idx])]
            return []
        return get_wechat_strip_entries(self._slides, self._deck_settings.active_strip_idx)

    def set_zoom_fit(self) -> None:
        self._zoom_mode = "fit"
        self._apply_zoom()

    def zoom_in(self) -> None:
        current = self.transform().m11()
        self._zoom_mode = "manual"
        self._manual_scale = clamp(current * 1.2, 0.05, 5.0)
        self._apply_zoom()

    def zoom_out(self) -> None:
        current = self.transform().m11()
        self._zoom_mode = "manual"
        self._manual_scale = clamp(current / 1.2, 0.05, 5.0)
        self._apply_zoom()

    def _apply_zoom(self) -> None:
        w, h = get_wrapped_logical_dimensions(self._deck_settings)
        if w <= 0 or h <= 0:
            return
        total_h = self._scene_total_h if self._scene_total_h > 0 else h
        if self._zoom_mode == "fit":
            margin = max(24.0, min(w, h) * 0.03)
            self.fitInView(
                QRectF(-margin, -margin, w + margin * 2, total_h + margin * 2),
                Qt.AspectRatioMode.KeepAspectRatio,
            )
        else:
            self.resetTransform()
            self.scale(self._manual_scale, self._manual_scale)
        self.zoom_scale_changed.emit(self.transform().m11())

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._zoom_mode == "fit":
            self._apply_zoom()

    def _render_add_slide_card(self, w: int, card_h: int) -> QImage:
        """Draws a crisp monochrome B&W minimalist '+ Add Slide' button card."""
        img = QImage(w, card_h, QImage.Format.Format_RGBA8888)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        pad = max(10.0, w * 0.015)
        rect = QRectF(pad, pad, w - pad * 2, card_h - pad * 2)
        p.setBrush(QColor("#171717"))
        pen = QPen(QColor("#525252"), max(2.5, w * 0.003), Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawRoundedRect(rect, max(12.0, w * 0.018), max(12.0, w * 0.018))

        f = QFont("Segoe UI")
        f.setPixelSize(max(24, round(w * 0.036)))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor("#e5e5e5"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr("wrapped_canvas_add_slide"))
        p.end()
        return img

    def rebuild_scene(self) -> None:
        w, h = get_wrapped_logical_dimensions(self._deck_settings)
        self._scene.clear()
        self._visible_entries = self._visible_strip_entries()
        self._add_slide_rect = None
        self._hits = WrappedHitRegions()

        if not self._deck_settings.wechat_stitch:
            self._scene_total_h = h
            self._scene.setSceneRect(QRectF(0, 0, w, h))
            if not self._visible_entries:
                return
            _gidx, sl = self._visible_entries[0]
            canvas_img = QImage(w, h, QImage.Format.Format_RGBA8888)
            painter = QPainter(canvas_img)
            self._hits = render_wrapped_slide_to_painter(
                painter=painter,
                width=float(w),
                height=float(h),
                slide=sl,
                images_by_path=self._qimages,
                pixmaps_cache=self._pixmaps,
                is_export=False,
            )
            painter.end()

            pix_item = QGraphicsPixmapItem(QPixmap.fromImage(canvas_img))
            pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            self._scene.addItem(pix_item)

            border = QGraphicsRectItem(QRectF(0, 0, w, h))
            border.setPen(QPen(QColor("#2c2c2c"), max(1.0, w * 0.0012)))
            border.setZValue(10)
            self._scene.addItem(border)
            dims = (w, h)
        else:
            # Live WeChat Vertical Long-Strip Preview + interactive '+ Add Slide' footer!
            n_slides = len(self._visible_entries)
            footer_h = max(140, round(h * (0.28 if n_slides == 0 else 0.16)))
            gap_above_footer = max(16, round(h * 0.018)) if n_slides > 0 else 0
            total_h = n_slides * h + gap_above_footer + footer_h
            self._scene_total_h = total_h
            self._scene.setSceneRect(QRectF(0, 0, w, total_h))

            for local_i, (global_i, sl) in enumerate(self._visible_entries):
                y_off = local_i * h
                s_img = QImage(w, h, QImage.Format.Format_RGBA8888)
                painter = QPainter(s_img)
                hits = render_wrapped_slide_to_painter(
                    painter=painter,
                    width=float(w),
                    height=float(h),
                    slide=sl,
                    images_by_path=self._qimages,
                    pixmaps_cache=self._pixmaps,
                    is_export=False,
                )
                painter.end()

                if global_i == self._selected_idx:
                    if hits.photo_rect is not None:
                        hits.photo_rect = hits.photo_rect.translated(0.0, float(y_off))
                    hits.card_rects = [r.translated(0.0, float(y_off)) for r in hits.card_rects]
                    if hits.loupe_center is not None:
                        hits.loupe_center = QPointF(hits.loupe_center.x(), hits.loupe_center.y() + y_off)
                    if hits.target_center is not None:
                        hits.target_center = QPointF(hits.target_center.x(), hits.target_center.y() + y_off)
                    self._hits = hits

                p_item = QGraphicsPixmapItem(QPixmap.fromImage(s_img))
                p_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                p_item.setPos(0, y_off)
                self._scene.addItem(p_item)

                outline = QGraphicsRectItem(QRectF(0, y_off, w, h))
                if global_i == self._selected_idx:
                    outline.setPen(QPen(QColor("#ffffff"), max(4.0, w * 0.005)))
                    outline.setZValue(20)
                else:
                    outline.setPen(
                        QPen(QColor(255, 255, 255, 55), max(1.5, w * 0.0018), Qt.PenStyle.DashLine)
                    )
                    outline.setZValue(12)
                self._scene.addItem(outline)

            # Interactive '+ Add Slide' footer right at the bottom of the strip
            footer_y = n_slides * h + gap_above_footer
            add_img = self._render_add_slide_card(w, footer_h)
            add_item = QGraphicsPixmapItem(QPixmap.fromImage(add_img))
            add_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            add_item.setPos(0, footer_y)
            add_item.setZValue(25)
            self._scene.addItem(add_item)
            self._add_slide_rect = QRectF(0, footer_y, w, footer_h)
            dims = (w, total_h)

        if dims != self._last_dims:
            self._last_dims = dims
            self._apply_zoom()

    def _hit_card(self, pt: QPointF) -> int:
        for i, r in enumerate(self._hits.card_rects):
            if r.contains(pt):
                return i
        return -1

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = self.mapToScene(event.position().toPoint())

            # 0. Clicking '+ Add Slide' footer at the bottom of a WeChat strip
            if self._add_slide_rect is not None and self._add_slide_rect.contains(pt):
                self.add_slide_clicked_in_strip.emit()
                event.accept()
                return

            if self._slide is None and not self._visible_entries:
                super().mousePressEvent(event)
                return

            # In WeChat Vertical Strip mode, clicking another slide selects it immediately!
            if self._deck_settings.wechat_stitch and self._visible_entries:
                _, h = get_wrapped_logical_dimensions(self._deck_settings)
                local_idx = int(pt.y() // max(1, h))
                if 0 <= local_idx < len(self._visible_entries):
                    global_idx = self._visible_entries[local_idx][0]
                    if global_idx != self._selected_idx:
                        self.slide_clicked_in_strip.emit(global_idx)
                        event.accept()
                        return

            if self._slide is None:
                super().mousePressEvent(event)
                return

            # 1. Check Magnifier Target Ring & Loupe Circle first
            if self._slide.template == "magnifier":
                if self._hits.target_center is not None:
                    if (
                        math.hypot(
                            pt.x() - self._hits.target_center.x(),
                            pt.y() - self._hits.target_center.y(),
                        )
                        <= max(24.0, self._hits.target_radius_px * 1.6)
                    ):
                        self._drag_kind = "target"
                        self.setCursor(Qt.CursorShape.ClosedHandCursor)
                        event.accept()
                        return
                if self._hits.loupe_center is not None:
                    if (
                        math.hypot(
                            pt.x() - self._hits.loupe_center.x(),
                            pt.y() - self._hits.loupe_center.y(),
                        )
                        <= self._hits.loupe_radius_px
                    ):
                        self._drag_kind = "loupe"
                        self.setCursor(Qt.CursorShape.ClosedHandCursor)
                        event.accept()
                        return

            # 2. Check card hit (cards / grid_2x2 / before_after)
            cidx = self._hit_card(pt)
            if cidx >= 0 and cidx < len(self._slide.cards):
                self.card_clicked.emit(cidx)
                card = self._slide.cards[cidx]
                if card.image is not None:
                    self._drag_kind = "card"
                    self._drag_card_idx = cidx
                    self._drag_start = pt
                    self._drag_orig_ox = card.offset_x
                    self._drag_orig_oy = card.offset_y
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return

            # 3. Main photo pan (including 1-photo Mega Wall!)
            has_single_main = (
                self._slide.image is not None
                or (self._slide.template == "mega_wall" and len(self._slide.wall_images) == 1)
            )
            if has_single_main and self._hits.photo_rect and self._hits.photo_rect.contains(pt):
                self._drag_kind = "main"
                self._drag_start = pt
                self._drag_orig_ox = self._slide.offset_x
                self._drag_orig_oy = self._slide.offset_y
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = self.mapToScene(event.position().toPoint())
            if self._add_slide_rect is not None and self._add_slide_rect.contains(pt):
                event.accept()
                return
            if self._slide is not None:
                cidx = self._hit_card(pt)
                if cidx >= 0:
                    self.photo_double_clicked.emit(cidx)
                    event.accept()
                    return
                if self._hits.photo_rect is None or self._hits.photo_rect.contains(pt):
                    self.photo_double_clicked.emit(-1)
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pt = self.mapToScene(event.position().toPoint())
        w, h = get_wrapped_logical_dimensions(self._deck_settings)

        if self._drag_kind is None:
            if self._add_slide_rect is not None and self._add_slide_rect.contains(pt):
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            super().mouseMoveEvent(event)
            return

        if self._drag_kind == "target":
            local_y = pt.y() % float(h) if self._deck_settings.wechat_stitch else pt.y()
            self.loupe_moved.emit(
                "target", clamp(pt.x() / float(w), 0.04, 0.96), clamp(local_y / float(h), 0.04, 0.96)
            )
            event.accept()
            return

        if self._drag_kind == "loupe":
            local_y = pt.y() % float(h) if self._deck_settings.wechat_stitch else pt.y()
            self.loupe_moved.emit(
                "loupe", clamp(pt.x() / float(w), 0.14, 0.86), clamp(local_y / float(h), 0.14, 0.86)
            )
            event.accept()
            return

        if self._drag_kind == "card" and self._slide is not None and 0 <= self._drag_card_idx < len(self._hits.card_rects):
            r = self._hits.card_rects[self._drag_card_idx]
            card = self._slide.cards[self._drag_card_idx]
            nx = clamp(self._drag_orig_ox + (pt.x() - self._drag_start.x()) / max(1.0, r.width()), -1.5, 1.5)
            ny = clamp(self._drag_orig_oy + (pt.y() - self._drag_start.y()) / max(1.0, r.height()), -1.5, 1.5)
            self.photo_transformed.emit(self._drag_card_idx, nx, ny, card.scale)
            event.accept()
            return

        if self._drag_kind == "main" and self._slide is not None and self._hits.photo_rect is not None:
            r = self._hits.photo_rect
            nx = clamp(self._drag_orig_ox + (pt.x() - self._drag_start.x()) / max(1.0, r.width()), -1.5, 1.5)
            ny = clamp(self._drag_orig_oy + (pt.y() - self._drag_start.y()) / max(1.0, r.height()), -1.5, 1.5)
            self.photo_transformed.emit(-1, nx, ny, self._slide.scale)
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_kind is not None:
            self._drag_kind = None
            self._drag_card_idx = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
            return

        if self._slide is None:
            super().wheelEvent(event)
            return

        pt = self.mapToScene(event.position().toPoint())
        factor = 1.08 if event.angleDelta().y() > 0 else 1.0 / 1.08

        cidx = self._hit_card(pt)
        if cidx >= 0 and cidx < len(self._slide.cards) and self._slide.cards[cidx].image is not None:
            card = self._slide.cards[cidx]
            self.photo_transformed.emit(cidx, card.offset_x, card.offset_y, clamp(card.scale * factor, 0.25, 5.0))
            event.accept()
            return

        has_single_main = (
            self._slide.image is not None
            or (self._slide.template == "mega_wall" and len(self._slide.wall_images) == 1)
        )
        if has_single_main:
            self.photo_transformed.emit(
                -1,
                self._slide.offset_x,
                self._slide.offset_y,
                clamp(self._slide.scale * factor, 0.25, 5.0),
            )
            event.accept()
            return

        super().wheelEvent(event)

    def _extract_paths(self, mime_data) -> List[str]:
        if not mime_data.hasUrls():
            return []
        return [
            url.toLocalFile()
            for url in mime_data.urls()
            if url.isLocalFile() and is_supported_image(url.toLocalFile())
        ]

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._extract_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = self._extract_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        pt = self.mapToScene(event.position().toPoint())
        cidx = self._hit_card(pt)
        self.files_dropped.emit(cidx, paths)
        event.acceptProposedAction()
