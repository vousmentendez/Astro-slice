from __future__ import annotations

import math
from typing import Dict, List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
)

from ..background import build_blurred_backdrop_qimage
from ..exporter import compute_watermark_rect, render_watermark_layer
from ..geometry import (
    clamp,
    compute_diagonal_strips,
    compute_strip_coverage_clearance,
    get_grid_logical_dimensions,
    hit_test_strip,
)
from ..i18n import tr
from ..image_utils import is_supported_image
from ..models import GridSettings, StripItem, WatermarkConfig
from ..presets import get_safe_area_for_preset


class StripCanvasView(QGraphicsView):
    """
    Interactive QGraphicsView + QGraphicsScene for the Diagonal Strip Grid.
    - Clips each strip photo inside its diagonal QGraphicsPathItem (ItemClipsChildrenToShape)
    - Drag & drop JPG/JPEG/PNG directly from Windows Explorer onto any diagonal strip
    - Click to select strip, drag to pan photo, wheel to zoom photo, Ctrl+wheel to zoom view
    - Click & drag watermark directly on canvas
    - Automatic zoom-to-fit on resize
    """

    strip_selected = Signal(int)  # -1 means deselected
    strip_transform_changed = Signal(int, float, float, float)  # idx, offset_x, offset_y, scale
    files_dropped_on_strip = Signal(int, list)  # strip_idx, List[str]
    watermark_moved = Signal(float, float)  # normalized custom_x, custom_y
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

        # State references updated by MainWindow
        self._grid_settings = GridSettings()
        self._strips: List[StripItem] = []
        self._pixmaps: Dict[str, QPixmap] = {}  # file_path -> preview QPixmap
        self._selected_index: Optional[int] = 0
        self._hovered_drop_index: Optional[int] = None

        self._watermark = WatermarkConfig()
        self._logo_pixmap: Optional[QPixmap] = None
        self._wm_rect: Optional[QRectF] = None

        # Viewport zoom state
        self._zoom_mode: str = "fit"  # 'fit' | 'manual'
        self._manual_scale: float = 1.0

        # Pointer interaction state
        self._drag_kind: Optional[str] = None  # 'strip' | 'watermark'
        self._drag_strip_idx: int = -1
        self._drag_start_scene = QPointF()
        self._drag_orig_offset_x: float = 0.0
        self._drag_orig_offset_y: float = 0.0
        self._drag_orig_wm_center = QPointF()
        self._hovering_wm: bool = False

        # Track drop highlight item for instant visual feedback during dragMove
        self._drop_overlay_item: Optional[QGraphicsPathItem] = None

    def set_state(
        self,
        grid_settings: GridSettings,
        strips: List[StripItem],
        pixmaps: Dict[str, QPixmap],
        selected_index: Optional[int],
        watermark: WatermarkConfig,
        logo_pixmap: Optional[QPixmap],
    ) -> None:
        self._grid_settings = grid_settings
        self._strips = strips
        self._pixmaps = pixmaps
        self._selected_index = selected_index
        self._watermark = watermark
        self._logo_pixmap = logo_pixmap
        self.rebuild_scene()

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
        w, h = get_grid_logical_dimensions(self._grid_settings)
        if w <= 0 or h <= 0:
            return
        if self._zoom_mode == "fit":
            margin = 36
            scene_rect = QRectF(-margin, -margin, w + margin * 2, h + margin * 2)
            self.fitInView(scene_rect, Qt.AspectRatioMode.KeepAspectRatio)
        else:
            self.resetTransform()
            self.scale(self._manual_scale, self._manual_scale)
        self.zoom_scale_changed.emit(self.transform().m11())

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._zoom_mode == "fit":
            self._apply_zoom()

    def rebuild_scene(self) -> None:
        w, h = get_grid_logical_dimensions(self._grid_settings)
        self._scene.clear()
        self._drop_overlay_item = None
        self._scene.setSceneRect(QRectF(0, 0, w, h))

        # Canvas outer clip container so outer strip polygons never spill outside [0, W] x [0, H]
        canvas_path = QPainterPath()
        canvas_path.addRect(QRectF(0, 0, w, h))
        canvas_root = QGraphicsPathItem(canvas_path)
        canvas_root.setBrush(QBrush(QColor(self._grid_settings.background_color or "#121212")))
        canvas_root.setPen(QPen(QColor("#2c2c2c"), max(1.0, w * 0.001)))
        canvas_root.setFlag(QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape, True)
        self._scene.addItem(canvas_root)

        # Optional blurred-photo backdrop behind strips (visible through unfilled gaps or empty slots)
        if self._grid_settings.bg_mode == "blur":
            strip_paths = [
                s.image.file_path
                for s in self._strips[: self._grid_settings.strip_count]
                if s.image is not None
            ]
            if strip_paths:
                bd = build_blurred_backdrop_qimage(
                    w,
                    h,
                    strip_paths,
                    blur_strength=self._grid_settings.bg_blur,
                    dim_pct=self._grid_settings.bg_dim,
                    fallback_color=self._grid_settings.background_color,
                    pixmaps_cache=self._pixmaps,
                )
                bd_item = QGraphicsPixmapItem(
                    QPixmap.fromImage(
                        bd.scaled(
                            w,
                            h,
                            Qt.AspectRatioMode.IgnoreAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    ),
                    canvas_root,
                )
                bd_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                bd_item.setZValue(-10)

        strip_geoms, dividers = compute_diagonal_strips(
            float(w),
            float(h),
            self._grid_settings.strip_count,
            self._grid_settings.angle,
        )

        # Build each clipped diagonal strip
        for i, geom in enumerate(strip_geoms):
            poly = QPolygonF([QPointF(px, py) for px, py in geom.polygon])
            path = QPainterPath()
            path.addPolygon(poly)
            path.closeSubpath()

            strip_container = QGraphicsPathItem(path, canvas_root)
            strip_container.setFlag(QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape, True)
            strip_container.setPen(QPen(Qt.PenStyle.NoPen))

            item = self._strips[i] if i < len(self._strips) else None
            pix = (
                self._pixmaps.get(item.image.file_path)
                if item and item.image
                else None
            )

            if item and item.image and pix is not None and not pix.isNull():
                strip_container.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                pix_w = pix.width()
                pix_h = pix.height()
                base_scale = max(geom.bbox_width / pix_w, geom.bbox_height / pix_h)
                final_scale = base_scale * item.scale

                pix_item = QGraphicsPixmapItem(pix, strip_container)
                pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                pix_item.setTransformOriginPoint(pix_w / 2.0, pix_h / 2.0)

                cx = geom.center_x + item.offset_x * w
                cy = geom.center_y + item.offset_y * h
                pix_item.setPos(cx - pix_w / 2.0, cy - pix_h / 2.0)
                pix_item.setScale(final_scale)
                pix_item.setRotation(item.rotation)
            else:
                # Empty strip placeholder
                bg_hex = "#181818" if i % 2 == 0 else "#1d1d1d"
                strip_container.setBrush(QBrush(QColor(bg_hex)))

                num_size = max(16, min(36, round(geom.bbox_width * 0.16)))
                num_lbl = QGraphicsSimpleTextItem(f"#{i + 1}", strip_container)
                num_font = QFont("Segoe UI")
                num_font.setPixelSize(num_size)
                num_font.setBold(True)
                num_lbl.setFont(num_font)
                num_lbl.setBrush(
                    QBrush(QColor("#d4d4d4" if self._selected_index == i else "#525252"))
                )
                nb = num_lbl.boundingRect()
                num_lbl.setPos(geom.center_x - nb.width() / 2.0, geom.center_y - nb.height() * 0.85)

                if geom.bbox_width > 95:
                    hint_lbl = QGraphicsSimpleTextItem(tr("canvas_drop_hint"), strip_container)
                    hint_font = QFont("Segoe UI")
                    hint_font.setPixelSize(max(11, min(15, round(geom.bbox_width * 0.065))))
                    hint_lbl.setFont(hint_font)
                    hint_lbl.setBrush(QBrush(QColor("#525252")))
                    hb = hint_lbl.boundingRect()
                    hint_lbl.setPos(geom.center_x - hb.width() / 2.0, geom.center_y + nb.height() * 0.15)

        # Draw dividing borders between strips
        if self._grid_settings.border_width > 0:
            ref_scale = max(w, h) / 1920.0
            eff_w = max(1.0, self._grid_settings.border_width * ref_scale)
            tan_a = math.tan(math.radians(self._grid_settings.angle))
            bleed = eff_w * 2.0

            pen = QPen(QColor(self._grid_settings.border_color or "#000000"))
            pen.setWidthF(eff_w)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)

            for div in dividers:
                line = QGraphicsLineItem(
                    div.x_top + bleed * tan_a,
                    div.y_top - bleed,
                    div.x_bot - bleed * tan_a,
                    div.y_bot + bleed,
                    canvas_root,
                )
                line.setPen(pen)
                line.setZValue(20)

        # Selection highlight & edge-fill visual feedback (Blue = touching edge, Amber + bubble = unfilled!)
        edge_tol = max(7.0, max(w, h) * 0.006)
        for i, geom in enumerate(strip_geoms):
            item = self._strips[i] if i < len(self._strips) else None
            if item is None or item.image is None:
                continue
            pix = self._pixmaps.get(item.image.file_path)
            if pix is None or pix.isNull():
                continue

            clearance = compute_strip_coverage_clearance(
                geom,
                float(w),
                float(h),
                float(pix.width()),
                float(pix.height()),
                item.offset_x,
                item.offset_y,
                item.scale,
                item.rotation,
            )

            is_sel = self._selected_index == i
            is_unfilled = clearance < -1.5
            is_touching_edge = -1.5 <= clearance <= edge_tol

            if is_unfilled or (is_sel and is_touching_edge):
                poly = QPolygonF([QPointF(px, py) for px, py in geom.polygon])
                sp = QPainterPath()
                sp.addPolygon(poly)
                sp.closeSubpath()
                clipped = sp.intersected(canvas_path)
                hl_item = QGraphicsPathItem(clipped, canvas_root)
                hl_item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                if is_unfilled:
                    pen = QPen(QColor("#f59e0b"), max(3.5, max(w, h) * 0.0030), Qt.PenStyle.DashLine)
                    hl_item.setPen(pen)
                    hl_item.setZValue(32)

                    # Subtle speech-bubble warning pill on unfilled strip
                    badge_txt = tr("slice_unfilled_tip")
                    bf = QFont("Segoe UI")
                    bf.setPixelSize(max(12, round(min(w, h) * 0.017)))
                    bf.setBold(True)
                    t_item = QGraphicsSimpleTextItem(badge_txt, canvas_root)
                    t_item.setFont(bf)
                    t_item.setBrush(QBrush(QColor("#fef3c7")))
                    tb = t_item.boundingRect()
                    bw = tb.width() + 16
                    bh = tb.height() + 8
                    bx = clamp(geom.center_x - bw / 2.0, 8.0, w - bw - 8.0)
                    by = clamp(geom.center_y - bh / 2.0, 8.0, h - bh - 8.0)

                    pill_path = QPainterPath()
                    pill_path.addRoundedRect(QRectF(bx, by, bw, bh), bh / 2.0, bh / 2.0)
                    pill = QGraphicsPathItem(pill_path, canvas_root)
                    pill.setBrush(QBrush(QColor(120, 53, 15, 225)))
                    pill.setPen(QPen(QColor("#f59e0b"), max(1.2, w * 0.001)))
                    pill.setZValue(38)
                    t_item.setPos(bx + 8, by + 4)
                    t_item.setZValue(39)
                else:
                    # Crisp electric blue glow when zoomed/panned right onto the frame edge!
                    pen = QPen(QColor("#38bdf8"), max(4.0, max(w, h) * 0.0036))
                    hl_item.setPen(pen)
                    hl_item.setZValue(33)

        # Standard white selection outline when comfortably filled (neither unfilled nor touching edge)
        if (
            self._selected_index is not None
            and 0 <= self._selected_index < len(strip_geoms)
        ):
            sel_geom = strip_geoms[self._selected_index]
            sel_item_data = (
                self._strips[self._selected_index]
                if self._selected_index < len(self._strips)
                else None
            )
            draw_white = True
            if sel_item_data and sel_item_data.image:
                spix = self._pixmaps.get(sel_item_data.image.file_path)
                if spix and not spix.isNull():
                    cl = compute_strip_coverage_clearance(
                        sel_geom,
                        float(w),
                        float(h),
                        float(spix.width()),
                        float(spix.height()),
                        sel_item_data.offset_x,
                        sel_item_data.offset_y,
                        sel_item_data.scale,
                        sel_item_data.rotation,
                    )
                    if cl <= edge_tol:
                        draw_white = False

            if draw_white:
                sel_poly = QPolygonF([QPointF(px, py) for px, py in sel_geom.polygon])
                sel_path = QPainterPath()
                sel_path.addPolygon(sel_poly)
                sel_path.closeSubpath()
                sel_clipped = sel_path.intersected(canvas_path)

                sel_item = QGraphicsPathItem(sel_clipped, canvas_root)
                sel_pen = QPen(QColor(255, 255, 255, 215))
                sel_pen.setWidthF(max(3.0, max(w, h) * 0.0028))
                sel_item.setPen(sel_pen)
                sel_item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                sel_item.setZValue(30)

        # Optional Safe Area guide (e.g., YouTube Banner)
        safe = get_safe_area_for_preset(self._grid_settings.aspect_preset)
        if safe is not None:
            sx, sy, sw, sh = safe
            safe_rect = QGraphicsRectItem(QRectF(sx * w, sy * h, sw * w, sh * h), canvas_root)
            spen = QPen(QColor(255, 255, 255, 110), max(1.5, w * 0.0012), Qt.PenStyle.DashLine)
            safe_rect.setPen(spen)
            safe_rect.setZValue(35)

        # Optional Instagram Carousel Split vertical guides (preview-only)
        splits = max(1, min(10, int(self._grid_settings.carousel_splits)))
        if splits > 1:
            split_pen = QPen(
                QColor(110, 215, 255, 185),
                max(2.0, max(w, h) * 0.0018),
                Qt.PenStyle.DashLine,
            )
            slide_w = w / float(splits)
            badge_font = QFont("Segoe UI")
            badge_font.setPixelSize(max(13, round(min(w, h) * 0.022)))
            badge_font.setBold(True)
            for k in range(splits):
                if k > 0:
                    sx = k * slide_w
                    sline = QGraphicsLineItem(sx, 0.0, sx, float(h), canvas_root)
                    sline.setPen(split_pen)
                    sline.setZValue(36)
                lbl = QGraphicsSimpleTextItem(f"{k + 1}/{splits}", canvas_root)
                lbl.setFont(badge_font)
                lbl.setBrush(QBrush(QColor(110, 215, 255, 215)))
                lb = lbl.boundingRect()
                lbl.setPos(k * slide_w + (slide_w - lb.width()) / 2.0, max(10.0, h * 0.014))
                lbl.setZValue(37)

        # Drag-over highlight overlay
        if (
            self._hovered_drop_index is not None
            and 0 <= self._hovered_drop_index < len(strip_geoms)
        ):
            drop_geom = strip_geoms[self._hovered_drop_index]
            drop_poly = QPolygonF([QPointF(px, py) for px, py in drop_geom.polygon])
            drop_path = QPainterPath()
            drop_path.addPolygon(drop_poly)
            drop_path.closeSubpath()
            drop_clipped = drop_path.intersected(canvas_path)

            self._drop_overlay_item = QGraphicsPathItem(drop_clipped, canvas_root)
            self._drop_overlay_item.setBrush(QBrush(QColor(255, 255, 255, 45)))
            drop_pen = QPen(QColor("#ffffff"))
            drop_pen.setWidthF(max(3.0, max(w, h) * 0.003))
            self._drop_overlay_item.setPen(drop_pen)
            self._drop_overlay_item.setZValue(40)

        # Watermark layer on top
        self._wm_rect = None
        if self._watermark.enabled:
            logo_qimg = (
                self._logo_pixmap.toImage()
                if self._logo_pixmap is not None and not self._logo_pixmap.isNull()
                else None
            )
            logo_size = (
                (logo_qimg.width(), logo_qimg.height())
                if logo_qimg is not None
                else None
            )
            self._wm_rect = compute_watermark_rect(w, h, self._watermark, logo_size)
            rendered = render_watermark_layer(w, h, self._watermark, logo_qimg)
            if rendered is not None:
                wm_qimg, draw_rect = rendered
                wm_item = QGraphicsPixmapItem(QPixmap.fromImage(wm_qimg), canvas_root)
                wm_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                wm_item.setPos(draw_rect.topLeft())
                wm_item.setZValue(100)

                if (self._hovering_wm or self._drag_kind == "watermark") and self._wm_rect:
                    pad_box = max(5.0, w * 0.004)
                    box = QGraphicsRectItem(
                        self._wm_rect.adjusted(-pad_box, -pad_box, pad_box, pad_box),
                        canvas_root,
                    )
                    dash_pen = QPen(QColor(255, 255, 255, 190))
                    dash_pen.setWidthF(max(1.5, w * 0.0014))
                    dash_pen.setStyle(Qt.PenStyle.DashLine)
                    box.setPen(dash_pen)
                    box.setZValue(101)

        self._apply_zoom()

    def _is_point_in_watermark(self, scene_pt: QPointF) -> bool:
        if not self._watermark.enabled or self._wm_rect is None:
            return False
        w, _ = get_grid_logical_dimensions(self._grid_settings)
        pad = max(10.0, w * 0.008)
        return self._wm_rect.adjusted(-pad, -pad, pad, pad).contains(scene_pt)

    # --- Mouse Interactions ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = self.mapToScene(event.position().toPoint())
            w, h = get_grid_logical_dimensions(self._grid_settings)

            if self._is_point_in_watermark(pt) and self._wm_rect is not None:
                self._drag_kind = "watermark"
                self._drag_start_scene = pt
                self._drag_orig_wm_center = self._wm_rect.center()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return

            idx = hit_test_strip(
                pt.x(),
                pt.y(),
                float(w),
                float(h),
                self._grid_settings.strip_count,
                self._grid_settings.angle,
            )
            if idx >= 0:
                self.strip_selected.emit(idx)
                item = self._strips[idx] if idx < len(self._strips) else None
                if item and item.image:
                    self._drag_kind = "strip"
                    self._drag_strip_idx = idx
                    self._drag_start_scene = pt
                    self._drag_orig_offset_x = item.offset_x
                    self._drag_orig_offset_y = item.offset_y
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
            else:
                self.strip_selected.emit(-1)

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pt = self.mapToScene(event.position().toPoint())
        w, h = get_grid_logical_dimensions(self._grid_settings)

        if self._drag_kind == "watermark":
            dx = pt.x() - self._drag_start_scene.x()
            dy = pt.y() - self._drag_start_scene.y()
            nx = clamp(self._drag_orig_wm_center.x() + dx, 0.0, float(w)) / float(w)
            ny = clamp(self._drag_orig_wm_center.y() + dy, 0.0, float(h)) / float(h)
            self.watermark_moved.emit(nx, ny)
            event.accept()
            return

        if self._drag_kind == "strip" and 0 <= self._drag_strip_idx < len(self._strips):
            dx = pt.x() - self._drag_start_scene.x()
            dy = pt.y() - self._drag_start_scene.y()
            item = self._strips[self._drag_strip_idx]
            new_ox = self._drag_orig_offset_x + dx / float(w)
            new_oy = self._drag_orig_offset_y + dy / float(h)
            self.strip_transform_changed.emit(self._drag_strip_idx, new_ox, new_oy, item.scale)
            event.accept()
            return

        # Hover cursor feedback
        hover_wm = self._is_point_in_watermark(pt)
        if hover_wm != self._hovering_wm:
            self._hovering_wm = hover_wm
            self.rebuild_scene()

        if hover_wm:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            idx = hit_test_strip(
                pt.x(),
                pt.y(),
                float(w),
                float(h),
                self._grid_settings.strip_count,
                self._grid_settings.angle,
            )
            if idx >= 0 and idx < len(self._strips) and self._strips[idx].image:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_kind is not None:
            self._drag_kind = None
            self._drag_strip_idx = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.rebuild_scene()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Ctrl + Wheel zooms the viewport canvas
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
            return

        # Normal Wheel zooms the image inside the hovered/selected strip
        pt = self.mapToScene(event.position().toPoint())
        w, h = get_grid_logical_dimensions(self._grid_settings)
        idx = hit_test_strip(
            pt.x(),
            pt.y(),
            float(w),
            float(h),
            self._grid_settings.strip_count,
            self._grid_settings.angle,
        )
        target = idx if idx >= 0 else (self._selected_index if self._selected_index is not None else -1)
        if 0 <= target < len(self._strips) and self._strips[target].image:
            item = self._strips[target]
            if self._selected_index != target:
                self.strip_selected.emit(target)
            factor = 1.08 if event.angleDelta().y() > 0 else 1.0 / 1.08
            new_scale = clamp(item.scale * factor, 0.2, 5.0)
            self.strip_transform_changed.emit(target, item.offset_x, item.offset_y, new_scale)
            event.accept()
            return

        super().wheelEvent(event)

    # --- Windows Explorer Drag & Drop ---
    def _extract_image_paths(self, mime_data) -> List[str]:
        if not mime_data.hasUrls():
            return []
        paths: List[str] = []
        for url in mime_data.urls():
            if url.isLocalFile():
                p = url.toLocalFile()
                if is_supported_image(p):
                    paths.append(p)
        return paths

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_image_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if not self._extract_image_paths(event.mimeData()):
            event.ignore()
            return
        pt = self.mapToScene(event.position().toPoint())
        w, h = get_grid_logical_dimensions(self._grid_settings)
        idx = hit_test_strip(
            pt.x(),
            pt.y(),
            float(w),
            float(h),
            self._grid_settings.strip_count,
            self._grid_settings.angle,
        )
        new_hover = idx if idx >= 0 else None
        if new_hover != self._hovered_drop_index:
            self._hovered_drop_index = new_hover
            self.rebuild_scene()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        if self._hovered_drop_index is not None:
            self._hovered_drop_index = None
            self.rebuild_scene()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        paths = self._extract_image_paths(event.mimeData())
        pt = self.mapToScene(event.position().toPoint())
        w, h = get_grid_logical_dimensions(self._grid_settings)
        idx = hit_test_strip(
            pt.x(),
            pt.y(),
            float(w),
            float(h),
            self._grid_settings.strip_count,
            self._grid_settings.angle,
        )
        self._hovered_drop_index = None
        if paths:
            target_idx = idx if idx >= 0 else 0
            self.files_dropped_on_strip.emit(target_idx, paths)
            event.acceptProposedAction()
        else:
            self.rebuild_scene()
            event.ignore()
